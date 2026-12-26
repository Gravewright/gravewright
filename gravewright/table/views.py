"""Render the table shell and expose authorized resource/member state over HTTP."""

import json
from pathlib import Path

from django.conf import settings
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET

from gravewright.accounts.services import AuthError
from gravewright.campaigns.services import get_campaign
from gravewright.web.responses import navigate
from gravewright.administration.configuration import runtime

ROOT = Path(__file__).parent
DOCK = json.loads((ROOT / "dock.json").read_text(encoding="utf-8"))
TOOL_TEXT = json.loads((ROOT / 'tool_messages.json').read_text(encoding='utf-8'))
TEXT = json.loads((ROOT / "messages.json").read_text(encoding="utf-8"))


@require_GET
@ensure_csrf_cookie
def table(request, campaign_id, detached_chat=False):
    if not request.user.is_authenticated:
        return navigate(request, "/login")
    try:
        campaign = get_campaign(request.user, campaign_id)
    except AuthError:
        raise Http404 from None
    owner = any(
        m.user_id == request.user.pk and m.role == "gm"
        for m in campaign.memberships.all()
    )
    layers = DOCK["layers"] if owner else DOCK["layers"][:1]
    requested_layer = request.GET.get("layer")
    initial_layer = (requested_layer if owner and not detached_chat
                     and any(layer["id"] == requested_layer for layer in layers) else "game")
    member_role = next(m.role for m in campaign.memberships.all() if m.user_id == request.user.pk)
    from gravewright.campaigns.catalog import get_ruleset
    from gravewright.campaigns.systems import resolve_system_id, sheet_provider
    ruleset = get_ruleset(campaign.system, campaign_id=campaign.pk) or {}
    from gravewright.dice.preferences import FACES, state as dice_preferences
    from gravewright.tokens.death_markers import preference as death_marker_preference
    context = {
        'dice_faces': FACES,
        'death_marker': death_marker_preference(campaign.pk) if owner else None,
        'dice_preferences': dice_preferences(campaign.pk, request.user.pk),
        "actor_sheet_provider": sheet_provider(campaign.system),
        "system_id": resolve_system_id(campaign.system),
        "table_system": {
            "id": resolve_system_id(campaign.system),
            "title": ruleset.get("title") or campaign.system,
            "version": ruleset.get("version", ""),
            "available": bool(ruleset),
        },
        **TEXT,
        't': lambda key: TOOL_TEXT.get(key, key),
        'renderer_debug': runtime.APP_DEBUG,
        'command_palette_enabled': settings.COMMAND_PALETTE_ENABLED,
        # The GM assistant runs a CLI on this machine; only the campaign GM sees it.
        'assistant_enabled': bool(settings.GRAVEWRIGHT_ASSISTANT_CLI) and owner and member_role == 'gm',
        'lobby_enabled': settings.LOBBY_READY_CHECK_ENABLED,
        "detached_chat": detached_chat,
        "campaign": campaign,
        "owner": owner,
        "member_role": member_role,
        "layers": layers,
        "initial_layer": initial_layer,
        "tools": {
            layer["id"]: [
                tool
                for tool in DOCK["tools"][layer["id"]]
                if (owner or tool["id"] != 'visibility')
                and (member_role != 'streamer' or tool['id'] == 'select')
            ]
            for layer in layers
        },
        # Directories follow the selected system's document capabilities.
        "directories": [
            p
            for p in DOCK["directories"]
            if (owner or p["id"] not in {"scenes"})
            and (p['id'] != 'items' or ruleset.get('itemTypes'))
        ],
    }
    from gravewright.modules.localization import for_request
    from gravewright.web.localization import template_context
    # A table shows a translation only while its GM keeps the language module active there.
    for_request(request, campaign.pk)
    context.update(template_context(request))
    if not detached_chat:
        from gravewright.actors import services as actors
        from gravewright.journals import services as journals
        from gravewright.maps import services as maps
        from .domain import state
        context['initial_content'] = {
            'maps': maps.state(campaign.pk, request.user.pk),
            'actors': actors.state(campaign.pk, request.user.pk),
            'journals': journals.state(campaign.pk, request.user.pk),
            'items': state(campaign.pk, request.user.pk, 'items'),
        }
        context['has_scenes'] = bool(context['initial_content']['maps']['maps'])
        context['has_actors'] = bool(context['initial_content']['actors']['actors'])
    response = render(request, "gravewright_table/page.html", context, using="jinja2")
    response['Cache-Control'] = 'private, no-store'
    return response


@require_GET
def module_state(request,campaign_id,module):
    from .domain import state
    from gravewright.maps.services import MapError
    from gravewright.journals.services import JournalError
    from django.http import JsonResponse
    if not request.user.is_authenticated:return JsonResponse({'error':'Authentication required.'},status=403)
    try:return JsonResponse(state(campaign_id,request.user.pk,module,request.GET.get('sceneId') or None,request.GET.get('previewTokenId') or None))
    except (MapError,JournalError) as error:return JsonResponse({'error':str(error)},status=403)


@require_GET
def mindmap_read(request, campaign_id, method):
    """Native read routes remain usable by read-only guest streamer sessions."""
    from django.http import JsonResponse
    from gravewright.modules.frontend import invoke
    from gravewright.modules.packages import ModuleFailure
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'permission_denied'}, status=403)
    if method not in ('read', 'resources', 'resolve'):
        raise Http404
    raw = request.GET.get('payload', '{}')
    try:
        if len(raw) > 8192:
            raise ValueError()
        payload = json.loads(raw)
        value = invoke(campaign_id, request.user.pk, 'mindmaps', method, payload)
    except (ValueError, TypeError, RecursionError):
        return JsonResponse({'error': 'invalid_data'}, status=400)
    except ModuleFailure as error:
        return JsonResponse({'error': error.code, 'message': error.message}, status=error.status)
    response = JsonResponse(value, safe=value is not None)
    response['Cache-Control'] = 'private, no-store'
    return response


@require_GET
def permission_members(request,campaign_id):
    from django.http import JsonResponse
    from gravewright.journals.services import member,JournalError
    from gravewright.campaigns.models import Membership
    try:
        if not request.user.is_authenticated or member(campaign_id,request.user.pk).role!='gm':raise Http404
        return JsonResponse({'members':[{'id':str(m.user_id),'name':m.user.name} for m in Membership.objects.filter(campaign_id=campaign_id).select_related('user')]})
    except JournalError:raise Http404 from None
