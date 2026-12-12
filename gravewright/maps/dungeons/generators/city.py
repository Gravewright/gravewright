"""Cities with connected streets, public squares and varied, accessible lots."""

import math
from collections import deque

from .. import city_roofs
from ..graphs import connect, voronoi
from ..capacity import grid
from ..layout import LAYOUT_ATTEMPTS, Layout, components, edge, rect_room
from ..props import facing, place, prop, scatter
from ..recipe import DungeonError
from ..themes import theme

STREET_ZONE, PLAZA_ZONE, YARD_ZONE, DOCK_ZONE, BUILDING_ZONES = 70_000, 70_001, 70_002, 70_003, 71_000
MAX_BUILDINGS = 140


def _streets(columns, rows, rng):
    """Space gently winding avenues far enough apart to leave usable blocks."""
    street = bytearray(columns * rows)
    for vertical, span, length in ((False, rows, columns), (True, columns, rows)):
        lanes = max(1, round(span / 13))
        spacing = span / (lanes + 1)
        for lane in range(lanes):
            offset = spacing * (lane + 1) + (rng.random() - .5) * min(2, spacing / 4)
            phase = rng.random() * math.tau
            amplitude = min(1.4, spacing / 7)
            period = rng.between(24, 40)
            for step in range(length * 2):
                along = step / 2
                across = offset + math.sin(along / period * math.tau + phase) * amplitude
                x, y = (across, along) if vertical else (along, across)
                for cy in range(math.floor(y - 1), math.ceil(y + 1)):
                    for cx in range(math.floor(x - 1), math.ceil(x + 1)):
                        if (0 <= cx < columns and 0 <= cy < rows
                                and math.hypot(cx + .5 - x, cy + .5 - y) <= .9):
                            street[cy * columns + cx] = 1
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


def _reserved_buildings(columns, rows, count, rng):
    """Spread the guaranteed lots over town, then grow them into unused space."""
    available = rng.shuffle(grid(columns, rows, size=3, gap=2, border=1))
    selected = [min(available, key=lambda box: (box[0] + 1.5 - columns / 2) ** 2
                    + (box[1] + 1.5 - rows / 2) ** 2)]
    available.remove(selected[0])
    while len(selected) < count and available:
        following = max(available, key=lambda box: min((box[0] - other[0]) ** 2 + (box[1] - other[1]) ** 2
                                                       for other in selected))
        selected.append(following)
        available.remove(following)
    occupied = {(cx, cy) for x, y, w, h in selected for cy in range(y, y + h) for cx in range(x, x + w)}
    result = []
    for x, y, w, h in selected:
        own = {(cx, cy) for cy in range(y, y + h) for cx in range(x, x + w)}
        for side in rng.shuffle([0, 1, 2, 3] * 2)[:rng.between(2, 6)]:
            nx, ny = x - (side == 0), y - (side == 1)
            nw, nh = w + (side in (0, 2)), h + (side in (1, 3))
            if nx < 1 or ny < 1 or nx + nw > columns - 1 or ny + nh > rows - 1:
                continue
            if any((cx, cy) in occupied and (cx, cy) not in own
                   for cy in range(ny - 1, ny + nh + 1) for cx in range(nx - 1, nx + nw + 1)):
                continue
            x, y, w, h = nx, ny, nw, nh
            own = {(cx, cy) for cy in range(y, y + h) for cx in range(x, x + w)}
            occupied.update(own)
        result.append((x, y, w, h))
    return result


def _plazas(columns, rows, street, count, rng, buildings=()):
    """Choose roomy squares on the street network, entirely on dry public land."""
    blocked = {(cx, cy) for x, y, w, h in buildings for cy in range(y, y + h) for cx in range(x, x + w)}
    candidates = [(x, y) for y in range(3, rows - 3) for x in range(3, columns - 3)
                  if not blocked or all((cx, cy) not in blocked for cy in range(y - 2, y + 3)
                                        for cx in range(x - 2, x + 3))]
    rng.shuffle(candidates)
    candidates.sort(key=lambda p: (not street[p[1] * columns + p[0]],
                                   (p[0] - columns / 2) ** 2 + (p[1] - rows / 2) ** 2))
    selected = []
    mask = bytearray(columns * rows)
    for x, y in candidates:
        if any(math.hypot(x - sx, y - sy) < 8 for sx, sy in selected):
            continue
        selected.append((x, y))
        for cy in range(y - 2, y + 3):
            for cx in range(x - 2, x + 3):
                if (cx - x) ** 2 + (cy - y) ** 2 <= 6:
                    mask[cy * columns + cx] = 1
        if len(selected) >= count:
            break
    return [(x + .5, y + .5) for x, y in selected], mask


def _public_access(layout, street, plaza, shore):
    """Join every doorstep, square and quay to one public network in bounded BFS passes."""
    columns = layout.columns
    allowed = {key for key in range(columns * shore) if layout.zone[key] in layout.open_zones}
    public = {key for key in allowed if street[key] or plaza[key]}
    if not allowed:
        return False
    start = min(public or allowed, key=lambda key: (key % columns - columns / 2) ** 2
                + (key // columns - shore / 2) ** 2)

    def neighbours(key):
        x, y = key % columns, key // columns
        return (ny * columns + nx for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                if 0 <= nx < columns and 0 <= ny < shore)

    connected, queue = {start}, deque([start])
    while queue:
        for key in neighbours(queue.popleft()):
            if key in public and key not in connected:
                connected.add(key)
                queue.append(key)
    # One distance tree gives all doors a path to the same connected network.
    parents = {key: None for key in sorted(connected)}
    queue = deque(sorted(connected))
    while queue:
        previous = queue.popleft()
        for key in neighbours(previous):
            if key in allowed and key not in parents:
                parents[key] = previous
                queue.append(key)
    targets = sorted(public - connected)
    for door in layout.doors:
        ax, ay, bx, by = door["edge"]
        outside = ((ax - 1, ay), (ax, ay)) if ax == bx else ((ax, ay - 1), (ax, ay))
        targets.extend(y * columns + x for x, y in outside if 0 <= x < columns and 0 <= y < shore
                       and y * columns + x in allowed)
    # Even a small square with two houses has an approach from outside town.
    entries = ((columns / 2, 0), (columns / 2, shore - 1)) if shore >= columns else (
        (0, shore / 2), (columns - 1, shore / 2))
    for x, y in entries:
        targets.append(min(allowed, key=lambda key: (key % columns - x) ** 2 + (key // columns - y) ** 2))
    for target in targets:
        if target not in parents:
            return False
        current = target
        while current not in connected:
            connected.add(current)
            current = parents[current]
    for key in connected:
        if not plaza[key]:
            street[key] = 1
            layout.zone[key] = STREET_ZONE
    return True


def city(recipe, streams):
    columns, rows, count = recipe["columns"], recipe["rows"], recipe["rooms"]
    look = theme(recipe)
    rng = streams["rooms"]
    detail = recipe.get("detail", 1)
    for attempt in range(LAYOUT_ATTEMPTS if recipe.get("_reserved") else 0, LAYOUT_ATTEMPTS + 1):
        layout = Layout(columns, rows, "city")
        layout.walls, layout.open_zones = False, {STREET_ZONE, PLAZA_ZONE, YARD_ZONE, DOCK_ZONE}
        # A port city ends in a harbor: water along the south edge with piers.
        shore = rows - max(4, rows // 6) if look.get("harbor") else rows
        street = _streets(columns, shore, rng) + bytearray(columns * (rows - shore))
        districts = max(2, count // 5 + 1)
        seeds, plaza = _plazas(columns, shore, street, districts, rng)
        plaza += bytearray(columns * (rows - shore))
        district_seeds = seeds or [(columns / 2, shore / 2)]
        district = voronoi(columns, rows, district_seeds)
        style = [rng.between(7, 10) for _ in district_seeds]
        for key in range(columns * rows):
            if key // columns >= shore:
                continue
            layout.floor[key] = 1
            layout.zone[key] = PLAZA_ZONE if plaza[key] else STREET_ZONE if street[key] else YARD_ZONE
        docks = _docks(layout, shore, street, rng) if shore < rows else []
        layout.water_exclusions.update(docks)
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
                # Lot → Building: keep a yard for the door's public approach.
                x, y, w, h = lx + 1, ly + 1, lw - 2, lh - 2
                if w < 3 or h < 3:
                    continue
                if all(cy * columns + cx in members for cy in range(y, y + h) for cx in range(x, x + w)):
                    buildings.append((x, y, w, h))
        if attempt == LAYOUT_ATTEMPTS:
            buildings = _reserved_buildings(columns, shore, count, rng)
            street = bytearray(columns * rows)
            seeds, plaza = _plazas(columns, shore, street, districts, rng, buildings)
            plaza += bytearray(columns * (rows - shore))
            for key in range(columns * shore):
                layout.zone[key] = PLAZA_ZONE if plaza[key] else YARD_ZONE
            if docks:
                for key in docks:
                    x = key % columns
                    street[(shore - 1) * columns + x] = 1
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
        if not _public_access(layout, street, plaza, shore):
            continue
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
        # Exterior city lighting belongs at the doorstep, not on a roof's peak.
        layout.lights = []
        for door in layout.doors:
            number = door["zones"][0]
            if number > len(layout.rooms):
                continue
            if (recipe["lighting"] == "sparse" and layout.rooms[number - 1]["role"] not in ("entrance", "goal")
                    and not streams["lighting"].chance(.35)):
                continue
            ax, ay, bx, by = door["edge"]
            adjacent = ((ax - 1, ay), (ax, ay)) if ax == bx else ((ax, ay - 1), (ax, ay))
            x, y = next((x, y) for x, y in adjacent if layout.inside(x, y)
                        and layout.zone[y * columns + x] in layout.open_zones)
            layout.lights.append({"x": x + .5, "y": y + .5, "radius": 2.5, "intensity": .6, "room": number})
        roofs = look["roofs"]
        built = [zone for zone in sorted(set(layout.zone)) if 0 < zone < STREET_ZONE or zone >= BUILDING_ZONES]
        layout.zone_paint = {zone: roofs[district[_first_cell(layout, zone)] % len(roofs)] for zone in built}
        layout.zone_slot = {zone: "roof" for zone in built}
        for index, box in enumerate(buildings):
            zone = order.get(index) or BUILDING_ZONES + index
            city_roofs.add(layout, box, zone, layout.zone_paint[zone], detail)
        layout.skip_zones = {STREET_ZONE, PLAZA_ZONE, YARD_ZONE, DOCK_ZONE}
        layout.role_names = False
        layout.extra_floors.append({"box": (0, 0, columns, rows), "paint": look["ground"], "label": "ground",
                                    "order": "under", "slot": "ground", "backdrop": not look.get("harbor")})
        if shore < rows:
            # The harbor surface can be omitted like any other terrain.
            layout.extra_floors.append({"box": (0, shore, columns, rows - shore), "paint": look["liquid"],
                                        "label": look["liquidLabel"], "order": "under", "slot": "water"})
            layout.extra_floors.append({"cells": docks, "paint": "#7a5c3c", "label": "dock", "order": "under", "slot": "street"})
        layout.extra_floors.append({"cells": [key for key in range(columns * rows) if street[key]],
                                    "paint": look["street"], "label": "streets", "order": "under", "slot": "street",
                                    "organic": (2, .035)})
        layout.extra_floors.append({"cells": [key for key in range(columns * rows) if plaza[key]],
                                    "polygons": [[(sx + 2.5 * math.cos(math.tau * index / 40),
                                                   sy + 2.5 * math.sin(math.tau * index / 40)) for index in range(40)]
                                                 for sx, sy in seeds],
                                    "paint": look["plaza"], "label": "plaza", "order": "under", "slot": "plaza",
                                    "organic": (2, .035)})
        layout.extra_floors = [extra for extra in layout.extra_floors if "cells" not in extra or extra["cells"]]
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

    def plaza_prop(item):
        # A circular square does not reserve its bounding box's corners.
        # Furniture must fit on public land, including its whole footprint.
        angle = math.radians(item["rotation"])
        radius = item["size"] / 2 * (abs(math.cos(angle)) + abs(math.sin(angle)))
        if all(zone(x, y) in layout.open_zones
               for y in range(math.floor(item["y"] - radius), math.ceil(item["y"] + radius))
               for x in range(math.floor(item["x"] - radius), math.ceil(item["x"] + radius))):
            place(layout, item)

    for sx, sy in seeds:
        plaza_prop(prop("fountain", sx, sy, 1.6, block=.6))
        for side in rng.shuffle([0, 1, 2, 3])[:2 + rng.below(3)]:
            dx, dy = ((0, -1), (1, 0), (0, 1), (-1, 0))[side]
            plaza_prop(prop("stall", sx + dx * 1.9, sy + dy * 1.9, 1.4, rotation=facing(-dx, -dy)))
        for dx, dy in ((-1.9, -1.9), (1.9, 1.9)):
            plaza_prop(prop("bench", sx + dx, sy + dy, 1.3, rotation=45))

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
