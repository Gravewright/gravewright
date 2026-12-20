"""Recipient-bound presentations; tool presentations preserve existing access."""
from copy import deepcopy

from django.conf import settings
from django.core import signing
from django.db import transaction

from gravewright.campaigns.models import Campaign, Membership
from gravewright.journals.services import JournalError, identifier, member
from gravewright.maps.models import Receipt
from gravewright.maps.services import MapError

TTL = 90
SALT = 'gravewright.document.presentation.v1'
TOOL_KINDS = {'clock', 'clue', 'mindmap'}


def projection(who, payload):
    from gravewright.actors import services as actors
    from gravewright.items import services as items
    kind, resource_id = payload.get('kind'), payload.get('id')
    if not isinstance(kind, str):
        raise JournalError('Invalid document type.')
    if kind == 'actor':
        return actors.sheet(who.campaign_id, who.user_id, resource_id, payload.get('tokenId'))
    if kind == 'item' and not payload.get('tokenId'):
        return items.project(items.get(resource_id, who), who)
    if kind in TOOL_KINDS and not payload.get('tokenId'):
        from . import clocks, clues, mindmaps
        service = {'clock': clocks, 'clue': clues, 'mindmap': mindmaps}[kind]
        row = service._get(resource_id, who)
        if kind == 'clue' and who.role != 'gm':
            from .ownership import resource_allows
            if (row.visibility != 'players' or row.value != row.segments
                    or not resource_allows(who, 'clues', row, default='read')):
                raise JournalError('The presentation expired or is unavailable.', 'not_found')
        return service.project(row, who)
    raise JournalError('Invalid document type.')


@transaction.atomic
def present(campaign_id, user_id, payload, request_id):
    Campaign.objects.select_for_update().get(pk=campaign_id)
    who = member(campaign_id, user_id)
    if who.role != 'gm':
        raise JournalError('Only the GM can present a document.', 'forbidden')
    if set(payload) - {'kind', 'id', 'tokenId', 'targets'}:
        raise JournalError('Invalid command.')
    projection(who, payload)
    targets = payload.get('targets')
    if targets is not None:
        if not settings.TARGETED_HANDOUTS_ENABLED:
            raise JournalError('Targeted handouts are disabled.', 'forbidden')
        if not isinstance(targets, list) or not targets or len(targets) > 1000:
            raise JournalError('Choose at least one player.')
        targets = list(dict.fromkeys(str(identifier(value)) for value in targets))
        allowed = set(str(value) for value in Membership.objects.filter(
            campaign_id=campaign_id, user_id__in=targets, user__is_active=True,
            role__in=['player', 'streamer']).values_list('user_id', flat=True))
        if set(targets) != allowed:
            raise JournalError('Choose at least one player.')
    event = {'resource_type': payload['kind'], 'kind': payload['kind'],
             'id': str(identifier(payload['id'])), 'tokenId': payload.get('tokenId'),
             'campaign_id': str(campaign_id), 'issuer': str(user_id), 'target': '', 'targets': targets}
    rid = identifier(request_id)
    previous = Receipt.objects.filter(campaign_id=campaign_id, user_id=user_id, request_id=rid).first()
    if previous:
        if previous.result.get('presentation') != event:
            raise JournalError('This resource changed. Refresh before editing.', 'conflict')
        return previous.result
    result = {'presentation': event}
    Receipt.objects.create(campaign_id=campaign_id, user_id=user_id, request_id=rid, result=result)
    from gravewright.realtime.dispatch import send
    transaction.on_commit(lambda: send(campaign_id, {'type': 'room.handout', 'payload': event,
                                                     'request_id': str(rid)}), robust=True)
    return result


def ticket(event, user_id):
    return signing.dumps({**event, 'user_id': str(user_id)}, salt=SALT)


def resolve(value, user_id, campaign_id=None):
    try:
        if not isinstance(value, str) or not value or len(value) > 8192:
            raise ValueError()
        data = signing.loads(value, salt=SALT, max_age=TTL)
        if data['user_id'] != str(user_id) or (campaign_id and data['campaign_id'] != str(campaign_id)):
            raise ValueError()
        if data.get('targets') is not None and str(user_id) not in data['targets']:
            raise ValueError()
        recipient = member(data['campaign_id'], user_id)
        issuer = member(data['campaign_id'], data['issuer'])
        if issuer.role != 'gm':
            raise ValueError()
        view = deepcopy(projection(recipient if data['kind'] in TOOL_KINDS else issuer, data))
        view.pop('permissions', None)
        view.update(canEdit=False, canOpen=True)
        if data['kind'] in TOOL_KINDS:
            view.update(canConfigure=False)
            view.pop('gmNotes', None)
            view.pop('editorIds', None)
        for key in ('portraitUrl', 'tokenUrl'):
            if (view.get(key) or '').startswith('/game/actors/asset/'):
                view[key] = f"/game/document-presentation/{value}/asset/{view[key].rsplit('/', 1)[-1]}"
        return {'kind': data['kind'], 'view': view, 'tokenId': data.get('tokenId'), 'expiresIn': TTL}
    except (signing.BadSignature, KeyError, ValueError, TypeError, MapError, JournalError):
        raise JournalError('The presentation expired or is unavailable.', 'not_found') from None


def read(request, campaign_id, ticket):
    from django.http import JsonResponse, Http404, HttpResponseNotAllowed
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    if not request.user.is_authenticated:
        raise Http404
    try:
        response = JsonResponse(resolve(ticket, request.user.pk, campaign_id))
        response['Cache-Control'] = 'private, no-store'
        return response
    except JournalError:
        raise Http404 from None


def asset(request, ticket, asset_id):
    from django.http import FileResponse, Http404, HttpResponseNotAllowed
    from gravewright.actors.models import Asset
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    if not request.user.is_authenticated:
        raise Http404
    try:
        value = resolve(ticket, request.user.pk)
        if value['kind'] != 'actor':
            raise Http404
        row = Asset.objects.get(pk=asset_id, actor_id=value['view']['id'])
        from gravewright.campaigns.systems import asset_content_type
        response = FileResponse(row.file.open('rb'), content_type=asset_content_type(row.kind))
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response
    except (JournalError, Asset.DoesNotExist, OSError):
        raise Http404 from None
