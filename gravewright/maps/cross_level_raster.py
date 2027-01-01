"""Conservative, recipient-specific cutouts of the base map through floor holes.

Never return the original tile URL or transparent pixels containing hidden RGB.
Cells touched by projected obstacle edges stay closed; all corners and the center
of every remaining cell must pass the same authoritative ray test as tokens.
"""
import hashlib
import json
import math
from io import BytesIO

import numpy
from PIL import Image, ImageDraw

from gravewright.campaigns.read_scope import reuse
from . import spatial_visibility as visibility
from .models import Exploration, SceneState, Tile


def _context(scene, who):
    if not getattr(scene, "_level_id", None):
        from .building_raster import context as building_context
        from gravewright.tokens.visibility import guard
        return guard(scene, who, lambda: building_context(scene, who), lambda: None, part="floor-raster")
    if not getattr(scene, "_level_id", None) or not visibility.active(scene):
        return None
    sources = [row for row in visibility.observers(scene, who) if visibility.observer(row)[2] > 0][:4]
    if not sources:
        return None
    engine = visibility.geometry(scene, who)
    base = SceneState.objects.filter(scene=scene).values_list("version", flat=True).first()
    exploration = (Exploration.objects.filter(scene=scene).values_list("cells", flat=True).first()
                   if scene.settings.get("exploration") else None)
    signature = [str(scene.pk), scene.version, str(scene._level_id), base, exploration,
                 [(str(row.pk), row.version) for row in sources],
                 [(str(row.pk), row.version) for row in engine.floors + engine.surfaces + engine.walls]]
    revision = hashlib.sha256(json.dumps(signature, separators=(",", ":")).encode()).hexdigest()[:24]
    return engine, sources, revision


def context(scene, who):
    return reuse(("cross-floor-raster", scene.pk, getattr(scene, "_level_id", None), who.pk), lambda: _context(scene, who))


def projection(scene, who):
    found = context(scene, who)
    if found is None:
        return None
    return {"levelId": None, "width": scene.width, "height": scene.height,
            "url": f"/api/maps/{scene.pk}/cross-level-raster?floor={scene._level_id}&v={found[2]}"}


def _line(draw, a, b, width, height):
    """Clip unbounded projected edges before handing coordinates to Pillow."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    low, high = 0.0, 1.0
    for p, q in ((-dx, a[0] + 1), (dx, width + 1 - a[0]), (-dy, a[1] + 1), (dy, height + 1 - a[1])):
        if abs(p) < 1e-12:
            if q < 0:
                return
        elif p < 0:
            low = max(low, q / p)
        else:
            high = min(high, q / p)
    if low <= high:
        draw.line([(a[0] + dx * low, a[1] + dy * low), (a[0] + dx * high, a[1] + dy * high)], fill=1, width=3)


def _edges(engine, origin, width, height, *, bounds=None, elevation=0):
    image = Image.new("1", (width, height))
    draw = ImageDraw.Draw(image)
    sx, sy, eye = origin
    left, top, span_x, span_y = bounds or (0, 0, engine.scene.width, engine.scene.height)
    low, high = sorted((eye, elevation))
    def pixel(point):
        return ((point[0] - left) * width / span_x, (point[1] - top) * height / span_y)
    def project(point, z):
        near = eye - 1e-7 if eye > elevation else eye + 1e-7
        z = min(max(z, low), high)
        z = min(z, near) if eye > elevation else max(z, near)
        amount = (elevation - eye) / (z - eye)
        return pixel((sx + (point[0] - sx) * amount, sy + (point[1] - sy) * amount))
    def prism(points, bottom, top, closed=True):
        if top < low or bottom > high:
            return
        if abs(eye - elevation) < 1e-8:
            # In the observer plane, shadow boundaries run from each edge vertex
            # away from the eye. Bound their rasterization, never the sight ray.
            reach = math.hypot(span_x, span_y) + math.hypot(sx - left, sy - top) + 1
            for point in points:
                length = math.hypot(point[0] - sx, point[1] - sy)
                if length:
                    far = (point[0] + (point[0] - sx) * reach / length, point[1] + (point[1] - sy) * reach / length)
                    _line(draw, pixel(point), pixel(far), width, height)
            for a, b in zip(points, points[1:] + (points[:1] if closed else [])):
                _line(draw, pixel(a), pixel(b), width, height)
            return
        lower, upper = [project(point, bottom) for point in points], [project(point, top) for point in points]
        for polygon in (lower, upper):
            for a, b in zip(polygon, polygon[1:] + (polygon[:1] if closed else [])):
                _line(draw, a, b, width, height)
        for a, b in zip(lower, upper):
            _line(draw, a, b, width, height)
    for row in engine.surfaces:
        value = row.data
        if not value["enabled"]:
            continue
        for polygon in [value["polygon"], *value["openings"]]:
            prism(polygon, value["bottom"], value["top"])
    for row in engine.walls:
        value = engine.wall(row)
        if value is None or value.get("door_state") == "open" or value.get("vision_behavior") == "pass":
            continue
        interval = engine.interval(row.level_id)
        bottom = interval[0] if value.get("vertical_bottom") is None else value["vertical_bottom"]
        top = interval[1] if value.get("vertical_top") is None else value["vertical_top"]
        prism([(value["x1"], value["y1"]), (value["x2"], value["y2"])], max(bottom, low), min(top, high), False)
    return numpy.asarray(image)


def _uncovered(cover, left, top, right, bottom):
    if cover is None:
        return True
    cover = cover.scenery
    x0, y0 = math.floor(left * cover.scale), math.floor(top * cover.scale)
    x1, y1 = math.ceil(right * cover.scale), math.ceil(bottom * cover.scale)
    height, width = cover.revealed.shape
    if x0 < 0 or y0 < 0 or x1 > width or y1 > height:
        return False
    return bool(cover.revealed[y0:y1, x0:x1].all())


def mask(engine, sources):
    cost = max(1, len(engine.walls) + 2 * len(engine.surfaces) + len(engine.floors))
    limit = min(96, int(math.sqrt(visibility.MAX_TESTS * .75 / (len(sources) * cost * 5))))
    if limit < 8:
        return Image.new("L", (1, 1))
    scene = engine.scene
    width = max(1, round(limit * scene.width / max(scene.width, scene.height)))
    height = max(1, round(limit * scene.height / max(scene.width, scene.height)))
    result = numpy.zeros((height, width), dtype=bool)
    cover = engine.cover(None)
    # A fresh budget belongs to this independent raster computation.
    engine.remaining = visibility.MAX_TESTS
    for source in sources:
        origin = visibility.observer(source)
        source_cover = engine.cover(source.level_id)
        if source_cover is not None and not source_cover.point(*origin[:2]):
            continue
        edges = _edges(engine, origin, width, height)
        maximum = source.vision_range * scene.settings.get("measureValue", 1)
        for y in range(height):
            for x in range(width):
                if result[y, x] or edges[y, x]:
                    continue
                left, right = x * scene.width / width, (x + 1) * scene.width / width
                top, bottom = y * scene.height / height, (y + 1) * scene.height / height
                if not _uncovered(cover, left, top, right, bottom):
                    continue
                points = [(left, top, 0), (right, top, 0), (right, bottom, 0), (left, bottom, 0), ((left + right) / 2, (top + bottom) / 2, 0)]
                if maximum and any(math.hypot((point[0] - origin[0]) * engine.factor, (point[1] - origin[1]) * engine.factor, origin[2]) > maximum for point in points):
                    continue
                result[y, x] = all(engine.ray(origin, point, source.level_id, None) for point in points)
    return Image.fromarray(result.astype(numpy.uint8) * 255)


def render(scene, who):
    found = context(scene, who)
    if found is None:
        return None
    engine, sources, _ = found
    if getattr(engine, "building", False):
        from .building_raster import render as building_render
        return building_render(engine, sources)
    visible = mask(engine, sources)
    scale = min(1, 512 / max(scene.width, scene.height))
    size = max(1, math.ceil(scene.width * scale)), max(1, math.ceil(scene.height * scale))
    image = Image.new("RGBA", size)
    if visible.getextrema()[1]:
        base = Image.new("RGBA", size)
        for tile in Tile.objects.filter(scene=scene, lod=scene.max_lod):
            ratio = (2 ** tile.lod) * scale
            with tile.file.open("rb") as stream, Image.open(stream) as part:
                art = part.convert("RGBA").resize((max(1, math.ceil(part.width * ratio)), max(1, math.ceil(part.height * ratio))))
                base.paste(art, (round(tile.x * scene.tile_size * ratio), round(tile.y * scene.tile_size * ratio)))
        image.paste(base, mask=visible.resize(size, Image.Resampling.NEAREST))
    result = BytesIO()
    image.save(result, "PNG")
    return result.getvalue()
