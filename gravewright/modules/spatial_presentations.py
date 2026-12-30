"""Bounded 2.5D effect projections; only authorized coverage leaves the server."""
import base64
from collections import OrderedDict
from copy import deepcopy
import hashlib
import json
import math
import threading

import numpy

from gravewright.campaigns.read_scope import reuse
from gravewright.maps import cross_level_raster, spatial_visibility
from gravewright.maps.models import Exploration, SceneLevel, SceneState
from . import execution
from .packages import ModuleFailure

MAX_PLANES = 4
GRID = 32
MAX_OBSERVERS = 4
_cache = OrderedDict()
_lock = threading.Lock()


def validate(value, scene):
    from .presentations import number
    execution.fields(value, {"planes", "bounds"}, {"planes", "bounds"})
    planes, bounds = value["planes"], value["bounds"]
    if not isinstance(planes, list) or not 1 <= len(planes) <= MAX_PLANES:
        raise ModuleFailure("limit")
    execution.fields(bounds, {"x", "y", "width", "height"}, {"x", "y", "width", "height"})
    for key, item in bounds.items():
        number(item, 1 if key in ("width", "height") else 0, scene.width if key in ("x", "width") else scene.height)
    if bounds["x"] + bounds["width"] > scene.width or bounds["y"] + bounds["height"] > scene.height:
        raise ModuleFailure("invalid_data")
    result, used = [], set()
    for plane in planes:
        execution.fields(plane, {"levelId", "elevation"}, {"levelId", "elevation"})
        level = execution.identifier(plane["levelId"]) if plane["levelId"] is not None else None
        if level in used: raise ModuleFailure("invalid_data")
        floor = SceneLevel.objects.filter(scene=scene, pk=level).first() if level is not None else None
        if level is not None and floor is None: raise ModuleFailure("not_found")
        number(plane["elevation"], -1e6, 1e6)
        ceiling = scene.floors.order_by("bottom").values_list("bottom", flat=True).first() if level is None else None
        if (floor and not floor.bottom <= plane["elevation"] <= floor.top
                or level is None and ceiling is not None and plane["elevation"] > ceiling):
            raise ModuleFailure("invalid_data")
        used.add(level)
        result.append({"levelId": str(level) if level else None, "elevation": plane["elevation"]})
    return {"planes": result, "bounds": deepcopy(bounds)}


def candidate(definition, who, scene):
    if who.role == "gm": return True
    public = {str(pk) for pk in scene.floors.filter(visibility="players").values_list("pk", flat=True)} | {None}
    return any(plane["levelId"] in public for plane in definition["spatial"]["planes"])


def _signature(scene, who, spec, engine, sources):
    base = SceneState.objects.filter(scene=scene).values("version", "lighting", "fog").first()
    explored = list(Exploration.objects.filter(scene=scene).values("cells"))
    value = [str(scene.pk), scene.width, scene.height, scene.settings, str(who.pk), who.role,
             str(getattr(scene, "_level_id", None)), spec, base, explored,
             [(str(row.pk), row.grid_x, row.grid_y, row.elevation, row.observer_height,
               row.vision_range, row.version, spatial_visibility.square(row)) for row in sources],
             [(str(row.pk), row.bottom, row.top, row.visibility, row.fog, row.lighting, row.cells, row.version) for row in engine.floors],
             [(str(row.pk), str(row.level_id), row.data, row.version) for row in engine.surfaces + engine.walls]]
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()).digest()


def _mask(scene, who, spec, engine, sources):
    bounds = spec["bounds"]
    left, top, span_x, span_y = (bounds[key] for key in ("x", "y", "width", "height"))
    columns = max(1, round(GRID * span_x / max(span_x, span_y)))
    rows = max(1, round(GRID * span_y / max(span_x, span_y)))
    visible = numpy.zeros((rows, columns), dtype=bool)
    planes = []
    for plane in spec["planes"]:
        level_id = execution.identifier(plane["levelId"]) if plane["levelId"] else None
        if engine.public(level_id) and engine.interval(level_id)[0] <= plane["elevation"] <= engine.interval(level_id)[1]:
            planes.append((plane, level_id))
    if who.role == "gm" and planes:
        visible[:] = True
    else:
        for plane, level_id in planes:
            cover = engine.cover(level_id)
            elevation = plane["elevation"]
            for source in sources:
                origin = spatial_visibility.observer(source)
                source_cover = engine.cover(source.level_id)
                if source_cover is not None and not source_cover.point(*origin[:2]): continue
                edges = cross_level_raster._edges(engine, origin, columns, rows,
                    bounds=(left, top, span_x, span_y), elevation=elevation)
                maximum = source.vision_range * scene.settings.get("measureValue", 1)
                for y in range(rows):
                    for x in range(columns):
                        if visible[y, x] or edges[y, x]: continue
                        x0, x1 = left + x * span_x / columns, left + (x + 1) * span_x / columns
                        y0, y1 = top + y * span_y / rows, top + (y + 1) * span_y / rows
                        if not cross_level_raster._uncovered(cover, x0, y0, x1, y1): continue
                        points = [(x0, y0, elevation), (x1, y0, elevation), (x1, y1, elevation),
                                  (x0, y1, elevation), ((x0 + x1) / 2, (y0 + y1) / 2, elevation)]
                        if maximum and any(math.hypot((point[0] - origin[0]) * engine.factor,
                            (point[1] - origin[1]) * engine.factor, point[2] - origin[2]) > maximum for point in points): continue
                        if all(engine.ray(origin, point, source.level_id, level_id) for point in points): visible[y, x] = True
    if not visible.any(): return None
    return {"bounds": deepcopy(bounds), "columns": columns, "rows": rows,
            "bits": base64.b64encode(numpy.packbits(visible.flatten()).tobytes()).decode("ascii")}


def project(definition, who):
    from gravewright.maps import services
    from gravewright.tokens import services as tokens
    from gravewright.tokens.visibility import guard
    scene = services.scene(definition["sceneId"], who)
    spec = definition["spatial"]
    def compute():
        engine = spatial_visibility.Geometry(scene, who)
        sources = [row for row in spatial_visibility.observers(scene, who) if tokens.variant_visible(row, who)][:MAX_OBSERVERS]
        key = _signature(scene, who, spec, engine, sources)
        with _lock:
            if key in _cache:
                _cache.move_to_end(key)
                return deepcopy(_cache[key])
        failed = False
        def unavailable():
            nonlocal failed
            failed = True
            return None
        mask = guard(scene, who, lambda: _mask(scene, who, spec, engine, sources), unavailable, part="presentations")
        if failed: return None
        with _lock:
            _cache[key] = mask
            while len(_cache) > 64: _cache.popitem(last=False)
        return deepcopy(mask)
    mask = reuse(("presentation-plane-mask", str(who.pk), definition["sceneId"], json.dumps(spec, sort_keys=True)), compute)
    selected = str(scene._level_id) if scene._level_id else None
    key = hashlib.sha256(json.dumps([selected, mask], sort_keys=True).encode()).hexdigest()[:24]
    return {"levelId": selected, "projection": {"key": key, "visible": mask is not None, "mask": mask}}
