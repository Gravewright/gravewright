"""World maps on a hexagonal grid: biomes, coasts and borders follow whole hexagons.

The generator works on its raster of square cells. Each hexagon then takes the
terrain found at its middle, and the raster takes back the terrain of the hexagon
under every cell, so symbols and provinces agree with what is drawn.
"""

import math

from .. import hexgrid
from .geometry import _reduce, area, chains, clip
from .layout import edge

NEIGHBORS = ((1, 0), (0, 1), (-1, 1), (-1, 0), (0, -1), (1, -1))
WATER, BEACH = 0, 60_001
LOWLANDS = (60_002, 60_003, 60_004, 60_005)
OVERLAP = .04       # biomes reach under their neighbors, so no line shows between them
BANK = .14          # width of the sand drawn around the water
MIN_BORDER = .1     # the builder's shortest wall
MAX_BORDERS = 400   # past this, borders cut across hexagons instead of following every side
CENTERED = ("settlement", "town", "peak", "tree")


def _key(point):
    return round(point[0], 6), round(point[1], 6)


class HexMap:
    """The hexagons of a map and the terrain zone of each one; zero is water."""

    def __init__(self, kind, columns, rows):
        self.kind, self.columns, self.rows = kind, columns, rows
        self.sample, self.size, self.zone = {}, {}, {}
        across = kind == "hex-horizontal"
        length, lines = (rows, columns) if across else (columns, rows)
        for line in range(-2, math.ceil(lines / hexgrid.ROW) + 2):
            for step in range(-line // 2 - 2, math.ceil(length - line / 2) + 2):
                cell = (line, step) if across else (step, line)
                visible = clip(hexgrid.corners(kind, *cell), 0, 0, columns, rows)
                if not visible:
                    continue
                x, y = hexgrid.center(kind, *cell)
                if not (0 <= x < columns and 0 <= y < rows):
                    x = sum(point[0] for point in visible) / len(visible)
                    y = sum(point[1] for point in visible) / len(visible)
                self.sample[cell] = min(columns - 1, int(x)), min(rows - 1, int(y))
                self.size[cell] = abs(area(visible))
        self.cells = sorted(self.sample, key=lambda cell: (self.sample[cell][1], self.sample[cell][0], cell))

    def around(self, cell):
        for dq, dr in NEIGHBORS:
            other = cell[0] + dq, cell[1] + dr
            if other in self.sample:
                yield other

    def index(self, cell):
        x, y = self.sample[cell]
        return y * self.columns + x

    def at(self, x, y):
        return hexgrid.at(self.kind, x, y)

    def read(self, land, zones, height, level, water=None):
        """Take the terrain at the middle of every hexagon; ``water`` is an exact share of the map."""
        self.zone = {cell: zones[self.index(cell)] if land[self.index(cell)] else WATER for cell in self.cells}
        if water is not None:
            target, flooded, total = sum(self.size.values()) * water / 100, set(), 0.0
            for cell in sorted(self.cells, key=lambda cell: (height[self.index(cell)], cell)):
                if total + self.size[cell] / 2 > target:
                    break
                flooded.add(cell)
                total += self.size[cell]
            for cell in self.cells:
                if cell in flooded:
                    self.zone[cell] = WATER
                elif self.zone[cell] == WATER:
                    self.zone[cell] = 60_002
        for cell in self.cells:
            if (self.zone[cell] in LOWLANDS and level(height[self.index(cell)]) < .2
                    and any(self.zone[other] == WATER for other in self.around(cell))):
                self.zone[cell] = BEACH

    def smooth(self, passes):
        """Join single hexagons to the land around them."""
        for _ in range(passes):
            changes = {}
            for cell in self.cells:
                if self.zone[cell] == WATER:
                    continue
                counts = {}
                for other in self.around(cell):
                    if self.zone[other] != WATER:
                        counts[self.zone[other]] = counts.get(self.zone[other], 0) + 1
                if counts:
                    zone, count = max(sorted(counts.items()), key=lambda item: item[1])
                    if count >= 4 and zone != self.zone[cell]:
                        changes[cell] = zone
            self.zone.update(changes)

    def flood(self, path):
        """A river takes every hexagon it crosses."""
        for key in path:
            cell = self.at(key % self.columns + .5, key // self.columns + .5)
            if cell in self.zone:
                self.zone[cell] = WATER

    def write(self, layout, land):
        """Give every square cell of the raster the terrain of the hexagon under its middle."""
        for key in range(self.columns * self.rows):
            zone = self.zone.get(self.at(key % self.columns + .5, key // self.columns + .5), WATER)
            land[key] = zone != WATER
            layout.floor[key], layout.zone[key] = int(zone != WATER), zone

    def outlines(self, cells, grow=0):
        """Boundaries of a set of hexagons: outer ones clockwise, holes the other way."""
        sides = set()
        for cell in cells:
            points = [_key(point) for point in hexgrid.corners(self.kind, *cell)]
            if self.kind == "hex-horizontal":
                points.reverse()
            sides.update(zip(points, points[1:] + points[:1]))
        # A side found both ways lies between two hexagons of the set.
        following = dict(side for side in sides if side[::-1] not in sides)
        loops = []
        while following:
            first = min(following)
            loop, point = [], first
            while point in following:
                loop.append(point)
                point = following.pop(point)
            loops.append(_grown(loop, grow) if grow else loop)
        return loops

    def borders(self, labels):
        """Lines between hexagons of two provinces, as ``{pair: [(start, end), ...]}``."""
        sides = {}
        for cell in self.cells:
            if self.zone[cell] == WATER:
                continue
            own = labels[self.index(cell)]
            for other in self.around(cell):
                if other < cell or self.zone[other] == WATER or labels[self.index(other)] == own:
                    continue
                shared = sorted({_key(point) for point in hexgrid.corners(self.kind, *cell)}
                                & {_key(point) for point in hexgrid.corners(self.kind, *other)})
                if len(shared) == 2:
                    sides.setdefault(tuple(sorted((own, labels[self.index(other)]))), set()).add(edge(*shared[0], *shared[1]))
        exact = sum(len(edges) for edges in sides.values()) <= MAX_BORDERS
        result = {}
        for pair, edges in sorted(sides.items()):
            lines = [line if exact else _reduce(line, .3) for line in chains(edges)]
            result[pair] = [part for line in lines for part in
                            (self._inside(start, end) for start, end in zip(line, line[1:])) if part]
        return result

    def _inside(self, start, end):
        """The part of a line inside the map, or nothing when it is too short to draw."""
        low, high = 0.0, 1.0
        for origin, step, limit in ((start[0], end[0] - start[0], self.columns), (start[1], end[1] - start[1], self.rows)):
            if abs(step) < 1e-9:
                if not 0 <= origin <= limit:
                    return None
                continue
            near, far = sorted((-origin / step, (limit - origin) / step))
            low, high = max(low, near), min(high, far)
        points = [tuple(round(a + (b - a) * share, 4) for a, b in zip(start, end)) for share in (low, high)]
        return points if low < high and math.dist(*points) >= MIN_BORDER else None

    def center_symbols(self, layout):
        """Put cities, peaks and forests in the middle of their hexagon, one in each."""
        taken, kept = set(), []
        for item in layout.props:
            if item["slot"] in CENTERED:
                cell = self.at(item["x"], item["y"])
                x, y = hexgrid.center(self.kind, *cell)
                if (cell in taken or not self.zone.get(cell) or not (0 <= x < self.columns and 0 <= y < self.rows)
                        or item["slot"] != "settlement"
                        and self.zone[cell] != layout.zone[layout.index(int(item["x"]), int(item["y"]))]):
                    continue
                taken.add(cell)
                item = {**item, "x": round(x, 4), "y": round(y, 4)}
            kept.append(item)
        layout.props = kept


def _grown(loop, distance):
    """Move every side outward; a hole becomes smaller."""
    def normal(a, b):
        length = math.dist(a, b)
        return (b[1] - a[1]) / length, (a[0] - b[0]) / length

    result = []
    for index, point in enumerate(loop):
        before, after = normal(loop[index - 1], point), normal(point, loop[(index + 1) % len(loop)])
        scale = distance / (1 + before[0] * after[0] + before[1] * after[1])
        result.append((point[0] + (before[0] + after[0]) * scale, point[1] + (before[1] + after[1]) * scale))
    return result


def surfaces(layout, recipe, look):
    """Paint the water of a hexagonal world; returns the share of the map it covers."""
    from .shore import tint
    tiles = layout.hexes
    wet = {cell for cell in tiles.cells if tiles.zone[cell] == WATER}
    if not wet:
        return 0.0
    if recipe["waterBanks"]:
        layout.extra_floors.append({"polygons": tiles.outlines(wet, BANK), "paint": "#b6a175", "path": "water/bank",
                                    "label": "bank", "order": "over", "feature": "water", "blocks": 8})
    layout.extra_floors.append({"polygons": tiles.outlines(wet), "paint": look["sea"], "path": "water/hexes",
                                "label": "water", "order": "over", "slot": "water", "blocks": 8})
    if recipe["waterDepth"]:
        deep = {cell for cell in wet if all(other in wet for other in tiles.around(cell))}
        if deep:
            layout.extra_floors.append({"polygons": tiles.outlines(deep), "paint": tint(look["sea"], -.32),
                                        "path": "water/deep", "label": "deepWater", "order": "over", "opacity": .45,
                                        "feature": "water", "blocks": 8})
    return round(100 * sum(tiles.size[cell] for cell in wet) / sum(tiles.size.values()), 2)
