"""Organic carving shared by caves and cave passages.

Chambers are blobs whose radius follows polar noise; tunnels follow an A* route
over a noise field, so they meander, and are carved with a brush whose width
changes along the way. A band around the carved skeleton is roughened and
settled by a cellular automaton, which leaves alcoves and irregular walls while
the protected core keeps every chamber connected.
"""

import math

from .layout import CORRIDOR

# A tunnel brush never drops below a plus shape, so passages stay at least two
# cells wide after the outline is rounded.
MIN_BRUSH, MAX_BRUSH = 1.0, 1.75


def blob(layout, chamber, noise, zone=1, room=0, protect=True, allow=lambda x, y: True):
    """Carve a noisy disc; returns its cells. The inner part is protected."""
    cx, cy, radius = chamber["fx"], chamber["fy"], chamber["radius"]
    offset = chamber["noise"]
    cells = []
    reach = math.ceil(radius * 1.45) + 1
    for y in range(math.floor(cy) - reach, math.floor(cy) + reach + 1):
        for x in range(math.floor(cx) - reach, math.floor(cx) + reach + 1):
            if not (0 < x < layout.columns - 1 and 0 < y < layout.rows - 1) or not allow(x, y):
                continue
            dx, dy = x + .5 - cx, y + .5 - cy
            distance = math.hypot(dx, dy)
            angle = math.atan2(dy, dx)
            # Two octaves around the rim make lobes and small bays.
            edge = radius * (1 + .32 * noise.noise(offset + math.cos(angle) * 1.3, offset + math.sin(angle) * 1.3)
                             + .12 * noise.noise(offset * 2 + math.cos(angle) * 3.1, math.sin(angle) * 3.1 - offset))
            if distance <= edge:
                layout.carve(x, y, room, zone)
                cells.append((x, y))
                if protect and distance <= edge * .55:
                    layout.protected.add((x, y))
    return cells


def meander(layout, search, start, goal, noise, passable, scale=5.0, strength=3.2, floor_cost=None, *, diagonal=False):
    """An A* route whose cost follows a noise field, so it winds instead of running straight."""
    columns = layout.columns

    def cost(x, y):
        value = 1 + strength * (noise.noise(x / scale, y / scale) * .5 + .5)
        if floor_cost is not None and layout.floor[y * columns + x]:
            value = min(value, floor_cost)
        return value

    return search.route(layout, start, goal, passable, cost, diagonal=diagonal)


def brush(layout, path, noise, allow, zone=CORRIDOR, low=MIN_BRUSH, high=MAX_BRUSH, phase=0.0):
    """Carve a path with a round brush whose radius drifts between ``low`` and ``high``."""
    carved = []
    for index, (x, y) in enumerate(path):
        radius = low + (high - low) * (noise.noise(index / 7 + phase, phase * 3.7) * .5 + .5)
        reach = math.ceil(radius)
        for dy in range(-reach, reach + 1):
            for dx in range(-reach, reach + 1):
                nx, ny = x + dx, y + dy
                if dx * dx + dy * dy > radius * radius + 1e-9:
                    continue
                if not (0 < nx < layout.columns - 1 and 0 < ny < layout.rows - 1):
                    continue
                if (dx or dy) and not allow(nx, ny):
                    continue
                if not layout.is_floor(nx, ny):
                    layout.carve(nx, ny, zone=zone)
                    carved.append((nx, ny))
        layout.protected.add((x, y))
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if layout.is_floor(x + dx, y + dy) and allow(x + dx, y + dy):
                layout.protected.add((x + dx, y + dy))
    return carved


def roughen(layout, rng, editable, chance=.42, iterations=3, zone=CORRIDOR):
    """Randomize a band around the carved area, then let the 4-5 rule settle it into rock walls."""
    band = set()
    for key in range(layout.columns * layout.rows):
        if not layout.floor[key]:
            continue
        x, y = key % layout.columns, key // layout.columns
        for dy in (-2, -1, 0, 1, 2):
            for dx in (-2, -1, 0, 1, 2):
                nx, ny = x + dx, y + dy
                if 0 < nx < layout.columns - 1 and 0 < ny < layout.rows - 1:
                    band.add((nx, ny))
    band = sorted(cell for cell in band if cell not in layout.protected and editable(*cell))
    for x, y in band:
        key = layout.index(x, y)
        if layout.floor[key]:
            if rng.chance(.18):
                layout.floor[key], layout.zone[key] = 0, 0
        elif rng.chance(chance * .55):
            layout.carve(x, y, zone=zone)
    members = set(band)
    for _ in range(iterations):
        changes = []
        for x, y in band:
            walls = sum(1 for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dx or dy) and not layout.is_floor(x + dx, y + dy))
            floor = layout.is_floor(x, y)
            if floor and walls >= 5:
                changes.append((x, y, 0))
            elif not floor and walls <= 3:
                changes.append((x, y, 1))
        for x, y, value in changes:
            key = layout.index(x, y)
            if value:
                layout.carve(x, y, zone=zone)
            else:
                layout.floor[key], layout.zone[key] = 0, 0
    return members


def tidy(layout, editable, passes=3, zone=CORRIDOR):
    """Remove one-cell spikes and fill one-cell notches, so rounded outlines stay clean."""
    for _ in range(passes):
        changed = False
        for y in range(1, layout.rows - 1):
            for x in range(1, layout.columns - 1):
                if (x, y) in layout.protected or not editable(x, y):
                    continue
                around = sum(layout.is_floor(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                key = layout.index(x, y)
                if layout.floor[key] and around <= 1:
                    layout.floor[key], layout.zone[key] = 0, 0
                    changed = True
                elif not layout.floor[key] and around >= 3:
                    layout.carve(x, y, zone=zone)
                    changed = True
        if not changed:
            return


def distance_to_rock(layout, x, y, limit=4):
    """Chebyshev distance from a floor cell to the nearest rock, up to ``limit``."""
    for ring in range(1, limit + 1):
        for dy in range(-ring, ring + 1):
            for dx in range(-ring, ring + 1):
                if max(abs(dx), abs(dy)) == ring and not layout.is_floor(x + dx, y + dy):
                    return ring
    return limit + 1
