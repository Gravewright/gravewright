"""Authoritative scene token commands and ephemeral, recipient-filtered motion."""

import itertools
import math
import uuid
from copy import deepcopy

from django.conf import settings
from django.db import transaction

from gravewright.actors import services as actors
from gravewright.actors.models import Actor
from gravewright.campaigns.models import Campaign
from gravewright.campaigns.variants import resolve as variant_policy
from gravewright.campaigns.read_scope import scope as read_scope
from gravewright.campaigns.systems import resolve_system_id
from gravewright.journals.services import JournalError, identifier, member
from gravewright.maps import hexgrid
from gravewright.maps.levels import elements as level_elements
from gravewright.maps import services as maps
from gravewright.maps.models import Receipt, SceneState
from gravewright.maps.objects import boolean, choice, number

from . import visibility
from .models import Token
from gravewright.administration.configuration import runtime


def variant_visible(row, who):
    policy = variant_policy(who.campaign)
    return not policy or policy.matches(data(row))


def control(row, who):
    # Independent token snapshots retain their own document variant.
    return variant_visible(row, who) and actors.access(row.actor, who, True, variant_checked=True)


def get(value, who, *, trigger=False):
    """A token this member may use. ``trigger`` accepts one their own move took under the fog."""
    query = Token.objects.select_related("actor", "scene")
    if who.role == "gm":
        # Read collision settings with the token, without loading large fog/drawing data.
        query = query.select_related("scene__environment").defer(
            "scene__environment__fog", "scene__environment__drawings"
        )
    t = (
        query
        .filter(pk=identifier(value), scene__campaign_id=who.campaign_id)
        .first()
    )
    if not t or not variant_visible(t, who):
        raise maps.MapError("Token not found.", "not_found")
    authorized = maps.scene(t.scene_id, who)
    if 'environment' in t.scene._state.fields_cache:
        authorized._state.fields_cache['environment'] = t.scene._state.fields_cache['environment']
    t.scene = authorized
    if trigger:
        from gravewright.maps.levels import at
        if t.level_id and who.role != 'gm' and t.level.visibility != 'players':
            raise maps.MapError('Token not found.', 'not_found')
        at(t.scene, t.level)
    if (t.hidden and who.role != "gm" if trigger else not visibility.receives(t, who)):
        raise maps.MapError("Token not found.", "not_found")
    if not trigger and t.level_id != getattr(t.scene, '_level_id', None):
        # Looking through an opening does not move controls or writes to that floor.
        raise maps.MapError("Token not found.", "not_found")
    return t


@read_scope()
def concerns(campaign, user, about):
    """Whether this member can read any of the tokens or actors one commit touched."""
    try:
        who = member(campaign, user)
        found = Token.objects.select_related("actor", "scene").filter(
            pk__in=about.get("tokens", ()), scene__campaign_id=campaign)
        for t in found:
            if variant_visible(t, who) and visibility.receives(t, who):
                try:
                    maps.scene(t.scene_id, who)
                    return True
                except maps.MapError:
                    continue
        return any(actors.access(row, who) for row in Actor.objects.filter(
            pk__in=about.get("actors", ()), campaign_id=campaign))
    except (maps.MapError, JournalError):
        return False


def data(t):
    """Resolve the authoritative sheet source for a linked or snapshot token."""
    return t.actor.data if t.linked else t.snapshot


def presentation(t):
    """Read optional token hints without imposing a sheet schema on systems."""
    raw = data(t)
    config = raw.get('token') if isinstance(raw.get('token'), dict) else {}
    size = config.get('size', 1)
    if type(size) not in (int, float) or not math.isfinite(size) or not 1 <= size <= 100:
        size = 1
    display = config.get('display') if isinstance(config.get('display'), dict) else {}
    bars = raw.get('bars') if isinstance(raw.get('bars'), dict) else {}
    safe_bars = {}
    for key in ('bar_1', 'bar_2'):
        bar = bars.get(key)
        if isinstance(bar, dict) and all(type(bar.get(k)) in (int, float) and math.isfinite(bar[k]) for k in ('value', 'max')):
            safe_bars[key] = {k: bar[k] for k in ('value', 'max')}
    return {'token': {**config, 'size': size, 'display': display}, 'bars': safe_bars}


def appearance(t, config):
    """Keep scene presentation independent of the installed system's sheet schema."""
    saved = t.appearance
    return {
        "nameDisplay": saved.get("nameDisplay", "selected-or-hover"),
        "showTurnIndicator": saved.get("showTurnIndicator", True),
        "bars": {
            key: {
                "visibility": saved.get("bars", {}).get(key, {}).get("visibility",
                    "everyone" if config["display"].get(key, True) else "owner"),
                "color": saved.get("bars", {}).get(key, {}).get("color", default),
            }
            for key, default in (("bar_1", "#4caf50"), ("bar_2", "#3b82f6"))
        },
    }


def clean_appearance(raw, previous):
    if not isinstance(raw, dict) or set(raw) - {"nameDisplay", "showTurnIndicator", "bars"}:
        raise maps.MapError("Invalid token appearance.")
    result = deepcopy(previous)
    if "nameDisplay" in raw:
        result["nameDisplay"] = choice(raw["nameDisplay"], {"always", "selected", "hover", "selected-or-hover"})
    if "showTurnIndicator" in raw:
        result["showTurnIndicator"] = boolean(raw["showTurnIndicator"])
    if "bars" in raw:
        bars = raw["bars"]
        if not isinstance(bars, dict) or set(bars) - {"bar_1", "bar_2"}:
            raise maps.MapError("Invalid token appearance.")
        for key, bar in bars.items():
            if not isinstance(bar, dict) or set(bar) - {"visibility", "color"}:
                raise maps.MapError("Invalid token appearance.")
            if "visibility" in bar:
                result["bars"][key]["visibility"] = choice(bar["visibility"], {"everyone", "owner", "gm"})
            if "color" in bar:
                result["bars"][key]["color"] = maps.color(bar["color"])
    return result


def display_name(t, who, sheet=None, own=None):
    """Return the label this member may read, or an empty string when it is masked."""
    config = (sheet or presentation(t))["token"]
    if who.role != "gm" and not config["display"].get("name", True):
        if not (control(t, who) if own is None else own):
            return ""
    return t.actor.name if t.linked else config.get("name", t.actor.name)


def shown_actor(t, who, own=None):
    """Return the actor behind a token, or None while its name is masked for this member.

    The identifier would tie two unknown tokens to each other, or an unknown one to
    an actor already met. Whoever can open the sheet knows the actor anyway.
    """
    masked = who.role != "gm" and not presentation(t)["token"]["display"].get("name", True)
    if masked and not (control(t, who) if own is None else own) and not actors.access(t.actor, who):
        return None
    return str(t.actor_id)


def project(t, who):
    """Expose geometry and only the bars, names and conditions this member sees."""
    if not variant_visible(t, who):
        raise maps.MapError("Token not found.", "not_found")
    sheet = presentation(t)
    config = sheet["token"]
    gm = who.role == "gm"
    own = control(t, who)
    style = appearance(t, config)
    bars = {
        k: {**v, "color": style["bars"][k]["color"]}
        for k, v in sheet["bars"].items()
        if gm or style["bars"][k]["visibility"] == "everyone"
        or style["bars"][k]["visibility"] == "owner" and own
    }
    # Imported here: the marker service builds on this module's token access rules.
    from gravewright.trade.drops import on_token
    from .death_markers import project as death_marker
    loot = on_token(t, who)
    return {
        "id": str(t.pk),
        "mapId": str(t.scene_id),
        "actorId": shown_actor(t, who, own),
        "actorType": t.actor.type,
        "systemId": resolve_system_id(who.campaign.system),
        # Placing a second token of an actor unlinks the first. Only who can open the
        # sheet may notice, or an unseen token would announce itself on a visible one.
        "linkMode": "linked" if t.linked and actors.access(t.actor, who) else "snapshot",
        "gridX": t.grid_x,
        "gridY": t.grid_y,
        "cells": config["size"],
        "heightCells": config["size"],
        "name": display_name(t, who, sheet, own),
        "imageUrl": actors.image_url(t.actor, "token")
        or actors.image_url(t.actor, "portrait"),
        "version": t.version,
        "hidden": t.hidden,
        "layer": "gm" if t.hidden else "game",
        "locked": t.locked,
        "rotation": t.rotation,
        "elevation": t.elevation,
        "bodyHeight": t.body_height,
        "observerHeight": t.observer_height,
        "levelId": str(t.level_id) if t.level_id else None,
        "disposition": t.disposition,
        "canControl": own,
        "canOpenSheet": actors.access(t.actor, who),
        # How far a creature sees is for those who see through it.
        **({"visionEnabled": t.vision_enabled, "visionRange": t.vision_range} if gm or own else {}),
        "bars": bars,
        "nameDisplay": style["nameDisplay"],
        "showTurnIndicator": style["showTurnIndicator"],
        **({"appearance": style} if gm else {}),
        "deathMarker": death_marker(t.death_marker, who.campaign_id),
        **({"loot": loot} if loot else {}),
        "conditions": [
            deepcopy(c) for c in t.conditions if gm or c["visible_to"] == "everyone"
        ],
    }


@read_scope()
def rows(scene, who):
    visible = visibility.allowed(scene, who)
    result = [
        project(t, who)
        for t in visibility.scene_tokens(scene)
        if (not t.hidden or who.role == "gm") and variant_visible(t, who)
        and (visible is None or t.pk in visible)
    ]
    from gravewright.maps.spatial_visibility import cross_projection
    result.extend(cross_projection(scene, who))
    return result


def teleport_metadata(visible, candidates):
    """Keep transport markers only for the recipient's current token revisions."""
    if not isinstance(candidates, list):
        return {}
    versions = {row["id"]: row["version"] for row in visible}
    accepted = {}
    for entry in candidates:
        if (isinstance(entry, dict) and isinstance(entry.get("id"), str)
                and type(entry.get("version")) is int
                and versions.get(entry["id"]) == entry["version"]):
            accepted[entry["id"]] = {"id": entry["id"], "version": entry["version"]}
    return {"teleports": list(accepted.values())} if accepted else {}


def state(campaign, user, map_id):
    who = member(campaign, user)
    scene = maps.scene(map_id, who)
    return {"mapId": str(scene.pk), "levelId": str(scene._level_id) if scene._level_id else None,
            "tokens": rows(scene, who)}


def geometry(scene):
    s = {**maps.DEFAULTS, **scene.settings}
    scale = s["imageScale"]
    return (
        s["gridSize"] * scale,
        s["gridOffsetX"] * scale,
        s["gridOffsetY"] * scale,
        scene.width,
        scene.height,
    )


def hex_grid(scene):
    """The hexagonal grid type of a scene, or None on a square grid."""
    kind = scene.settings.get("gridType")
    return kind if kind in hexgrid.HEX_TYPES else None


def room(scene):
    """Columns and rows between the grid origin and the end of the map, in cells."""
    cell, ox, oy, w, h = geometry(scene)
    return (w - ox) / cell, (h - oy) / cell


@read_scope()
def vision(scene, who):
    cell, ox, oy, _, _ = geometry(scene)
    return (
        [
            {
                "x": ox + (t.grid_x + presentation(t)["token"]["size"] / 2) * cell,
                "y": oy + (t.grid_y + presentation(t)["token"]["size"] / 2) * cell,
                "radius": t.vision_range * cell,
                "elevation": t.elevation + t.observer_height,
            }
            for t in visibility.scene_tokens(scene)
            if t.vision_enabled and not t.hidden and control(t, who)
        ]
        if who.role != "gm"
        else []
    )


def position(t, x, y):
    x = number(x, 0)
    y = number(y, 0)
    cell, ox, oy, w, h = geometry(t.scene)
    size = presentation(t)["token"]["size"]
    if x > max(0, (w - ox) / cell - size) or y > max(0, (h - oy) / cell - size):
        raise maps.MapError("Token is outside the map.")
    return x, y


def blocked(t, a, b, walls=None):
    cell, ox, oy, _, _ = geometry(t.scene)
    size = presentation(t)["token"]["size"]
    ax = ox + (a[0] + size / 2) * cell
    ay = oy + (a[1] + size / 2) * cell
    rx = (b[0] - a[0]) * cell
    ry = (b[1] - a[1]) * cell
    for obj in walls if walls is not None else level_elements(t.scene).filter(kind="walls"):
        w = obj.data
        if (
            w.get("movement_behavior") == "pass"
            or (w["kind"] == "door" and w["door_state"] == "open")
            or (
                w.get("vertical_bottom") is not None
                and t.elevation < w["vertical_bottom"]
            )
            or (w.get("vertical_top") is not None and t.elevation > w["vertical_top"])
        ):
            continue
        sx = w["x2"] - w["x1"]
        sy = w["y2"] - w["y1"]
        den = rx * sy - ry * sx
        if abs(den) < 1e-9:
            continue
        qx = w["x1"] - ax
        qy = w["y1"] - ay
        if 0 <= (qx * sy - qy * sx) / den <= 1 and 0 <= (qx * ry - qy * rx) / den <= 1:
            return True
    return False


def movement_restricted(scene, who):
    """Players always collide; GMs can opt into collision in dynamic scenes."""
    if who.role != "gm":
        return True
    from gravewright.maps.levels import environment
    state = environment(scene)
    lighting = state.lighting if state else {}
    return lighting.get("mode") == "dynamic" and lighting.get("restrict_gm_movement") is True


def movement(t, who, raw, start=None, limit=512, walls=None, preflight=None):
    """Validate control, revision, bounds and path collisions without saving a move."""
    if not control(t, who) or t.locked:
        raise maps.MapError("Token is locked or not controlled.", "forbidden")
    actors.revision(t, raw.get("expectedVersion", raw.get("version")))
    end = position(t, raw.get("gridX"), raw.get("gridY"))
    path = raw.get("path", [])
    if not isinstance(path, list) or len(path) > limit:
        raise maps.MapError("Invalid movement path.")
    points = [start or (t.grid_x, t.grid_y)]
    for p in path:
        if isinstance(p, dict):
            points.append(position(t, p.get("gridX"), p.get("gridY")))
        elif isinstance(p, list) and len(p) == 2:
            points.append(position(t, *p))
        else:
            raise maps.MapError("Invalid movement path.")
    points.append(end)
    if preflight is not None:
        points = preflight(points)
        end = points[-1]
    restricted = movement_restricted(t.scene, who)
    cached_walls = (
        list(level_elements(t.scene).filter(kind="walls"))
        if restricted and walls is None
        else []
    )
    if restricted and any(
        blocked(t, a, b, walls if walls is not None else cached_walls)
        for a, b in itertools.pairwise(points)
    ):
        raise maps.MapError("Movement blocked by a wall.", "blocked")
    return end


def _transition_signature(action, raw):
    import hashlib
    import json
    try:
        return hashlib.sha256(json.dumps([action, raw], sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    except (TypeError, ValueError):
        raise maps.MapError("Invalid token command.") from None


def _validate_transition_replay(action, raw, result):
    if result.get("floorTransition") and result.get("movementOperation") != _transition_signature(action, raw):
        raise maps.MapError("The request identifier belongs to another operation.", "conflict")


def command(campaign, user, action, raw, request_id):
    """Replay without a write lock and project acknowledgements after the write commits."""
    if not isinstance(raw, dict):
        raise maps.MapError("Invalid token command.")
    request_id = identifier(request_id)
    previous = Receipt.objects.filter(
        campaign_id=campaign, user_id=user, request_id=request_id
    ).first()
    result = previous.result if previous else _write_command(campaign, user, action, raw, request_id)
    _validate_transition_replay(action, raw, result)
    # Refresh authorization after commit: notification callbacks or another writer
    # can have changed grants or token visibility since the command was applied.
    who = member(campaign, user)
    from gravewright.journals.services import writable
    writable(who)
    if result.get("floorTransition", {}).get("followedController") and who.role == "player":
        from gravewright.maps.audience import destination
        current = destination(who)
        scene = maps.scene(current.pk if current is not None else raw.get("mapId"), who)
    else:
        scene = maps.scene(raw.get("mapId"), who)
    if previous:
        from gravewright.table.variant_replays import validate
        validate(who, 'tokens', raw, result)
    visible = rows(scene, who)
    visible_ids = {token["id"] for token in visible}
    return {
        "tokens": visible,
        "createdIds": [value for value in result.get("createdIds", []) if value in visible_ids],
        **({"stopped": True} if result.get("stopped") else {}),
        **({"mapId": str(scene.pk), "floorTransition": deepcopy(result["floorTransition"])} if result.get("floorTransition") else {}),
        **teleport_metadata(visible, result.get("teleports")),
    }


def _place(step):
    """One step of a validated movement path."""
    return (step["gridX"], step["gridY"]) if isinstance(step, dict) else tuple(step)


@transaction.atomic
def _write_command(campaign, user, action, raw, request_id):
    """Keep command authorization, automation and the second receipt check atomic."""
    Campaign.objects.select_for_update().get(pk=campaign)
    who = member(campaign, user)
    from gravewright.journals.services import writable
    writable(who)
    previous = Receipt.objects.filter(
        campaign_id=campaign, user_id=user, request_id=request_id
    ).first()
    if previous:
        _validate_transition_replay(action, raw, previous.result)
        from gravewright.table.variant_replays import validate
        validate(who, 'tokens', raw, previous.result)
        return previous.result
    scene = maps.scene(raw.get("mapId"), who)
    from gravewright.modules import document_events
    with document_events.operation(request_id):
        return _apply_write(who, scene, action, raw, request_id)


def _apply_write(who, scene, action, raw, request_id):
    """The campaign transaction also owns the bounded native event capture."""
    from gravewright.modules import document_events
    campaign, user = who.campaign_id, who.user_id
    captured = document_events.before(who, 'tokens', action, raw)
    created = []
    presence_changes = []
    movement_regions = None
    floor_candidate = None
    floor_transition = None
    stopped = False
    configured = []

    def presence(token, before, after, path=()):
        presence_changes.append({"token": token, "id": str(token.pk), "before": before,
                                 "after": after, "path": path})
    if action == "place":
        maps.manage(who)
        actor = actors.get(raw.get("actorId"), who)
        existing = list(actor.tokens.all())
        linked = not existing
        for t in existing:
            if t.linked:
                t.snapshot = deepcopy(actor.data)
                if isinstance(t.snapshot.get('token'), dict):
                    t.snapshot["token"]["name"] = actor.name
                t.linked = False
                # What the board shows is the same, so the version players receive stays.
                t.save()
        snapshot = deepcopy(actor.data)
        if isinstance(snapshot.get('token'), dict):
            snapshot["token"]["name"] = actor.name
        from gravewright.maps.scene_floors import placement as floor_placement
        t = Token(
            scene=scene, actor=actor, linked=linked, snapshot={} if linked else snapshot,
            level_id=getattr(scene, '_level_id', None),
            elevation=scene._view_level.bottom if getattr(scene, '_view_level', None) else floor_placement(scene)["bottom"],
        )
        x, y = raw.get("gridX"), raw.get("gridY")
        kind = hex_grid(scene)
        if kind and boolean(raw.get("snap", False)):
            # The browser sends the drop point; only the sheet knows the size that centers it.
            size = presentation(t)["token"]["size"]
            x, y = hexgrid.place(kind, size, number(x, 0) - size / 2, number(y, 0) - size / 2, *room(scene))
        t.grid_x, t.grid_y = position(t, x, y)
        t.save()
        created = [str(t.pk)]
        presence(t, None, (t.grid_x, t.grid_y, t.elevation))
    elif action == "move":
        t = get(raw.get("id"), who)
        if t.scene_id != scene.pk:
            raise maps.MapError("Token is not in this scene.")
        before=(t.grid_x,t.grid_y,t.elevation)
        from gravewright.maps.regions import presence_rows
        from gravewright.maps.movement import truncate
        movement_regions = presence_rows(scene)
        accepted = []
        def preflight(points):
            nonlocal stopped, floor_candidate
            from gravewright.maps.floor_transitions import truncate as floor_prefix
            prefix = truncate(scene, who, t, points, movement_regions)
            prefix, floor_candidate = floor_prefix(scene, who, t, prefix, movement_regions)
            accepted.extend(prefix)
            stopped = accepted != points
            return accepted
        t.grid_x, t.grid_y = movement(t, who, raw, preflight=preflight)
        t.version += 1
        t.save()
        from gravewright.maps.zones import movement_events
        movement_events(scene,t,before)
        presence(t, before, (t.grid_x, t.grid_y, t.elevation), accepted[1:-1])
    else:
        ids = raw.get("tokenIds")
        if (
            not isinstance(ids, list)
            or not 1 <= len(ids) <= 100
            or len(set(map(str, ids))) != len(ids)
        ):
            raise maps.MapError("Invalid token selection.")
        if action == "duplicate" and len(ids) > runtime.TOKEN_CREATE_MANY_MAX:
            raise maps.MapError("Token creation limit exceeded.")
        selected = [get(i, who) for i in ids]
        if any(t.scene_id != scene.pk for t in selected):
            raise maps.MapError("Token is not in this scene.")
        rotate = (
            action == "configure"
            and isinstance(raw.get("values"), dict)
            and set(raw["values"]) == {"rotation"}
        )
        conditions = action in {'condition-add', 'condition-remove'}
        if conditions:
            if any(not control(t, who) for t in selected):
                raise maps.MapError('Token is read only.', 'forbidden')
            if action == 'condition-add' and who.role != 'gm' and raw.get('visibility') != 'everyone':
                raise maps.MapError('Only the GM can create hidden conditions.', 'forbidden')
            if action == 'condition-remove' and who.role != 'gm' and any(
                c['condition_id'] == raw.get('conditionId') and c['visible_to'] != 'everyone'
                for t in selected for c in t.conditions
            ):
                raise maps.MapError('Condition not available.', 'forbidden')
        if not rotate and not conditions:
            maps.manage(who)
        for t in selected:
            before = (t.grid_x, t.grid_y, t.elevation)
            previous_configuration = {field: deepcopy(getattr(t, field)) for field in (
                'hidden', 'vision_enabled', 'vision_range', 'rotation', 'elevation', 'body_height',
                'observer_height', 'locked', 'disposition', 'appearance', 'conditions')}
            if action == "remove":
                presence(t, before, None)
                from gravewright.modules.events import token_event
                token_event(t, request_id, "tokens.removed", who=who)
                t.delete()
                continue
            if action == "duplicate":
                snapshot = deepcopy(data(t))
                if isinstance(snapshot.get('token'), dict):
                    snapshot["token"]["name"] = snapshot["token"].get("name", t.actor.name)
                t.pk = uuid.uuid4()
                t.linked = False
                t.snapshot = snapshot
                t.version = 1
                t.sheet_version = 1
                t.death_marker = None  # A copy is a new creature.
                width, height = room(scene)
                size = presentation(t)["token"]["size"]
                if kind := hex_grid(scene):
                    t.grid_x, t.grid_y = hexgrid.beside(kind, size, t.grid_x, t.grid_y, width, height)
                else:
                    t.grid_x = min(t.grid_x + 1, max(0, width - size))
                    t.grid_y = min(t.grid_y + 1, max(0, height - size))
                created.append(str(t.pk))
            elif action == "hidden":
                t.hidden = boolean(raw.get("hidden"))
            elif action == "vision":
                t.vision_enabled = boolean(raw.get("enabled"))
                t.vision_range = number(raw.get("range"), 0)
            elif action == "configure":
                if len(selected) != 1 or not control(t, who):
                    raise maps.MapError("Select one controlled token.")
                actors.revision(t, raw.get("expectedVersion"))
                values = raw.get("values")
                if not isinstance(values, dict) or set(values) - {
                    "rotation",
                    "elevation",
                    "bodyHeight",
                    "observerHeight",
                    "locked",
                    "disposition",
                    "appearance",
                }:
                    raise maps.MapError("Invalid token configuration.")
                for k, v in values.items():
                    if k in ("bodyHeight", "observerHeight"):
                        setattr(t, "body_height" if k == "bodyHeight" else "observer_height", number(v, 0))
                        continue
                    if k == "appearance":
                        t.appearance = clean_appearance(v, appearance(t, presentation(t)["token"]))
                        continue
                    setattr(
                        t,
                        k,
                        boolean(v)
                        if k == "locked"
                        else choice(v, {"friendly", "neutral", "hostile", "unknown"})
                        if k == "disposition"
                        else number(v) % 360
                        if k == "rotation"
                        else number(v),
                    )
                if t.observer_height > t.body_height:
                    raise maps.MapError("Invalid token configuration.")
            elif action == "condition-add":
                from gravewright.combat.conditions import duration
                clock = duration(raw.get('duration'))
                if len(t.conditions) >= 100:
                    raise maps.MapError("Too many conditions.")
                description = raw.get('description', '')
                if not isinstance(description, str) or len(description) > 4000:
                    raise maps.MapError('Invalid condition description.')
                t.conditions.append(
                    {
                        "condition_id": uuid.uuid4().hex,
                        "label": maps.title(raw.get("label")),
                        "description": description.strip(),
                        "kind": choice(
                            raw.get("kind"), {"neutral", "positive", "negative"}
                        ),
                        "visible_to": choice(raw.get("visibility"), {"everyone", "gm"}),
                        **({'duration': clock} if clock else {}),
                    }
                )
            elif action == "condition-remove":
                t.conditions = [
                    c
                    for c in t.conditions
                    if c["condition_id"] != raw.get("conditionId")
                ]
            else:
                raise maps.MapError("Unknown token command.")
            t.version += 1
            t.save()
            if action in document_events.TOKEN_ACTIONS and any(
                    getattr(t, key) != value for key, value in previous_configuration.items()):
                configured.append(t)
            if action == "duplicate":
                presence(t, None, (t.grid_x, t.grid_y, t.elevation))
            elif action == "configure" and before[2] != t.elevation:
                presence(t, before, (t.grid_x, t.grid_y, t.elevation))
    from gravewright.maps.regions import token_events
    from gravewright.maps.blueprint_delays import automation_request
    with automation_request(request_id) as world:
        token_events(scene, who, presence_changes, rows=movement_regions)
        if floor_candidate is not None:
            from gravewright.maps.floor_transitions import traverse
            floor_transition = traverse(scene, who, t, floor_candidate, accepted, request_id, world)
        if configured:
            from gravewright.maps.blueprint_native_events import dispatch as native_trigger
            native_trigger(scene, who, 'token:configure', tokens=configured)
    if action == "hidden" or action == "configure" and "disposition" in raw.get("values", {}):
        # Filter metadata is configuration, so establish presence without events.
        from gravewright.maps.regions import rebaseline
        rebaseline(scene)
    from gravewright.maps import exploration
    if exploration.enabled(scene):
        walks = [(change["token"], [place[:2] for place in (change["before"], *map(_place, change["path"]), change["after"]) if place])
                 for change in presence_changes if change["token"].scene_id == scene.pk]
        if action == "hidden":
            walks += [(row, [(row.grid_x, row.grid_y)]) for row in scene.tokens.filter(pk__in=ids).select_related("actor")]
        exploration.follow(scene, walks)
    teleports = []
    if world.teleported:
        moved = scene.tokens.filter(pk__in=world.teleported)
        if who.role != "gm":
            moved = moved.filter(hidden=False)
        teleports = [{"id": str(pk), "version": version}
                     for pk, version in moved.values_list("pk", "version")]
    receipt_result = {"createdIds": created, **({"teleports": teleports} if teleports else {}),
                      **({"stopped": True} if stopped else {}),
                      **({"floorTransition": floor_transition, "movementOperation": _transition_signature(action, raw)}
                         if floor_transition else {})}
    document_events.after(who, 'tokens', action, raw, receipt_result, request_id, captured)
    Receipt.objects.create(
        campaign_id=campaign, user_id=user, request_id=request_id, result=receipt_result
    )
    from gravewright.modules.events import token_event
    for change in presence_changes:
        if floor_transition and change["id"] in floor_transition["transferredIds"]:
            continue  # The transfer already emitted its departure and arrival.
        if change["after"] is not None:
            relocated = change["id"] in world.teleported
            if relocated:
                change["token"].refresh_from_db()
            path = ([] if relocated or change["before"] is None else
                    [list(change["before"][:2]), *[list(_place(p)) for p in change["path"]], list(change["after"][:2])])
            token_event(change["token"], request_id,
                        "tokens.created" if change["before"] is None else "tokens.moved", path, who=who, teleported=relocated)
    from gravewright.realtime.dispatch import changed
    touched = [change["id"] for change in presence_changes] + created + [str(pk) for pk in world.teleported]
    if action not in ("place", "move", "duplicate"):  # Copying leaves the original as it was.
        touched += map(str, ids)
    changed(campaign, user, 'tokens', action, request_id, {"mapId": str(scene.pk), **receipt_result},
            about={"tokens": touched})
    return receipt_result


@read_scope()
def preview(campaign, user, map_id, positions, previous):
    """Validate transient drag coordinates without changing persisted positions."""
    who = member(campaign, user)
    scene = maps.scene(map_id, who)
    if not isinstance(positions, list) or not 1 <= len(positions) <= 100:
        raise maps.MapError("Invalid drag preview.")
    requested = []
    for position in positions:
        if not isinstance(position, dict):
            raise maps.MapError("Invalid drag preview.")
        requested.append(identifier(position.get("id")))
    if len(set(requested)) != len(requested):
        raise maps.MapError("Invalid drag scope.")
    result = []
    available = {t.pk: t for t in scene.tokens.filter(pk__in=requested).select_related("actor")}
    walls = list(level_elements(scene).filter(kind="walls")) if movement_restricted(scene, who) else []
    from gravewright.maps.regions import presence_rows
    from gravewright.maps.movement import truncate
    from gravewright.maps.floor_transitions import truncate as floor_prefix
    gates = presence_rows(scene)
    for token_id, p in zip(requested, positions):
        t = available.get(token_id)
        if t is None or (t.hidden and who.role != "gm") or not variant_visible(t, who):
            raise maps.MapError("Token not available.")
        t.scene = scene
        x, y = movement(t, who, p, previous.get(str(t.pk)), 16, walls,
                        preflight=lambda points: floor_prefix(scene, who, t,
                            truncate(scene, who, t, points, gates), gates)[0])
        result.append({"id": str(t.pk), "gridX": x, "gridY": y, "version": t.version})
    return result


@read_scope()
def motion_for(campaign, user, map_id, positions):
    """A preview carries only coordinates, never another recipient's sheet projection.

    Players follow a token only while its saved and its dragged places are in sight.
    """
    who = member(campaign, user)
    scene = maps.scene(map_id, who)
    queryset = scene.tokens.filter(pk__in=[p["id"] for p in positions])
    if who.role != "gm":
        queryset = queryset.filter(hidden=False)
    policy = variant_policy(who.campaign)
    versions = ({str(token.pk): token.version for token in queryset.select_related('actor')
                 if policy.matches(data(token))} if policy else
                {str(pk): version for pk, version in queryset.values_list('pk', 'version')})
    current = [p for p in positions if versions.get(p["id"]) == p["version"]]
    return visibility.followed(scene, who, current) if current else current
