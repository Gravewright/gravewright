"""Planned objects (trees, rocks, barrels, columns, altars...) and where generators put them.

An object is drawn only from its material slot: when the GM chose no image or
family for a slot, its objects are left out and the map keeps its basic layout.
``block`` is the radius of an outline that stops movement; ``glow`` lights a
placed object (braziers, lamps, candles).
"""

import math

from .graphs import poisson_disk

# Lights carried by objects, as (color, radius, animation).
GLOWS = {"brazier": ("#ffae5c", 3.5, "fire"), "lamp": ("#ffd9a0", 4.0, "torch"), "candle": ("#ffe7b8", 1.8, "candle")}


def prop(slot, x, y, size, *, rotation=0.0, room=None, block=None, blocks=None, glow=None):
    item = {"slot": slot, "x": round(x, 4), "y": round(y, 4), "size": round(size, 4), "rotation": round(rotation % 360, 2),
            "room": room}
    if block:
        item["block"] = round(block, 4)
    if blocks:
        item["blocks"] = blocks
    if isinstance(glow, dict):
        item["glow"] = {"intensity": .6, **glow}
    elif slot in GLOWS:
        color, radius, animation = GLOWS[slot]
        item["glow"] = {"color": color, "radius": round(radius * (glow or 1), 3), "animation": animation,
                        "intensity": .75}
    return item


def place(layout, item):
    """Add an object unless another one already stands on its cell; returns whether it was added."""
    cell = (int(item["x"]), int(item["y"]))
    if cell in layout.prop_cells or not layout.is_floor(*cell):
        return False
    layout.prop_cells.add(cell)
    layout.props.append(item)
    return True


def scatter(layout, rng, radius, accept, limit, area=None):
    """Poisson-disk points over the map (or a box) where ``accept(x, y)`` holds and no object stands."""
    left, top, width, height = area or (0, 0, layout.columns, layout.rows)
    points = poisson_disk(width, height, radius, rng,
                          lambda px, py: (int(px + left), int(py + top)) not in layout.prop_cells
                          and accept(px + left, py + top), limit=max(limit * 6, 200))
    return [(px + left, py + top) for px, py in points][:max(0, limit)]


def rim_cells(layout, room, number, keep_clear=()):
    """A rectangular room's inner ring as ``(x, y, rotation)``; objects face the room."""
    x0, y0, width, height = room["x"], room["y"], room["width"], room["height"]
    result = []
    for x in range(x0 + 1, x0 + width - 1):
        result += [(x, y0, 180.0), (x, y0 + height - 1, 0.0)]
    for y in range(y0 + 1, y0 + height - 1):
        result += [(x0, y, 90.0), (x0 + width - 1, y, 270.0)]
    clear = set(keep_clear)
    return [(x, y, rotation) for x, y, rotation in result
            if (x, y) not in clear and layout.is_floor(x, y) and layout.room_of[layout.index(x, y)] == number]


def corner_cells(layout, number):
    """A rectangular room's four corner cells as ``(x, y, rotation)``, facing into the room."""
    room = layout.rooms[number - 1]
    x0, y0, x1, y1 = room["x"], room["y"], room["x"] + room["width"] - 1, room["y"] + room["height"] - 1
    return [(x, y, rotation) for x, y, rotation in ((x0, y0, 135.0), (x1, y0, 225.0), (x1, y1, 315.0), (x0, y1, 45.0))
            if layout.is_floor(x, y) and layout.room_of[layout.index(x, y)] == number]


def doorway_cells(layout, number):
    """Cells of a room next to any opening, door or socket; objects keep them clear."""
    room = layout.rooms[number - 1]
    clear = set()
    edges = [door["edge"] for door in layout.doors]
    edges += [socket["edge"] for connection in layout.connections for socket in connection["sockets"]]
    edges += list(layout.open_edges)
    x0, y0, x1, y1 = room["x"] - 1, room["y"] - 1, room["x"] + room["width"] + 1, room["y"] + room["height"] + 1
    for ax, ay, bx, by in edges:
        if not (x0 <= ax <= x1 and y0 <= ay <= y1):
            continue
        for x in range(min(ax, bx) - 1, max(ax, bx) + 1):
            for y in range(min(ay, by) - 1, max(ay, by) + 1):
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        clear.add((x + dx, y + dy))
    return clear


def furnish(layout, rng, number, slots, count, size=.9, keep_clear=(), **extra):
    """Up to ``count`` objects against a rectangular room's walls, away from its openings.

    ``slots`` is one slot or a sequence to pick from for each object (barrels or crates).
    """
    room = layout.rooms[number - 1]
    choices = (slots,) if isinstance(slots, str) else tuple(slots)
    cells = rim_cells(layout, room, number, doorway_cells(layout, number) | set(keep_clear))
    rng.shuffle(cells)
    chosen = []
    for x, y, rotation in cells:
        if len(chosen) >= count:
            break
        if any(abs(x - item["x"] + .5) <= 1 and abs(y - item["y"] + .5) <= 1 for item in chosen):
            continue
        item = prop(choices[rng.below(len(choices))], x + .5, y + .5, size, rotation=rotation, room=number, **extra)
        if place(layout, item):
            chosen.append(item)
    return chosen


def centerpiece(layout, number, slot, size, rotation=0.0, offset=(0, 0), **extra):
    """An object near a room's center, never on the center cell itself (lights and tokens use it)."""
    room = layout.rooms[number - 1]
    cx, cy = room["x"] + room["width"] // 2 + offset[0], room["y"] + room["height"] // 2 + offset[1]
    if offset == (0, 0):
        cx += 1 if room["width"] >= room["height"] else 0
        cy += 0 if room["width"] >= room["height"] else 1
    if not (layout.is_floor(cx, cy) and layout.room_of[layout.index(cx, cy)] == number):
        return None
    if (cx, cy) in doorway_cells(layout, number):
        return None
    item = prop(slot, cx + .5, cy + .5, size, rotation=rotation, room=number, **extra)
    return item if place(layout, item) else None


def colonnade(layout, number, slot="column", spacing=2, inset=2, size=.7):
    """Two rows of columns along a rectangular room's longer axis, leaving its middle free."""
    room = layout.rooms[number - 1]
    x0, y0, width, height = room["x"], room["y"], room["width"], room["height"]
    if min(width, height) < 2 * inset + 3:
        return []
    clear = doorway_cells(layout, number)
    result = []
    if width >= height:
        rows = (y0 + inset, y0 + height - 1 - inset)
        cells = [(x, y) for y in rows for x in range(x0 + inset, x0 + width - inset, spacing)]
    else:
        cols = (x0 + inset, x0 + width - 1 - inset)
        cells = [(x, y) for x in cols for y in range(y0 + inset, y0 + height - inset, spacing)]
    center = (x0 + width // 2, y0 + height // 2)
    for x, y in cells:
        if (x, y) in clear or (x, y) == center:
            continue
        item = prop(slot, x + .5, y + .5, size, room=number, block=size * .42, blocks="all")
        if place(layout, item):
            result.append(item)
    return result


def facing(dx, dy):
    """The rotation that turns an image's bottom edge toward ``(dx, dy)``."""
    return math.degrees(math.atan2(-dx, dy)) % 360


def settle(layout):
    """Keep blocking objects where they cannot cut a route.

    An object that stops movement must stand in open floor (all eight neighbours
    walkable), away from every room's center and every mechanism; otherwise it
    keeps its image but loses its collision.
    """
    from .verify import center_cell
    centers = [center_cell(room) for room in layout.rooms]
    busy = {tuple(item["cell"]) for item in layout.mechanisms} | {(region["x"], region["y"]) for region in layout.regions}
    kept = []
    for item in layout.props:
        if item.get("block"):
            x, y = int(item["x"]), int(item["y"])
            open_floor = all(layout.is_floor(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
            # A thin column may stand diagonally next to a room's center; anything wider keeps a ring free.
            near = (lambda dx, dy: abs(dx) + abs(dy) <= 1) if item.get("blocks") == "all" else \
                (lambda dx, dy: max(abs(dx), abs(dy)) <= 1)
            clear = not any(near(x - cx, y - cy) for cx, cy in centers) and (x, y) not in busy
            if not (open_floor and clear):
                item = {key: value for key, value in item.items() if key not in ("block", "blocks")}
        kept.append(item)
    layout.props = kept


def omit(layout, slots):
    """Leave out the optional features the GM unchecked, after planning, so nothing else moves."""
    if not slots:
        return
    left_out = set(slots)
    layout.props = [item for item in layout.props if item["slot"] not in left_out]
    layout.glows = [item for item in layout.glows if item.get("slot") not in left_out]
    layout.extra_floors = [extra for extra in layout.extra_floors
                           if extra.get("slot") not in left_out]
