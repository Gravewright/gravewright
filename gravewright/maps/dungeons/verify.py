"""Geometric verification of a generated dungeon before it is returned."""

import math


def _orientation(a, b, c):
    value = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return 0 if abs(value) < 1e-12 else 1 if value > 0 else -1


def _on_segment(a, b, c):
    return min(a[0], b[0]) - 1e-12 <= c[0] <= max(a[0], b[0]) + 1e-12 and min(a[1], b[1]) - 1e-12 <= c[1] <= max(a[1], b[1]) + 1e-12


def crosses(p1, p2, q1, q2):
    """Whether two segments meet, touching included (a conservative block)."""
    o1, o2 = _orientation(p1, p2, q1), _orientation(p1, p2, q2)
    o3, o4 = _orientation(q1, q2, p1), _orientation(q1, q2, p2)
    if o1 != o2 and o3 != o4:
        return True
    return ((o1 == 0 and _on_segment(p1, p2, q1)) or (o2 == 0 and _on_segment(p1, p2, q2))
            or (o3 == 0 and _on_segment(q1, q2, p1)) or (o4 == 0 and _on_segment(q1, q2, p2)))


def _blocker(segments):
    """A test for steps between neighbouring cell centers that cross a segment."""
    buckets = {}
    for start, end in segments:
        for y in range(math.floor(min(start[1], end[1])) - 1, math.floor(max(start[1], end[1])) + 1):
            for x in range(math.floor(min(start[0], end[0])) - 1, math.floor(max(start[0], end[0])) + 1):
                buckets.setdefault((x, y), []).append((start, end))

    def blocked(cell, other):
        a, b = (cell[0] + .5, cell[1] + .5), (other[0] + .5, other[1] + .5)
        seen = set()
        for key in (cell, other):
            for segment in buckets.get(key, ()):
                if segment not in seen:
                    seen.add(segment)
                    if crosses(a, b, *segment):
                        return True
        return False

    return blocked


def reachable(layout, segments, start):
    """Walkable cells a token reaches from ``start`` without crossing a segment."""
    blocked = _blocker(segments)
    if not layout.is_floor(*start):
        return set()
    reached, stack = {start}, [start]
    while stack:
        cell = stack.pop()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            other = (cell[0] + dx, cell[1] + dy)
            if other not in reached and layout.is_floor(*other) and not blocked(cell, other):
                reached.add(other)
                stack.append(other)
    return reached


def _blocking(walls):
    return [((wall["x1"], wall["y1"]), (wall["x2"], wall["y2"])) for wall in walls
            if wall.get("behavior", {}).get("movement") != "pass"]


def unreachable_rooms(layout, walls):
    """Rooms a token cannot reach from the entrance with every door open.

    Movement goes between the centers of neighboring walkable cells and is
    blocked whenever that step crosses a wall segment.
    """
    entrance = next(room for room in layout.rooms if room["role"] == "entrance")
    reached = reachable(layout, _blocking(walls), center_cell(entrance))
    return [index for index, room in enumerate(layout.rooms) if center_cell(room) not in reached]


def puzzle_solution(layout, walls, doors):
    """Walk the puzzle: locked and secret doors block until a plate opens them.

    Returns the plates in the order they open their doors, or ``None`` when the
    goal stays out of reach or a lock can be bypassed before its plate.
    """
    entrance = center_cell(next(room for room in layout.rooms if room["role"] == "entrance"))
    goal = center_cell(next(room for room in layout.rooms if room["role"] == "goal"))
    base = _blocking(walls)
    closed = {door["id"]: ((door["x1"], door["y1"]), (door["x2"], door["y2"])) for door in doors
              if door["state"] == "locked" or door.get("presentation") == "secret"}
    plates = {}
    for item in layout.mechanisms:
        plates.setdefault(layout.doors[item["door"]]["id"], []).append(tuple(item["cell"]))
    order, first = [], True
    while True:
        reached = reachable(layout, base + list(closed.values()), entrance)
        if first and any(item["label"] == "plate" for item in layout.mechanisms) and goal in reached:
            return None
        first = False
        opened = sorted(door for door, cells in plates.items() if door in closed and any(cell in reached for cell in cells))
        if not opened:
            return order if goal in reached else None
        for door in opened:
            del closed[door]
            order.append(door)


def center_cell(room):
    if "anchor" in room:
        return tuple(room["anchor"])
    if "radius" in room:
        return (room["cx"], room["cy"])
    return (room["x"] + room["width"] // 2, room["y"] + room["height"] // 2)
