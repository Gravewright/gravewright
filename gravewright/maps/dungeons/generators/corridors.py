"""Rooms joined by corridors: traditional dungeons, hybrid passages and catacombs."""

import math

from ..graphs import assign_roles, bsp, connect, kruskal
from ..capacity import grid
from ..layout import (CORRIDOR, LAYOUT_ATTEMPTS, PLACEMENT_TRIES, MARGIN, Layout, doors_at_deeper_end,
                      fill_holes, near_room, rect_room, route_corridors)
from ..noise import Simplex
from ..organic import brush, roughen, tidy
from ..props import centerpiece, colonnade, corner_cells, furnish, place, prop
from ..recipe import room_side, unfit
from ..themes import theme


def _finish(layout, recipe, rooms, tree, loops, missing, streams):
    assign_roles(rooms, tree + loops, streams["graph"])
    doors_at_deeper_end(layout, recipe["doors"])
    if missing:
        layout.warnings.append({"template": "Only {count} of the requested loops fit.",
                                "params": {"count": recipe["loops"] - missing}})
    return layout


def varied_rooms(columns, rows, count, side, rng, spread=2, low=3, margin=MARGIN):
    """Rejection-sampled rectangles of uneven size: one great hall, a few large rooms and many small ones."""
    rooms = []
    for index in range(count):
        scale = 1.35 if index == 0 else (.75 + rng.random() * .55)
        for _ in range(PLACEMENT_TRIES):
            width = max(low, min(columns - 4, round(side * scale * (.8 + rng.random() * .45)) + rng.between(-spread, spread)))
            height = max(low, min(rows - 4, round(side * scale * (.8 + rng.random() * .45)) + rng.between(-spread, spread)))
            if width > columns - 2 or height > rows - 2:
                continue
            x, y = rng.between(1, columns - width - 1), rng.between(1, rows - height - 1)
            if all(x + width + margin <= other["x"] or other["x"] + other["width"] + margin <= x
                   or y + height + margin <= other["y"] or other["y"] + other["height"] + margin <= y
                   for other in rooms):
                rooms.append(rect_room(x, y, width, height))
                break
        else:
            return None
    # Room numbers follow position, not size, so the great hall is not always "Room 1".
    return sorted(rooms, key=lambda room: (room["y"], room["x"]))


def traditional(recipe, streams, *, separate=False):
    """Delaunay + MST + A*: rooms of uneven size, a spanning tree of short corridors and loops."""
    look = theme(recipe)
    for attempt in range(0 if recipe.get("_reserved") else LAYOUT_ATTEMPTS):
        side = max(3, room_side(recipe) * look.get("roomScale", 1) * .97 ** attempt)
        rooms = varied_rooms(recipe["columns"], recipe["rows"], recipe["rooms"], side, streams["rooms"],
                             spread=look.get("spread", 2))
        if rooms is None:
            continue
        shape_rooms(rooms, streams["rooms"])
        layout = Layout(recipe["columns"], recipe["rows"], recipe["type"])
        layout.rooms = rooms
        for number, room in enumerate(rooms, 1):
            layout.carve_room(room, number)
        tree, loops, missing = connect(rooms, recipe["loops"], streams["graph"])
        edges = [(False, edge) for edge in tree] + [(True, edge) for edge in loops]
        if not route_corridors(layout, rooms, edges, streams, separate=separate, turn=look.get("turn", .6)):
            continue
        layout.floor_mode = "runs"
        _finish(layout, recipe, rooms, tree, loops, missing, streams)
        _furnish(layout, streams["lighting"], look, recipe.get("detail", 1))
        if look.get("channels"):
            _channels(layout, look)
        return layout
    layout = packed(recipe, streams, separate=separate)
    _furnish(layout, streams["lighting"], look, recipe.get("detail", 1))
    if look.get("channels"):
        _channels(layout, look)
    return layout


def packed(recipe, streams, *, separate=False):
    """Reserved small chambers and a noncrossing chain when sampling exhausts itself.

    Consecutive boxes share a straight clear lane; the snake never traverses
    another chamber. Optional loops are omitted rather than risking the tree.
    """
    rooms = [rect_room(*box, rect=True) for box in grid(recipe["columns"], recipe["rows"])[:recipe["rooms"]]]
    if len(rooms) != recipe["rooms"]:
        raise unfit(recipe)
    layout = Layout(recipe["columns"], recipe["rows"], recipe["type"])
    layout.rooms = rooms
    for number, room in enumerate(rooms, 1):
        layout.carve_room(room, number)
    tree = [(index, index + 1) for index in range(len(rooms) - 1)]
    if not route_corridors(layout, rooms, [(False, edge) for edge in tree], streams, separate=separate, turn=0):
        raise unfit(recipe)
    layout.floor_mode = "runs"
    return _finish(layout, recipe, rooms, tree, [], recipe["loops"], streams)


def shape_rooms(rooms, rng):
    """Vary chamber footprints while retaining their reserved placement boxes.

    Cycle a shuffled palette so ordinary maps contain several recognizable
    shapes. Small chambers stay rectangular to retain usable door approaches.
    """
    shapes = rng.shuffle(["circle", "oval", "octagon", "cross", "rectangle"])
    eligible = [room for room in rooms if min(room["width"], room["height"]) >= 5]
    for index, room in enumerate(eligible):
        shape = shapes[index % len(shapes)]
        width, height = room["width"], room["height"]
        if shape == "circle":
            width = height = min(width, height)
        elif shape == "oval" and width == height:
            if width >= 7:
                height -= 2
            else:
                shape = "circle"
        x = room["x"] + (room["width"] - width) // 2
        y = room["y"] + (room["height"] - height) // 2
        room.update(x=x, y=y, width=width, height=height, cx=x + width / 2, cy=y + height / 2, shape=shape)


def _furnish(layout, rng, look, detail=1):
    """Dress the rooms: colonnades and braziers in great halls, barrels and crates along the walls,
    a table in mid-sized rooms, a chest in the goal and in dead ends, webs in corners, bones in cells."""
    degree = {}
    for connection in layout.connections:
        for end in (connection["a"], connection["b"]):
            degree[end + 1] = degree.get(end + 1, 0) + 1
    clutter = look.get("clutter", 1)
    for number, room in enumerate(layout.rooms, 1):
        area = room["width"] * room["height"]
        if room["role"] == "goal" or degree.get(number, 0) == 1 and room["role"] != "entrance":
            # The treasure comes first: a chest against the wall, or mid-room when the walls are all doorways.
            if not furnish(layout, rng, number, "chest", 1, size=1.1):
                centerpiece(layout, number, "chest", 1.1)
        great = min(room["width"], room["height"]) >= 7 and room["role"] != "entrance" and detail >= .35
        if great:
            colonnade(layout, number, spacing=2 if area < 90 else 3)
            horizontal = room["width"] >= room["height"]
            for side in (-1, 1):
                offset = (side * (room["width"] // 2 - 1), 0) if horizontal else (0, side * (room["height"] // 2 - 1))
                centerpiece(layout, number, "brazier", .9, offset=offset)
        else:
            furnish(layout, rng, number, ("barrel", "crate"), round((1 + rng.below(2)) * clutter * max(detail, .35)))
            if area >= 16 and rng.chance(.6):
                centerpiece(layout, number, "table", min(2.4, room["width"] - 2), rotation=0 if room["width"] >= room["height"] else 90)
        if room["role"] == "entrance":
            centerpiece(layout, number, "brazier", .9)
        corners = corner_cells(layout, number)
        rng.shuffle(corners)
        for x, y, rotation in corners[:1 + (rng.chance(.3))]:
            if rng.chance(.45 * max(detail, .3)):
                place(layout, prop("web", x + .5, y + .5, 1.4, rotation=rotation, room=number))
        if look.get("bones") or rng.chance(.15):
            furnish(layout, rng, number, "bones", 1, size=.8)


def _channels(layout, look):
    """Sewers: a channel down every corridor and a cistern in the larger rooms."""
    strips = []
    for x, y, width, height in layout.runs:
        if width >= height:
            strips.append([(x + .1, y + .3), (x + width - .1, y + .3), (x + width - .1, y + .7), (x + .1, y + .7)])
        else:
            strips.append([(x + .3, y + .1), (x + .7, y + .1), (x + .7, y + height - .1), (x + .3, y + height - .1)])
    for room in layout.rooms:
        if min(room["width"], room["height"]) >= 5 and room["role"] not in ("entrance", "goal"):
            x, y, width, height = room["x"], room["y"], room["width"], room["height"]
            strips.append([(x + 1.5, y + 1.5), (x + width - 1.5, y + 1.5), (x + width - 1.5, y + height - 1.5),
                           (x + 1.5, y + height - 1.5)])
    layout.extra_floors.append({"polygons": strips, "paint": look["liquid"], "label": look["liquidLabel"],
                                "order": "over", "slot": "water", "opacity": look["liquidOpacity"]})


def hybrid(recipe, streams):
    """BSP + cellular automaton + A*: partitioned rooms joined by organic passages."""
    columns, rows = recipe["columns"], recipe["rows"]
    look = theme(recipe)
    low, high = look.get("brush", (.85, 1.3))
    for attempt in range(0 if recipe.get("_reserved") else LAYOUT_ATTEMPTS):
        rng = streams["rooms"]
        parts = bsp(1, 1, columns - 2, rows - 2, recipe["rooms"], rng, minimum=7)
        if parts is None:
            break
        rooms = []
        for px, py, pw, ph in parts:
            # Each leaf keeps a two-cell border, so neighbouring rooms stay four cells apart.
            width = rng.between(3, max(3, min(pw - 4, round(room_side(recipe) * 1.2))))
            height = rng.between(3, max(3, min(ph - 4, round(room_side(recipe) * 1.2))))
            if width > pw - 4 or height > ph - 4:
                rooms = None
                break
            rooms.append(rect_room(px + rng.between(2, pw - width - 2), py + rng.between(2, ph - height - 2), width, height,
                                   rect=True))
        if rooms is None:
            continue
        layout = Layout(columns, rows, "hybrid")
        layout.rooms = rooms
        for number, room in enumerate(rooms, 1):
            layout.carve_room(room, number)
        tree, loops, missing = connect(rooms, recipe["loops"], streams["graph"])
        edges = [(False, edge) for edge in tree] + [(True, edge) for edge in loops]
        if not route_corridors(layout, rooms, edges, streams, passage=True, wobble=look.get("wobble", 2.5)):
            continue
        noise = Simplex(streams["corridors"])
        clear = lambda x, y: (0 < x < columns - 1 and 0 < y < rows - 1  # noqa: E731
                              and not near_room(layout, x, y, set()))
        for number, connection in enumerate(layout.connections):
            brush(layout, connection["path"], noise, clear, low=low, high=high, phase=number * 7.3)
        roughen(layout, streams["corridors"], clear, chance=.18, iterations=1)
        fill_holes(layout, 4, clear)
        tidy(layout, clear)
        layout.smooth, layout.floor_mode, layout.zone_walls = True, "outline", False
        _finish(layout, recipe, rooms, tree, loops, missing, streams)
        _hybrid_dressing(layout, streams["lighting"], look)
        return layout
    layout = packed(recipe, streams)
    layout.smooth, layout.floor_mode, layout.zone_walls = True, "outline", False
    _hybrid_dressing(layout, streams["lighting"], look)
    return layout


def _hybrid_dressing(layout, rng, look):
    passages = [(x, y) for key in range(layout.columns * layout.rows)
                for x, y in [(key % layout.columns, key // layout.columns)]
                if layout.floor[key] and not layout.room_of[key]]
    if look.get("flooded"):
        # Flooded passages: water over every passage, rooms stay dry.
        keys = [layout.index(x, y) for x, y in passages if not near_room(layout, x, y, set())]
        if keys:
            layout.extra_floors.append({"cells": keys, "paint": look["liquid"], "label": look["liquidLabel"],
                                        "order": "over", "slot": "water", "opacity": .75, "organic": True})
    open_passage = lambda x, y: (not near_room(layout, x, y, set())  # noqa: E731
                                 and all(layout.is_floor(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)))
    if look.get("timbers"):
        # Mine carts stand in the wider stretches of the tunnels.
        for index, (x, y) in enumerate(sorted(passages, key=lambda cell: (cell[1], cell[0]))):
            if index % 11 == 0 and rng.chance(.5) and not near_room(layout, x, y, set()) and all(
                    layout.is_floor(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                place(layout, prop("cart", x + .5, y + .5, 1.4, rotation=rng.choice((0, 90))))
    for x, y in rng.shuffle([cell for cell in passages if open_passage(*cell)])[:max(1, len(passages) // 60)]:
        place(layout, prop("mushroom", x + .5, y + .5, .6 + rng.random() * .4, rotation=rng.random() * 360))
    for number, room in enumerate(layout.rooms, 1):
        furnish(layout, rng, number, ("barrel", "crate"), 1 + rng.below(2) + bool(look.get("timbers")))
        corners = corner_cells(layout, number)
        if corners and rng.chance(.5):
            x, y, rotation = corners[rng.below(len(corners))]
            place(layout, prop("web", x + .5, y + .5, 1.4, rotation=rotation, room=number))
        if room["role"] != "entrance" and rng.chance(.4):
            furnish(layout, rng, number, "bones", 1, size=.8)
        if room["role"] not in ("entrance",) and rng.chance(.5):
            x, y = room["x"] + 1 + rng.below(max(1, room["width"] - 2)), room["y"] + 1 + rng.below(max(1, room["height"] - 2))
            size = .7 + rng.random() * .5
            place(layout, prop("rock", x + .5, y + .5, size, rotation=rng.random() * 360, room=number, block=size * .38))


def catacombs(recipe, streams):
    """Random walk + MST: burial chambers joined by narrow galleries lined with niches."""
    columns, rows = recipe["columns"], recipe["rows"]
    look = theme(recipe)
    for attempt in range(0 if recipe.get("_reserved") else LAYOUT_ATTEMPTS):
        side = max(3, min(6, room_side(recipe) * .7 * look.get("roomScale", 1) * .97 ** attempt))
        rooms = varied_rooms(columns, rows, recipe["rooms"], side, streams["rooms"], spread=1)
        if rooms is None:
            continue
        layout = Layout(columns, rows, "catacombs")
        layout.rooms = rooms
        for number, room in enumerate(rooms, 1):
            layout.carve_room(room, number)
        weight = lambda a, b: (rooms[a]["cx"] - rooms[b]["cx"]) ** 2 + (rooms[a]["cy"] - rooms[b]["cy"]) ** 2  # noqa: E731
        tree, spare = kruskal(len(rooms), [(a, b) for a in range(len(rooms)) for b in range(a + 1, len(rooms))], weight)
        _, loops, missing = connect(rooms, recipe["loops"], streams["graph"], candidates=tree + spare)
        edges = [(False, edge) for edge in tree] + [(True, edge) for edge in loops]
        if not route_corridors(layout, rooms, edges, streams, walk=True):
            continue
        detail = recipe.get("detail", 1)
        _side_galleries(layout, streams["corridors"], round(len(rooms) * detail))
        layout.floor_mode = "runs"
        _finish(layout, recipe, rooms, tree, loops, missing, streams)
        _niches(layout, streams["corridors"], look, detail)
        _burials(layout, streams["lighting"], look, detail)
        return layout
    layout = packed(recipe, streams)
    _burials(layout, streams["lighting"], look, recipe.get("detail", 1))
    return layout


def _side_galleries(layout, rng, count):
    """Dead-end galleries branching from the tunnels, so the catacomb feels like a warren."""
    columns = layout.columns
    tunnels = sorted(cell for cell in layout.protected if not layout.room_of[layout.index(*cell)])
    rng.shuffle(tunnels)
    made = 0
    for x, y in tunnels:
        if made >= count:
            break
        direction = rng.choice(((1, 0), (-1, 0), (0, 1), (0, -1)))
        length = rng.between(3, 7)
        cells, cx, cy = [], x, y
        for _ in range(length):
            cx, cy = cx + direction[0], cy + direction[1]
            if not (1 < cx < columns - 2 and 1 < cy < layout.rows - 2) or layout.is_floor(cx, cy):
                break
            # A gallery never runs beside another floor cell or a room.
            side = ((direction[1], direction[0]), (-direction[1], -direction[0]))
            if near_room(layout, cx, cy, set()) or any(layout.is_floor(cx + sx, cy + sy) for sx, sy in side) \
                    or layout.is_floor(cx + direction[0], cy + direction[1]):
                break
            cells.append((cx, cy))
        if len(cells) >= 3:
            for cell in cells:
                layout.carve(*cell, zone=CORRIDOR)
                layout.protected.add(cell)
            layout.runs.append((min(c[0] for c in cells), min(c[1] for c in cells),
                                max(c[0] for c in cells) - min(c[0] for c in cells) + 1,
                                max(c[1] for c in cells) - min(c[1] for c in cells) + 1))
            made += 1


def _niches(layout, rng, look, detail=1):
    """Burial niches: one-cell alcoves beside galleries, each holding a tomb when the slot has art."""
    chance = look.get("niches", .45) * detail
    for x, y in sorted(layout.protected):
        if layout.room_of[layout.index(x, y)] or not rng.chance(chance):
            continue
        for dx, dy in rng.shuffle([(1, 0), (-1, 0), (0, 1), (0, -1)]):
            nx, ny = x + dx, y + dy
            if (0 < nx < layout.columns - 1 and 0 < ny < layout.rows - 1 and not layout.is_floor(nx, ny)
                    and not near_room(layout, nx, ny, set())
                    and sum(layout.is_floor(nx + ex, ny + ey) for ex, ey in ((1, 0), (-1, 0), (0, 1), (0, -1))) == 1
                    and sum(layout.is_floor(nx + ex, ny + ey) for ex in (-1, 0, 1) for ey in (-1, 0, 1)) <= 3):
                layout.carve(nx, ny, zone=CORRIDOR)
                layout.runs.append((nx, ny, 1, 1))
                # The niche's open side faces the gallery; the burial's foot points out of it.
                place(layout, prop("coffin" if rng.chance(.4) else "tomb", nx + .5, ny + .5, .9,
                                   rotation=math.degrees(math.atan2(dx, -dy)) % 360))
                break


def _burials(layout, rng, look, detail=1):
    """Sarcophagi in the chambers, bones along the galleries and puddles in flooded catacombs."""
    for number, room in enumerate(layout.rooms, 1):
        if room["role"] == "entrance":
            continue
        horizontal = room["width"] >= room["height"]
        count = (room["width"] if horizontal else room["height"]) // 2 - 1
        for step in range(max(0, count)):
            if horizontal:
                x, y = room["x"] + 1 + step * 2, room["y"] + room["height"] // 2
            else:
                x, y = room["x"] + room["width"] // 2, room["y"] + 1 + step * 2
            if (x, y) == (room["x"] + room["width"] // 2, room["y"] + room["height"] // 2):
                continue
            place(layout, prop("tomb", x + .5, y + .5, 1.6, rotation=90 if horizontal else 0, room=number, block=.45))
        # Candles burn in the chamber corners; royal tombs have more of them.
        corners = corner_cells(layout, number)
        rng.shuffle(corners)
        for x, y, rotation in corners[:round(look.get("candles", 1))]:
            place(layout, prop("candle", x + .5, y + .5, .5, rotation=rotation, room=number))
    galleries = sorted(cell for cell in layout.protected if not layout.room_of[layout.index(*cell)])
    rng.shuffle(galleries)
    for x, y in galleries[:round(len(galleries) * .06 * look.get("bones", .5) * detail)]:
        place(layout, prop("bones", x + .5, y + .5, .8, rotation=rng.random() * 360))
    # Webs hang at the dead ends of the galleries.
    ends = [(x, y) for x, y in galleries
            if sum(layout.is_floor(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))) == 1]
    for x, y in ends[:round(len(ends) * .5 * detail)]:
        place(layout, prop("web", x + .5, y + .5, 1.2, rotation=rng.random() * 360))
    if look.get("puddles"):
        noise = Simplex(rng)
        cells = [layout.index(x, y) for x, y in galleries if noise.noise(x / 4, y / 4) > .25]
        if cells:
            layout.extra_floors.append({"cells": cells, "paint": look["liquid"], "label": look["liquidLabel"],
                                        "order": "over", "slot": "water", "opacity": .7, "organic": True})
