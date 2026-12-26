"""What a player's board leaves uncovered, computed on the server.

This mirrors ``visibility-polygon.js``: the same rays, the same blocking rules and
the same walls the player receives. The shared scenarios in
``tests/fixtures/token-sight.json`` are produced by the browser code and keep both
in step. Coordinates are board pixels.
"""
import numpy as np

TURN = 2 * np.pi
BASE_ANGLES = np.arange(128) * TURN / 128
OFFSET = 1e-5
# Two walls sharing an endpoint must not leak through rounding at the exact corner.
CORNER = 1e-9
PAIRS = 400_000
# Narrower openings than this many pixels never show on the player's board.
SLIVER = 1.0


class Occluders:
    """Walls that stop one channel, ready to answer rays from any source."""

    def __init__(self, walls):
        rows = [(w["x1"], w["y1"], w["x2"], w["y2"],
                 -np.inf if w.get("vertical_bottom") is None else w["vertical_bottom"],
                 np.inf if w.get("vertical_top") is None else w["vertical_top"]) for w in walls]
        self.rows = np.array(rows, dtype=float).reshape(-1, 6)

    @classmethod
    def for_sight(cls, walls):
        return cls([w for w in walls if w.get("door_state") != "open"
                    and w.get("blocks_sight") != 0 and w.get("vision_behavior") != "pass"])

    @classmethod
    def for_light(cls, walls):
        return cls([w for w in walls if w.get("door_state") != "open"
                    and w.get("blocks_light") != 0 and w.get("light_behavior") != "pass"])

    def near(self, x, y, radius, elevation):
        x1, y1, x2, y2, bottom, top = self.rows.T
        return self.rows[(elevation >= bottom) & (elevation <= top)
                         & (np.maximum(x1, x2) >= x - radius) & (np.minimum(x1, x2) <= x + radius)
                         & (np.maximum(y1, y2) >= y - radius) & (np.minimum(y1, y2) <= y + radius), :4]


def polygon(source, radius, occluders):
    """Ordered boundary points around ``source``; a cone also starts and ends at it."""
    x, y = source["x"], source["y"]
    walls = occluders.near(x, y, radius, source.get("elevation") or 0)
    first = np.arctan2(walls[:, 1] - y, walls[:, 0] - x)
    last = np.arctan2(walls[:, 3] - y, walls[:, 2] - x)
    ends = np.concatenate([first, last])
    angles = np.concatenate([BASE_ANGLES, ends - OFFSET, ends, ends + OFFSET])
    width = source.get("angle")
    width = 360 if width is None else width
    cone = width < 360
    if cone:
        direction, half = np.radians(source.get("rotation") or 0), np.radians(width) / 2
        angles = np.concatenate([angles, [direction - half, direction + half]])
        angles = angles[np.abs(_relative(angles, direction)) <= half + 1e-9]
    angles = np.sort(angles % TURN)
    distance = _cast(x, y, angles, radius, walls, first, last)
    if cone:
        order = np.argsort(_relative(angles, direction), kind="stable")
        angles, distance = angles[order], distance[order]
    points = np.column_stack([x + np.cos(angles) * distance, y + np.sin(angles) * distance])
    return np.vstack([[x, y], points, [x, y]]) if cone else points


def _relative(angles, direction):
    return np.arctan2(np.sin(angles - direction), np.cos(angles - direction))


def _cast(x, y, angles, radius, walls, first, last):
    """Distance along each sorted ray, testing a wall only against rays it can meet."""
    distance = np.full(len(angles), float(radius))
    if not len(walls) or not len(angles):
        return distance
    dx, dy = np.cos(angles), np.sin(angles)
    span = np.arctan2(np.sin(last - first), np.cos(last - first))
    start = np.where(span >= 0, first, last) - 2 * OFFSET
    span = np.abs(span) + 4 * OFFSET
    # A source standing on the wall's line has no reliable side: test every ray.
    around = span > np.pi - 1e-3
    start = start % TURN
    twice = np.concatenate([angles, angles + TURN])
    low = np.where(around, 0, np.searchsorted(twice, start, "left"))
    high = np.where(around, len(angles), np.searchsorted(twice, start + span, "right"))
    counts = high - low
    ox, oy = walls[:, 0] - x, walls[:, 1] - y
    sx, sy = walls[:, 2] - walls[:, 0], walls[:, 3] - walls[:, 1]
    offset = ox * sy - oy * sx
    groups = np.cumsum(counts) // PAIRS
    for group in range(groups[-1] + 1):
        chosen = np.flatnonzero(groups == group)
        if not len(chosen):
            continue
        size = counts[chosen]
        wall = np.repeat(chosen, size)
        ray = (np.arange(len(wall)) - np.repeat(np.cumsum(size) - size, size) + low[wall]) % len(angles)
        rx, ry = dx[ray], dy[ray]
        cross = rx * sy[wall] - ry * sx[wall]
        crossing = np.abs(cross) >= 1e-10
        cross = np.where(crossing, cross, 1)
        along = offset[wall] / cross
        across = (ox[wall] * ry - oy[wall] * rx) / cross
        hit = crossing & (along >= 0) & (across >= -CORNER) & (across <= 1 + CORNER)
        np.minimum.at(distance, ray[hit], along[hit])
    return distance


def reveals(source, points, squares):
    """Which squares ``(center x, center y, half side)`` the polygon uncovers in part."""
    squares = np.asarray(squares, dtype=float).reshape(-1, 3)
    cx, cy, half = squares.T
    sx, sy = source["x"] - cx, source["y"] - cy
    result = np.zeros(len(squares), dtype=bool)
    if not len(squares) or not len(points):
        return result
    following = np.roll(points, -1, axis=0)
    a = points - (source["x"], source["y"])
    b = following - (source["x"], source["y"])
    opening = np.abs(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(axis=1)))
    # A source standing on a wall sees nothing past it, not even its own square.
    wide = (opening > 0) & (np.maximum(np.hypot(*a.T), np.hypot(*b.T)) >= SLIVER)
    a, b, opening = a[wide], b[wide], opening[wide]
    limit = max(PAIRS // max(1, len(a)), 1)
    for begin in range(0, len(squares), limit):
        part = slice(begin, begin + limit)
        hit = _meets(sx[part, None], sy[part, None], half[part, None], a, b)
        reach = np.maximum(np.hypot(sx[part], sy[part]), half[part])
        result[part] = (hit * opening).sum(axis=1) * reach >= SLIVER
    return result


def _meets(sx, sy, half, a, b):
    """Separating-axis test between squares at the origin and triangles source, a, b."""
    ax, ay, bx, by = a[:, 0], a[:, 1], b[:, 0], b[:, 1]
    hit = ((sx + np.minimum(0, np.minimum(ax, bx)) < half) & (sx + np.maximum(0, np.maximum(ax, bx)) > -half)
           & (sy + np.minimum(0, np.minimum(ay, by)) < half) & (sy + np.maximum(0, np.maximum(ay, by)) > -half))
    turn = ax * by - ay * bx
    for ex, ey, other in ((ax, ay, turn), (bx, by, -turn)):
        base = ex * sy - ey * sx
        reach = half * (np.abs(ex) + np.abs(ey))
        hit &= (base + np.minimum(0, other) < reach) & (base + np.maximum(0, other) > -reach)
    ex, ey = bx - ax, by - ay
    base = ex * (sy + ay) - ey * (sx + ax)
    other = ey * ax - ex * ay
    reach = half * (np.abs(ex) + np.abs(ey))
    return hit & (base + np.minimum(0, other) < reach) & (base + np.maximum(0, other) > -reach)
