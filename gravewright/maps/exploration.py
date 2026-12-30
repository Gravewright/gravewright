"""What the party knows of a map: cells that are unknown, sighted or explored.

One record serves the whole party. While a scene uses it, this module answers beside the
manual fog (``fog.current``) for everything a player receives:

* nothing of an unknown cell leaves the server, not even its part of the map image;
* a sighted cell gives its part of the map image, which is where terrain is painted;
* an explored cell gives everything else as well.

Characters controlled by players, and the token that travels for the party (travel.py),
explore the cells they cross and sight the ones around them; the GM corrects the record by hand. Cells are the ones of ``hexcrawl.py``, and
squares and hexagons keep separate records.
"""
import itertools
import math
import threading
from collections import OrderedDict

import numpy
from PIL import Image, ImageDraw

from gravewright.campaigns.read_scope import reuse

from . import fog, hexcrawl, hexgrid
from .models import Exploration, HexPlace, HexRegion
from .services import MapError
from .levels import key as level_key

MAX_CELLS = 200_000
MAX_SIGHT = 10
# A walk longer than this, in cells, is recorded by its ends only.
MAX_WALK = 5_000
STATES = ("unknown", "sighted", "explored")
# The middle of a cell, as a share of it: what reaches it is in the cell, not only beside it.
CORE = .5
# Raster pixels around the explored cells in which a wall still belongs to their border.
BORDER = 2


def enabled(scene):
    return scene.settings.get("exploration") is True


def record(scene):
    return reuse(("exploration", level_key(scene)), lambda: _record(scene))


def _record(scene):
    from .levels import environment
    row = (environment(scene) if getattr(scene, '_level_id', None) else
           Exploration.objects.filter(scene=scene).first() or Exploration(scene=scene))
    row.scene = scene
    return row


def _grid(scene):
    return "square" if hexcrawl.square(scene) else "hex"


def runs(scene):
    """The runs of explored and of sighted cells."""
    return _runs(record(scene))


def _runs(row):
    held = row.cells.get(_grid(row.scene)) or {}
    return held.get("explored") or [], held.get("sighted") or []


# --- what players receive

def _outlines(kind, cells, share):
    """The corners of cells, in cells from the grid origin: an array (cell, corner, axis)."""
    q, r = numpy.array(list(cells), dtype=float).T
    if kind == "square":
        middles = numpy.stack((q + .5, r + .5), axis=1)
        around = numpy.array([(-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5)])
    else:
        along, across = (r, q) if kind == "hex-horizontal" else (q, r)
        middles = numpy.stack((.5 + along + across / 2, hexgrid.RADIUS + across * hexgrid.ROW), axis=1)
        if kind == "hex-horizontal":
            middles = middles[:, ::-1]
        around = numpy.array(hexgrid.corners(kind, 0, 0)) - hexgrid.center(kind, 0, 0)
    return middles[:, None] + around[None] * share


class Rasters:
    """The last pictures of each scene's record. New cells extend the stored ones."""
    SCENES = 4

    def __init__(self):
        self.lock = threading.Lock()
        self.scenes = OrderedDict()

    def clear(self):
        with self.lock:
            self.scenes.clear()

    def get(self, scene_id, ground, runs):
        """``ground`` is (kind, cell, origin x, origin y, width, height)."""
        with self.lock:
            entry = self.scenes.get(scene_id)
            if not entry or entry["ground"] != ground or entry["runs"] != runs:
                entry = self._build(entry if entry and entry["ground"] == ground else None, ground, runs)
                self.scenes[scene_id] = entry
            self.scenes.move_to_end(scene_id)
            while len(self.scenes) > self.SCENES:
                self.scenes.popitem(last=False)
            return entry

    def _build(self, before, ground, runs):
        explored, sighted = (hexcrawl.decode(value, MAX_CELLS) for value in runs)
        width, height = ground[4:]
        scale = min(1, fog.RASTER / max(width, height))
        size = max(1, math.ceil(width * scale)), max(1, math.ceil(height * scale))
        if before and explored >= before["explored"] and explored | sighted >= before["sighted"]:
            known, core = before["known"].copy(), before["core"].copy()
            fresh, seen = explored - before["explored"], sighted - before["sighted"]
        else:
            known, core = Image.new("L", size), Image.new("L", size)
            fresh, seen = explored, sighted
        self._paint(known, ground, scale, seen, 1)
        self._paint(known, ground, scale, fresh, 2)
        self._paint(core, ground, scale, fresh, 1, CORE)
        return {"ground": ground, "runs": runs, "explored": explored, "sighted": sighted,
                "known": known, "core": core, "scale": scale, "cover": None}

    @staticmethod
    def _paint(image, ground, scale, cells, value, share=1):
        if not cells:
            return
        kind, cell, x, y = ground[:4]
        points = (_outlines(kind, cells, share) * cell + (x, y)) * scale
        draw = ImageDraw.Draw(image)
        for outline in points.reshape(len(points), -1).tolist():
            draw.polygon(outline, fill=value)


rasters = Rasters()


class Cover(fog.Fog):
    """The explored cells of a scene, without what the manual fog covers of them.

    A place belongs to one cell. An object belongs to every cell whose middle it
    reaches, so one that only touches its neighbour's edge stays unknown.
    """

    def __init__(self, entry, manual):
        known = numpy.asarray(entry["known"])
        shown, core = known > 0, numpy.asarray(entry["core"]) > 0
        revealed = known == 2
        if manual:
            shown, core, revealed = (part & manual.revealed for part in (shown, core, revealed))
        super().__init__(entry["scale"], revealed, [], False)
        self.ground, self.cells, self.core, self.manual = entry["ground"], entry["explored"], core, manual
        self._scenery = fog.Fog(self.scale, shown, [], False)
        self._edges = None
        if manual:
            # A stroke over unknown cells would tell that something is there.
            reached = fog.Fog(self.scale, known > 0, [], False)
            self.ops = [op for op in manual.ops if reached.box(
                *(value * self.ground[1] for value in _reach(op)))]

    @property
    def scenery(self):
        return self._scenery

    @property
    def edges(self):
        """Walls stand on the border between cells and belong to both of them."""
        if self._edges is None:
            wide = self.revealed.copy()
            for _ in range(BORDER):
                grown = wide.copy()
                grown[1:] |= wide[:-1]
                grown[:-1] |= wide[1:]
                grown[:, 1:] |= wide[:, :-1]
                grown[:, :-1] |= wide[:, 1:]
                wide = grown
            self._edges = wide & self.manual.revealed if self.manual else wide
        return self._edges

    def point(self, x, y):
        kind, cell, ox, oy = self.ground[:4]
        x_cells, y_cells = (x - ox) / cell, (y - oy) / cell
        at = (math.floor(x_cells), math.floor(y_cells)) if kind == "square" else hexgrid.at(kind, x_cells, y_cells)
        return at in self.cells and (self.manual is None or self.manual.point(x, y))

    def box(self, left, top, right, bottom):
        """Whether a token of this size stands on an explored cell."""
        kind, cell, ox, oy = self.ground[:4]
        under = footprint(kind, (right - left) / cell, (left - ox) / cell, (top - oy) / cell)
        return not under.isdisjoint(self.cells) and (self.manual is None or self.manual.box(left, top, right, bottom))

    def shape(self, points, *, closed=True, thickness=1):
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        if self.point(sum(xs) / len(xs), sum(ys) / len(ys)) if closed else self.point(*points[0]):
            return True
        found = self.window(points, closed=closed, thickness=thickness)
        return found is not None and bool((found[0] & self.core[found[1]]).any())


def _reach(op):
    """The box around a fog stroke, in cells."""
    geom = op["geom"]
    if op["shape"] == "polygon":
        xs, ys = zip(*geom["points_cells"])
        return min(xs), min(ys), max(xs), max(ys)
    reach = geom["radius_cells"] if op["shape"] == "circle" else geom["size_cells"] / 2
    x, y = geom["center_x_cells"], geom["center_y_cells"]
    return x - reach, y - reach, x + reach, y + reach


def cover(scene, manual):
    """The ``Cover`` of a scene that uses exploration; ``manual`` is its fog, if any."""
    from gravewright.tokens.services import geometry
    ground = (hexcrawl.grid(scene)[0], *geometry(scene))
    entry = rasters.get(level_key(scene), ground, _runs(record(scene)))
    if manual:
        return Cover(entry, manual)
    if entry["cover"] is None:
        entry["cover"] = Cover(entry, None)
    return entry["cover"]


def view(scene, who):
    """The record as this member's board draws it."""
    if not enabled(scene):
        return {"enabled": False}
    row = record(scene)
    explored, sighted = _runs(row)
    result = {"enabled": True, "explored": explored, "sighted": sighted}
    if who.role == "gm":
        return {**result, "moving": row.moving, "sight": row.sight}
    return {**result, **_names(scene, hexcrawl.decode(explored, MAX_CELLS))}


def _names(scene, explored):
    """The names the GM shows to players, once their cells are explored."""
    squares, regions = hexcrawl.square(scene), []
    for row in HexRegion.objects.filter(scene=scene, square=squares, shown=True):
        cells = hexcrawl.decode(row.cells) & explored
        if cells:
            regions.append({"name": row.name, "color": row.color, "cells": hexcrawl.encode(cells)})
    places = []
    for row in HexPlace.objects.filter(scene=scene, square=squares).order_by("r", "q"):
        points = [point["name"] for point in row.points if point.get("shown") is True]
        name = row.name if row.shown else ""
        if (row.q, row.r) in explored and (name or points):
            places.append({"q": row.q, "r": row.r, "name": name, "points": points})
    return {"regions": regions, "places": places}


# --- exploring

def footprint(kind, size, x, y):
    """The cells under a token given by its top left corner, in cells from the origin."""
    if kind in hexgrid.HEX_TYPES:
        return hexgrid.footprint(kind, size, x, y)
    # A token that leans over the next square by less than this is not in it.
    slack = min(.05, size / 4)
    return {(q, r) for q in range(math.floor(x + slack), math.ceil(x + size - slack))
            for r in range(math.floor(y + slack), math.ceil(y + size - slack))}


def around(kind, cells, reach):
    """The cells within ``reach`` steps of others; on squares a diagonal is one step."""
    steps = range(-reach, reach + 1)
    near = [(q, r) for q in steps for r in steps if kind == "square" or abs(q + r) <= reach]
    return {(q + dq, r + dr) for q, r in cells for dq, dr in near}


def crossed(kind, size, points):
    """Every cell a token covers along its way, given the places of its top left corner."""
    length = sum(math.dist(a, b) for a, b in itertools.pairwise(points))
    found = set()
    if length > MAX_WALK:
        points = [points[0], points[-1]]
    for place in points:
        found |= footprint(kind, size, *place)
    if length <= MAX_WALK:
        for (ax, ay), (bx, by) in itertools.pairwise(points):
            steps = math.ceil(math.dist((ax, ay), (bx, by)) * 4)
            for step in range(1, steps):
                found |= footprint(kind, size, ax + (bx - ax) * step / steps, ay + (by - ay) * step / steps)
    return found


def _store(row, explored, sighted):
    explored, sighted = (hexcrawl.inside(row.scene, cells) for cells in (explored, sighted - explored))
    if len(explored) + len(sighted) > MAX_CELLS:
        raise MapError(f"Use at most {MAX_CELLS} cells.")
    held = {"explored": hexcrawl.encode(explored), "sighted": hexcrawl.encode(sighted)}
    if held == dict(zip(("explored", "sighted"), _runs(row), strict=True)):
        return False
    row.cells = {**row.cells, _grid(row.scene): held}
    row.save()
    return True


def follow(scene, walks):
    """Record where the players' characters went: (token, places of its top left corner)."""
    from gravewright.tokens.services import presentation
    from gravewright.tokens.visibility import player_character
    if not enabled(scene):
        return False
    row = _record(scene)
    if not row.moving:
        return False
    from .travel import party
    kind, reached, leader = hexcrawl.grid(scene)[0], set(), party(scene)
    for token, points in walks:
        # Only the campaign of the reader matters here, and a scene names it as well.
        if token.level_id == getattr(scene, '_level_id', None) and not token.hidden and (token.pk == leader or player_character(token.actor, scene)):
            reached |= crossed(kind, presentation(token)["token"]["size"], points)
    if not reached:
        return False
    explored, sighted = (hexcrawl.decode(runs, MAX_CELLS) for runs in _runs(row))
    return _store(row, explored | reached, sighted | around(kind, reached, row.sight))


def _party(scene):
    """The players' characters where they stand."""
    return [(token, [(token.grid_x, token.grid_y)])
            for token in scene.tokens.filter(hidden=False, level_id=getattr(scene, '_level_id', None)).select_related("actor").prefetch_related("actor__assets")]


# --- the GM's commands (hexcrawl.apply)

def configure(scene, who, hexes, p):
    row = _record(scene)
    if "moving" in p:
        if type(p["moving"]) is not bool:
            raise MapError("Invalid exploration.")
        row.moving = p["moving"]
    if "sight" in p:
        if type(p["sight"]) is not int or not 0 <= p["sight"] <= MAX_SIGHT:
            raise MapError("Invalid sight range.")
        row.sight = p["sight"]
    row.save()
    if "enabled" in p:
        if type(p["enabled"]) is not bool:
            raise MapError("Invalid exploration.")
        scene.settings = {**scene.settings, "exploration": p["enabled"]}
        scene.save(update_fields=["settings"])
        if p["enabled"]:
            # The party would otherwise not see the cells it already stands on.
            follow(scene, _party(scene))


def mark(scene, who, hexes, p):
    """Set cells, or the whole map, to one of the three states by hand."""
    state = p.get("state")
    if state not in STATES:
        raise MapError("Invalid exploration.")
    row = _record(scene)
    if p.get("all") is True:
        cells = everything(scene) if state != "unknown" else set()
        explored = sighted = set()
    else:
        cells = hexcrawl.decode(p.get("cells"), MAX_CELLS)
        explored, sighted = (hexcrawl.decode(runs, MAX_CELLS) - cells for runs in _runs(row))
    if state == "explored":
        explored = explored | cells
    elif state == "sighted":
        sighted = sighted | cells
    _store(row, explored, sighted)


OPERATIONS = {"exploration": configure, "explore": mark}


def everything(scene):
    """Every cell that touches the map."""
    kind, (left, top, right, bottom) = hexcrawl.grid(scene)
    if kind == "square":
        across, down = range(math.floor(left), math.ceil(right)), range(math.floor(top), math.ceil(bottom))
        if len(across) * len(down) > MAX_CELLS:
            raise MapError(f"Use at most {MAX_CELLS} cells.")
        return {(q, r) for q in across for r in down}
    if (right - left) * (bottom - top) > MAX_CELLS:
        raise MapError(f"Use at most {MAX_CELLS} cells.")
    # Lines of hexagons, along which the other coordinate shifts by half a step.
    flat = kind == "hex-horizontal"
    near, far, low, high = (left, right, top, bottom) if flat else (top, bottom, left, right)
    cells = set()
    for line in range(math.floor(near / hexgrid.ROW) - 2, math.ceil(far / hexgrid.ROW) + 2):
        for step in range(math.floor(low - line / 2) - 2, math.ceil(high - line / 2) + 2):
            cells.add((line, step) if flat else (step, line))
    return hexcrawl.inside(scene, cells)


def validate(fields):
    """Refuse a record of an archive that this module could not have written."""
    cells = fields["cells"]
    if (type(fields["moving"]) is not bool or type(fields["sight"]) is not int
            or not 0 <= fields["sight"] <= MAX_SIGHT or not isinstance(cells, dict) or not cells.keys() <= {"hex", "square"}):
        raise MapError("Invalid exploration.")
    for held in cells.values():
        if not isinstance(held, dict) or not held.keys() <= {"explored", "sighted"}:
            raise MapError("Invalid exploration.")
        for runs in held.values():
            hexcrawl.decode(runs, MAX_CELLS)
