"""What the GM's manual fog hides: the single rule for every player delivery.

Nothing under the fog leaves the server for a player, their own tokens included.
The fog exists only while manual lighting is on; then this raster, at the resolution
of the board's own fog canvas, answers for tokens, scene objects and map pixels.

An object is delivered while some part of its footprint is uncovered. Walls are cut
at the edge of the fog and artwork loses its covered pixels, because both can span
several rooms.
"""
from gravewright.maps.levels import key as level_key
import hashlib
import math
import threading
import uuid
from collections import OrderedDict
from io import BytesIO

import numpy
from PIL import Image, ImageDraw

from gravewright.campaigns.read_scope import reuse

# The board paints its fog at this resolution too (scene-layers.js, ``fog``).
RASTER = 2048
LIMIT = 1e8
CARD = (56, 80)


class Fog:
    """The uncovered pixels of one scene, asked in scene coordinates."""

    def __init__(self, scale, revealed, ops, outside):
        self.scale, self.revealed, self.ops, self.outside = scale, revealed, ops, outside
        self._image = None

    @property
    def scenery(self):
        """The part of the map's own picture that players receive (exploration.py shows more of it)."""
        return self

    @property
    def edges(self):
        """The pixels where walls are uncovered."""
        return self.revealed

    @property
    def image(self):
        if self._image is None:
            self._image = Image.fromarray(self.revealed.astype(numpy.uint8) * 255)
        return self._image

    def point(self, x, y):
        height, width = self.revealed.shape
        column, row = math.floor(x * self.scale), math.floor(y * self.scale)
        if 0 <= column < width and 0 <= row < height:
            return bool(self.revealed[row, column])
        return self.outside

    def box(self, left, top, right, bottom):
        """Whether any part of an upright rectangle is uncovered."""
        height, width = self.revealed.shape
        x0, y0 = math.floor(left * self.scale), math.floor(top * self.scale)
        # An edge resting on a pixel boundary does not reach into the next pixel.
        x1 = max(x0 + 1, math.ceil(right * self.scale - 1e-6))
        y1 = max(y0 + 1, math.ceil(bottom * self.scale - 1e-6))
        if self.outside and (x0 < 0 or y0 < 0 or x1 > width or y1 > height):
            return True
        return bool(self.revealed[max(0, y0):max(0, y1), max(0, x0):max(0, x1)].any())

    def shape(self, points, *, closed=True, thickness=1):
        """Whether any part of a polygon, or of an open path, is uncovered."""
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        if not self.box(min(xs), min(ys), max(xs), max(ys)):
            return False
        found = self.window(points, closed=closed, thickness=thickness)
        return self.outside if found is None else bool((found[0] & self.revealed[found[1]]).any())

    def window(self, points, *, closed=True, thickness=1):
        """A painted outline and its place in the raster, or ``None`` outside the scene."""
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        height, width = self.revealed.shape
        x0, y0 = max(0, math.floor(min(xs) * self.scale)), max(0, math.floor(min(ys) * self.scale))
        x1 = min(width, math.ceil(max(xs) * self.scale) + 1)
        y1 = min(height, math.ceil(max(ys) * self.scale) + 1)
        if x1 <= x0 or y1 <= y0:
            return None
        mask = Image.new("L", (x1 - x0, y1 - y0))
        path = [(x * self.scale - x0, y * self.scale - y0) for x, y in points]
        draw = ImageDraw.Draw(mask)
        if closed and len(path) > 2:
            draw.polygon(path, fill=1, outline=1)
        elif len(path) > 1:
            draw.line(path, fill=1, width=max(1, round(thickness * self.scale)))
        else:
            draw.point(path, fill=1)
        return numpy.asarray(mask, dtype=bool), (slice(y0, y1), slice(x0, x1))

    def spans(self, x1, y1, x2, y2):
        """The uncovered stretches of a segment, as pairs of positions from 0 to 1."""
        steps = max(1, math.ceil(math.hypot(x2 - x1, y2 - y1) * self.scale))
        along = (numpy.arange(steps) + .5) / steps
        height, width = self.revealed.shape
        columns = numpy.floor((x1 + (x2 - x1) * along) * self.scale).astype(numpy.int64)
        rows = numpy.floor((y1 + (y2 - y1) * along) * self.scale).astype(numpy.int64)
        inside = (columns >= 0) & (columns < width) & (rows >= 0) & (rows < height)
        shown = numpy.full(steps, self.outside)
        shown[inside] = self.edges[rows[inside], columns[inside]]
        edges = numpy.flatnonzero(numpy.diff(numpy.concatenate(([0], shown.astype(numpy.int8), [0]))))
        return [(start / steps, end / steps) for start, end in edges.reshape(-1, 2).tolist()]

    def mask(self, size, matrix):
        """An ``L`` image of ``size`` whose pixels map to the scene through ``matrix``."""
        return self.image.transform(size, Image.Transform.AFFINE, [value * self.scale for value in matrix],
                                    Image.Resampling.NEAREST, fillcolor=255 if self.outside else 0)


# --- building the raster

def _nonzero(path, size):
    """A self-crossing outline filled as the board's canvas fills it."""
    winding = numpy.zeros((size[1], size[0]), dtype=numpy.int32)
    ax, ay = path[0]
    for (bx, by), (cx, cy) in zip(path[1:], path[2:]):
        turn = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if turn:
            part = Image.new("L", size)
            ImageDraw.Draw(part).polygon([(ax, ay), (bx, by), (cx, cy)], fill=1)
            winding += numpy.asarray(part, dtype=numpy.int32) * (1 if turn > 0 else -1)
    return Image.fromarray((winding != 0).astype(numpy.uint8) * 255)


def _crosses(path):
    points = numpy.array(path, dtype=float)
    after = numpy.roll(points, -1, axis=0)

    def side(a, b, c):
        return (b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1]) - (b[..., 1] - a[..., 1]) * (c[..., 0] - a[..., 0])
    a, b, c, d = points[:, None], after[:, None], points[None], after[None]
    return bool(((side(a, b, c) * side(a, b, d) < 0) & (side(c, d, a) * side(c, d, b) < 0)).any())


def _paint(owner, op, scale, value):
    geom, draw = op["geom"], ImageDraw.Draw(owner)

    def at(cells):
        return max(-LIMIT, min(LIMIT, cells * scale))
    if op["shape"] == "polygon":
        path = [(at(x), at(y)) for x, y in geom["points_cells"]]
        if len(path) > 3 and _crosses(path):
            left, top = max(0, math.floor(min(x for x, _ in path))), max(0, math.floor(min(y for _, y in path)))
            right = min(owner.width, math.ceil(max(x for x, _ in path)) + 1)
            bottom = min(owner.height, math.ceil(max(y for _, y in path)) + 1)
            if right > left and bottom > top:
                filled = _nonzero([(x - left, y - top) for x, y in path], (right - left, bottom - top))
                owner.paste(value, (left, top, right, bottom), filled)
        else:
            draw.polygon(path, fill=value)
        return
    reach = geom["radius_cells"] if op["shape"] == "circle" else geom["size_cells"] / 2
    # Pixel centers: a rectangle ending on a boundary does not paint the next pixel.
    box = [at(geom["center_x_cells"] - reach), at(geom["center_y_cells"] - reach),
           at(geom["center_x_cells"] + reach) - 1, at(geom["center_y_cells"] + reach) - 1]
    box[2], box[3] = max(box[0], box[2]), max(box[1], box[3])
    (draw.ellipse if op["shape"] == "circle" else draw.rectangle)([round(value) for value in box], fill=value)


def _needed(owner, ops, baseline, scale):
    """The strokes that still shape what is uncovered; erased ones would tell a secret."""
    painted = numpy.asarray(owner)
    count = numpy.bincount(painted.ravel(), minlength=len(ops) + 1)
    kept = {index for index, op in enumerate(ops) if op["mode"] != baseline and count[index + 1]}
    if len(kept) < len(ops):
        first = Image.new("I", owner.size)
        for index in sorted(kept, reverse=True):
            _paint(first, ops[index], scale, index + 1)
        first = numpy.asarray(first)
        over = numpy.bincount(painted[(first > 0) & (first < painted)], minlength=len(ops) + 1)
        kept |= {index for index, op in enumerate(ops) if op["mode"] == baseline and over[index + 1]}
    return [op for index, op in enumerate(ops) if index in kept]


class FogCache:
    """The last raster of each scene. A longer list of strokes extends the stored one."""
    SCENES = 4

    def __init__(self):
        self.lock = threading.Lock()
        self.scenes = OrderedDict()

    def clear(self):
        with self.lock:
            self.scenes.clear()

    def get(self, scene_id, geometry, baseline, ops):
        with self.lock:
            entry = self.scenes.get(scene_id)
            same = entry and entry["key"] == (geometry, baseline) and entry["ops"] == ops[:len(entry["ops"])]
            if same and len(entry["ops"]) == len(ops):
                self.scenes.move_to_end(scene_id)
                return entry["fog"]
            cell, width, height = geometry
            scale = min(1, RASTER / max(width, height))
            size = (max(1, math.ceil(width * scale)), max(1, math.ceil(height * scale)))
            owner, start = (entry["owner"].copy(), len(entry["ops"])) if same else (Image.new("I", size), 0)
            for index, op in enumerate(ops[start:], start):
                _paint(owner, op, cell * scale, index + 1)
            modes = numpy.array([baseline == "reveal", *(op["mode"] == "reveal" for op in ops)])
            fog = Fog(scale, modes[numpy.asarray(owner)], _needed(owner, ops, baseline, cell * scale),
                      baseline == "reveal")
            self.scenes[scene_id] = {"key": (geometry, baseline), "ops": ops, "owner": owner, "fog": fog}
            self.scenes.move_to_end(scene_id)
            while len(self.scenes) > self.SCENES:
                self.scenes.popitem(last=False)
            return fog


cache = FogCache()


def painted(scene):
    """Whether the GM's fog is on: the board paints it in manual lighting only."""
    from .objects import environment
    env = environment(scene)
    return bool(env and (env.fog or {}).get("enabled") and (env.lighting or {}).get("mode") == "manual")


def active(scene):
    """Whether something covers places of this scene: the GM's fog or unexplored cells."""
    from . import exploration
    return exploration.enabled(scene) or painted(scene)


def current(scene):
    """What covers this scene for its players, or ``None``."""
    from . import exploration
    own = manual(scene)
    if not exploration.enabled(scene):
        return own
    return reuse(("scene-cover", level_key(scene)), lambda: exploration.cover(scene, own))


def manual(scene):
    from .objects import environment
    if not painted(scene):
        return None
    env = environment(scene)

    def build():
        from gravewright.tokens.services import geometry
        cell, _, _, width, height = geometry(scene)
        return cache.get(level_key(scene), (cell, width, height),
                         "hide" if env.fog.get("baseline") == "hide_all" else "reveal", env.fog.get("ops") or [])
    return reuse(("scene-fog", level_key(scene)), build)


def over(scene, who):
    """The fog that limits this member. The GM sees through it."""
    return None if who.role == "gm" else current(scene)


# --- scene objects

def _turned(x, y, points, degrees):
    angle = math.radians(degrees or 0)
    cos, sin = math.cos(angle), math.sin(angle)
    return [(x + px * cos - py * sin, y + px * sin + py * cos) for px, py in points]


def _rectangle(x, y, width, height, degrees):
    half_w, half_h = width / 2, height / 2
    return _turned(x, y, [(-half_w, -half_h), (half_w, -half_h), (half_w, half_h), (-half_w, half_h)], degrees)


def _circle(x, y, radius):
    return [(x + radius * math.cos(step * math.pi / 16), y + radius * math.sin(step * math.pi / 16))
            for step in range(32)]


def _wall(fog, row):
    line = (row["x1"], row["y1"], row["x2"], row["y2"])
    spans = fog.spans(*line)
    if not spans or row.get("kind") == "door" or spans == [(0, 1)]:
        return [row] if spans else []
    x1, y1, x2, y2 = line
    # Each stretch needs its own identity; the first keeps the wall's.
    return [{**row, "id": row["id"] if index == 0 else str(uuid.uuid5(uuid.UUID(row["id"]), str(index))),
             "x1": x1 + (x2 - x1) * start, "y1": y1 + (y2 - y1) * start,
             "x2": x1 + (x2 - x1) * end, "y2": y1 + (y2 - y1) * end}
            for index, (start, end) in enumerate(spans)]


def _marker(row):
    length, origin = row.get("length", 0), row["origin"]
    if row.get("kind") == "circle":
        return _circle(origin["x"], origin["y"], length)
    if row.get("kind") == "rect":
        points = [(0, 0), (length, 0), (length, row.get("width", 0)), (0, row.get("width", 0))]
    else:
        half = (length * math.tan(math.radians(row.get("angle", 0)) / 2) if row.get("kind") == "cone"
                else row.get("width", 0) / 2 if row.get("kind") == "wide-cone" else 0)
        points = [(0, 0), (length, -half), (length, half)] if half else [(0, 0), (length, 0)]
    return _turned(origin["x"], origin["y"], points, row.get("direction", 0))


def drawing(fog, row):
    points = [(p["x"], p["y"]) if isinstance(p, dict) else tuple(p) for p in row["points"]]
    if row["kind"] == "text":
        # The box is measured by the browser; the anchor alone decides here.
        return fog.point(*points[0])
    if row["kind"] in ("rect", "ellipse") and len(points) > 1:
        (x0, y0), (x1, y1) = points[0], points[-1]
        points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    anchor = points[0]
    points = _turned(*anchor, [(x - anchor[0], y - anchor[1]) for x, y in points], row.get("rotation"))
    return fog.shape(points, closed=row["kind"] in ("rect", "ellipse"), thickness=row.get("width", 1))


def zone(geometry):
    if geometry["shape"] == "circle":
        return _circle(geometry["x"], geometry["y"], geometry["radius"])
    if geometry["shape"] == "rect":
        x, y, width, height = (geometry[key] for key in ("x", "y", "width", "height"))
        return [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]
    return [(point["x"], point["y"]) for point in geometry["points"]]


def placement(row):
    """The outline of an image on the scene."""
    return _rectangle(row["x"], row["y"], row["natural_width"] * row["scale"],
                      row["natural_height"] * row["scale"], row.get("rotation"))


def card(row):
    """The outline of a card on the scene."""
    return _rectangle(row["x"], row["y"], CARD[0] * row["scale"], CARD[1] * row["scale"], row["rotation"])


def _artwork(row, width, height):
    """How the pixels of an image file reach the scene."""
    angle = math.radians(row.get("rotation") or 0)
    ax, ay = row["natural_width"] * row["scale"] / width, row["natural_height"] * row["scale"] / height
    a, b, d, e = ax * math.cos(angle), -ay * math.sin(angle), ax * math.sin(angle), ay * math.cos(angle)
    return a, b, row["x"] - (a * width + b * height) / 2, d, e, row["y"] - (d * width + e * height) / 2


def picture(row):
    """Artwork the Map Builder generates: part of the map, like its tiles."""
    return bool(row.get("surface") or row.get("surfacePlane"))


def _image(fog, row):
    fog = fog.scenery if picture(row) else fog
    points = placement(row)
    if not fog.shape(points):
        return None
    # At this size the answer only names the uncovered part, so a new one is a new address.
    size = [max(1, min(512, math.ceil(side * row["scale"] * fog.scale)))
            for side in (row["natural_width"], row["natural_height"])]
    mask = fog.mask(size, _artwork(row, *size))
    if mask.getextrema()[0] == 255:
        return row
    return {**row, "src": f'{row["src"]}?fog={hashlib.sha1(mask.tobytes()).hexdigest()[:16]}'}


def conceal(scene, who, state):
    """Remove from a player's ``layer_state`` everything the fog covers."""
    fog = over(scene, who)
    if fog is None:
        return state
    state["fog"] = {**state["fog"], "ops": fog.ops}
    state["walls"] = [part for row in state["walls"] for part in _wall(fog, row)]
    for kind in ("lights", "particles", "journalPins"):
        state[kind] = [row for row in state[kind] if fog.point(row["x"], row["y"])]
    # A shader without radius paints the whole scene, like weather, from no place in it.
    state["shaders"] = [row for row in state["shaders"]
                        if not row.get("radius") or fog.point(row["x"], row["y"])]
    state["images"] = [row for row in (_image(fog, row) for row in state["images"]) if row]
    state["markers"] = [row for row in state["markers"] if fog.shape(_marker(row))]
    state["drawings"]["rows"] = [row for row in state["drawings"]["rows"] if drawing(fog, row)]
    state["zones"] = [row for row in state["zones"] if fog.shape(zone(row["geometry"]))]
    cell = _cell(scene)
    state["vision"] = [row for row in state["vision"]
                       if fog.box(row["x"] - cell / 2, row["y"] - cell / 2, row["x"] + cell / 2, row["y"] + cell / 2)]
    return state


def _cell(scene):
    from gravewright.tokens.services import geometry
    return geometry(scene)[0]


def standing(scene, row):
    """The square a placed merchant stands on."""
    half = _cell(scene) * row["size"] / 2
    return _rectangle(row["x"], row["y"], half * 2, half * 2, 0)


def shows_object(scene, who, obj):
    """Whether the fog leaves this stored object in the member's scene."""
    fog = over(scene, who)
    if fog is None:
        return True
    data = obj.data
    if obj.kind == "walls":
        return bool(fog.spans(data["x1"], data["y1"], data["x2"], data["y2"]))
    if obj.kind == "images":
        return bool(data.get("src")) and (fog.scenery if picture(data) else fog).shape(placement(data))
    if obj.kind == "zones":
        return fog.shape(zone(data["geometry"]))
    if obj.kind == "stockPins":
        return fog.shape(standing(scene, data))
    return fog.point(data["x"], data["y"])


# --- map pixels

class Pixels:
    """Covered copies of tiles and artwork, shared by every player of a scene."""
    BUDGET = 32 * 1024 * 1024

    def __init__(self):
        self.lock = threading.Lock()
        self.entries = OrderedDict()
        self.bytes = 0

    def get(self, key, render):
        with self.lock:
            if key in self.entries:
                self.entries.move_to_end(key)
                return self.entries[key]
        raw = render()
        with self.lock:
            if key not in self.entries:
                self.entries[key] = raw
                self.bytes += len(raw)
                while self.bytes > self.BUDGET and len(self.entries) > 1:
                    self.bytes -= len(self.entries.popitem(last=False)[1])
        return raw


pixels = Pixels()


def _encoded(image, form, **options):
    out = BytesIO()
    image.save(out, form, **options)
    return out.getvalue()


def tile(fog, row, tile_size):
    """The bytes of one map tile with its covered pixels black, or ``None`` to send it as stored."""
    fog = fog.scenery
    with row.file.open("rb") as stream, Image.open(stream) as image:
        size = image.size
        ratio = 2 ** row.lod
        mask = fog.mask(size, (ratio, 0, row.x * tile_size * ratio, 0, ratio, row.y * tile_size * ratio))
        low, high = mask.getextrema()
        if low == 255:
            return None
        if high == 0:
            return pixels.get(("black", size), lambda: _encoded(Image.new("RGB", size), "WEBP", lossless=True))

        def render():
            canvas = Image.new("RGB", size)
            canvas.paste(image.convert("RGB"), mask=mask)
            return _encoded(canvas, "WEBP", lossless=True, quality=0, method=0)
        return pixels.get((row.file.name, hashlib.sha1(mask.tobytes()).digest()), render)


def artwork(fog, asset, placements):
    """An image file without the pixels every one of its ``placements`` keeps covered.

    ``None`` sends the file as stored.
    """
    with asset.file.open("rb") as stream, Image.open(stream) as image:
        size = image.size
        shown = numpy.zeros((size[1], size[0]), dtype=bool)
        for row in placements:
            shown |= numpy.asarray((fog.scenery if picture(row) else fog).mask(size, _artwork(row, *size))) > 0
        if shown.all():
            return None

        def render():
            canvas = Image.new("RGBA", size)
            canvas.paste(image.convert("RGBA"), mask=Image.fromarray(shown.astype(numpy.uint8) * 255))
            return _encoded(canvas, "PNG", compress_level=1)
        return pixels.get((asset.file.name, hashlib.sha1(numpy.packbits(shown).tobytes()).digest()), render)
