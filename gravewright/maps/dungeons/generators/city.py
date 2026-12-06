"""Cities: an L-system grows the streets, Voronoi districts set the style and a shape grammar builds lots."""

import math

from ..graphs import connect, voronoi
from ..layout import LAYOUT_ATTEMPTS, Layout, components, edge, rect_room
from ..props import facing, place, prop, scatter
from ..recipe import DungeonError
from ..themes import theme

STREET_ZONE, PLAZA_ZONE, YARD_ZONE, DOCK_ZONE, BUILDING_ZONES = 70_000, 70_001, 70_002, 70_003, 71_000
MAX_BUILDINGS = 140
RULES = (("F[+A]FA", .35), ("F[-A]FA", .3), ("F[+A][-A]FA", .35))


def _expand(rng, depth):
    """A stochastic L-system: A rewrites into street segments and branches."""
    text = "[A][+A][-A][++A]"
    for _ in range(depth):
        result = []
        for symbol in text:
            if symbol == "A":
                roll, chosen = rng.random(), RULES[-1][0]
                for rule, chance in RULES:
                    roll -= chance
                    if roll <= 0:
                        chosen = rule
                        break
                result.append(chosen)
            else:
                result.append(symbol)
        text = "".join(result)
    return text


def _streets(columns, rows, rng):
    """Turtle interpretation on the grid: F draws a two-cell-wide street, +/- turn 90°."""
    street = bytearray(columns * rows)
    step = max(5, min(columns, rows) // 6)
    directions = ((0, -1), (1, 0), (0, 1), (-1, 0))
    x, y, heading = columns // 2, rows // 2, 0
    stack = []
    for symbol in _expand(rng, 3):
        if symbol == "F":
            length = step + rng.between(-1, 2)
            dx, dy = directions[heading]
            for _ in range(length):
                for ox, oy in ((0, 0), (1, 0), (0, 1), (1, 1)):
                    if 1 <= x + ox < columns - 1 and 1 <= y + oy < rows - 1:
                        street[(y + oy) * columns + x + ox] = 1
                nx, ny = x + dx, y + dy
                if not (1 <= nx < columns - 2 and 1 <= ny < rows - 2):
                    break
                x, y = nx, ny
        elif symbol == "+":
            heading = (heading + 1) % 4
        elif symbol == "-":
            heading = (heading + 3) % 4
        elif symbol == "[":
            stack.append((x, y, heading))
        elif symbol == "]" and stack:
            x, y, heading = stack.pop()
    return street


def _lots(x, y, width, height, largest, rng, result):
    """Shape grammar: Block → Lot | Block Block, splitting the longer side; a lot is at least 5 cells wide."""
    vertical = width >= height
    size = width if vertical else height
    if (width <= largest and height <= largest) or size < 10:
        if min(width, height) >= 5:
            result.append((x, y, width, height))
        return
    cut = rng.between(max(5, size // 2 - 2), min(size - 5, size // 2 + 2))
    if vertical:
        _lots(x, y, cut, height, largest, rng, result)
        _lots(x + cut, y, width - cut, height, largest, rng, result)
    else:
        _lots(x, y, width, cut, largest, rng, result)
        _lots(x, y + cut, width, height - cut, largest, rng, result)


FUNCTIONS = ("tavern", "inn", "smithy", "guildhall", "manor", "warehouse", "shrine", "marketHall", "bakery",
             "stables", "tannery", "library")


def city(recipe, streams):
    columns, rows, count = recipe["columns"], recipe["rows"], recipe["rooms"]
    look = theme(recipe)
    rng = streams["rooms"]
    detail = recipe.get("detail", 1)
    for _ in range(LAYOUT_ATTEMPTS):
        layout = Layout(columns, rows, "city")
        layout.walls, layout.open_zones = False, {STREET_ZONE, PLAZA_ZONE, YARD_ZONE, DOCK_ZONE}
        # A port city ends in a harbor: water along the south edge with piers.
        shore = rows - max(4, rows // 6) if look.get("harbor") else rows
        street = _streets(columns, shore, rng) + bytearray(columns * (rows - shore))
        districts = max(2, count // 5 + 1)
        seeds = [(rng.between(4, columns - 5) + .5, rng.between(4, shore - 5) + .5) for _ in range(districts)]
        district = voronoi(columns, rows, seeds)
        style = [rng.between(7, 10) for _ in seeds]
        plaza = bytearray(columns * rows)
        for sx, sy in seeds:
            for yy in range(int(sy) - 2, int(sy) + 3):
                for xx in range(int(sx) - 2, int(sx) + 3):
                    if 1 <= xx < columns - 1 and 1 <= yy < rows - 1:
                        plaza[yy * columns + xx] = 1
        for key in range(columns * rows):
            if key // columns >= shore:
                continue
            layout.floor[key] = 1
            layout.zone[key] = PLAZA_ZONE if plaza[key] else STREET_ZONE if street[key] else YARD_ZONE
        docks = _docks(layout, shore, street, rng) if shore < rows else []
        free = lambda key: layout.floor[key] and not street[key] and not plaza[key] and key // columns < shore - 1  # noqa: E731
        buildings = []
        for block in components(layout, free):
            xs, ys = [key % columns for key in block], [key // columns for key in block]
            members = set(block)
            bx, by = min(xs), min(ys)
            bw, bh = max(xs) - bx + 1, max(ys) - by + 1
            largest = style[district[block[0]]]
            lots = []
            _lots(bx, by, bw, bh, largest, rng, lots)
            for lx, ly, lw, lh in lots:
                # Lot → Building: a one-cell yard on every side keeps each door on the street.
                x, y, w, h = lx + 1, ly + 1, lw - 2, lh - 2
                if w < 3 or h < 3:
                    continue
                if all(cy * columns + cx in members for cy in range(y, y + h) for cx in range(x, x + w)):
                    buildings.append((x, y, w, h))
        buildings = sorted(buildings, key=lambda b: (b[1], b[0]))
        if len(buildings) < count:
            continue
        if len(buildings) > MAX_BUILDINGS:
            rng.shuffle(buildings)
            buildings = sorted(buildings[:MAX_BUILDINGS], key=lambda b: (b[1], b[0]))
        # The largest buildings are the named rooms; the rest are ordinary houses.
        notable = sorted(range(len(buildings)), key=lambda index: (-(buildings[index][2] * buildings[index][3]), index))[:count]
        order = {index: number for number, index in enumerate(sorted(notable), 1)}
        names = rng.shuffle(list(FUNCTIONS))
        layout.rooms = []
        for index, (x, y, w, h) in enumerate(buildings):
            number = order.get(index)
            zone = number if number else BUILDING_ZONES + index
            for cy in range(y, y + h):
                for cx in range(x, x + w):
                    key = cy * columns + cx
                    layout.zone[key] = zone
                    if number:
                        layout.room_of[key] = number
            if number:
                label = names[number - 1] if number <= len(names) else "building"
                layout.rooms.append(rect_room(x, y, w, h, label=label))
            _door(layout, x, y, w, h, zone, street, plaza)
        tree, loops, _ = connect(layout.rooms, recipe["loops"], streams["graph"])
        layout.connections = [{"a": a, "b": b, "loop": loop, "sockets": [], "path": []}
                              for loop, pairs in ((False, tree), (True, loops)) for a, b in pairs]
        centre = (columns / 2, rows)
        entrance = min(range(len(layout.rooms)), key=lambda i: (math.hypot(layout.rooms[i]["cx"] - centre[0], layout.rooms[i]["cy"] - centre[1]), i))
        goal = max(range(len(layout.rooms)), key=lambda i: (math.hypot(layout.rooms[i]["cx"] - layout.rooms[entrance]["cx"],
                                                                      layout.rooms[i]["cy"] - layout.rooms[entrance]["cy"]), -i))
        for index, room in enumerate(layout.rooms):
            room["role"] = "entrance" if index == entrance else "goal" if index == goal else "ordinary"
            room["depth"] = round(math.hypot(room["cx"] - layout.rooms[entrance]["cx"], room["cy"] - layout.rooms[entrance]["cy"]))
        roofs = look["roofs"]
        built = [zone for zone in sorted(set(layout.zone)) if 0 < zone < STREET_ZONE or zone >= BUILDING_ZONES]
        layout.zone_paint = {zone: roofs[district[_first_cell(layout, zone)] % len(roofs)] for zone in built}
        layout.zone_slot = {zone: "roof" for zone in built}
        layout.skip_zones = {STREET_ZONE, PLAZA_ZONE, YARD_ZONE, DOCK_ZONE}
        layout.role_names = False
        layout.extra_floors.append({"box": (0, 0, columns, rows), "paint": look["ground"], "label": "ground",
                                    "order": "under", "slot": "ground", "backdrop": not look.get("harbor")})
        if shore < rows:
            # The harbor surface can be omitted like any other terrain.
            layout.extra_floors.append({"box": (0, shore, columns, rows - shore), "paint": look["liquid"],
                                        "label": look["liquidLabel"], "order": "under", "slot": "water"})
            layout.extra_floors.append({"cells": docks, "paint": "#7a5c3c", "label": "dock", "order": "under", "slot": "street"})
        layout.extra_floors.append({"cells": [key for key in range(columns * rows) if street[key] and not plaza[key]],
                                    "paint": look["street"], "label": "streets", "order": "under", "slot": "street"})
        layout.extra_floors.append({"cells": [key for key in range(columns * rows) if plaza[key]],
                                    "paint": look["plaza"], "label": "plaza", "order": "under", "slot": "plaza"})
        _greenery(layout, rng, look, seeds, detail)
        return layout
    raise DungeonError("{rooms} rooms do not fit in a {columns} × {rows} map. Use fewer rooms or a larger map.",
                       rooms=count, columns=columns, rows=rows)


def _door(layout, x, y, w, h, zone, street, plaza):
    """The door faces the street or plaza beyond the yard, in the middle of that side."""
    columns = layout.columns

    def public(cx, cy):
        return layout.inside(cx, cy) and (street[cy * columns + cx] or plaza[cy * columns + cx])

    sides = []
    for order, (side, cells, (dx, dy)) in enumerate((
            ("S", [(cx, y + h) for cx in range(x + 1, x + w - 1)], (0, 1)),
            ("N", [(cx, y - 1) for cx in range(x + 1, x + w - 1)], (0, -1)),
            ("E", [(x + w, cy) for cy in range(y + 1, y + h - 1)], (1, 0)),
            ("W", [(x - 1, cy) for cy in range(y + 1, y + h - 1)], (-1, 0)))):
        score = sum(public(cx, cy) * 2 + public(cx + dx, cy + dy) for cx, cy in cells)
        sides.append((-score, order, side, cells))
    _, _, side, cells = min(sides)
    cx, cy = cells[len(cells) // 2]
    if side == "S":
        border = edge(cx, y + h, cx + 1, y + h)
    elif side == "N":
        border = edge(cx, y, cx + 1, y)
    elif side == "E":
        border = edge(x + w, cy, x + w, cy + 1)
    else:
        border = edge(x, cy, x, cy + 1)
    layout.open_edges.add(border)
    layout.doors.append({"edge": border, "zones": (zone, STREET_ZONE)})


def _first_cell(layout, zone):
    return next(key for key in range(layout.columns * layout.rows) if layout.zone[key] == zone)


def _docks(layout, shore, street, rng):
    """Piers from the shore into the harbor, two cells wide, every few cells."""
    columns, rows = layout.columns, layout.rows
    cells = []
    x = rng.between(2, 6)
    while x < columns - 3:
        length = rng.between(2, max(2, rows - shore - 1))
        for y in range(shore, shore + length):
            for dx in (0, 1):
                key = y * columns + x + dx
                layout.floor[key], layout.zone[key] = 1, DOCK_ZONE
                cells.append(key)
        # The pier meets a street on the shore.
        for y in range(shore - 2, shore):
            for dx in (0, 1):
                street[y * columns + x + dx] = 1
        x += rng.between(7, 11)
    return cells


def _greenery(layout, rng, look, seeds, detail):
    """Plazas with a fountain, market stalls and benches; carts and lamps on the streets; barrels and crates
    by the houses; trees in the yards; ships in a port's harbor."""
    columns, rows = layout.columns, layout.rows
    zone = lambda x, y: layout.zone[y * columns + x] if layout.inside(x, y) and layout.floor[y * columns + x] else None  # noqa: E731
    for sx, sy in seeds:
        place(layout, prop("fountain", sx, sy, 1.6, block=.6))
        for side in rng.shuffle([0, 1, 2, 3])[:2 + rng.below(3)]:
            dx, dy = ((0, -1), (1, 0), (0, 1), (-1, 0))[side]
            place(layout, prop("stall", sx + dx * 1.9, sy + dy * 1.9, 1.4, rotation=facing(-dx, -dy)))
        for dx, dy in ((-1.9, -1.9), (1.9, 1.9)):
            place(layout, prop("bench", sx + dx, sy + dy, 1.3, rotation=45))

    def street(px, py, wide=False):
        x, y = int(px), int(py)
        if zone(x, y) != STREET_ZONE:
            return False
        # A cart needs the street to run on both sides of it.
        return not wide or (zone(x + 1, y) == zone(x - 1, y) == STREET_ZONE
                            or zone(x, y + 1) == zone(x, y - 1) == STREET_ZONE)

    def kerb(px, py):
        x, y = int(px), int(py)
        return street(px, py) and any(zone(x + dx, y + dy) == YARD_ZONE for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))

    def yard(px, py):
        x, y = int(px), int(py)
        return all(zone(x + dx, y + dy) == YARD_ZONE for dx in (-1, 0, 1) for dy in (-1, 0, 1))

    def by_house(px, py):
        x, y = int(px), int(py)
        return zone(x, y) == YARD_ZONE and any(
            (zone(x + dx, y + dy) or 0) < STREET_ZONE or (zone(x + dx, y + dy) or 0) >= BUILDING_ZONES
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)) if zone(x + dx, y + dy) is not None)

    area = columns * rows
    for px, py in scatter(layout, rng, 7.0, kerb, round(min(40, area / 70) * detail)):
        place(layout, prop("lamp", px, py, .6))
    for px, py in scatter(layout, rng, 9.0, lambda px, py: street(px, py, True), round(min(8, area / 400) * detail)):
        x, y = int(px), int(py)
        along = 0 if zone(x + 1, y) == STREET_ZONE and zone(x - 1, y) == STREET_ZONE else 90
        place(layout, prop("cart", px, py, 1.6, rotation=along))
    for px, py in scatter(layout, rng, 3.5, by_house, round(min(30, area / 90) * detail)):
        place(layout, prop(rng.choice(("barrel", "crate")), px, py, .8, rotation=rng.random() * 360))
    for px, py in scatter(layout, rng, 3.0, yard, round(min(60, area / 50) * detail)):
        place(layout, prop("tree", px, py, 1.3 + rng.random() * 1.0, rotation=rng.random() * 360))
    # Ships ride at anchor in the harbor, off the piers.
    water = [(x, y) for y in range(rows) for x in range(columns) if not layout.floor[y * columns + x]
             and all(layout.inside(x + dx, y + dy) and not layout.floor[(y + dy) * columns + x + dx]
                     for dx in (-2, -1, 0, 1, 2) for dy in (-1, 0, 1))]
    rng.shuffle(water)
    ships = []
    for x, y in water:
        if len(ships) >= max(1, columns // 16) or any(abs(x - sx) < 6 and abs(y - sy) < 3 for sx, sy in ships):
            continue
        ships.append((x, y))
        layout.props.append(prop("ship", x + .5, y + .5, 3.0, rotation=90 + rng.choice((0, 180))))
