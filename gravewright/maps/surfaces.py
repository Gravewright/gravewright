"""GM-authored horizontal barriers; image transparency never grants sight."""
from copy import deepcopy

from . import spatial_sight
from .models import SceneObject
from .objects import boolean, choice, entry, get_object, number
from .services import MapError, manage

MAX_SURFACES = 128
MAX_POINTS = 64
MAX_OPENINGS = 16
CHANNELS = ("vision", "light", "sound", "movement")


def polygon(value, maximum=MAX_POINTS):
    if not isinstance(value, list) or not 3 <= len(value) <= maximum:
        raise MapError("Invalid scene coordinate or value.")
    result = []
    for point in value:
        if not isinstance(point, list) or len(point) != 2:
            raise MapError("Invalid scene coordinate or value.")
        result.append([number(component) for component in point])
    turns = [spatial_sight.cross((b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1]))
             for a, b, c in zip(result, result[1:] + result[:1], result[2:] + result[:2])]
    if not (all(turn > spatial_sight.EPSILON for turn in turns) or all(turn < -spatial_sight.EPSILON for turn in turns)):
        raise MapError("Invalid scene coordinate or value.")
    # Uniform turn does not by itself exclude a star winding multiple times.
    for index, (a, b) in enumerate(zip(result, result[1:] + result[:1])):
        for other in range(index + 2, len(result)):
            if index == 0 and other == len(result) - 1:
                continue
            if spatial_sight.intersection(a, b, result[other], result[(other + 1) % len(result)]) is not None:
                raise MapError("Invalid scene coordinate or value.")
    return result


def validate(raw, previous=None):
    fields = {"kind", "polygon", "bottom", "top", "openings", "channels", "enabled", "name"}
    if not isinstance(raw, dict) or set(raw) - fields - {"id", "surface_id", "expectedVersion"}:
        raise MapError("Invalid scene command.")
    value = {**deepcopy(previous or {}), **{key: item for key, item in raw.items() if key in fields}}
    outline = polygon(value.get("polygon"))
    bottom, top = number(value.get("bottom")), number(value.get("top"))
    if top < bottom:
        raise MapError("Upper height must be greater than lower height.")
    holes = value.get("openings", [])
    if not isinstance(holes, list) or len(holes) > MAX_OPENINGS:
        raise MapError("Invalid scene command.")
    holes = [polygon(hole, 32) for hole in holes]
    for index, hole in enumerate(holes):
        if not all(spatial_sight.inside(point, outline, strict=True) for point in hole):
            raise MapError("Invalid scene coordinate or value.")
        for other in holes[:index]:
            if (any(spatial_sight.inside(point, other) for point in hole)
                    or any(spatial_sight.inside(point, hole) for point in other)
                    or any(spatial_sight.intersection(a, b, c, d) is not None
                           for a, b in zip(hole, hole[1:] + hole[:1]) for c, d in zip(other, other[1:] + other[:1]))):
                raise MapError("Invalid scene coordinate or value.")
    channels = value.get("channels", {})
    if not isinstance(channels, dict) or set(channels) - set(CHANNELS):
        raise MapError("Invalid scene option.")
    result = {"kind": choice(value.get("kind", "floor"), {"floor", "ceiling"}), "polygon": outline,
              "bottom": bottom, "top": top, "openings": holes,
              "channels": {key: choice(channels.get(key, "block"), {"block", "pass"}) for key in CHANNELS},
              "enabled": boolean(value.get("enabled", True))}
    if "name" in value:
        from .element_names import clean_name
        result["name"] = clean_name(value["name"])
    return result


def apply(scene, who, action, payload):
    manage(who)
    if action == "create":
        if scene.elements.count() >= 5000 or scene.elements.filter(kind="surfaces").count() >= MAX_SURFACES:
            raise MapError("Scene object limit reached.")
        row = SceneObject.objects.create(scene=scene, kind="surfaces", data=validate(payload))
    elif action in ("update", "delete"):
        row = get_object(scene, payload.get("id", payload.get("surface_id")), "surfaces")
        revision = payload.get("expectedVersion")
        if type(revision) is not int or row.version != revision:
            raise MapError("This object changed. Reopen it and try again.", "conflict")
        if action == "delete":
            if set(payload) - {"id", "surface_id", "expectedVersion"}:
                raise MapError("Invalid scene command.")
            row.delete()
            return {"surfaces": True, "levels": True}
        row.data = validate(payload, row.data)
        row.version += 1
        row.save(update_fields=["data", "version"])
    else:
        raise MapError("Invalid scene command.")
    return {"surface": entry(row), "surfaces": True, "levels": True}
