"""Open maps: forests (simplex noise + Poisson disk) and world maps (fractal noise + Voronoi + erosion)."""

import math

from ..fields import Field
from ..capacity import grid
from ..geometry import _reduce, area, chaikin, organic
from ..hexes import OVERLAP, HexMap
from ..graphs import assign_roles, connect, poisson_disk, voronoi
from ..layout import LAYOUT_ATTEMPTS, Layout, Search, components, rect_room
from ..noise import Simplex
from ..props import facing, place, prop, scatter
from ..recipe import DungeonError
from ..shore import natural_outlines
from ..themes import theme

PATH_ZONE, GROUND_ZONE = 50_001, 50_000
MAX_THICKETS = 30
WORLD_EPSILON = 1.0  # coasts and biome edges are simplified into organic shapes
BIOMES = {  # zone: (label, paint)
    60_001: ("beach", "#c9b27c"), 60_002: ("plains", "#7f9a52"), 60_003: ("woods", "#3f6b3a"),
    60_004: ("desert", "#d2b66d"), 60_005: ("swamp", "#4d6145"), 60_006: ("hills", "#8a8457"),
    60_007: ("mountains", "#7b746c"), 60_008: ("snow", "#e6ecef"),
}


def forest(recipe, streams):
    """Simplex noise + Poisson disk: clearings joined by trails through woods, thickets, hills and streams.

    Noise gives the land its relief (high ground with slopes along its edge), the
    woods their density and the thickets their shape; streams follow the valleys.
    Clearings are Poisson-spaced blobs joined by trails (minimum spanning tree plus
    loops, routed by A* around thickets and water). Trees, bushes and rocks use
    spaced samples distributed across the whole map. Terrain patches follow
    field contours over a continuous ground surface.
    """
    columns, rows, count = recipe["columns"], recipe["rows"], recipe["rooms"]
    look = theme(recipe)
    rng, scenery = streams["rooms"], streams["lighting"]
    woods, relief = Simplex(streams["corridors"]), Simplex(streams["graph"])
    for attempt in range(LAYOUT_ATTEMPTS if recipe.get("_reserved") else 0, LAYOUT_ATTEMPTS + 1):
        spacing = max(6, math.sqrt(columns * rows / count) * .8 * .97 ** attempt)
        centers = ([(x + w / 2 - 4, y + h / 2 - 4) for x, y, w, h in
                    grid(columns, rows, size=7, gap=1, border=1)] if attempt == LAYOUT_ATTEMPTS
                   else poisson_disk(columns - 8, rows - 8, spacing, rng))
        if len(centers) < count:
            continue
        rng.shuffle(centers)
        layout = Layout(columns, rows, "forest")
        layout.walls, layout.zone_walls = False, False
        for key in range(columns * rows):
            layout.floor[key], layout.zone[key] = 1, GROUND_ZONE
        clearings, glade = [], Field(columns, rows)
        for number, (px, py) in enumerate(sorted(centers[:count]), 1):
            cx, cy = px + 4, py + 4
            radius = 2.2 + rng.random() * 1.6
            glade.disc(cx, cy, radius, woods, rng.random() * 50, wobble=.28)
            anchor = (int(cx), int(cy))
            clearings.append(rect_room(math.floor(cx - radius), math.floor(cy - radius), math.ceil(radius * 2),
                                       math.ceil(radius * 2), anchor=anchor, cx=anchor[0] + .5, cy=anchor[1] + .5))
        glade.seal()
        height = [relief.fractal(i / 14, j / 14, 3) for j in range(rows + 1) for i in range(columns + 1)]
        water = _streams(layout, height, rng, look, [room["anchor"] for room in clearings])
        tree, loops, missing = connect(clearings, recipe["loops"], streams["graph"])
        trail = Field(columns, rows)
        search = Search()
        thick = Field(columns, rows)
        thick.values = [woods.fractal(index % (columns + 1) / 9, index // (columns + 1) / 9, 3) - look["thickets"]
                        for index in range(len(thick.values))]
        ok = True
        for loop_edge, (a, b) in [(False, edge) for edge in tree] + [(True, edge) for edge in loops]:
            path = search.route(layout, clearings[a]["anchor"], clearings[b]["anchor"], lambda x, y: True,
                                lambda x, y: 1 + (3 if thick.center(x, y) > 0 else 0) + (4 if water.center(x, y) > 0 else 0)
                                + woods.noise(x / 4, y / 4), diagonal=True)
            if not path:
                ok = False
                break
            # Smooth the route's bends over meaningful distances. Cutting
            # corners on every one-cell step only rounds a tiny right angle.
            points = chaikin(_reduce([(x + .5, y + .5) for x, y in path], .7), 3, False)
            trail.stroke(points, [.62] * len(points))
            layout.connections.append({"a": a, "b": b, "loop": loop_edge, "sockets": [], "path": path})
        if not ok:
            continue
        trail.seal()
        for number, room in enumerate(clearings, 1):
            for y in range(room["y"], room["y"] + room["height"]):
                for x in range(room["x"], room["x"] + room["width"]):
                    if glade.inside(x, y):
                        layout.room_of[layout.index(x, y)] = number
        # Thickets keep clear of clearings, trails and water.
        for index, value in enumerate(thick.values):
            if glade.values[index] > -.6 or trail.values[index] > -.7 or water.values[index] > -.5:
                thick.values[index] = min(value, -.3)
        thick.seal(1)
        high = Field(columns, rows)
        high.values = [value - .22 for value in height]
        high.seal()
        layout.rooms = clearings
        layout.skip_zones = {GROUND_ZONE}
        detail = recipe.get("detail", 1)
        coarse = .06 + (1 - detail) * .3
        extras = [{"box": (0, 0, columns, rows), "paint": look["ground"], "label": "forest", "order": "under",
                   "slot": "ground"},
                  {"polygons": rounded(high.loops(4 + (1 - detail) * 20), epsilon=coarse) if detail >= .35 else [],
                   "paint": look["high"], "label": "high", "order": "over", "slot": "hills"},
                  {"polygons": rounded(water.loops()), "paint": look["liquid"], "label": look["liquidLabel"],
                   "order": "over", "slot": "water", "opacity": look["liquidOpacity"]},
                  {"polygons": rounded(glade.loops(), 3, .035), "paint": look["clearing"], "label": "clearing", "order": "over",
                   "slot": "clearing"},
                  {"polygons": rounded(trail.loops(), epsilon=coarse), "paint": look["path"], "label": "path",
                   "order": "over", "slot": "path", "blocks": 8},
                  {"polygons": rounded(largest(thick.loops(6), round(MAX_THICKETS * max(.3, detail))),
                                       epsilon=coarse),
                   "paint": look["thicket"], "label": "thicket", "order": "over", "slot": "thicket", "walls": True,
                   "blocks": 8}]
        layout.extra_floors = [extra for extra in extras if "box" in extra or extra["polygons"]]
        if detail >= .35:
            _slopes(layout, high, water, scenery)
        _woods(layout, scenery, woods, look, glade, trail, water, thick, detail)
        assign_roles(clearings, tree + loops, streams["graph"])
        if missing:
            layout.warnings.append({"template": "Only {count} of the requested loops fit.",
                                    "params": {"count": recipe["loops"] - missing}})
        return layout
    raise DungeonError("{rooms} rooms do not fit in a {columns} × {rows} map. Use fewer rooms or a larger map.",
                       rooms=count, columns=columns, rows=rows)


def largest(loops, count):
    """The ``count`` largest outer outlines and the holes that lie inside them."""
    outers = sorted((loop for loop in loops if area(loop) > 0), key=lambda loop: -area(loop))[:count]
    boxes = [(min(x for x, _ in loop), min(y for _, y in loop), max(x for x, _ in loop), max(y for _, y in loop))
             for loop in outers]
    holes = [loop for loop in loops if area(loop) < 0
             and any(box[0] <= loop[0][0] <= box[2] and box[1] <= loop[0][1] <= box[3] for box in boxes)]
    return outers + holes


def rounded(loops, iterations=2, epsilon=.16):
    """Field contours rounded by Chaikin cutting and simplified, so they stay smooth and light."""
    return [organic(loop, iterations, epsilon) for loop in loops]


def _streams(layout, height, rng, look, avoid):
    """Streams that follow the valleys from one map edge to the opposite one."""
    columns, rows = layout.columns, layout.rows
    water = Field(columns, rows)
    if min(columns, rows) < 24:
        return water
    search = Search()
    width = columns + 1
    for number in range(look.get("rivers", 1)):
        across = rng.chance(.5)
        if across:
            start, goal = (0, rng.between(rows // 5, rows - rows // 5)), (columns - 1, rng.between(rows // 5, rows - rows // 5))
        else:
            start, goal = (rng.between(columns // 5, columns - columns // 5), 0), (rng.between(columns // 5, columns - columns // 5), rows - 1)
        path = search.route(layout, start, goal, lambda x, y: True,
                            lambda x, y: 1 + 6 * (height[y * width + x] + 1) / 2
                            + (25 if any(abs(x - ax) <= 3 and abs(y - ay) <= 3 for ax, ay in avoid) else 0))
        if not path:
            continue
        points = chaikin([(x + .5, y + .5) for x, y in path], 3, False)
        phase = rng.random() * 30
        water.stroke(points, [.7 + .5 * (math.sin(index / 7 + phase) * .5 + .5) for index in range(len(points))])
    return water


def _slopes(layout, high, water, rng):
    """Slope objects along the edge of the high ground, their low side facing downhill."""
    last = None
    for loop in high.loops(4):
        travelled = 0.0
        for index, (ax, ay) in enumerate(loop):
            bx, by = loop[(index + 1) % len(loop)]
            length = math.hypot(bx - ax, by - ay)
            travelled += length
            if travelled < 4.0 or length < .05:
                continue
            travelled = 0.0
            mx, my = (ax + bx) / 2, (ay + by) / 2
            if not (1 <= mx < layout.columns - 1 and 1 <= my < layout.rows - 1) or water.center(int(mx), int(my)) > -.2:
                continue
            # Inside (high ground) lies on the right of the outline; downhill is on its left.
            dx, dy = (by - ay) / length, -(bx - ax) / length
            place(layout, prop("slope", mx, my, 2.4, rotation=facing(dx, dy)))
            last = (mx, my)
    return last


def _forest_points(layout, rng, spacing, accept, limit):
    """Sample every part of the forest before limiting optional scenery.

    Starting a growing point cloud and taking its first points concentrates
    capped objects near its seed. Jittered strata cover the whole map, while
    round-robin regions retain that coverage when a detail budget trims it.
    """
    if limit <= 0:
        return []
    columns, rows = layout.columns, layout.rows
    step = max(spacing, math.sqrt(columns * rows / max(64, limit * 6)))
    across, down = math.ceil(columns / step), math.ceil(rows / step)
    regions = [[] for _ in range(16)]
    for gy in range(down):
        for gx in range(across):
            for _ in range(8):
                px = (gx + rng.random()) * columns / across
                py = (gy + rng.random()) * rows / down
                if (int(px), int(py)) not in layout.prop_cells and accept(px, py):
                    regions[min(3, int(py * 4 / rows)) * 4 + min(3, int(px * 4 / columns))].append((px, py))
                    break
    for region in regions:
        rng.shuffle(region)
    rng.shuffle(regions)
    chosen, buckets = [], {}
    while any(regions) and len(chosen) < limit:
        for region in regions:
            while region and len(chosen) < limit:
                px, py = region.pop()
                gx, gy = int(px / spacing), int(py / spacing)
                if any((px - x) ** 2 + (py - y) ** 2 < spacing ** 2
                       for ny in range(gy - 1, gy + 2) for nx in range(gx - 1, gx + 2)
                       for x, y in buckets.get((nx, ny), ())):
                    continue
                chosen.append((px, py))
                buckets.setdefault((gx, gy), []).append((px, py))
                break
    return chosen


def _woods(layout, rng, noise, look, glade, trail, water, thick, detail=1):
    """Trees where the woods are dense; bushes, flowers and stumps by the trails and clearings; fallen logs,
    mushrooms and rocks in the woods; reeds on the banks."""
    columns, rows = layout.columns, layout.rows
    inside = lambda x, y: 1 <= x < columns - 1 and 1 <= y < rows - 1  # noqa: E731
    open_ground = lambda x, y: (glade.center(x, y) < -.3 and trail.center(x, y) < -.4  # noqa: E731
                                and water.center(x, y) < -.3)

    def woods(px, py):
        x, y = int(px), int(py)
        return inside(x, y) and open_ground(x, y) and noise.noise(px / 7, py / 7) > -.35

    def canopy(px, py, reach=1.1):
        if not woods(px, py):
            return False
        # The entire crown, not just its trunk, must leave clearings and paths
        # open. Trees can grow inside thickets as well as on open forest ground.
        if min(px, py, columns - px, rows - py) < reach:
            return False
        return all(field.at(x + dx, y + dy) < 0
                   for y in range(int(py - reach), min(rows, math.ceil(py + reach)))
                   for x in range(int(px - reach), min(columns, math.ceil(px + reach)))
                   for field in (glade, trail, water) for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)))

    def edges(px, py):
        x, y = int(px), int(py)
        return inside(x, y) and open_ground(x, y) and (trail.center(x, y) > -1.2 or thick.center(x, y) > -.25)

    def meadow(px, py):
        x, y = int(px), int(py)
        return inside(x, y) and (glade.center(x, y) > -.1 or trail.center(x, y) > -1.3) and trail.center(x, y) < -.3 \
            and water.center(x, y) < -.3

    def bank(px, py):
        x, y = int(px), int(py)
        return inside(x, y) and -.6 < water.center(x, y) < .05 and trail.center(x, y) < -.3

    area = columns * rows
    trees = look["trees"]
    for slot, accept, spacing, amount, low, high in (
            ("tree", canopy, 2.3, min(240, area / 12) * trees, 1.5, 2.9),
            ("log", woods, 5.0, min(14, area / 180) * trees, 2.0, 3.2),
            ("stump", edges, 4.0, min(14, area / 200), .6, .9),
            ("mushroom", woods, 3.0, min(20, area / 150), .4, .7),
            ("bush", edges, 2.0, 40, .8, 1.3),
            ("flower", meadow, 1.6, min(50, area / 50), .5, .8),
            ("reed", bank, 1.5, min(40, area / 60), .6, 1.0),
            ("rock", woods, 5.0, 14, .7, 1.5)):
        for px, py in _forest_points(layout, rng, spacing, accept, round(amount * detail)):
            size = low + rng.random() * (high - low)
            rotation = rng.random() * 360
            if slot == "tree":
                angle = math.radians(rotation)
                reach = (abs(math.cos(angle)) + abs(math.sin(angle))) / 2
                while size > low and not canopy(px, py, size * reach):
                    size = max(low, size * .85)
            place(layout, prop(slot, px, py, size, rotation=rotation,
                               block=size * .38 if slot == "rock" else None))


def _biomes(recipe, streams, layout):
    """Give every cell of a world its land or water and its biome."""
    columns, rows, count = recipe["columns"], recipe["rows"], recipe["rooms"]
    look = theme(recipe)
    relief, moisture = Simplex(streams["rooms"]), Simplex(streams["corridors"])
    rng = streams["graph"]
    scale = 2.6 * look.get("roughness", 1) / min(columns, rows)
    height = []
    for y in range(rows):
        for x in range(columns):
            nx, ny = (x + .5) / columns * 2 - 1, (y + .5) / rows * 2 - 1
            falloff = 1 - min(1, (nx * nx + ny * ny) * .9)
            height.append(relief.fractal(x * scale, y * scale, 5) * .55 + falloff * look["falloff"])
    _erode(height, columns, rows, rng)
    layout.elevation = height
    ordered = sorted(height)
    requested_water = 0 if "water" in recipe["omit"] else recipe.get("waterPercent")
    water_count = round(len(ordered) * requested_water / 100) if requested_water is not None else None
    sea = (ordered[min(len(ordered) - 1, water_count)] if water_count else ordered[0] - 1e-6) if water_count is not None else ordered[int(len(ordered) * look["seaLevel"])]
    peak = ordered[-1]
    land = [value > sea for value in height]
    if water_count is not None:
        submerged = set(sorted(range(len(height)), key=lambda key: (height[key], key))[:water_count])
        land = [key not in submerged for key in range(len(height))]
    for group in components(layout, lambda key: land[key]) if water_count is None else ():
        if len(group) < 6:
            for key in group:
                land[key] = False
    for key in range(columns * rows):
        if land[key]:
            layout.floor[key] = 1
    span = max(1e-6, peak - sea)
    for y in range(rows):
        for x in range(columns):
            key = layout.index(x, y)
            if not land[key]:
                continue
            level = (height[key] - sea) / span
            wet = moisture.fractal(x * scale * 1.2, y * scale * 1.2, 3) - look["dry"]
            # Warmth falls toward the map's top and bottom edges and with altitude.
            warmth = 1 - abs((y + .5) / rows * 2 - 1) - look["cold"] - level * .3
            zone = (60_008 if level > .86 - look["cold"] * .4 or warmth < .12 else 60_007 if level > .7
                    else 60_006 if level > .52 else 60_004 if wet < -.25 else 60_005 if wet > .45 and level < .3
                    else 60_003 if wet > .05 else 60_002)
            layout.zone[key] = zone
    _majority(layout, land, 2)
    _absorb_specks(layout, land, 6)
    if recipe.get("gridType"):
        layout.hexes = HexMap(recipe["gridType"], columns, rows)
        layout.hexes.read(land, layout.zone, height, lambda value: (value - sea) / span, requested_water)
        layout.hexes.smooth(1 + round((1 - recipe.get("detail", 1)) * 4))
        if requested_water is None:
            for path in _rivers(height, land, columns, rows, sea, rng, max(1, count // 3)):
                layout.hexes.flood(path)
        layout.hexes.write(layout, land)
    # Low land on the coast is beach.
    for key in range(columns * rows) if not layout.hexes else ():
        x, y = key % columns, key // columns
        if (land[key] and layout.zone[key] in (60_002, 60_003, 60_004, 60_005)
                and (height[key] - sea) / span < .2
                and any(not (0 <= nx < columns and 0 <= ny < rows) or not land[ny * columns + nx]
                        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)))):
            layout.zone[key] = 60_001
    return height, land, sea, requested_water


def terrain(recipe, streams):
    """The cells of each biome of a world, and of its water, as ``{label: {(q, r)}}``."""
    columns, rows = recipe["columns"], recipe["rows"]
    layout = Layout(columns, rows, "world")
    height, land, sea, requested_water = _biomes(recipe, streams, layout)
    if layout.hexes:
        zones = layout.hexes.zone
    else:
        zones = {(key % columns, key // columns): layout.zone[key] if land[key] else 0 for key in range(columns * rows)}
        if requested_water is None:
            for path in _rivers(height, land, columns, rows, sea, streams["graph"], max(1, recipe["rooms"] // 3)):
                zones.update(((key % columns, key // columns), 0) for key in path)
    result = {}
    for cell, zone in zones.items():
        result.setdefault(BIOMES[zone][0] if zone else "water", set()).add(cell)
    return result


def world(recipe, streams):
    """Fractal noise + Voronoi + erosion: continents, biomes by height, moisture and latitude, rivers and provinces.

    Variants move the sea level (archipelagos), the cold (frozen worlds) and the
    dryness (arid worlds). Coasts and biome edges are rounded so nothing follows
    the grid; capitals, peaks and forests can carry symbols from the library.
    On a hexagonal grid, land, biomes and provinces are made of whole hexagons.
    """
    columns, rows, count = recipe["columns"], recipe["rows"], recipe["rooms"]
    look = theme(recipe)
    rng = streams["graph"]
    layout = Layout(columns, rows, "world")
    layout.walls, layout.zone_walls, layout.verify = False, False, False
    height, land, sea, requested_water = _biomes(recipe, streams, layout)
    # A permanent base surface remains underneath every optional biome.
    layout.extra_floors.append({"box": (0, 0, columns, rows), "paint": look["sea"], "slot": "water", "order": "under"})
    base_land = [key for key in range(columns * rows) if land[key]]
    if layout.hexes:
        layout.extra_floors = [{"box": (0, 0, columns, rows), "paint": "#698453", "slot": "ground", "order": "under"}]
    elif base_land:
        layout.extra_floors.append({"cells": base_land, "paint": "#698453", "slot": "ground", "order": "under"})
    if not base_land:
        layout.lights = []
        return layout
    # Provinces: Voronoi regions around Poisson-spaced capitals on land.
    land_cells = [key for key in range(columns * rows) if land[key]]
    if len(land_cells) < count * 4:
        count = max(1, len(land_cells) // 4)
        layout.warnings.append({"template": "Only {rooms} provinces fit on the remaining land.", "params": {"rooms": count}})
    spacing = math.sqrt(len(land_cells) / count) * .8
    seeds = poisson_disk(columns, rows, spacing, rng, lambda px, py: land[int(py) * columns + int(px)])
    while len(seeds) < count:
        key = land_cells[rng.below(len(land_cells))]
        seeds.append((key % columns + .5, key // columns + .5))
    rng.shuffle(seeds)
    seeds = sorted(seeds[:count])
    labels = voronoi(columns, rows, seeds)
    for key in land_cells:
        layout.room_of[key] = labels[key] + 1
    provinces = []
    for number, (sx, sy) in enumerate(seeds, 1):
        keys = [key for key in land_cells if labels[key] == number - 1]
        xs, ys = [key % columns for key in keys], [key // columns for key in keys]
        anchor = (int(sx), int(sy)) if land[int(sy) * columns + int(sx)] else (xs[0], ys[0])
        provinces.append({"x": min(xs), "y": min(ys), "width": max(xs) - min(xs) + 1, "height": max(ys) - min(ys) + 1,
                          "cx": anchor[0] + .5, "cy": anchor[1] + .5, "anchor": anchor})
    layout.rooms = provinces
    neighbours = set()
    for key in land_cells:
        x, y = key % columns, key // columns
        for nx, ny in ((x + 1, y), (x, y + 1)):
            if layout.inside(nx, ny) and land[layout.index(nx, ny)] and labels[layout.index(nx, ny)] != labels[key]:
                pair = tuple(sorted((labels[key], labels[layout.index(nx, ny)])))
                neighbours.add(pair)
    tree, loops, _ = connect(provinces, 0, rng, candidates=sorted(neighbours) or None)
    layout.connections = [{"a": a, "b": b, "loop": False, "sockets": [], "path": []} for a, b in tree]
    assign_roles(provinces, tree, rng)
    layout.borders = labels
    detail = recipe.get("detail", 1)
    rounding = (3, .06 + (1 - detail) * .3)
    # Shallow water rings the coasts; it lies on the sea, which is the map background.
    shallows = [key for key in range(columns * rows) if not land[key]
                and any(land[(key // columns + dy) * columns + key % columns + dx]
                        for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2)
                        if 0 <= key % columns + dx < columns and 0 <= key // columns + dy < rows)]
    if shallows and detail and requested_water is None and not layout.hexes:
        layout.extra_floors.append({"cells": shallows, "paint": _lighter(look["sea"]), "label": "shallows",
                                    "order": "under", "organic": rounding, "opacity": .8, "blocks": 8, "slot": "water"})
    # Each biome reaches one cell into its land neighbours, so rounded edges overlap instead of
    # leaving the sea visible between them. Islands scatter every layer, so world layers split
    # into tight blocks to bound the painted area.
    # With the least detail, beaches and swamps join the plains and woods and biomes stop overlapping.
    merged = {60_001: 60_002, 60_005: 60_003} if not detail else {}
    for zone, (label, paint) in BIOMES.items():
        if zone in merged:
            continue
        if layout.hexes:
            tiles = [cell for cell in layout.hexes.cells if merged.get(layout.hexes.zone[cell], layout.hexes.zone[cell]) == zone]
            if tiles:
                layout.extra_floors.append({"polygons": layout.hexes.outlines(tiles, OVERLAP), "paint": paint, "label": label,
                                            "order": "under", "slot": label, "blocks": 8})
            continue
        members = {key for key in land_cells if merged.get(layout.zone[key], layout.zone[key]) == zone}
        if not members:
            continue
        grown = set(members)
        for key in members if detail > .15 else ():
            x, y = key % columns, key // columns
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < columns and 0 <= ny < rows and land[ny * columns + nx]:
                    grown.add(ny * columns + nx)
        layout.extra_floors.append({"polygons": natural_outlines(layout, grown, epsilon=rounding[1]),
                                    "paint": paint, "label": label, "order": "under", "slot": label, "blocks": 8})
    rivers = Field(columns, rows)
    for path in _rivers(height, land, columns, rows, sea, rng, max(1, count // 3)) if requested_water is None and not layout.hexes else ():
        points = chaikin([(key % columns + .5, key // columns + .5) for key in path], 3, False)
        rivers.stroke(points, [.35 + .45 * index / max(1, len(points) - 1) for index in range(len(points))])
    loops = rivers.loops(.5)
    if loops:
        layout.extra_floors.append({"polygons": rounded(loops, 1, .1), "paint": look.get("river", "#3a6ea5"),
                                    "label": "river", "order": "over", "slot": "water"})
    layout.skip_zones = set(BIOMES)
    layout.lights = []
    _symbols(layout, rng, provinces, detail)
    if layout.hexes:
        layout.hexes.center_symbols(layout)
    return layout


def _lighter(color, share=.2):
    red, green, blue = (int(color[index:index + 2], 16) for index in (1, 3, 5))
    return "#" + "".join(f"{round(value + (255 - value) * share):02x}" for value in (red, green, blue))


def _symbols(layout, rng, provinces, detail):
    """Capitals on every province, towns across the lowlands, peaks on the mountains, groves in the woods and
    ships off the coasts."""
    for number, province in enumerate(provinces, 1):
        x, y = province["anchor"]
        place(layout, prop("settlement", x + .5, y + .5, 1.6, room=number))
    zone_at = lambda *zones: lambda px, py: layout.zone[layout.index(int(px), int(py))] in zones and \
        layout.floor[layout.index(int(px), int(py))]  # noqa: E731
    area = layout.columns * layout.rows
    capitals = [province["anchor"] for province in provinces]
    lowland = zone_at(60_002, 60_003, 60_006, 60_001)
    towns = lambda px, py: lowland(px, py) and all(abs(px - x) + abs(py - y) > 4 for x, y in capitals)  # noqa: E731
    for px, py in scatter(layout, rng, 4.0, towns, round(len(provinces) * 2 * detail)):
        place(layout, prop("town", px, py, 1.1))
    for px, py in scatter(layout, rng, 3.5, zone_at(60_007), round(min(60, area / 80) * detail)):
        place(layout, prop("peak", px, py, 2.2))
    for px, py in scatter(layout, rng, 2.8, zone_at(60_003), round(min(80, area / 60) * detail)):
        place(layout, prop("tree", px, py, 1.4, rotation=rng.random() * 360))
    # Ships sail the open sea, which is not walkable land, a few cells off the coast.
    columns = layout.columns

    def offshore(px, py):
        x, y = int(px), int(py)
        near = [layout.floor[(y + dy) * columns + x + dx] for dx in range(-3, 4) for dy in range(-3, 4)
                if layout.inside(x + dx, y + dy)]
        return not layout.floor[y * columns + x] and any(near) and not any(
            layout.inside(x + dx, y + dy) and layout.floor[(y + dy) * columns + x + dx]
            for dx in (-1, 0, 1) for dy in (-1, 0, 1))

    for px, py in poisson_disk(layout.columns, layout.rows, 6.0, rng, offshore)[:round(min(8, area / 600) * detail)]:
        layout.props.append(prop("ship", px, py, 1.8, rotation=rng.random() * 360))


def _erode(height, columns, rows, rng, droplets=None):
    """Hydraulic erosion: droplets carve valleys downhill and deposit at the end."""
    droplets = droplets or min(6000, columns * rows)
    for _ in range(droplets):
        x, y = rng.below(columns), rng.below(rows)
        sediment = 0.0
        for _ in range(24):
            key = y * columns + x
            best, target = height[key], None
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < columns and 0 <= ny < rows and height[ny * columns + nx] < best:
                    best, target = height[ny * columns + nx], (nx, ny)
            if target is None:
                height[key] += sediment
                break
            drop = min(.012, (height[key] - best) * .35)
            height[key] -= drop
            sediment += drop * .8
            x, y = target
        else:
            height[y * columns + x] += sediment


def _rivers(height, land, columns, rows, sea, rng, count):
    """Rivers flow by steepest descent from high springs to the sea."""
    springs = sorted((key for key in range(columns * rows) if land[key]), key=lambda key: (-height[key], key))[:max(20, count * 10)]
    rng.shuffle(springs)
    paths, used = [], []
    for start in springs:
        if len(used) >= count:
            break
        sx, sy = start % columns, start // columns
        if any(abs(sx - ux) + abs(sy - uy) < 6 for ux, uy in used):
            continue
        path, key = [], start
        for _ in range(columns + rows):
            path.append(key)
            if not land[key]:
                break
            x, y = key % columns, key // columns
            options = [ny * columns + nx for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                       if 0 <= nx < columns and 0 <= ny < rows and ny * columns + nx not in path]
            if not options:
                break
            key = min(options, key=lambda other: (height[other], other))
        if len(path) >= 5:
            used.append((sx, sy))
            paths.append(path)
    return paths


def _majority(layout, land, passes):
    """A majority filter removes single-cell biome speckles."""
    columns = layout.columns
    for _ in range(passes):
        changes = []
        for key in range(columns * layout.rows):
            if not land[key]:
                continue
            x, y = key % columns, key // columns
            counts = {}
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if (dx or dy) and layout.inside(x + dx, y + dy) and land[layout.index(x + dx, y + dy)]:
                        zone = layout.zone[layout.index(x + dx, y + dy)]
                        counts[zone] = counts.get(zone, 0) + 1
            if counts:
                zone, count = max(sorted(counts.items()), key=lambda item: item[1])
                if count >= 5 and zone != layout.zone[key]:
                    changes.append((key, zone))
        for key, zone in changes:
            layout.zone[key] = zone


def _absorb_specks(layout, land, limit):
    """Biome patches smaller than ``limit`` cells join the biome that surrounds them."""
    columns = layout.columns
    for zone in sorted(BIOMES):
        for group in components(layout, lambda key, zone=zone: land[key] and layout.zone[key] == zone):
            if len(group) >= limit:
                continue
            members, around = set(group), {}
            for key in group:
                x, y = key % columns, key // columns
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    other = ny * columns + nx
                    if layout.inside(nx, ny) and land[other] and other not in members:
                        around[layout.zone[other]] = around.get(layout.zone[other], 0) + 1
            if around:
                target = max(sorted(around.items()), key=lambda item: item[1])[0]
                for key in group:
                    layout.zone[key] = target
