"""What a player's scene leaves out: the GM's manual fog, or the dark.

Only one of the two exists at a time, because the fog belongs to manual lighting and
sight to dynamic lighting. The fog hides everything it fully covers (``fog.py``). Cells
the party did not explore are covered in both (``exploration.py``).

In total darkness the board paints black whatever a member's sources do not uncover,
and nothing painted black leaves the server:

* images, cards, zones, merchants and other people's drawings need part of their footprint in
  sight;
* a light, a particle emitter or a shader needs part of the area it reaches, up to the
  walls, in sight: the glow of a lamp shows although the lamp does not;
* a door out of sight is an ordinary closed wall. If light that the player sees comes
  through it, the wall is left out instead, or that light would vanish.

In partial darkness the board shows the whole map dimmed, so everything is sent.
Markers and journal pins are drawn above the darkness on purpose. The shape of the
walls and the artwork the Map Builder generates for floors and walls belong to the
map picture, which players still receive whole.
"""
from gravewright.maps.levels import key as level_key
import math
import threading
from collections import OrderedDict

import numpy
from django.db import connection
from PIL import Image, ImageDraw

from gravewright.campaigns.read_scope import reuse, scope

from . import fog, sight

# Measured in raster pixels. Two outlines that share a wall overlap by a line at most
# two pixels wide; anything in sight overlaps by at least a block of this side.
BLOCK = 3
# A door starts beside the end of another wall, which may be in sight without it.
JAMB = 4


class Area(fog.Fog):
    """The part of one scene that a member's sources uncover."""

    def __init__(self, scale, revealed):
        super().__init__(scale, revealed, [], False)

    def _pixel(self, x, y):
        height, width = self.revealed.shape
        column, row = math.floor(x * self.scale), math.floor(y * self.scale)
        return bool(0 <= column < width and 0 <= row < height and self.revealed[row, column])

    def around(self, x, y):
        """Whether a place and everything right beside it are in sight."""
        step = 1 / self.scale
        return all(self._pixel(x + dx * step, y + dy * step) for dx in (-1, 0, 1) for dy in (-1, 0, 1))

    def meets(self, points):
        """Whether part of a polygon is in sight, and not just the wall between them."""
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        if not self.box(min(xs), min(ys), max(xs), max(ys)):
            return False
        if min(max(xs) - min(xs), max(ys) - min(ys)) * self.scale < BLOCK + 2:
            # Too small for the raster to hold a block of it.
            return self.around(sum(xs) / len(xs), sum(ys) / len(ys))
        found = self.window(points)
        return found is not None and _eroded(found[0] & self.revealed[found[1]]).any()

    def beside(self, x1, y1, x2, y2):
        """Whether a door's line borders what is in sight."""
        length = math.hypot(x2 - x1, y2 - y1)
        margin = min(.25, JAMB / self.scale / length) if length else 0
        ax, ay = x1 + (x2 - x1) * margin, y1 + (y2 - y1) * margin
        bx, by = x2 - (x2 - x1) * margin, y2 - (y2 - y1) * margin
        height, width = self.revealed.shape
        # Room for the block next to the line, and for eroding it.
        left, right = (round(value * self.scale) for value in sorted((ax, bx)))
        top, bottom = (round(value * self.scale) for value in sorted((ay, by)))
        x0, y0 = max(0, left - 6), max(0, top - 6)
        x1, y1 = min(width, right + 7), min(height, bottom + 7)
        if x1 - x0 < BLOCK or y1 - y0 < BLOCK:
            return False
        blocks = Image.fromarray(_eroded(self.revealed[y0:y1, x0:x1]).astype(numpy.uint8))
        line = Image.new("L", blocks.size)
        # An eroded pixel names the block around it, one pixel further in.
        path = [(ax * self.scale - x0 - 1, ay * self.scale - y0 - 1), (bx * self.scale - x0 - 1, by * self.scale - y0 - 1)]
        ImageDraw.Draw(line).line(path, fill=1, width=5)
        return bool((numpy.asarray(line) & numpy.asarray(blocks)).any())


def _eroded(mask):
    """The centers of the fully set blocks of a mask, whose border is lost."""
    if min(mask.shape) < BLOCK:
        return numpy.zeros((1, 1), dtype=bool)
    rows = mask[:-2] & mask[1:-1] & mask[2:]
    return rows[:, :-2] & rows[:, 1:-1] & rows[:, 2:]


class Areas:
    """The last areas in sight. Players rarely share one, so each needs its place."""
    LIMIT = 8

    def __init__(self):
        self.lock = threading.Lock()
        self.entries = OrderedDict()

    def clear(self):
        with self.lock:
            self.entries.clear()

    def get(self, key, build):
        with self.lock:
            if key in self.entries:
                self.entries.move_to_end(key)
                return self.entries[key]
        area = build()
        # A wall revision read inside a transaction may be rolled back and used again.
        if not connection.in_atomic_block:
            with self.lock:
                self.entries[key] = area
                while len(self.entries) > self.LIMIT:
                    self.entries.popitem(last=False)
        return area


areas = Areas()


def _raster(width, height, polygons):
    scale = min(1, fog.RASTER / max(width, height))
    image = Image.new("L", (max(1, math.ceil(width * scale)), max(1, math.ceil(height * scale))))
    draw = ImageDraw.Draw(image)
    for points in polygons:
        if len(points) > 2:
            draw.polygon((points * scale).ravel().tolist(), fill=1)
    return Area(scale, numpy.asarray(image, dtype=bool))


def in_sight(scene, who):
    """The member's ``Area``, or ``None`` when the dark hides nothing from them."""
    from gravewright.tokens import visibility
    if who.role == "gm" or not visibility.total(scene):
        return None

    def compute():
        view = visibility.view(scene, who)
        width, height = view.geometry[3:]
        walls = view.walls()
        key = (level_key(scene), walls["key"], width, height,
               tuple((channel, reach, tuple(sorted(source.items()))) for channel, source, reach in view.sources))
        return areas.get(key, lambda: _raster(width, height, view.polygons()))

    def blank():
        width, height = _geometry(scene)[3:]
        return _raster(width, height, [])
    return reuse(("in-sight", level_key(scene), who.user_id), lambda: visibility.guard(scene, who, compute, blank, "area"))


def _geometry(scene):
    from gravewright.tokens.services import geometry
    return geometry(scene)


# --- what each kind of object covers

def _emissions(kind, row, cell, width, height):
    """The areas a light, emitter or shader paints: (wall channel, source, reach)."""
    source = {"x": row["x"], "y": row["y"]}
    if kind == "lights":
        source.update(elevation=row.get("elevation") or 0, angle=row.get("angle", 360), rotation=row.get("rotation") or 0)
        dim = row["dim_radius"]
        reach = math.hypot(width, height) * 2 if dim == 0 else max(dim, row["bright_radius"]) * cell
        return [("light", source, reach)]
    if kind == "particles":
        return [("light", source, max(.5, row.get("scale") or 1) * cell)]
    reach = row["radius"] * cell
    glow = [("light", source, reach)] if (row.get("light_emission") or 0) > 0 else []
    return [("sight", source, reach), *glow]


def _lit(scene, area, kind, row, walls):
    from gravewright.tokens import visibility
    # A shader without radius paints the whole scene, like weather, from no place in it.
    if kind == "shaders" and not row.get("radius") or area.around(row["x"], row["y"]):
        return True
    cell, _, _, width, height = _geometry(scene)
    for channel, source, reach in _emissions(kind, row, cell, width, height):
        x, y = source["x"], source["y"]
        if reach > 0 and area.box(x - reach, y - reach, x + reach, y + reach):
            points = visibility.cache.polygon(level_key(scene), walls, channel, source, reach)
            if len(points) > 2 and area.meets(points.tolist()):
                return True
    return False


def _image(area, row):
    return fog.picture(row) or area.meets(fog.placement(row))


def _card(cover, row):
    outline = fog.card(row)
    return cover.meets(outline) if isinstance(cover, Area) else cover.shape(outline)


def _passes_light(row):
    return row.get("door_state") == "open" or row.get("light_behavior") == "pass" or row.get("blocks_light") == 0


def _shares(cells):
    count = max(8, min(256, math.ceil(cells * 4)))
    return [step / count for step in range(1, count)]


def _walls(scene, area, state, walls):
    """Doors out of sight as plain walls, unless light in sight comes through them."""
    from gravewright.tokens import visibility

    from .objects import plain_wall
    hidden = [row for row in state["walls"] if row.get("kind") == "door"
              and not area.beside(row["x1"], row["y1"], row["x2"], row["y2"])]
    if not hidden:
        return state["walls"]
    lit, passing = set(), [row for row in hidden if _passes_light(row)]
    if passing:
        cell, _, _, width, height = _geometry(scene)
        # Two pixels to each side of places along the door, at most a quarter of a cell apart.
        places = [(row["id"], (row["x1"] + (row["x2"] - row["x1"]) * share, row["y1"] + (row["y2"] - row["y1"]) * share, 2))
                  for row in passing for share in _shares(math.hypot(row["x2"] - row["x1"], row["y2"] - row["y1"]) / cell)]
        for kind in ("lights", "particles", "shaders"):
            for row in state[kind]:
                if kind != "lights" and not (row.get("light_emission") or 0) > 0 or kind == "shaders" and not row.get("radius"):
                    continue
                channel, source, reach = _emissions(kind, row, cell, width, height)[-1]
                near = [(door, place) for door, place in places if door not in lit
                        and math.hypot(place[0] - source["x"], place[1] - source["y"]) <= reach]
                if near:
                    points = visibility.cache.polygon(level_key(scene), walls, channel, source, reach)
                    shown = sight.reveals(source, points, [place for _, place in near])
                    lit |= {door for (door, _), hit in zip(near, shown, strict=True) if hit}
    unseen = {row["id"] for row in hidden}
    return [plain_wall({**row, "version": 1}) if row["id"] in unseen else row
            for row in state["walls"] if row["id"] not in lit]


# --- the rules

def cards(scene, who, rows):
    """The scene's cards this member's board shows."""
    if not rows:
        return rows
    with scope():
        covers = [cover for cover in (fog.over(scene, who), in_sight(scene, who)) if cover]
    return [row for row in rows if all(_card(cover, row) for cover in covers)]


def conceal(scene, who, state):
    """Remove from a player's ``layer_state`` everything their board covers."""
    state = fog.conceal(scene, who, state)
    area = in_sight(scene, who)
    if area is None:
        return state
    from gravewright.tokens import visibility

    def compute():
        walls = visibility.walls(scene)
        result = {kind: [row for row in state[kind] if _lit(scene, area, kind, row, walls)]
                  for kind in ("lights", "particles", "shaders")}
        result["images"] = [row for row in state["images"] if _image(area, row)]
        result["zones"] = [row for row in state["zones"] if area.meets(fog.zone(row["geometry"]))]
        result["drawings"] = {**state["drawings"], "rows": [
            row for row in state["drawings"]["rows"] if row.get("canEdit") or fog.drawing(area, row)]}
        result["walls"] = _walls(scene, area, {**state, **result}, walls)
        return result

    def blank():
        from .objects import plain_wall
        return {**{kind: [] for kind in ("lights", "particles", "shaders", "images", "zones")},
                "drawings": {**state["drawings"], "rows": []},
                "walls": [plain_wall({**row, "version": 1}) if row.get("kind") == "door" else row for row in state["walls"]]}
    return {**state, **visibility.guard(scene, who, compute, blank, "objects")}


def shows_object(scene, who, obj):
    """Whether this stored object is on the member's visible floor and in sight."""
    from .levels import bind
    bind(scene, who)
    if obj.level_id != getattr(scene, '_level_id', None):
        return False
    if not fog.shows_object(scene, who, obj):
        return False
    area = in_sight(scene, who)
    if area is None:
        return True
    from gravewright.tokens import visibility
    data = obj.data

    def compute():
        if obj.kind == "walls":
            return data.get("kind") != "door" or area.beside(data["x1"], data["y1"], data["x2"], data["y2"])
        if obj.kind == "images":
            return _image(area, data)
        if obj.kind == "zones":
            return area.meets(fog.zone(data["geometry"]))
        if obj.kind == "stockPins":
            return area.meets(fog.standing(scene, data))
        if obj.kind in ("lights", "particles", "shaders"):
            return _lit(scene, area, obj.kind, data, visibility.walls(scene))
        return True
    return visibility.guard(scene, who, compute, lambda: False, "object")
