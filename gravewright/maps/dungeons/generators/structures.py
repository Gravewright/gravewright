"""Buildings whose rooms share walls: castles (BSP + shape grammar) and temples (graph grammar + BSP)."""

import math

from ..graphs import bsp
from ..layout import LAYOUT_ATTEMPTS, Layout, door_between, rect_room, zone_depths
from ..noise import Simplex
from ..props import centerpiece, doorway_cells, furnish, place, prop, scatter
from ..recipe import DungeonError
from ..themes import theme


def _rooms_into(layout, rooms):
    layout.rooms = rooms
    for number, room in enumerate(rooms, 1):
        layout.carve_room(room, number)


def _roles(layout, entrance, goal):
    """Depth through the doorways; unreachable rooms make the attempt fail."""
    depth, adjacency = zone_depths(layout, entrance)
    for number, room in enumerate(layout.rooms, 1):
        if number not in depth:
            return False
        room["depth"] = depth[number]
        room["role"] = ("entrance" if number == entrance else "goal" if number == goal
                        else "hub" if len(adjacency.get(number, ())) >= 3 else "ordinary")
    layout.connections = [{"a": a - 1, "b": b - 1, "loop": False, "sockets": [], "path": []}
                          for a in sorted(adjacency) for b in sorted(adjacency[a]) if a < b <= len(layout.rooms)]
    return True


GROUND = 80_000
OUTBUILDINGS = ("barracks", "stables", "smithy", "kitchen", "storehouse", "chapel")


def castle(recipe, streams):
    """Shape grammar: Castle → Grounds + Moat + Curtain(Gatehouse, Courtyard, Towers, Keep, Outbuildings).

    The castle stands in open grounds. Its curtain is thicker than the inner
    walls, towers stand out of its corners, a bridge crosses the moat to the
    gatehouse, outbuildings line the curtain and BSP splits the keep into halls:
    the largest is the great hall and the farthest from the gate the throne room.
    """
    columns, rows, count = recipe["columns"], recipe["rows"], recipe["rooms"]
    look = theme(recipe)
    if count < 5 or columns < 24 or rows < 22:
        return compact(recipe, streams)
    rng = streams["rooms"]
    moat = look.get("moat", True)
    for attempt in range(0 if recipe.get("_reserved") else LAYOUT_ATTEMPTS):
        layout = Layout(columns, rows, "castle")
        margin = 4 if moat and min(columns, rows) >= 30 else 3
        left, top, right, bottom = margin, margin, columns - margin, rows - margin - 2
        width, height = right - left, bottom - top
        towers = 4 if count >= 10 else 2 if count >= 7 else 0
        tower = 3 if min(width, height) < 30 else 4
        keep_w = max(6, round(width * (.44 + rng.random() * .1)))
        keep_h = max(6, round(height * (.36 + rng.random() * .08)))
        keep_rooms = max(2, min(round((count - 3 - towers) * .5), keep_w * keep_h // 12))
        buildings = max(0, count - 3 - towers - keep_rooms)
        gate_w, gate_d = 5, 3
        gx = left + (width - gate_w) // 2
        rooms = [rect_room(gx + 1, bottom, gate_w - 2, rows - bottom, label="approach"),
                 rect_room(gx, bottom - gate_d, gate_w, gate_d, label="gatehouse")]
        corners = [(left - 1, bottom - tower + 1), (right - tower + 1, bottom - tower + 1),
                   (left - 1, top - 1), (right - tower + 1, top - 1)]
        for tx, ty in corners[:towers]:
            rooms.append(rect_room(tx, ty, tower, tower, label="tower"))
        kx = left + (width - keep_w) // 2
        parts = bsp(kx, top, keep_w, keep_h, keep_rooms, rng, minimum=3)
        if parts is None:
            continue
        for px, py, pw, ph in parts:
            rooms.append(rect_room(px, py, pw, ph, label="hall"))
        # Outbuildings stand against the side walls and the back corners, between the towers.
        reserved = tower if towers else 0
        slots = []
        for side in (left, right - 4):
            y = top + (reserved if towers == 4 else 0) + 1
            while y + 3 <= bottom - gate_d - (reserved if towers else 0) - 1:
                depth = min(bottom - gate_d - 1 - y, rng.between(3, 5))
                if not (side + 4 >= kx - 1 and side < kx + keep_w + 1 and y < top + keep_h + 1):
                    slots.append((side, y, 4, depth))
                y += depth + 1
        rng.shuffle(slots)
        labels = rng.shuffle(list(OUTBUILDINGS))
        for index, (x, y, w, h) in enumerate(sorted(slots[:buildings], key=lambda slot: (slot[0], slot[1]))):
            rooms.append(rect_room(x, y, w, h, label=labels[index % len(labels)]))
        if buildings > len(slots):
            continue
        courtyard = rect_room(left, top, width, height, label="courtyard")
        rooms.insert(2, courtyard)
        layout.rooms = rooms
        for key in range(columns * rows):
            layout.floor[key], layout.zone[key] = 1, GROUND
        for y in range(top, bottom):
            for x in range(left, right):
                layout.carve(x, y, 3, 3)
        for number, room in enumerate(rooms, 1):
            if number != 3:
                layout.carve_room(room, number)
        courtyard["anchor"] = next(((x, y) for y in range(bottom - gate_d - 2, top, -1)
                                    for x in range(left + width // 2, right) if layout.zone[layout.index(x, y)] == 3), None)
        if courtyard["anchor"] is None:
            continue
        door_between(layout, 1, 2, width=3, kind="gate")
        door_between(layout, 2, 3, width=2)
        for number, room in enumerate(rooms, 1):
            if room["label"] == "tower" or room["label"] in OUTBUILDINGS:
                door_between(layout, number, 3)
        halls = [number for number, room in enumerate(rooms, 1) if room["label"] == "hall"]
        joined, pending = {halls[0]}, set(halls[1:])
        while pending:
            for number in sorted(pending):
                if any(door_between(layout, number, other) for other in sorted(joined)):
                    joined.add(number); pending.discard(number)
                    break
            else:
                break
        entry = max(halls, key=lambda number: rooms[number - 1]["y"] + rooms[number - 1]["height"])
        if pending or not door_between(layout, entry, 3, width=2):
            continue
        goal = max(halls, key=lambda number: (abs(rooms[number - 1]["cx"] - rooms[entry - 1]["cx"])
                                              + abs(rooms[number - 1]["cy"] - rooms[entry - 1]["cy"]), -number))
        if goal == entry and len(halls) > 1:
            goal = halls[0]
        if not _roles(layout, 1, goal):
            continue
        great = max((number for number in halls if number != goal),
                    key=lambda number: (rooms[number - 1]["width"] * rooms[number - 1]["height"], -number), default=None)
        rooms[goal - 1]["label"] = "throne"
        if great:
            rooms[great - 1]["label"] = "greatHall"
        layout.role_names = False
        layout.open_zones = {GROUND, 1}
        layout.outer_zones = {GROUND, 1}
        layout.zone_paint = {GROUND: look["ground"], 1: look["approach"], 3: look["courtyard"]}
        layout.zone_slot = {GROUND: "ground", 1: "courtyard", 3: "courtyard"}
        _grounds(layout, streams["lighting"], look, (left, top, right, bottom), towers and tower, moat,
                 recipe.get("detail", 1))
        return layout
    return compact(recipe, streams)


def _grounds(layout, rng, look, curtain, tower, moat, detail=1):
    """The moat ring, trees in the grounds and a well in the courtyard."""
    left, top, right, bottom = curtain
    columns, rows = layout.columns, layout.rows
    footprint = (left - (1 if tower else 0), top - (1 if tower else 0), right + (1 if tower else 0), bottom)
    if moat:
        cells = []
        for y in range(rows):
            for x in range(columns):
                gap = max(footprint[0] - x - 1, x - footprint[2], footprint[1] - y - 1, y - footprint[3], -1)
                if 0 <= gap <= 1 and layout.zone[layout.index(x, y)] != 1:
                    cells.append(layout.index(x, y))
        layout.extra_floors.append({"cells": cells, "paint": look["liquid"], "label": look["liquidLabel"],
                                    "order": "over", "slot": "water", "opacity": look["liquidOpacity"]})

    def grounds(px, py):
        x, y = int(px), int(py)
        return (layout.zone[layout.index(x, y)] == GROUND and
                max(footprint[0] - x, x - footprint[2] + 1, footprint[1] - y, y - footprint[3] + 1) >= 3)

    for px, py in scatter(layout, rng, 3.2, grounds, round(40 * detail)):
        place(layout, prop("tree", px, py, 1.6 + rng.random() * 1.2, rotation=rng.random() * 360))
    yard = [(x, y) for y in range(top + 1, bottom - 1) for x in range(left + 1, right - 1)
            if layout.zone[layout.index(x, y)] == 3
            and all(layout.zone[layout.index(x + dx, y + dy)] == 3 for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2))]
    if yard:
        x, y = yard[rng.below(len(yard))]
        place(layout, prop("fountain", x + .5, y + .5, 1.4, block=.6, room=3))
        rng.shuffle(yard)
        # Courtyard life: a cart, hay, barrels and crates.
        for (x, y), slot in zip(yard[1:], ("cart", "hay", "hay", "barrel", "barrel", "crate", "crate")):
            size = {"cart": 1.6, "hay": 1.1}.get(slot, .9)
            place(layout, prop(slot, x + .5, y + .5, size, rotation=rng.choice((0, 90, 180, 270)), room=3))
    _halls(layout, rng)


def _halls(layout, rng):
    """Each castle room dressed after its purpose."""
    for number, room in enumerate(layout.rooms, 1):
        label = room.get("label")
        horizontal = room["width"] >= room["height"]
        if label == "greatHall":
            length = max(1.5, (room["width"] if horizontal else room["height"]) - 3)
            centerpiece(layout, number, "table", min(length, 6), rotation=0 if horizontal else 90,
                        offset=(0, 1) if horizontal else (1, 0))
            furnish(layout, rng, number, "brazier", 2)
        elif label == "throne":
            furnish(layout, rng, number, "brazier", 2)
            furnish(layout, rng, number, "chest", 1, size=1.1)
        elif label == "kitchen":
            centerpiece(layout, number, "table", 1.8, rotation=0 if horizontal else 90)
            furnish(layout, rng, number, "barrel", 2)
        elif label == "stables":
            furnish(layout, rng, number, "hay", 3, size=1.1)
        elif label in ("storehouse", "smithy", "barracks"):
            furnish(layout, rng, number, ("barrel", "crate"), 3)
            if label == "smithy":
                furnish(layout, rng, number, "brazier", 1)
            if label == "barracks":
                centerpiece(layout, number, "table", 1.6, rotation=0 if horizontal else 90)


def temple(recipe, streams):
    """Graph grammar: Temple → Porch, Narthex, Nave(Chapel pairs), Sanctum(Vestries, Treasury); BSP splits the wings."""
    columns, rows, count = recipe["columns"], recipe["rows"], recipe["rooms"]
    if count < 4:
        return compact(recipe, streams)
    rng = streams["rooms"]
    # Rewriting the room program: each rule adds a symmetric pair or one rear room.
    program, extra = {"chapels": 0, "vestries": 0, "treasury": 0}, count - 4
    while extra > 0:
        if extra >= 2 and (program["vestries"] or rng.chance(.75)):
            program["chapels"] += 1; extra -= 2
        elif extra >= 2 and not program["vestries"]:
            program["vestries"] = 1; extra -= 2
        else:
            program["treasury"] = 1; extra -= 1
    largest = min(columns - 4, 45, max(15, round(columns * .6)))
    chapel_h = 3
    nave_min = max(6, program["chapels"] * (chapel_h + 1) + 1)
    treasury_h = 3 if program["treasury"] else 0
    if 2 + 2 + nave_min + 4 + treasury_h > rows - 2 or largest < 11:
        return compact(recipe, streams)
    for attempt in range(0 if recipe.get("_reserved") else LAYOUT_ATTEMPTS):
        # Proportions vary with the seed; later attempts fall back to the smallest ones.
        roomy = attempt < LAYOUT_ATTEMPTS // 2
        width = max(11, largest - (rng.between(0, 4) if roomy else 0))
        width -= (width - 1) % 2  # odd, so the nave sits on the axis
        porch_h, narthex_h, sanctum_h = (rng.between(2, 4), rng.between(2, 4), rng.between(4, 6)) if roomy else (2, 2, 4)
        nave_h = nave_min + (rng.between(0, 3) if roomy else 0)
        height = porch_h + narthex_h + nave_h + sanctum_h + treasury_h
        if height > rows - 2:
            continue
        layout = Layout(columns, rows, "temple")
        left = (columns - width) // 2
        top = (rows - height) // 2
        nave_w = max(5, width // 3 + (rng.choice((-2, 0, 2)) if roomy else 0))
        nave_w -= (nave_w + 1) % 2
        nave_w = min(nave_w, width - 6 - (width - nave_w) % 2)
        wing_w = (width - nave_w) // 2
        nave_x = left + wing_w
        rooms = []
        y = top + height - porch_h
        rooms.append(rect_room(nave_x, y, nave_w, porch_h, label="porch"))
        y -= narthex_h
        rooms.append(rect_room(left, y, width, narthex_h, label="narthex"))
        y -= nave_h
        nave_top = y
        rooms.append(rect_room(nave_x, y, nave_w, nave_h, label="nave"))
        sanctum_y = y - sanctum_h
        rooms.append(rect_room(nave_x, sanctum_y, nave_w, sanctum_h, label="sanctum"))
        if program["chapels"]:
            # Chapels stack along the nave, so each one opens onto it.
            parts = bsp(left, nave_top, wing_w, nave_h, program["chapels"], rng, minimum=chapel_h, axis="horizontal")
            if parts is None:
                continue
            for px, py, pw, ph in sorted(parts, key=lambda part: part[1]):
                # The right wing mirrors the left one across the temple axis.
                mirror = left + width - (px - left) - pw
                rooms.append(rect_room(px, py, pw, ph, label="chapel"))
                rooms.append(rect_room(mirror, py, pw, ph, label="chapel"))
        if program["vestries"]:
            rooms.append(rect_room(left, sanctum_y, wing_w, sanctum_h, label="vestry"))
            rooms.append(rect_room(nave_x + nave_w, sanctum_y, wing_w, sanctum_h, label="vestry"))
        if program["treasury"]:
            tw = max(3, nave_w - 2)
            rooms.append(rect_room(nave_x + (nave_w - tw) // 2, sanctum_y - 3, tw, 3, label="treasury"))
        _rooms_into(layout, rooms)
        door_between(layout, 1, 2, width=3)
        door_between(layout, 2, 3, width=3)
        door_between(layout, 3, 4, width=3)
        # A chapel the BSP placed away from the nave makes the attempt fail and retry.
        if not all(door_between(layout, number, 3 if room["label"] == "chapel" else 4)
                   for number, room in enumerate(rooms, 1) if room["label"] in ("chapel", "vestry", "treasury")):
            continue
        goal = next((number for number, room in enumerate(rooms, 1) if room["label"] == "treasury"), 4)
        if not _roles(layout, 1, goal):
            continue
        layout.role_names = False
        _sanctify(layout, streams["lighting"], theme(recipe), nave_x, nave_top, nave_w, nave_h, left, width)
        return layout
    return compact(recipe, streams)


def _sanctify(layout, rng, look, nave_x, nave_top, nave_w, nave_h, left, width):
    """Two rows of columns along the nave, an altar in the sanctum, statues in the chapels and moss in jungle temples."""
    rooms = layout.rooms
    if nave_w >= 5:
        clear = doorway_cells(layout, 3)
        spacing = look.get("columns", 2)
        for x in (nave_x + 1, nave_x + nave_w - 2):
            for y in range(nave_top + 1, nave_top + nave_h - 1, spacing):
                if (x, y) not in clear:
                    place(layout, prop("column", x + .5, y + .5, .7, room=3, block=.3, blocks="all"))
        # Pews in rows between the columns, split by a central aisle when the nave is wide enough.
        inner = nave_w - 4
        for y in range(nave_top + 2, nave_top + nave_h - 2, 2):
            if inner >= 5:
                half = (inner - 1) / 2
                for cx in (nave_x + 2 + half / 2, nave_x + nave_w - 2 - half / 2):
                    place(layout, prop("pew", cx, y + .5, half, room=3))
            elif inner >= 2:
                place(layout, prop("pew", nave_x + nave_w / 2, y + .5, inner, room=3))
    sanctum = rooms[3]
    place(layout, prop("altar", sanctum["x"] + sanctum["width"] / 2, sanctum["y"] + 1.2,
                       min(3, sanctum["width"] - 2), room=4, block=.5))
    for side in (-1, 1):
        x = sanctum["x"] + sanctum["width"] / 2 + side * min(2.5, sanctum["width"] / 2 - .7)
        place(layout, prop("brazier", x, sanctum["y"] + 1.2, .8, room=4))
    axis = left + width / 2
    for number, room in enumerate(rooms, 1):
        if room["label"] == "chapel":
            outer = room["x"] + .8 if room["cx"] < axis else room["x"] + room["width"] - .8
            facing = 270 if room["cx"] < axis else 90
            place(layout, prop("statue", outer, room["y"] + room["height"] / 2, 1.1, rotation=facing, room=number,
                               block=.4))
            for dy in (-1, 1):
                place(layout, prop("candle", outer + (1 if room["cx"] < axis else -1), room["y"] + room["height"] / 2 + dy,
                                   .5, room=number))
    if look.get("moss"):
        noise = Simplex(rng)
        cells = [key for key in range(layout.columns * layout.rows) if layout.floor[key]
                 and noise.fractal((key % layout.columns) / 5, (key // layout.columns) / 5, 3) > .2]
        if cells:
            layout.extra_floors.append({"cells": cells, "paint": look["moss"], "label": "moss", "order": "over", "slot": "cover",
                                        "opacity": .7, "organic": True})


def _compact_boxes(columns, rows, count):
    """Center a balanced floor plan, growing small keeps instead of stranding them in a corner."""
    choices = []
    for across in range(1, count + 1):
        down = math.ceil(count / across)
        if across * 4 <= columns - 4 and down * 4 <= rows - 4:
            shape_error = abs(math.log((across / down) / (columns / rows)))
            choices.append((shape_error + .15 * (across * down - count), across, down))
    _, across, down = min(choices)
    width, height = min(12, (columns - 4) // across), min(12, (rows - 4) // down)
    left, top = (columns - across * width) // 2, (rows - down * height) // 2
    return [(left + x * width, top + y * height, width, height)
            for y in range(down) for x in (range(across) if y % 2 == 0 else range(across - 1, -1, -1))][:count]


def compact(recipe, streams):
    """A compact keep or chapel, with adjacent rooms and an exact room budget.

    The full grammar remains preferred. This smaller grammar also supports a
    single hall/sanctuary without inventing extra approach or courtyard rooms.
    """
    columns, rows, count = recipe["columns"], recipe["rows"], recipe["rooms"]
    look, kind = theme(recipe), recipe["type"]
    layout = Layout(columns, rows, kind)
    boxes = _compact_boxes(columns, rows, count)
    labels = (["sanctum"] if kind == "temple" else ["throne"]) if count == 1 else (
        ["narthex"] + ["chapel"] * (count - 2) + ["sanctum"] if kind == "temple" else
        ["gatehouse"] + ["hall"] * (count - 2) + ["throne"])
    rooms = [rect_room(*box, label=label) for box, label in zip(boxes, labels)]
    _rooms_into(layout, rooms)
    for number in range(1, count):
        if not door_between(layout, number, number + 1):
            raise DungeonError("The generated layout could not be verified. Try another seed.")
    if not _roles(layout, 1, count):
        raise DungeonError("The generated layout could not be verified. Try another seed.")
    layout.role_names = False
    if kind == "castle":
        layout.extra_floors.append({"box": (0, 0, columns, rows), "paint": look["ground"],
                                    "label": "ground", "slot": "ground", "order": "under", "backdrop": True})
        _halls(layout, streams["lighting"])
    else:
        centerpiece(layout, count, "altar", 1.5, offset=(0, -1))
        for number in range(1, count + 1):
            furnish(layout, streams["lighting"], number, "candle", 1, size=.5)
    return layout
