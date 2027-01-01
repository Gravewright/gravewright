"""One bounded PNG of authorized lower-floor artwork in the viewed map's frame."""
import hashlib
import json
import math
from io import BytesIO

import numpy
from PIL import Image

from . import spatial_visibility as visibility
from .models import Exploration, SceneState, Tile
from .services import MapError


def context(scene, who):
    if getattr(scene, "_level_id", None) is not None or not visibility.active(scene):
        return None
    engine = visibility.geometry(scene, who)
    if not getattr(engine, "building", False):
        return None
    sources = visibility.observers(scene, who)[:4]
    if not sources:
        return None
    targets = [row for row in engine.floors if row.pk != scene.pk and engine.public(row.pk)
               and any(engine.origin(source)[2] > row.bottom for source in sources)]
    if not targets:
        return None
    environments = list(SceneState.objects.filter(scene_id__in=engine.maps).order_by("scene_id")
                        .values_list("scene_id", "version"))
    explored = list(Exploration.objects.filter(scene_id__in=engine.maps).order_by("scene_id")
                    .values_list("scene_id", "cells"))
    signature = [str(scene.pk), who.role, sorted((str(pk), enabled) for pk, enabled in engine.access.items()),
                 [(str(row.pk), row.version, row.settings, row.floor) for row in sorted(engine.maps.values(), key=lambda row: str(row.pk))],
                 environments, explored, [(str(row.pk), row.version) for row in sources],
                 [(str(row.pk), row.version) for row in engine.stored]]
    revision = hashlib.sha256(json.dumps(signature, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()[:24]
    engine.raster_targets = targets
    return engine, sources, revision


def _mask(engine, sources, target, limit):
    from .cross_level_raster import _edges, _uncovered
    scene = engine.scene
    width = max(1, round(limit * scene.width / max(scene.width, scene.height)))
    height = max(1, round(limit * scene.height / max(scene.width, scene.height)))
    result = numpy.zeros((height, width), dtype=bool)
    destination = engine.maps[target.pk]
    cover = engine.cover(target.pk)
    elevation = target.bottom + 1e-6
    for source in sources:
        origin = engine.origin(source)
        if origin[2] <= elevation or not engine.uncovered(source.scene_id, *origin[:2]):
            continue
        edges = _edges(engine, origin, width, height, elevation=elevation)
        maximum = source.vision_range * source.scene.settings.get("measureValue", 1)
        for y in range(height):
            for x in range(width):
                if result[y, x] or edges[y, x]:
                    continue
                left, right = x * scene.width / width, (x + 1) * scene.width / width
                top, bottom = y * scene.height / height, (y + 1) * scene.height / height
                low = engine.local(target.pk, left, top)
                high = engine.local(target.pk, right, bottom)
                if low[0] < 0 or low[1] < 0 or high[0] > destination.width or high[1] > destination.height:
                    continue
                if not _uncovered(cover, *low, *high):
                    continue
                points = [(left, top, elevation), (right, top, elevation), (right, bottom, elevation),
                          (left, bottom, elevation), ((left + right) / 2, (top + bottom) / 2, elevation)]
                if any(not engine.ground(target.pk, point) for point in points):
                    continue
                if maximum and any(math.sqrt(((point[0] - origin[0]) * engine.factor) ** 2
                                             + ((point[1] - origin[1]) * engine.factor) ** 2
                                             + (point[2] - origin[2]) ** 2) > maximum for point in points):
                    continue
                result[y, x] = all(engine.ray(origin, point, source.scene_id, target.pk) for point in points)
    return Image.fromarray(result.astype(numpy.uint8) * 255)


def _art(engine, target, size):
    destination = engine.maps[target.pk]
    canvas = Image.new("RGBA", size)
    scale, dx, dy = engine.transforms[target.pk]
    sx, sy = size[0] / engine.scene.width, size[1] / engine.scene.height
    rows = list(Tile.objects.filter(scene=destination, lod=destination.max_lod)[:65])
    if len(rows) > 64:
        raise MapError("Scene object limit reached.", "limit")
    for tile in rows:
        with tile.file.open("rb") as stream, Image.open(stream) as raw:
            if raw.width > destination.tile_size or raw.height > destination.tile_size:
                raise MapError("Scene object limit reached.", "limit")
            ratio = 2 ** tile.lod
            matrix = (1 / sx / scale / ratio, 0, -dx / scale / ratio - tile.x * destination.tile_size,
                      0, 1 / sy / scale / ratio, -dy / scale / ratio - tile.y * destination.tile_size)
            canvas.alpha_composite(raw.convert("RGBA").transform(size, Image.Transform.AFFINE, matrix,
                                                                  Image.Resampling.NEAREST))
    return canvas


def render(engine, sources):
    scene = engine.scene
    scale = min(1, 512 / max(scene.width, scene.height))
    size = max(1, math.ceil(scene.width * scale)), max(1, math.ceil(scene.height * scale))
    image = Image.new("RGBA", size)
    targets = sorted(engine.raster_targets, key=lambda row: row.bottom)
    cost = max(1, len(engine.walls) + len(engine.surfaces) * (len(engine.floors) + 2) + len(engine.floors))
    limit = min(96, int(math.sqrt(visibility.MAX_TESTS * .6 / (len(sources) * len(targets) * cost * 5))))
    engine.remaining = visibility.MAX_TESTS
    if limit >= 8:
        for target in targets:
            visible = _mask(engine, sources, target, limit)
            if visible.getextrema()[1]:
                layer = Image.new("RGBA", size)
                layer.paste(_art(engine, target, size), mask=visible.resize(size, Image.Resampling.NEAREST))
                image.alpha_composite(layer)
    # Never retain hidden RGB even when a source image itself uses alpha zero.
    pixels = numpy.asarray(image).copy()
    pixels[pixels[:, :, 3] == 0] = 0
    result = BytesIO()
    Image.fromarray(pixels).save(result, "PNG")
    return result.getvalue()
