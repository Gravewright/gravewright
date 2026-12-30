"""Domain API shared by native browser code and mounted extensions.

Only the explicit registry is callable. Identity is always derived from the
session; a module additionally names the activation set it was started from.
"""
from contextlib import nullcontext
import json
from uuid import UUID

from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from api import actors, tokens, maps, journals, resources, chat, dice, table, trade
from api.errors import AuthError, JournalError, MapError, RollError
from gravewright.accounts.views import read_json
from gravewright.campaigns.views import authenticated
from .packages import CONTRACT, ModuleFailure, explained

DOMAINS = {'actors': actors, 'tokens': tokens, 'maps': maps, 'journals': journals}
RESOURCE_DOMAINS = {'items', 'combat', 'cards', 'audio', 'compendiums', 'clocks', 'clues', 'mindmaps', 'trade'}


def invoke(campaign_id, user_id, domain, method, payload, request_id=None, scene_id=None):
    """Map an explicitly registered browser method onto its native public service.

    Read methods return the user's projection; writes retain native receipts,
    version checks and post-commit notifications. A caller bound to one scene passes
    ``scene_id``: attempts to target another scene then fail as stale contexts.
    """
    if not isinstance(domain, str) or not isinstance(method, str) or not isinstance(payload, dict):
        raise ModuleFailure('invalid_data')
    p = dict(payload)
    # A caller's scene is authoritative; a payload cannot silently retarget it.
    if scene_id is not None:
        if domain in ('clocks', 'clues', 'mindmaps') and p.get('scopeSceneId') is not None and str(p['scopeSceneId']) != str(scene_id):
            raise ModuleFailure('stale_context')
        if domain == 'maps' and method == 'navigate' and any(key in p and p[key] is None for key in ('sceneId', 'mapId')):
            raise ModuleFailure('stale_context')
        for key in ('sceneId', 'mapId'):
            if p.get(key) is not None and str(p[key]) != str(scene_id):
                raise ModuleFailure('stale_context')
        p['sceneId'] = p['mapId'] = str(scene_id)
    if domain == 'mindmaps' and 'sceneId' in p and 'mapId' in p and str(p['sceneId']) != str(p['mapId']):
        raise ModuleFailure('invalid_data')
    scene = p.get('sceneId') or p.get('mapId')
    try:
        if domain == 'journals' and method in ('resources', 'resolve'):
            allowed = {'resources': {'query', 'kinds', 'limit'}, 'resolve': {'reference'}}[method] | {'sceneId', 'mapId'}
            if set(p) - allowed or ('sceneId' in p and 'mapId' in p and p['sceneId'] != p['mapId']):
                raise ModuleFailure('invalid_data')
            if method == 'resources':
                return journals.resources(campaign_id, user_id, query=p.get('query', ''),
                    kinds=p.get('kinds'), limit=p.get('limit', 80), scene_id=scene)
            return journals.resolve(campaign_id, user_id, p.get('reference'))
        if domain == 'mindmaps' and method in ('read', 'resources', 'resolve'):
            from gravewright.table import mindmaps
            contexts = {'sceneId', 'mapId'}
            allowed = {'read': {'id'}, 'resources': {'query', 'kinds', 'limit'}, 'resolve': {'reference'}}[method] | contexts
            if set(p) - allowed:
                raise ModuleFailure('invalid_data')
            if method == 'read':
                return mindmaps.public_read(campaign_id, user_id, p.get('id'), scene)
            if method == 'resources':
                return mindmaps.public_resources(campaign_id, user_id, query=p.get('query', ''),
                    kinds=p.get('kinds'), limit=p.get('limit', 80), scene_id=scene)
            return mindmaps.public_resolve(campaign_id, user_id, p.get('reference'))
        if domain == 'visibility' and method == 'query':
            from gravewright.maps.spatial_visibility import query
            return query(campaign_id, user_id, p)
        if domain == 'levels':
            from gravewright.maps import levels
            if method in ('state', 'list'):
                if set(p) - {'sceneId', 'mapId'}:
                    raise ModuleFailure('invalid_data')
                return levels.state(campaign_id, user_id, scene)
            return levels.command(campaign_id, user_id, method,
                {**{key: value for key, value in p.items() if key not in ('sceneId', 'mapId')}, 'sceneId': scene}, request_id)
        if domain in ('mapBuilder', 'blueprints') or domain == 'maps' and method == 'exportUniversalVtt':
            if method != 'state' and method not in CONTRACT['domains'].get(domain, {}):
                raise ModuleFailure('unavailable')
            from gravewright.maps.public import invoke as maps_invoke
            return maps_invoke(campaign_id, user_id, domain, method, p, request_id, scene_id=scene_id)
        if domain == 'system':
            from api import systems
            if method == 'state':
                return systems.capabilities(campaign_id, user_id)
            if method == 'call':
                # The scene the caller has open travels beside the operation's own data.
                return systems.call(campaign_id, user_id, p.get('operation'), p.get('data', {}),
                                    UUID(str(request_id)), scene_id=scene_id or scene)
            raise ModuleFailure('unavailable')
        if domain == 'library':
            from api import library
            if method == 'state':
                return library.state(campaign_id, user_id)
            action = CONTRACT['domains']['library'].get(method)
            if action is None:
                raise ModuleFailure('unavailable')
            return library.command(campaign_id, user_id, action, p, UUID(str(request_id)))
        if domain == 'ownership':
            from api import ownership
            if method in ('state', 'read'):
                return ownership.state(campaign_id, user_id, p.get('kind'), p.get('id'))
            if method == 'update':
                return ownership.command(campaign_id, user_id, p.get('kind'), p.get('id'),
                                         p, UUID(str(request_id)))
            raise ModuleFailure('unavailable')
        if domain == 'tokens' and method == 'transfer':
            from gravewright.tokens.transfer import transfer
            return transfer(campaign_id, user_id, p, request_id)
        if domain == 'tokens' and method in ('deathMarkers', 'setDeathMarker', 'clearDeathMarker'):
            allowed = {'tokenIds', 'sceneId', 'mapId'} | ({'options'} if method == 'setDeathMarker' else set())
            if set(p) - allowed:
                raise ModuleFailure('invalid_data')
            args = (campaign_id, user_id, p.get('tokenIds'))
            if method == 'deathMarkers':
                return tokens.death_marker.get(*args, scene_id=scene_id)
            rid = UUID(str(request_id))
            if method == 'clearDeathMarker':
                return tokens.death_marker.clear(*args, request_id=rid, scene_id=scene_id)
            return tokens.death_marker.set(*args, p.get('options'), request_id=rid, scene_id=scene_id)
        if domain in CONTRACT['domains']:
            if method == 'state':
                if domain in RESOURCE_DOMAINS:
                    return resources.state(campaign_id, user_id, domain, scene, p.get('previewTokenId'))
                if domain == 'tokens':
                    return tokens.state(campaign_id, user_id, scene)
                return DOMAINS[domain].state(campaign_id, user_id)
            if domain == 'actors' and method == 'sheet':
                return actors.sheet(campaign_id, user_id, p.get('id'), p.get('tokenId'))
            if domain == 'maps' and method == 'layers':
                return maps.layer_state(campaign_id, user_id, scene)
            if domain == 'maps' and method == 'travel':
                return maps.travel_state(campaign_id, user_id, scene)
            if domain == 'trade' and method == 'goods':
                return trade.goods(campaign_id, user_id, p.get('id'), p.get('actorId'))
            action = CONTRACT['domains'][domain].get(method)
            if action is None:
                raise ModuleFailure('unavailable')
            rid = UUID(str(request_id))
            if domain in RESOURCE_DOMAINS:
                return resources.command(campaign_id, user_id, domain, action, p, rid)
            return DOMAINS[domain].command(campaign_id, user_id, action, p, rid)
        if domain == 'chat':
            if method == 'history':
                return chat.history(campaign_id, user_id, scene)
            if method == 'send':
                return chat.send(campaign_id, user_id, p.get('text'), UUID(str(request_id)), scene)
            if method == 'remove':
                if not p.get('id'):
                    raise ModuleFailure('invalid_data')
                return chat.remove(campaign_id, user_id, p['id'])
            if method == 'clear':
                return chat.remove(campaign_id, user_id)
        if domain == 'dice' and method == 'roll':
            return dice.roll(campaign_id, user_id, p.get('expression'), UUID(str(request_id)),
                             repeat=p.get('repeat', 1), label=p.get('label', ''),
                             visibility=p.get('visibility', 'public'), map_id=scene)
        if domain == 'table':
            if method in ('present', 'presentation'):
                from gravewright.table import presentations
                if method == 'present':
                    document = {key: value for key, value in p.items() if key not in ('sceneId', 'mapId')}
                    return presentations.present(campaign_id, user_id, document, request_id)
                return presentations.resolve(p.get('ticket'), user_id, campaign_id)
            if method == 'search':
                return table.search(campaign_id, user_id, p.get('query', ''), kind=p.get('kind',''), recent=p.get('recent'))
            if method == 'lobby':
                return table.lobby(campaign_id, user_id)
            if method == 'updateLobby':
                return table.update_lobby(campaign_id, user_id, p)
        raise ModuleFailure('unavailable')
    except ModuleFailure:
        raise
    except (JournalError, MapError, AuthError, RollError) as error:
        code = getattr(error, 'code', 'invalid_data')
        code = {'forbidden': 'permission_denied', 'not_a_member': 'permission_denied',
                'gm_required': 'permission_denied', 'owner_required': 'permission_denied',
                'blocked': 'permission_denied', 'invalid_input': 'invalid_data'}.get(code, code)
        if code not in ('not_found', 'permission_denied', 'conflict', 'invalid_data', 'unavailable', 'stale_context'):
            code = 'invalid_data'
        raise ModuleFailure(code, str(error)) from None
    except (ValueError, TypeError, KeyError):
        raise ModuleFailure('invalid_data') from None


def caller(table_id, module_id):
    """Attribute writes to the calling package; this describes them, it grants nothing."""
    if module_id is None:
        return nullcontext()
    from gravewright.campaigns.models import Campaign
    from gravewright.campaigns.systems import resolve_system_id
    from gravewright.tokens.death_markers import acting_as
    system = Campaign.objects.filter(pk=table_id).values_list('system', flat=True).first()
    return acting_as('system' if module_id == resolve_system_id(system) else 'module', module_id)


@require_http_methods(['GET', 'POST'])
@authenticated
@explained
def call(request, table_id, module_id=None):
    """Share dispatch while native services own their transaction scopes.

    In particular, map rendering prepares files outside its write transaction
    and rechecks authority and revisions when committing the prepared result.
    """
    if request.method == 'GET':
        question = request.GET.get('question', '')
        if len(question) > 7000:
            raise ModuleFailure('limit')
        try:
            data = json.loads(question)
        except (ValueError, TypeError):
            raise ModuleFailure('invalid_data') from None
        if not isinstance(data, dict) or (data.get('domain'), data.get('method')) not in {
                ('levels', 'state'), ('levels', 'list'), ('visibility', 'query')}:
            raise ModuleFailure('permission_denied')
    else:
        data = read_json(request)
    allowed = {'domain', 'method', 'payload', 'requestId'}
    if module_id is not None:
        allowed.add('moduleSetRevision')
    if not isinstance(data, dict) or set(data) - allowed:
        raise ModuleFailure('invalid_data')
    # This check also covers operations like dice evaluation that do not read a resource.
    from gravewright.journals.services import member
    try:
        member(table_id, request.user.pk)
    except JournalError:
        raise ModuleFailure('permission_denied') from None
    if module_id is not None:
        from .views import identity
        identity(request, table_id, module_id, data)
    try:
        with caller(table_id, module_id):
            value = invoke(table_id, request.user.pk, data.get('domain'), data.get('method'),
                           data.get('payload', {}), data.get('requestId'))
    except ModuleFailure as error:
        failure = {'error': error.code}
        if error.message != error.code:
            failure['message'] = error.message
        return JsonResponse(failure, status=error.status)
    response = JsonResponse({'value': value})
    response['Cache-Control'] = 'private, no-store'
    return response
