"""Hexagonal grid geometry shared by scene rules.

``static/gravewright_maps/hex-grid.js`` must give the same answers for
``tests/fixtures/hex-grid.json``.

Lengths are in cells: one cell is the distance between the centers of two
neighboring hexagons, which is also the width of a hexagon between flat sides.
Hexagons use axial coordinates ``(q, r)``. Positions start at the grid origin, the
top left corner of the box around hexagon ``(0, 0)``.

Vertical hexagons point up and form rows; horizontal ones have a flat side up and
form columns. Each orientation is the other with its axes exchanged, so only the
vertical one is written out.
"""

import math

HEX_TYPES = ("hex-vertical", "hex-horizontal")
GRID_TYPES = ("square", *HEX_TYPES)
# From the center to a corner, and between two rows of vertical hexagons.
RADIUS, ROW = 1 / math.sqrt(3), math.sqrt(3) / 2


def center(kind, q, r):
    if kind == "hex-horizontal":
        return center("hex-vertical", r, q)[::-1]
    return .5 + q + r / 2, RADIUS + r * ROW


def at(kind, x, y):
    """The hexagon that contains a point."""
    if kind == "hex-horizontal":
        return at("hex-vertical", y, x)[::-1]
    row = (y - RADIUS) / ROW
    column = x - .5 - row / 2
    third = -row - column
    q, r, s = (math.floor(value + .5) for value in (column, row, third))
    dq, dr, ds = abs(q - column), abs(r - row), abs(s - third)
    # The three rounded coordinates must add up to zero; the least certain one gives way.
    if dq > dr and dq > ds:
        q = -r - s
    elif dr > ds:
        r = -q - s
    return q, r


def distance(a, b):
    """Steps between two hexagons."""
    q, r = a[0] - b[0], a[1] - b[1]
    return (abs(q) + abs(r) + abs(q + r)) // 2


def corners(kind, q, r):
    """The six points where this hexagon meets two others."""
    if kind == "hex-horizontal":
        return [point[::-1] for point in corners("hex-vertical", r, q)]
    x, y = center(kind, q, r)
    side = RADIUS / 2
    return [(x, y - RADIUS), (x + .5, y - side), (x + .5, y + side),
            (x, y + RADIUS), (x - .5, y + side), (x - .5, y - side)]


def _settle(value):
    """Both ends of a corner shared by three hexagons must give the same number."""
    return math.floor(value * 1e6 + .5) / 1e6


def _anchors(kind, size, q, r):
    return corners(kind, q, r) if math.floor(size + .5) % 2 == 0 else [center(kind, q, r)]


def place(kind, size, x, y, width, height):
    """Where a token rests: odd sizes on a center, even sizes where three hexagons meet.

    Takes and returns its top left corner, kept inside the map.
    """
    room_x, room_y, half = max(0, width - size), max(0, height - size), size / 2
    x, y = min(room_x, max(0, x)), min(room_y, max(0, y))
    middle, best, distance = at(kind, x + half, y + half), (x, y), math.inf
    for q in range(middle[0] - 2, middle[0] + 3):
        for r in range(middle[1] - 2, middle[1] + 3):
            for cx, cy in _anchors(kind, size, q, r):
                left, top = _settle(cx - half), _settle(cy - half)
                away = math.hypot(left - x, top - y)
                if 0 <= left <= room_x and 0 <= top <= room_y and away < distance - 1e-6:
                    best, distance = (left, top), away
    return best


def places(kind, size, left, top, right, bottom):
    """Every resting place whose footprint box fits in a rectangle, row by row."""
    if right - left < size or bottom - top < size:
        return
    half, found = size / 2, set()
    # The axis along which the hexagons form lines, and one line more on each side.
    flat = kind == "hex-horizontal"
    near, far, low, high = (left, right, top, bottom) if flat else (top, bottom, left, right)
    for line in range(math.floor((near - RADIUS) / ROW) - 1, math.ceil((far - RADIUS) / ROW) + 2):
        for step in range(math.floor(low - .5 - line / 2) - 1, math.ceil(high - .5 - line / 2) + 2):
            q, r = (line, step) if flat else (step, line)
            for cx, cy in _anchors(kind, size, q, r):
                x, y = _settle(cx - half), _settle(cy - half)
                if x >= left and y >= top and x + size <= right and y + size <= bottom and (x, y) not in found:
                    found.add((x, y))
                    yield x, y


def beside(kind, size, x, y, width, height):
    """The first neighboring place that fits in the map, or the same one."""
    q, r = at(kind, x + size / 2, y + size / 2)
    cx, cy = center(kind, q, r)
    for dq, dr in ((1, 0), (0, 1), (-1, 1), (-1, 0), (0, -1), (1, -1)):
        nx, ny = center(kind, q + dq, r + dr)
        left, top = _settle(x + nx - cx), _settle(y + ny - cy)
        if 0 <= left <= max(0, width - size) and 0 <= top <= max(0, height - size):
            return left, top
    return x, y


def footprint(kind, size, x, y):
    """Hexagons under a token given by its top left corner."""
    cx, cy = x + size / 2, y + size / 2
    q, r = at(kind, cx, cy)
    reach = math.ceil(size / 2 / ROW) + 1
    found = {(q, r)}
    for a in range(q - reach, q + reach + 1):
        for b in range(r - reach, r + reach + 1):
            hx, hy = center(kind, a, b)
            if math.hypot(hx - cx, hy - cy) < size / 2 - 1e-6:
                found.add((a, b))
    return found


def segment_distance(x, y, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    along = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / length)) if length else 0
    return math.hypot(x - ax - along * dx, y - ay - along * dy)
