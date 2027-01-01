"""GM-authored stairs use presence regions and ordinary, independent floor maps."""

from copy import deepcopy
from math import hypot

from . import levels, regions, scene_floors
from .models import Scene, SceneObject
from .services import MapError


def _destination(source, value):
    from gravewright.journals.services import identifier
    if (not isinstance(value, dict)
            or set(value) - {"destinationSceneId", "destinationRegionId", "followController"}
            or not {"destinationSceneId", "destinationRegionId"} <= set(value)
            or type(value.get("followController", True)) is not bool):
        raise MapError("Invalid floor transition.")
    target = Scene.objects.filter(campaign_id=source.campaign_id,
                                 pk=identifier(value["destinationSceneId"])).first()
    if target is None or target.pk == source.pk or scene_floors.building_id(source) != scene_floors.building_id(target):
        raise MapError("Choose a destination floor in this building.")
    from .scene_floor_geometry import formation_scale
    formation_scale(source, target)
    arrival = SceneObject.objects.filter(scene=target, level=None, kind="zones",
                                        pk=identifier(value["destinationRegionId"])).first()
    if (arrival is None or not isinstance(arrival.data.get("region"), dict)
            or arrival.data.get("geometry", {}).get("shape") != "rect"):
        raise MapError("Choose a destination presence region on that floor.")
    levels.at(target, None)
    return target, arrival


def clean(value, *, scene_id, campaign_id):
    if value is None:
        return None
    source = Scene.objects.filter(pk=scene_id, campaign_id=campaign_id).first()
    if source is None:
        raise MapError("Scene not found or access denied.", "not_found")
    target, arrival = _destination(source, value)
    return {"destinationSceneId": str(target.pk), "destinationRegionId": str(arrival.pk),
            "followController": value.get("followController", True)}


def create_pair(who, source, payload):
    """Create both landings in the map command's campaign lock and receipt."""
    from . import services, zones
    from .objects import entry
    services.manage(who)
    allowed = {"mapId", "sceneId", "name", "geometry", "destinationSceneId", "destinationGeometry",
               "bidirectional", "followController", "enabled", "expectedSourceVersion", "expectedDestinationVersion"}
    if (set(payload) - allowed or "sceneId" in payload and str(payload["sceneId"]) != str(source.pk)
            or type(payload.get("bidirectional")) is not bool
            or type(payload.get("followController")) is not bool
            or type(payload.get("enabled", True)) is not bool or getattr(source, '_level_id', None) is not None):
        raise MapError("Invalid floor transition.")
    target = services.scene(payload.get("destinationSceneId"), who, write=True)
    if source.pk == target.pk or scene_floors.building_id(source) != scene_floors.building_id(target):
        raise MapError("Choose a destination floor in this building.")
    from .scene_floor_geometry import formation_scale
    formation_scale(source, target)
    scene_floors.expected_version(source, payload.get("expectedSourceVersion"))
    scene_floors.expected_version(target, payload.get("expectedDestinationVersion"))
    levels.at(target, None)
    name = services.title(payload.get("name"))
    rows = []
    for scene, geometry in ((source, payload.get("geometry")), (target, payload.get("destinationGeometry"))):
        if scene.elements.count() >= 5000 or len(regions.presence_rows(scene)) >= regions.MAX_REGIONS:
            raise MapError("The scene has too many presence regions.")
        data = zones.clean({"geometry": geometry, "region": {"name": name},
                            "enabled": payload.get("enabled", True)}, who, scene_id=scene.pk)
        rect = data["geometry"]
        from gravewright.tokens.services import geometry as token_geometry
        _, _, _, width, height = token_geometry(scene)
        if rect["x"] < 0 or rect["y"] < 0 or rect["x"] + rect["width"] > width or rect["y"] + rect["height"] > height:
            raise MapError("Place the stairs inside their maps.")
        row = SceneObject(scene=scene, kind="zones", data=data)
        regions.baseline(scene, [row])
        row.save()
        rows.append(row)
    departure, arrival = rows
    departure.data["region"]["transition"] = {"destinationSceneId": str(target.pk),
        "destinationRegionId": str(arrival.pk), "followController": payload["followController"]}
    departure.save(update_fields=["data"])
    if payload["bidirectional"]:
        arrival.data["region"]["transition"] = {"destinationSceneId": str(source.pk),
            "destinationRegionId": str(departure.pk), "followController": payload["followController"]}
        arrival.save(update_fields=["data"])
    for scene in (source, target):
        scene.version += 1
        scene.save(update_fields=["version", "updated_at"])
    return {"source": {**regions.projection(entry(departure)), "sceneId": str(source.pk)},
            "destination": {**regions.projection(entry(arrival)), "sceneId": str(target.pk)},
            "mapVersions": {str(source.pk): source.version, str(target.pk): target.version}, "floorTransitions": True}


def truncate(scene, who, token, points, rows):
    """Stop at the first authored entry, before checking walls beyond the stairs."""
    from .movement import entry
    from .blueprint_runtime import automation_paused
    if getattr(scene, '_level_id', None) is not None or automation_paused(scene):
        return points, None
    candidates = [row for row in rows if row.kind == "zones" and row.data.get("enabled")
                  and isinstance(row.data.get("region", {}).get("transition"), dict)
                  and str(token.pk) not in row.data["region"].get("arrivalGates", [])
                  and regions.token_filter(row.data["region"].get("filters"))(token)]
    for index, (start, end) in enumerate(zip(points, points[1:])):
        a, b = [regions.token_point(scene, token, (*point, token.elevation)) for point in (start, end)]
        crossings = []
        for row in candidates:
            at = entry(regions.shape(row.data), a, b)
            if at is not None:
                crossings.append((at, str(row.pk), row))
        if crossings:
            at, _, row = min(crossings, key=lambda value: (value[0], value[1]))
            # Commit a tiny step inside so ordinary occupancy observes the entry.
            at = min(1, at + 1e-6 / max(hypot(b[0] - a[0], b[1] - a[1]), 1e-6))
            prefix = [*points[:index + 1], tuple(start[axis] + (end[axis] - start[axis]) * at for axis in (0, 1))]
            return prefix, {"regionId": row.pk, "transition": deepcopy(row.data["region"]["transition"])}
    return points, None


def traverse(scene, who, token, candidate, points, request_id, world):
    """Transfer only the authenticated moving token; arrivals never recurse."""
    from gravewright.tokens import services as tokens
    from gravewright.tokens.transfer import _move_selected
    from .blueprint_world import _placement
    from .zones import Geometry
    from gravewright.table.ownership import resource_allows
    if not candidate or str(token.pk) in world.teleported:
        return None
    row = SceneObject.objects.filter(pk=candidate["regionId"], scene=scene, level=None, kind="zones").first()
    if row is None or not row.data.get("enabled"):
        return None
    transition = row.data.get("region", {}).get("transition")
    if transition != candidate["transition"]:
        raise MapError("The stairs changed. Try moving again.", "conflict")
    token.refresh_from_db()
    if (token.scene_id != scene.pk or token.level_id is not None or token.locked or not tokens.control(token, who)
            or not Geometry.contains(regions.shape(row.data), *regions.token_point(scene, token))):
        raise MapError("The triggering token changed. Try again.", "conflict")
    if not regions.token_filter(row.data["region"].get("filters"))(token):
        return None
    token.scene = scene
    target, arrival = _destination(scene, transition)
    if (not arrival.data.get("enabled") or who.role != "gm" and
            (who.role != "player" or target.visibility != "players" or not resource_allows(who, 'scenes', target, default='read'))):
        raise MapError("The stairs destination is unavailable.")
    landing = deepcopy(token)
    landing.scene = target
    landing.elevation = scene_floors.placement(target)["bottom"]
    if not regions.token_filter(arrival.data["region"].get("filters"))(landing):
        raise MapError("The stairs destination is unavailable.")
    bottom, top = (arrival.data["vertical"][key] for key in ("bottom", "top"))
    if bottom is not None and landing.elevation < bottom or top is not None and landing.elevation > top:
        raise MapError("The stairs destination is unavailable.")
    x, y = _placement(target, landing, arrival)
    from .exploration import follow
    follow(scene, [(token, points)])
    follows = transition.get("followController", True) and who.role == "player"
    world.teleported.add(str(token.pk))
    value = _move_selected(who, scene, target, [token], x, y, request_id,
                           follow_users=[str(who.user_id)] if follows else [], guard_arrivals=True)
    return {**value, "followedController": follows}
