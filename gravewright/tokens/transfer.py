"""Atomic scene/floor travel with durable retry and authorized destinations."""
from copy import deepcopy
import json

from django.db import transaction
from django.db.models import Q

from gravewright.campaigns.models import Campaign, Membership
from gravewright.combat.models import Encounter
from gravewright.journals.services import identifier, member
from gravewright.maps import audience, exploration, levels, regions, scene_floors
from gravewright.maps.scene_floor_geometry import formation_scale
from gravewright.maps import services as maps
from gravewright.maps.models import Receipt, SceneLevelSelection
from gravewright.maps.blueprint_delays import automation_request
from gravewright.maps.blueprint_world import _wall_blocks, _wall_blocks_hexes
from gravewright.realtime.dispatch import changed
from . import services as tokens


def placement(scene, selected):
    """Validate the complete formation, including occupied destination cells."""
    walls = list(levels.elements(scene).filter(kind="walls"))
    occupants = [(row.grid_x, row.grid_y, tokens.presentation(row)["token"]["size"])
                 for row in scene.tokens.filter(level_id=getattr(scene, '_level_id', None))
                 .exclude(pk__in=[token.pk for token in selected]).select_related("actor")]
    if len(selected) * max(1, len(walls) + len(occupants) + len(selected)) > 2_000_000:
        raise maps.MapError("Token creation limit exceeded.")
    cell, ox, oy, _, _ = tokens.geometry(scene)
    kind = tokens.hex_grid(scene)
    for token in selected:
        x, y = tokens.position(token, token.grid_x, token.grid_y)
        size = tokens.presentation(token)["token"]["size"]
        if kind:
            under = tokens.hexgrid.footprint(kind, size, x, y)
            overlaps = any(under & tokens.hexgrid.footprint(kind, other_size, px, py) for px, py, other_size in occupants)
            blocked = any(_wall_blocks_hexes(wall, token, kind, under, (x + size / 2, y + size / 2), (cell, ox, oy)) for wall in walls)
        else:
            overlaps = any(x < px + other_size and x + size > px and y < py + other_size and y + size > py
                           for px, py, other_size in occupants)
            left, top = ox + x * cell, oy + y * cell
            blocked = any(_wall_blocks(wall, token, left, top, left + size * cell, top + size * cell) for wall in walls)
        if overlaps or blocked:
            raise maps.MapError("The teleport destination has no available placement.")
        occupants.append((x, y, size))


@transaction.atomic
def transfer(campaign_id, user_id, payload, request_id):
    Campaign.objects.select_for_update().get(pk=campaign_id)
    who = member(campaign_id, user_id)
    maps.manage(who)
    required = {"mapId", "tokens", "destinationSceneId", "gridX", "gridY", "formation", "followUsers"}
    if (not isinstance(payload, dict) or not required <= payload.keys()
            or payload.keys() - required - {"sceneId", "destinationLevelId"}):
        raise maps.MapError("Invalid token command.")
    if payload["formation"] != "preserve" or not isinstance(payload["followUsers"], list):
        raise maps.MapError("Invalid token command.")
    # Separate authoritative instances keep an explicit target floor from
    # rebinding the source when both refer to the same scene.
    source, target = (maps.scene(payload[key], who, write=True) for key in ("mapId", "destinationSceneId"))
    if payload.get("sceneId") is not None and identifier(payload["sceneId"]) != source.pk:
        raise maps.MapError("Invalid token command.")
    rid = identifier(request_id)
    receipt = Receipt.objects.filter(campaign_id=campaign_id, user_id=user_id, request_id=rid).first()
    signature = {"action": "tokens.transfer", "payload": payload}
    if receipt:
        if json.dumps(receipt.result.get("signature"), sort_keys=True) != json.dumps(signature, sort_keys=True):
            raise maps.MapError("The request identifier belongs to another operation.", "conflict")
        return deepcopy(receipt.result["value"])
    if "destinationLevelId" in payload:
        levels.at(target, levels.readable(target, who, payload["destinationLevelId"]))
    if levels.key(source) == levels.key(target):
        raise maps.MapError("Invalid token command.")
    refs = payload["tokens"]
    if not isinstance(refs, list) or not 1 <= len(refs) <= 100:
        raise maps.MapError("Invalid token selection.")
    if any(not isinstance(ref, dict) or set(ref) != {"id", "expectedVersion"} for ref in refs):
        raise maps.MapError("Invalid token selection.")
    selected = [tokens.get(ref["id"], who) for ref in refs]
    if len({token.pk for token in selected}) != len(selected):
        raise maps.MapError("Invalid token selection.")
    ids = {str(token.pk) for token in selected}
    for ref, token in zip(refs, selected):
        if token.scene_id != source.pk or token.locked or not tokens.control(token, who):
            raise maps.MapError("Token is locked or not controlled.", "forbidden")
        tokens.actors.revision(token, ref["expectedVersion"])
    value = _move_selected(who, source, target, selected, payload["gridX"], payload["gridY"], rid,
                           follow_users=payload["followUsers"])
    Receipt.objects.create(campaign_id=campaign_id, user_id=user_id, request_id=rid,
                           result={"signature": signature, "value": value})
    changed(campaign_id, user_id, "tokens", "transfer", rid, value, about={"tokens": sorted(ids)})
    changed(campaign_id, user_id, "maps", "assign", rid, {})
    return value


def _move_selected(who, source, target, selected, x, y, rid, *, follow_users=(), guard_arrivals=False):
    """Internal relocation within an existing authorized campaign transaction.

    Manual transfers authorize their explicit destination above. An automatic
    floor transition supplies its server-validated region and one trigger token;
    this helper never expands that player's role or navigation authority.
    """
    if (source.campaign_id != who.campaign_id or target.campaign_id != who.campaign_id
            or levels.key(source) == levels.key(target) or not selected
            or any(token.scene_id != source.pk or token.level_id != getattr(source, '_level_id', None)
                   or token.locked or not tokens.control(token, who) for token in selected)):
        raise maps.MapError("Token is locked or not controlled.", "forbidden")
    ids = {str(token.pk) for token in selected}
    related = scene_floors.building_id(source) == scene_floors.building_id(target)
    if who.role != "gm":
        from gravewright.table.ownership import resource_allows
        if (who.role != "player" or not related or target.visibility != "players"
                or not resource_allows(who, 'scenes', target, default='read')
                or list(follow_users) not in ([], [str(who.user_id)])):
            raise maps.MapError("Scene not found or access denied.", "not_found")
    scale = formation_scale(source, target) if related else 1
    # Related floor maps share one tracker without moving its persisted identity.
    # Conflicting pre-existing trackers remain local until their GM resolves them.
    if source.pk != target.pk and related:
        from gravewright.combat.scene_context import find
        find(source, strict=True)
    elif source.pk != target.pk:
        for encounter in Encounter.objects.filter(Q(scene_id__in=scene_floors.siblings(source).values("pk"))
                                                   | Q(scene_id__in=scene_floors.siblings(target).values("pk"))):
            if encounter.active or any(entry.get("tokenId") in ids for entry in encounter.combatants):
                raise maps.MapError("Invalid token command.", "conflict")
    if follow_users:
        if (target.visibility != "players"
                or target._view_level is not None and target._view_level.visibility != "players"):
            raise maps.MapError("Scene not found or access denied.", "not_found")
    x, y = tokens.number(x, 0), tokens.number(y, 0)
    anchor = selected[0].grid_x, selected[0].grid_y
    departing, arriving = [], []
    for token in selected:
        before = (token.grid_x, token.grid_y, token.elevation)
        departing.append({"token": deepcopy(token), "id": str(token.pk), "before": before, "after": None, "teleport": True})
        token.scene = target
        token.level_id = getattr(target, '_level_id', None)
        token.elevation = target._view_level.bottom if target._view_level else scene_floors.placement(target)["bottom"]
        token.grid_x, token.grid_y = x + (before[0] - anchor[0]) * scale, y + (before[1] - anchor[1]) * scale
        arriving.append({"token": token, "id": str(token.pk), "before": None,
                         "after": (token.grid_x, token.grid_y, token.elevation), "teleport": True})
    placement(target, selected)
    from gravewright.modules.events import token_event
    with automation_request(rid):
        for change in departing:
            token_event(change["token"], rid, "tokens.removed", who=who)
        regions.token_events(source, who, departing)
        # Departure graphs still run with their source navigation authority.
        # Following happens before the corresponding arrival graphs execute.
        if follow_users:
            audience.assign(who, target, list(follow_users))
            for follower in Membership.objects.filter(campaign=who.campaign, role="player", user_id__in=follow_users):
                selection, _ = SceneLevelSelection.objects.get_or_create(membership=follower, scene=target)
                selection.level = target._view_level
                selection.version += 1
                selection.save()
        for token in selected:
            # Departure automations may touch the token. Never overwrite that work.
            updated = tokens.Token.objects.filter(pk=token.pk, scene=source, version=token.version).update(
                scene=target, level_id=token.level_id, elevation=token.elevation, grid_x=token.grid_x, grid_y=token.grid_y, version=token.version + 1)
            if not updated:
                raise maps.MapError("The triggering token changed. Try again.", "conflict")
            token.version += 1
        if guard_arrivals:
            from gravewright.maps.blueprint_world import _gate_arrivals
            for token in selected:
                _gate_arrivals(target, token)
        regions.token_events(target, who, arriving)
    # Arrival graphs can relocate a token within its new scene; read the final state.
    for token in selected:
        token.refresh_from_db()
        token.scene = target
        token_event(token, rid, "tokens.created", who=who)
    exploration.follow(target, [(token, [(token.grid_x, token.grid_y)]) for token in selected])
    value = {"sourceSceneId": str(source.pk), "destinationSceneId": str(target.pk),
             "sourceLevelId": str(source._level_id) if source._level_id else None,
             "destinationLevelId": str(target._level_id) if target._level_id else None,
             "transferredIds": [str(token.pk) for token in selected],
             "versions": {str(token.pk): token.version for token in selected}}
    return value
