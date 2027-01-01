"""Physical floors reuse ordinary scenes; only their placement belongs here."""

import math

from django.db.models import F
from django.utils import timezone

from .models import Scene
from .services import MapError

MAX_FLOORS = 64
LIMIT = 1_000_000
FIELDS = {"bottom", "top", "offsetX", "offsetY"}


def validate(value):
    """Canonical placement in base-scene height units and base raster pixels."""
    if not isinstance(value, dict) or set(value) - FIELDS or not {"bottom", "top"} <= set(value):
        raise MapError("Invalid floor placement.")
    clean = {"bottom": value["bottom"], "top": value["top"],
             "offsetX": value.get("offsetX", 0), "offsetY": value.get("offsetY", 0)}
    if any(type(number) not in (int, float) or abs(number) > LIMIT or not math.isfinite(number)
           for number in clean.values()) or clean["bottom"] >= clean["top"]:
        raise MapError("Invalid floor placement.")
    return clean


def _placement(scene):
    if not scene.parent_id or not scene.floor:
        return None
    try:
        return validate(scene.floor)
    except MapError:
        return None


def placement(scene):
    return _placement(scene) or {"bottom": 0, "top": None, "offsetX": 0, "offsetY": 0}


def family_root(scene):
    """A floor's base; an ordinary submap starts its own independent family."""
    if _placement(scene):
        parent = Scene.objects.filter(pk=scene.parent_id, campaign_id=scene.campaign_id, floor={}).first()
        if parent is not None:
            return parent
    return scene


def building_id(scene):
    return family_root(scene).pk


def siblings(scene):
    """Campaign-scoped queryset of the base and its valid direct floor maps."""
    root = family_root(scene)
    ids = [root.pk]
    for child in Scene.objects.filter(campaign_id=root.campaign_id, parent=root).exclude(floor={}):
        if _placement(child):
            ids.append(child.pk)
    return Scene.objects.filter(campaign_id=root.campaign_id, pk__in=ids)


def expected_version(row, value):
    if type(value) is not int or value != row.version:
        raise MapError("The scene changed. Reopen its settings and try again.", "conflict")


def validate_parent(scene, parent, floor):
    """Validate a relationship without moving, copying or changing map contents."""
    from . import layers
    floor = validate(floor)
    if parent is None or parent.campaign_id != scene.campaign_id:
        raise MapError("Scene not found or access denied.", "not_found")
    reason = layers.refusal(scene, parent)
    if reason:
        raise MapError(reason)
    if parent.floor or Scene.objects.filter(parent=scene).exclude(floor={}).exists():
        raise MapError("Floors must belong directly to a base map.")
    validate_destination(parent, floor, exclude_id=scene.pk)
    return floor


def validate_destination(parent, floor, *, exclude_id=None):
    """Validate a new floor before generating or uploading its raster."""
    floor = validate(floor)
    if parent.floor:
        raise MapError("Floors must belong directly to a base map.")
    rows = Scene.objects.filter(campaign_id=parent.campaign_id, parent=parent).exclude(floor={})
    if exclude_id is not None:
        rows = rows.exclude(pk=exclude_id)
    values = list(rows.values_list("floor", flat=True))
    if len(values) >= MAX_FLOORS:
        raise MapError("The base map has reached its floor limit.")
    for value in values:
        other = validate(value)
        if floor["bottom"] < other["top"] and other["bottom"] < floor["top"]:
            raise MapError("Floor height ranges cannot overlap.")
    return floor


def touch_parents(scene, *parent_ids):
    """A base revision also describes its floor catalog."""
    ids = {pk for pk in parent_ids if pk is not None and pk != scene.pk}
    if ids:
        Scene.objects.filter(campaign_id=scene.campaign_id, pk__in=ids).update(
            version=F("version") + 1, updated_at=timezone.now())


def attach(scene, parent, floor):
    """Attach inside the caller's campaign transaction, preserving all scene data."""
    from .layers import _folder
    clean = validate_parent(scene, parent, floor)
    previous_parent = scene.parent_id if scene.floor else None
    if previous_parent != parent.pk:
        from gravewright.combat.scene_context import validate_attach, validate_detach
        if previous_parent is not None:
            validate_detach(scene)
        validate_attach(scene, parent)
    if scene.folder_id != parent.folder_id:
        _folder(scene, parent.folder)
    scene.parent = parent
    scene.floor = clean
    scene.version += 1
    scene.save(update_fields=["parent", "floor", "folder", "version", "updated_at"])
    touch_parents(scene, previous_parent, parent.pk)
    parent.refresh_from_db(fields=["version", "updated_at"])
    return scene


def apply(who, scene, payload):
    from .services import scene as get_scene, view
    if (set(payload) - {"mapId", "sceneId", "parentId", "expectedVersion", "expectedParentVersion", "floor"}
            or "floor" not in payload or "sceneId" in payload and str(payload["sceneId"]) != str(scene.pk)):
        raise MapError("Invalid floor placement.")
    expected_version(scene, payload.get("expectedVersion"))
    if payload["floor"] is None:
        # Clearing the physical relationship keeps the existing ordinary submap.
        if "parentId" in payload and str(payload["parentId"] or "") != str(scene.parent_id or ""):
            raise MapError("Invalid floor placement.")
        parent = get_scene(scene.parent_id, who, write=True) if scene.parent_id else None
        if "expectedParentVersion" in payload:
            if parent is None:
                raise MapError("Invalid floor placement.")
            expected_version(parent, payload["expectedParentVersion"])
        if scene.floor:
            from gravewright.combat.scene_context import validate_detach
            validate_detach(scene)
            scene.floor = {}
            scene.version += 1
            scene.save(update_fields=["floor", "version", "updated_at"])
            touch_parents(scene, scene.parent_id)
    else:
        parent = get_scene(payload.get("parentId"), who, write=True)
        if "expectedParentVersion" in payload:
            expected_version(parent, payload["expectedParentVersion"])
        attach(scene, parent, payload["floor"])
    return {"map": view(scene, relationships=True), "floorChanged": True}


def creation_settings(target, who):
    """New floor maps inherit the base's distance scale, preserving their own pixels."""
    if not isinstance(target, dict) or "floor" not in target:
        return {}
    from .layers import destination
    from .services import DEFAULTS
    target = destination(target, who)
    parent = Scene.objects.get(campaign_id=who.campaign_id, pk=target["parentId"])
    return {key: parent.settings.get(key, DEFAULTS[key]) for key in ("measureValue", "measureUnit")}


def validate_archive(records):
    """Reject orphaned, nested, cyclic or overlapping floor metadata on import."""
    scenes = {str(row["pk"]): row["fields"] for row in records if row["model"] == "gravewright_maps.scene"}
    by_parent = {}
    for pk, fields in scenes.items():
        raw = fields.get("floor", {})
        if raw == {}:
            continue
        clean = validate(raw)
        parent_id = str(fields.get("parent"))
        parent = scenes.get(parent_id)
        if parent is None or parent.get("campaign") != fields.get("campaign") or parent.get("floor", {}):
            raise MapError("Invalid floor placement.")
        seen, ancestor = {pk}, parent_id
        while ancestor in scenes:
            if ancestor in seen or len(seen) >= 8:
                raise MapError("Invalid floor placement.")
            seen.add(ancestor)
            ancestor = str(scenes[ancestor].get("parent"))
        by_parent.setdefault(parent_id, []).append((clean["bottom"], clean["top"]))
    for bounds in by_parent.values():
        bounds.sort()
        if len(bounds) > MAX_FLOORS or any(left[1] > right[0] for left, right in zip(bounds, bounds[1:])):
            raise MapError("Invalid floor placement.")
