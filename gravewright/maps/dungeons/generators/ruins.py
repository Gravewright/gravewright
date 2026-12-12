"""Ruins: Wave Function Collapse lays out walled modules; noise breaks walls and spreads rubble."""

import itertools
import math

from ..layout import LAYOUT_ATTEMPTS, Layout, edge
from ..noise import Simplex
from ..props import place, prop, scatter
from ..recipe import DungeonError
from ..themes import theme

MODULE = 4
VOID, WALL, OPEN = 0, 1, 2
RUIN_ZONES = 30_000
GROUND = 29_999
# Tiles list their top, right, bottom and left side; a built module never opens onto the void.
TILES = [(VOID,) * 4] + list(itertools.product((WALL, OPEN), repeat=4))


def compatible(first, second):
    return first == second or {first, second} == {VOID, WALL}


def weight(tile, border):
    if tile == (VOID,) * 4:
        # Open ground between the ruined buildings: about as likely as all built modules together.
        return 30.0 if border else 14.0
    # Two or three walls per module make distinct rooms; fully open modules are rare.
    return (.25, 1.1, 2.6, 1.8, .2)[sum(side == WALL for side in tile)]


def collapse(width, height, rng):
    """Classic WFC with minimum-entropy selection and arc-consistency propagation."""
    domains = [set(range(len(TILES))) for _ in range(width * height)]
    sides = ((0, -1, 0, 2), (1, 0, 1, 3), (0, 1, 2, 0), (-1, 0, 3, 1))  # dx, dy, my side, their side

    def propagate(start):
        stack = [start]
        while stack:
            cell = stack.pop()
            x, y = cell % width, cell // width
            for dx, dy, mine, theirs in sides:
                nx, ny = x + dx, y + dy
                if not (0 <= nx < width and 0 <= ny < height):
                    continue
                other = ny * width + nx
                allowed = {TILES[tile][mine] for tile in domains[cell]}
                kept = {tile for tile in domains[other] if any(compatible(TILES[tile][theirs], side) for side in allowed)}
                if not kept:
                    return False
                if kept != domains[other]:
                    domains[other] = kept
                    stack.append(other)
        return True

    # Modules on the map edge cannot open outwards.
    for cell in range(width * height):
        x, y = cell % width, cell // width
        borders = ((y == 0, 0), (x == width - 1, 1), (y == height - 1, 2), (x == 0, 3))
        domains[cell] = {tile for tile in domains[cell] if all(not border or TILES[tile][side] != OPEN for border, side in borders)}
    for cell in range(width * height):
        if not propagate(cell):
            return None
    while True:
        open_cells = [cell for cell in range(width * height) if len(domains[cell]) > 1]
        if not open_cells:
            return [next(iter(domain)) for domain in domains]
        least = min(len(domains[cell]) for cell in open_cells)
        candidates = [cell for cell in open_cells if len(domains[cell]) == least]
        cell = candidates[rng.below(len(candidates))]
        x, y = cell % width, cell // width
        border = x in (0, width - 1) or y in (0, height - 1)
        options = sorted(domains[cell])
        total = sum(weight(TILES[tile], border) for tile in options)
        pick, roll = options[-1], rng.random() * total
        for tile in options:
            roll -= weight(TILES[tile], border)
            if roll <= 0:
                pick = tile
                break
        domains[cell] = {pick}
        if not propagate(cell):
            return None


def passable_groups(layout):
    """Cells reachable from each other through same-module neighbours or openings."""
    columns = layout.columns
    seen, groups = {}, []
    for start in range(columns * layout.rows):
        if not layout.floor[start] or start in seen:
            continue
        seen[start] = len(groups)
        stack, group = [start], [start]
        while stack:
            key = stack.pop()
            x, y = key % columns, key // columns
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if not layout.is_floor(nx, ny):
                    continue
                other = layout.index(nx, ny)
                if other in seen:
                    continue
                border = edge(max(x, nx), y, max(x, nx), y + 1) if dx else edge(x, max(y, ny), x + 1, max(y, ny))
                if layout.zone[key] == layout.zone[other] or border in layout.open_edges:
                    seen[other] = len(groups)
                    stack.append(other); group.append(other)
        groups.append(group)
    return groups, seen


def ruins(recipe, streams):
    """Ruined buildings in open ground.

    Wave Function Collapse lays out walled modules whose open sides join them into
    rooms; the rest of the map is open ground. Noise decay breaks walls into
    breaches and lets parts of the floors collapse into the ground; rubble, broken
    columns, rocks and plants finish the scene. Every room stays reachable.
    """
    columns, rows, count = recipe["columns"], recipe["rows"], recipe["rooms"]
    look = theme(recipe)
    # Larger maps use larger modules, so the wall count stays near the same.
    module = max(MODULE, round(math.sqrt(columns * rows / 150)))
    width, height = (columns - 4) // module, (rows - 4) // module
    if width < 1 or height < 1:
        raise DungeonError("{rooms} rooms do not fit in a {columns} × {rows} map. Use fewer rooms or a larger map.",
                           rooms=count, columns=columns, rows=rows)
    ox, oy = (columns - width * module) // 2, (rows - height * module) // 2
    rng = streams["rooms"]
    decay = Simplex(streams["corridors"])
    for attempt in range(LAYOUT_ATTEMPTS if recipe.get("_reserved") else 0, LAYOUT_ATTEMPTS + 1):
        tiles = ([1 if index < count else 0 for index in range(width * height)]
                 if attempt == LAYOUT_ATTEMPTS else collapse(width, height, rng))
        if tiles is None or sum(1 for tile in tiles if tile) < count:
            continue
        layout = Layout(columns, rows, "ruins")
        for key in range(columns * rows):
            layout.floor[key], layout.zone[key] = 1, GROUND
        built = [bool(tile) for tile in tiles]
        parent = list(range(width * height))

        def find(value):
            while parent[value] != value:
                parent[value] = parent[parent[value]]
                value = parent[value]
            return value

        for cell in range(width * height):
            if built[cell]:
                x, y = cell % width, cell // width
                for dy in range(module):
                    for dx in range(module):
                        layout.carve(ox + x * module + dx, oy + y * module + dy, zone=RUIN_ZONES + cell)
        # Open sides join modules into rooms; noise decay breaks walls into breaches.
        for cell in range(width * height):
            if not built[cell]:
                continue
            x, y = cell % width, cell // width
            for side, (dx, dy) in ((1, (1, 0)), (2, (0, 1)), (3, (-1, 0)), (0, (0, -1))):
                nx, ny = x + dx, y + dy
                inner = 0 <= nx < width and 0 <= ny < height and built[ny * width + nx]
                if side in (3, 0) and inner:
                    continue  # shared sides are handled once, from the left or top module
                opened = inner and TILES[tiles[cell]][side] == OPEN
                if opened:
                    parent[find(cell)] = find(ny * width + nx)
                for step in range(module):
                    if side in (1, 3):
                        line, along = ox + (x + (side == 1)) * module, oy + y * module + step
                        if opened or decay.noise(line / 5, along / 5) > .3:
                            layout.open_edges.add(edge(line, along, line, along + 1))
                    else:
                        line, along = oy + (y + (side == 2)) * module, ox + x * module + step
                        if opened or decay.noise(along / 5, line / 5) > .3:
                            layout.open_edges.add(edge(along, line, along + 1, line))
        _connect(layout)
        rooms = {}
        for cell in range(width * height):
            if built[cell]:
                rooms.setdefault(find(cell), []).append(cell)
        chosen = sorted(rooms, key=lambda root: (-len(rooms[root]), root))[:count]
        if len(chosen) < count:
            continue
        layout.rooms = []
        for number, root in enumerate(chosen, 1):
            cells = []
            for cell in rooms[root]:
                x, y = ox + (cell % width) * module, oy + (cell // width) * module
                cells += [(x + dx, y + dy) for dy in range(module) for dx in range(module)]
            for x, y in cells:
                layout.room_of[layout.index(x, y)] = number
            xs, ys = [x for x, _ in cells], [y for _, y in cells]
            cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
            anchor = min(cells, key=lambda cell: ((cell[0] - cx) ** 2 + (cell[1] - cy) ** 2, cell))
            layout.rooms.append({"x": min(xs), "y": min(ys), "width": max(xs) - min(xs) + 1, "height": max(ys) - min(ys) + 1,
                                 "cx": cx + .5, "cy": cy + .5, "anchor": anchor, "cells": cells})
        _roles(layout)
        layout.open_zones = {GROUND}
        layout.skip_zones = {GROUND}
        layout.zone_slot = {zone: "floor" for zone in set(layout.zone) if zone != GROUND}
        layout.floor_paint = look["floor"]
        layout.extra_floors.insert(0, {"box": (0, 0, columns, rows), "paint": look["ground"], "label": "ground",
                                       "order": "under", "slot": "ground", "backdrop": True})
        detail = recipe.get("detail", 1)
        _weather(layout, Simplex(streams["lighting"]), look, detail)
        _dress(layout, streams["lighting"], look, detail)
        return layout
    raise DungeonError("{rooms} rooms do not fit in a {columns} × {rows} map. Use fewer rooms or a larger map.",
                       rooms=count, columns=columns, rows=rows)


def _connect(layout):
    """Breach walls between separated areas; isolated islands are removed."""
    for _ in range(400):
        groups, group_of = passable_groups(layout)
        if len(groups) <= 1:
            return
        main = max(range(len(groups)), key=lambda index: (len(groups[index]), -index))
        for key in sorted(groups[main]):
            x, y = key % layout.columns, key // layout.columns
            target = next(((nx, ny) for nx, ny in ((x + 1, y), (x, y + 1), (x - 1, y), (x, y - 1))
                           if layout.is_floor(nx, ny) and group_of[layout.index(nx, ny)] != main), None)
            if target:
                nx, ny = target
                layout.open_edges.add(edge(max(x, nx), y, max(x, nx), y + 1) if nx != x else edge(x, max(y, ny), x + 1, max(y, ny)))
                break
        else:
            for index, group in enumerate(groups):
                if index != main:
                    for key in group:
                        layout.floor[key] = 0
                        layout.zone[key] = 0
            return


def _roles(layout):
    """Entrance: the room nearest the south edge; goal: the room farthest from it."""
    rooms = layout.rooms
    entrance = max(range(len(rooms)), key=lambda index: (rooms[index]["y"] + rooms[index]["height"], -index))
    ex, ey = rooms[entrance]["cx"], rooms[entrance]["cy"]
    distance = [math.hypot(room["cx"] - ex, room["cy"] - ey) for room in rooms]
    goal = max(range(len(rooms)), key=lambda index: (distance[index], -index))
    for index, room in enumerate(rooms):
        room["depth"] = round(distance[index])
        room["role"] = "entrance" if index == entrance else "goal" if index == goal else "ordinary"
    order = sorted(range(len(rooms)), key=lambda index: distance[index])
    layout.connections = [{"a": a, "b": b, "loop": False, "sockets": [], "path": []} for a, b in zip(order, order[1:])]


def _weather(layout, noise, look, detail=1):
    """Collapsed floors show the ground again (overgrowth, sand or water); rubble lies over the rest."""
    columns = layout.columns
    built = lambda key: layout.zone[key] != GROUND  # noqa: E731
    if not detail:
        return
    rise = (1 - detail) * .3
    patch = [key for key in range(columns * layout.rows)
             if built(key) and noise.fractal((key % columns) / 5, (key // columns) / 5, 3) > .36 + rise]
    if patch:
        layout.extra_floors.append({"cells": patch, "paint": look["patch"], "label": look["patchLabel"],
                                    "order": "over", "opacity": .85, "organic": True,
                                    "slot": "cover" if look["patchLabel"] != "water" else "water"})
    rubble = [key for key in range(columns * layout.rows)
              if noise.fractal((key % columns) / 3.5 + 40, (key // columns) / 3.5, 3) > .42 + rise
              and any(layout.zone[other] != GROUND for other in _around(layout, key))]
    if rubble:
        layout.extra_floors.append({"cells": rubble, "paint": look["rubble"], "label": "rubble", "order": "over",
                                    "organic": True, "slot": "rubble"})


def _around(layout, key):
    x, y = key % layout.columns, key // layout.columns
    return [layout.index(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if layout.inside(x + dx, y + dy)]


def _dress(layout, rng, look, detail=1):
    """Standing columns and toppled statues in the rooms; trees, fallen logs, rocks, bushes and flowers outside."""
    for number, room in enumerate(layout.rooms, 1):
        cells = [cell for cell in room["cells"] if cell != tuple(room["anchor"])]
        rng.shuffle(cells)
        for x, y in cells[:round((1 + (len(cells) > 40)) * detail)]:
            place(layout, prop("column", x + .5, y + .5, .75, room=number, block=.32, blocks="all"))
        if cells and rng.chance(.4):
            x, y = cells[-1]
            place(layout, prop("statue", x + .5, y + .5, 1.2, rotation=rng.random() * 360, room=number))
    ground = lambda px, py: layout.zone[layout.index(int(px), int(py))] == GROUND  # noqa: E731
    area = layout.columns * layout.rows
    plants = look["trees"]
    for slot, spacing, amount, low, high in (("tree", 3.4, min(40, area / 60) * plants, 1.5, 2.8),
                                             ("log", 5.0, min(10, area / 250) * max(.3, plants), 1.8, 3.0),
                                             ("rock", 4.5, 12, .7, 1.3),
                                             ("bush", 2.6, 24 * max(.3, plants), .8, 1.3),
                                             ("flower", 2.0, 30 * plants, .5, .8)):
        for px, py in scatter(layout, rng, spacing, ground, round(amount * detail)):
            size = low + rng.random() * (high - low)
            place(layout, prop(slot, px, py, size, rotation=rng.random() * 360,
                               block=size * .38 if slot == "rock" else None))
