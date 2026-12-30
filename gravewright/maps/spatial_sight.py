"""Bounded 2.5D line tests. XY is scene pixels; Z is the scene's physical unit.

Convex footprints and holes have closed, opaque edges. The midpoint of every
interval formed by polygon edges and slab planes is tested, rather than stepping
along a ray: thin ceilings cannot be skipped. This module never authorizes data.
"""
import math

EPSILON = 1e-8


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def inside(point, polygon, *, strict=False):
    signs = [cross((b[0] - a[0], b[1] - a[1]), (point[0] - a[0], point[1] - a[1]))
             for a, b in zip(polygon, polygon[1:] + polygon[:1])]
    return (all(value > EPSILON for value in signs) or all(value < -EPSILON for value in signs)
            if strict else all(value >= -EPSILON for value in signs) or all(value <= EPSILON for value in signs))


def intersection(a, b, c, d):
    """The closed segment intersection parameter, including collinear contact."""
    direction, edge = (b[0] - a[0], b[1] - a[1]), (d[0] - c[0], d[1] - c[1])
    offset = c[0] - a[0], c[1] - a[1]
    determinant = cross(direction, edge)
    if abs(determinant) <= EPSILON:
        if abs(cross(offset, direction)) > EPSILON:
            return None
        norm = sum(value * value for value in direction)
        if norm <= EPSILON:
            length = math.hypot(*edge)
            return 0 if length and abs(cross(offset, edge)) <= EPSILON and min(c[0], d[0]) - EPSILON <= a[0] <= max(c[0], d[0]) + EPSILON and min(c[1], d[1]) - EPSILON <= a[1] <= max(c[1], d[1]) + EPSILON else None
        values = [((p[0] - a[0]) * direction[0] + (p[1] - a[1]) * direction[1]) / norm for p in (c, d)]
        low, high = max(0, min(values)), min(1, max(values))
        return low if low <= high + EPSILON else None
    along, across = cross(offset, edge) / determinant, cross(offset, direction) / determinant
    return min(1, max(0, along)) if -EPSILON <= along <= 1 + EPSILON and -EPSILON <= across <= 1 + EPSILON else None


def point_at(a, b, value):
    return tuple(left + (right - left) * value for left, right in zip(a, b))


def surface_blocks(a, b, surface, channel="vision"):
    if not surface.get("enabled", True) or surface["channels"][channel] == "pass":
        return False
    low, high = surface["bottom"], surface["top"]
    if max(a[2], b[2]) < low - EPSILON or min(a[2], b[2]) > high + EPSILON:
        return False
    # A convex opening contains the entire slab segment when it contains both
    # ends. This exact early exit avoids repeated edge tests for broad apertures.
    if surface["openings"]:
        start, finish = 0.0, 1.0
        if abs(b[2] - a[2]) > EPSILON:
            cuts = [(height - a[2]) / (b[2] - a[2]) for height in (low, high)]
            start, finish = max(0, min(cuts)), min(1, max(cuts))
        entry, exit = point_at(a, b, start), point_at(a, b, finish)
        if start <= finish and any(inside(entry, hole, strict=True) and inside(exit, hole, strict=True)
                                   for hole in surface["openings"]):
            return False
    values = {0.0, 1.0}
    if abs(b[2] - a[2]) > EPSILON:
        values.update((height - a[2]) / (b[2] - a[2]) for height in (low, high)
                      if 0 <= (height - a[2]) / (b[2] - a[2]) <= 1)
    for polygon in [surface["polygon"], *surface["openings"]]:
        for c, d in zip(polygon, polygon[1:] + polygon[:1]):
            value = intersection(a, b, c, d)
            if value is not None:
                values.add(value)
    values = sorted(values)
    samples = values + [(left + right) / 2 for left, right in zip(values, values[1:])]
    for value in samples:
        point = point_at(a, b, value)
        if (low - EPSILON <= point[2] <= high + EPSILON and inside(point, surface["polygon"])
                and not any(inside(point, hole, strict=True) for hole in surface["openings"])):
            return True
    return False


def wall_blocks(a, b, wall, channel="vision", interval=(-math.inf, math.inf)):
    if wall.get("door_state") == "open" or wall.get(channel + "_behavior", "block") == "pass":
        return False
    value = intersection(a, b, (wall["x1"], wall["y1"]), (wall["x2"], wall["y2"]))
    if value is None:
        return False
    low = interval[0] if wall.get("vertical_bottom") is None else wall["vertical_bottom"]
    high = interval[1] if wall.get("vertical_top") is None else wall["vertical_top"]
    direction = b[0] - a[0], b[1] - a[1]
    edge = wall["x2"] - wall["x1"], wall["y2"] - wall["y1"]
    if abs(cross(direction, edge)) <= EPSILON:
        norm = sum(component * component for component in direction)
        if norm <= EPSILON:
            return max(a[2], b[2]) >= low - EPSILON and min(a[2], b[2]) <= high + EPSILON
        times = [((wall["x" + str(index)] - a[0]) * direction[0]
                  + (wall["y" + str(index)] - a[1]) * direction[1]) / norm for index in (1, 2)]
        values = [a[2] + (b[2] - a[2]) * t for t in (max(0, min(times)), min(1, max(times)))]
        return max(values) >= low - EPSILON and min(values) <= high + EPSILON
    z = a[2] + (b[2] - a[2]) * value
    return low - EPSILON <= z <= high + EPSILON
