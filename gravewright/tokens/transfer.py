"""Atomic GM-owned scene transfer with durable retry and audience destinations."""
from gravewright.maps.levels import elements as level_elements
from copy import deepcopy
import json

from django.db import transaction

from gravewright.campaigns.models import Campaign
from gravewright.combat.models import Encounter
from gravewright.journals.services import identifier, member
from gravewright.maps import audience, exploration, regions
from gravewright.maps import services as maps
from gravewright.maps.models import Receipt
from gravewright.maps.blueprint_delays import automation_request
from gravewright.maps.blueprint_world import _wall_blocks, _wall_blocks_hexes
from gravewright.realtime.dispatch import changed
from . import services as tokens


def placement(scene, selected):
    """Validate the complete formation, including occupied destination cells."""
    walls = list(level_elements(scene).filter(kind="walls"))
    occupants = [(row.grid_x, row.grid_y, tokens.presentation(row)["token"]["size"])
                 for row in scene.tokens.filter(level_id=getattr(scene, '_level_id', None)).select_related("actor")]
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
    if not isinstance(payload, dict) or not required <= payload.keys() or payload.keys() - required - {"sceneId"}:
        raise maps.MapError("Invalid token command.")
    if payload["formation"] != "preserve" or not isinstance(payload["followUsers"], list):
        raise maps.MapError("Invalid token command.")
    source, target = (maps.scene(payload[key], who) for key in ("mapId", "destinationSceneId"))
    if payload.get("sceneId") is not None and identifier(payload["sceneId"]) != source.pk:
        raise maps.MapError("Invalid token command.")
    if source.pk == target.pk:
        raise maps.MapError("Invalid token command.")
    rid = identifier(request_id)
    receipt = Receipt.objects.filter(campaign_id=campaign_id, user_id=user_id, request_id=rid).first()
    signature = {"action": "tokens.transfer", "payload": payload}
    if receipt:
        if json.dumps(receipt.result.get("signature"), sort_keys=True) != json.dumps(signature, sort_keys=True):
            raise maps.MapError("The request identifier belongs to another operation.", "conflict")
        return deepcopy(receipt.result["value"])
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
    # Preserve encounter entries. Explicitly remove participants before transfer;
    # an inactive tracker can also hold initiative the module must not erase.
    for encounter in Encounter.objects.filter(scene_id__in=(source.pk, target.pk)):
        if encounter.active or any(entry.get("tokenId") in ids for entry in encounter.combatants):
            raise maps.MapError("Invalid token command.", "conflict")
    if payload["followUsers"]:
        if target.visibility != "players":
            raise maps.MapError("Scene not found or access denied.", "not_found")
        audience.assign(who, target, payload["followUsers"])
    x, y = tokens.number(payload["gridX"], 0), tokens.number(payload["gridY"], 0)
    anchor = selected[0].grid_x, selected[0].grid_y
    departing, arriving = [], []
    for token in selected:
        before = (token.grid_x, token.grid_y, token.elevation)
        departing.append({"token": deepcopy(token), "id": str(token.pk), "before": before, "after": None, "teleport": True})
        token.scene = target
        token.level_id = getattr(target, '_level_id', None)
        if token.level_id:
            token.elevation = target._view_level.bottom
        token.grid_x, token.grid_y = x + before[0] - anchor[0], y + before[1] - anchor[1]
        arriving.append({"token": token, "id": str(token.pk), "before": None,
                         "after": (token.grid_x, token.grid_y, token.elevation), "teleport": True})
    placement(target, selected)
    from gravewright.modules.events import token_event
    with automation_request(rid):
        for change in departing:
            token_event(change["token"], rid, "tokens.removed", who=who)
        regions.token_events(source, who, departing)
        for token in selected:
            # Departure automations may touch the token. Never overwrite that work.
            updated = tokens.Token.objects.filter(pk=token.pk, scene=source, version=token.version).update(
                scene=target, level_id=token.level_id, elevation=token.elevation, grid_x=token.grid_x, grid_y=token.grid_y, version=token.version + 1)
            if not updated:
                raise maps.MapError("The triggering token changed. Try again.", "conflict")
            token.version += 1
        regions.token_events(target, who, arriving)
    # Arrival graphs can relocate a token within its new scene; read the final state.
    for token in selected:
        token.refresh_from_db()
        token.scene = target
        token_event(token, rid, "tokens.created", who=who)
    exploration.follow(target, [(token, [(token.grid_x, token.grid_y)]) for token in selected])
    value = {"sourceSceneId": str(source.pk), "destinationSceneId": str(target.pk),
             "transferredIds": [str(token.pk) for token in selected],
             "versions": {str(token.pk): token.version for token in selected}}
    Receipt.objects.create(campaign_id=campaign_id, user_id=user_id, request_id=rid,
                           result={"signature": signature, "value": value})
    changed(campaign_id, user_id, "tokens", "transfer", rid, value, about={"tokens": sorted(ids)})
    changed(campaign_id, user_id, "maps", "assign", rid, {})
    return value
