"""Scalar fields sampled at cell corners and their contours (marching squares).

Organic shapes (cave walls, coasts, thickets, pools) are the zero level of a
field instead of a union of grid cells, so their outlines cut through cells at
any angle. A cell counts as inside when its center lies inside the drawn contour,
and two neighbouring cells are joined when the step between their centers crosses
no contour segment, which is exactly the test a token's movement makes.
"""

import math

OUTSIDE = -1.0


class Field:
    def __init__(self, columns, rows, value=OUTSIDE):
        self.columns, self.rows = columns, rows
        self.width = columns + 1
        self.values = [value] * (self.width * (rows + 1))

    def at(self, i, j):
        return self.values[j * self.width + i]

    def raise_to(self, i, j, value):
        key = j * self.width + i
        if value > self.values[key]:
            self.values[key] = value

    def corners(self, cx, cy, reach):
        """Corner coordinates within ``reach`` of a point, clipped to the map."""
        for j in range(max(0, math.floor(cy - reach)), min(self.rows, math.ceil(cy + reach)) + 1):
            for i in range(max(0, math.floor(cx - reach)), min(self.columns, math.ceil(cx + reach)) + 1):
                yield i, j

    def disc(self, cx, cy, radius, noise=None, offset=0.0, wobble=.3):
        """A blob: 1 at its center, 0 on a rim whose radius follows polar noise."""
        for i, j in self.corners(cx, cy, radius * (1 + wobble + .15) + 1):
            dx, dy = i - cx, j - cy
            rim = radius
            if noise is not None:
                angle = math.atan2(dy, dx)
                rim *= 1 + wobble * noise.noise(offset + math.cos(angle) * 1.3, offset + math.sin(angle) * 1.3) \
                    + wobble * .4 * noise.noise(offset * 2 + math.cos(angle) * 3.1, math.sin(angle) * 3.1 - offset)
            self.raise_to(i, j, 1 - math.hypot(dx, dy) / max(.5, rim))

    def stroke(self, points, widths):
        """A tube along a polyline whose radius at each point is given in ``widths``."""
        for index in range(len(points) - 1):
            (ax, ay), (bx, by) = points[index], points[index + 1]
            wa, wb = widths[index], widths[index + 1]
            reach = max(wa, wb) + 1
            left, right = min(ax, bx) - reach, max(ax, bx) + reach
            top, bottom = min(ay, by) - reach, max(ay, by) + reach
            dx, dy = bx - ax, by - ay
            length = dx * dx + dy * dy
            for j in range(max(0, math.floor(top)), min(self.rows, math.ceil(bottom)) + 1):
                for i in range(max(0, math.floor(left)), min(self.columns, math.ceil(right)) + 1):
                    t = 0.0 if length == 0 else max(0.0, min(1.0, ((i - ax) * dx + (j - ay) * dy) / length))
                    distance = math.hypot(i - ax - t * dx, j - ay - t * dy)
                    radius = wa + (wb - wa) * t
                    self.raise_to(i, j, 1 - distance / radius)

    def add(self, function):
        """Add ``function(i, j)`` to every corner (noise, falloff, pillars)."""
        width = self.width
        for j in range(self.rows + 1):
            for i in range(width):
                self.values[j * width + i] += function(i, j)

    def seal(self, margin=0):
        """Force the map border (and ``margin`` corners inside it) outside, so contours close."""
        for j in range(self.rows + 1):
            for i in range(self.width):
                if min(i, j, self.columns - i, self.rows - j) <= margin:
                    key = j * self.width + i
                    self.values[key] = min(self.values[key], OUTSIDE)

    def center(self, x, y):
        return (self.at(x, y) + self.at(x + 1, y) + self.at(x, y + 1) + self.at(x + 1, y + 1)) / 4

    def inside(self, x, y):
        """Whether the cell's center lies inside the contour that ``loops`` draws."""
        if not (0 <= x < self.columns and 0 <= y < self.rows):
            return False
        values, width = self.values, self.width
        segments = cell_segments(values, width, x, y, lambda key: values[key] > 0)
        if segments is None:
            return values[y * width + x] > 0
        point = _pointer(values, width)
        cx, cy = x + .5, y + .5
        for start, end in segments:
            (ax, ay), (bx, by) = point(start), point(end)
            if (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) <= 0:
                return False
        return True

    def joined(self, x, y, nx, ny):
        """Whether a step between two neighbouring cell centers crosses no contour segment."""
        values, width = self.values, self.width
        point = _pointer(values, width)
        a, b = (x + .5, y + .5), (nx + .5, ny + .5)
        for cx, cy in ((x, y), (nx, ny)):
            for start, end in cell_segments(values, width, cx, cy, lambda key: values[key] > 0) or ():
                if _crosses(a, b, point(start), point(end)):
                    return False
        return True

    def regions(self, cells=None):
        """Groups of inside cells joined through open sides."""
        columns = self.columns
        inside = cells if cells is not None else {(x, y) for y in range(self.rows) for x in range(columns)
                                                  if self.inside(x, y)}
        seen, groups = set(), []
        for start in sorted(inside, key=lambda cell: (cell[1], cell[0])):
            if start in seen:
                continue
            group, stack = [start], [start]
            seen.add(start)
            while stack:
                x, y = stack.pop()
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if (nx, ny) in inside and (nx, ny) not in seen and self.joined(x, y, nx, ny):
                        seen.add((nx, ny))
                        stack.append((nx, ny))
                        group.append((nx, ny))
            groups.append(group)
        return groups

    def drop(self, cells, keep):
        """Push the corners of removed cells outside unless a kept cell uses them."""
        used = {(x + dx, y + dy) for x, y in keep for dx in (0, 1) for dy in (0, 1)}
        for x, y in cells:
            for i, j in ((x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)):
                if (i, j) not in used:
                    key = j * self.width + i
                    self.values[key] = min(self.values[key], OUTSIDE)

    def loops(self, smallest=1.2):
        """Closed contours of the zero level; outer outlines have a positive area, holes a negative one.

        Specks smaller than ``smallest`` cells (and holes a quarter of that) are left out.
        """
        result = []
        for loop in iso_loops(self.values, self.columns, self.rows, lambda key: self.values[key] > 0):
            size = _area(loop)
            if size >= smallest or size < 0 and -size >= smallest / 4:
                result.append(loop)
        return result


def _pointer(values, width):
    def point(key):
        kind, i, j = key
        if kind == "h":
            a, b = values[j * width + i], values[j * width + i + 1]
            t = .5 if a == b else max(0.0, min(1.0, a / (a - b)))
            return (round(i + t, 4), float(j))
        a, b = values[j * width + i], values[(j + 1) * width + i]
        t = .5 if a == b else max(0.0, min(1.0, a / (a - b)))
        return (float(i), round(j + t, 4))
    return point


def cell_segments(values, width, x, y, inside):
    """The contour segments of one cell, inside on their right; ``None`` when no contour crosses it."""
    tl, tr = inside(y * width + x), inside(y * width + x + 1)
    br, bl = inside((y + 1) * width + x + 1), inside((y + 1) * width + x)
    if tl == tr == br == bl:
        return None
    top, right, bottom, left = ("h", x, y), ("v", x + 1, y), ("h", x, y + 1), ("v", x, y)
    point = _pointer(values, width)
    states = (tl, tr, br, bl)
    if tl and br and not tr and not bl or tr and bl and not tl and not br:
        center = (values[y * width + x] + values[y * width + x + 1] + values[(y + 1) * width + x]
                  + values[(y + 1) * width + x + 1]) > 0
        if tl:  # TL and BR inside
            pairs = [(left, bottom), (right, top)] if center else [(left, top), (right, bottom)]
        else:   # TR and BL inside
            pairs = [(top, left), (bottom, right)] if center else [(top, right), (bottom, left)]
        return [_orient(pair, states, x, y, point, cut) for pair, cut in zip(pairs, _cut_corners(states, center))]
    crossing = [key for key, a, b in ((top, tl, tr), (right, tr, br), (bottom, br, bl), (left, bl, tl)) if a != b]
    return [_orient((crossing[0], crossing[1]), states, x, y, point)]


def iso_loops(values, columns, rows, inside):
    """Marching squares over ``(columns + 1) × (rows + 1)`` corner values.

    Segments keep the inside on their right (y grows downwards), which gives
    outer loops a positive shoelace area. Saddles follow the cell center.
    """
    width = columns + 1
    point = _pointer(values, width)
    following = {}
    for y in range(rows):
        for x in range(columns):
            for start, end in cell_segments(values, width, x, y, inside) or ():
                following[start] = end
    loops = []
    while following:
        start = min(following)
        loop, key = [], start
        while key in following:
            loop.append(point(key))
            key = following.pop(key)
        if len(loop) >= 3:
            loops.append(loop)
    return loops


def _cut_corners(states, center):
    """For a saddle, the corner each of its two segments cuts off (TL, TR, BR, BL indices)."""
    tl = states[0]
    if tl:
        return (3, 1) if center else (0, 2)
    return (0, 2) if center else (1, 3)


def _orient(pair, states, x, y, point, cut=None):
    """Return the pair ordered so the inside corners are on the segment's right."""
    corners = ((x, y, states[0]), (x + 1, y, states[1]), (x + 1, y + 1, states[2]), (x, y + 1, states[3]))
    (ax, ay), (bx, by) = point(pair[0]), point(pair[1])
    dx, dy = bx - ax, by - ay
    # A saddle segment is judged by the corner it cuts off; otherwise the corner
    # farthest from the segment decides the side reliably.
    best = corners[cut] if cut is not None else max(
        corners, key=lambda corner: abs(dx * (corner[1] - ay) - dy * (corner[0] - ax)))
    side = dx * (best[1] - ay) - dy * (best[0] - ax)
    return pair if (side > 0) == best[2] else (pair[1], pair[0])


def _crosses(p1, p2, q1, q2):
    """Whether two segments meet, touching included."""
    def orientation(a, b, c):
        value = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return 0 if abs(value) < 1e-12 else 1 if value > 0 else -1

    def between(a, b, c):
        return (min(a[0], b[0]) - 1e-12 <= c[0] <= max(a[0], b[0]) + 1e-12
                and min(a[1], b[1]) - 1e-12 <= c[1] <= max(a[1], b[1]) + 1e-12)

    o1, o2, o3, o4 = orientation(p1, p2, q1), orientation(p1, p2, q2), orientation(q1, q2, p1), orientation(q1, q2, p2)
    if o1 != o2 and o3 != o4:
        return True
    return ((o1 == 0 and between(p1, p2, q1)) or (o2 == 0 and between(p1, p2, q2))
            or (o3 == 0 and between(q1, q2, p1)) or (o4 == 0 and between(q1, q2, p2)))


def _area(loop):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(loop, loop[1:] + loop[:1])) / 2
