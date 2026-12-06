"""Editable exterior approaches and water crossings, routed around real walls."""

from collections import deque
import heapq
import math

from . import geometry, verify
from .recipe import BASE_SLOTS, DungeonError

DIRECTIONS = ((0, -1), (-1, 0), (1, 0), (0, 1))


def exterior_paths(layout, exterior, walls, side):
    """One bounded reverse search from a specific map edge, through exterior cells."""
    blocked = verify._blocker(verify._blocking(walls))
    def on_edge(cell):
        x, y = cell
        return {'north': y == 0, 'south': y == layout.rows - 1,
                'west': x == 0, 'east': x == layout.columns - 1}[side]
    starts = sorted(cell for cell in exterior if on_edge(cell))
    toward, queue = {cell: None for cell in starts}, deque(starts)
    while queue:
        cell = queue.popleft()
        for dx, dy in DIRECTIONS:
            other = cell[0] + dx, cell[1] + dy
            if other in exterior and other not in toward and not blocked(cell, other):
                toward[other] = cell
                queue.append(other)
    return toward


def room_routes(layout, walls, wet=frozenset(), allowed=None):
    """Connect room anchors on existing walkable floors; doors retain their state.

    The search ignores door leaves, as ordinary room connectivity does, but
    never ignores walls. Wet cells cost more, minimizing crossing lengths.
    """
    if not layout.rooms or layout.kind == 'world':
        return set()
    start = verify.center_cell(next((room for room in layout.rooms if room['role'] == 'entrance'), layout.rooms[0]))
    blocked = verify._blocker(verify._blocking(walls))
    came, costs, queue = {start: None}, {start: 0}, [(0, start)]
    goals = {verify.center_cell(room) for room in layout.rooms}
    remaining = set(goals)
    while queue and remaining:
        cost, cell = heapq.heappop(queue)
        if cost != costs[cell]:
            continue
        remaining.discard(cell)
        for dx, dy in DIRECTIONS:
            other = cell[0] + dx, cell[1] + dy
            if (not layout.is_floor(*other)
                    or (allowed is not None and layout.index(*other) not in allowed)
                    or blocked(cell, other)):
                continue
            value = cost + (12 if layout.index(*other) in wet else 1)
            if value < costs.get(other, float('inf')):
                costs[other], came[other] = value, cell
                heapq.heappush(queue, (value, other))
    if remaining:
        raise DungeonError('The room routes could not be verified. Try another seed.')
    cells = set()
    for goal in sorted(goals):
        cell = goal
        while cell is not None and layout.index(*cell) not in cells:
            cells.add(layout.index(*cell))
            cell = came[cell]
    return cells


def reserve(layout, cells):
    layout.dry_cells = set(cells)
    # Remove props whose footprint would occupy the reserved route.
    def overlaps(item):
        # Bound both collision and rotated artwork, regardless of asset aspect.
        reach = max(item.get('block', 0), item['size'] / math.sqrt(2)) + .5
        return any(layout.index(x, y) in cells
                   for y in range(max(0, math.floor(item['y'] - reach)), min(layout.rows, math.ceil(item['y'] + reach)))
                   for x in range(max(0, math.floor(item['x'] - reach)), min(layout.columns, math.ceil(item['x'] + reach))))
    layout.props = [item for item in layout.props if not overlaps(item)]


def paint(parts, layout, recipe, project_id, labels, material, cells, name, style, path):
    """Emit ordinary shaped floors and bounded tread/plank details, with provenance."""
    if not cells:
        return
    emitter = geometry.Emitter(layout, recipe, project_id, labels, material)
    outlines = geometry.boundary_loops(layout, lambda x, y: layout.index(x, y) in cells, cells)
    color = {'path': '#9e8b68', 'stairs': '#99958a', 'bridge': '#896548', 'ford': '#8cadad'}[style]
    for number, (box, shape) in enumerate(geometry.floor_blocks(outlines, layout.columns, layout.rows)):
        emitter.floor(f'{path}/{number}', *box, shape=shape, name=name, paint=color,
                      slot=BASE_SLOTS[layout.kind] if style == 'path' else None)
    if style in ('bridge', 'stairs'):
        for key in sorted(cells):
            x, y = key % layout.columns, key // layout.columns
            vertical = ((y - 1) * layout.columns + x in cells if y else False) or (y + 1) * layout.columns + x in cells
            # One tread per cell keeps long approaches within the object budget.
            box = (x + .08, y + .44, .84, .12) if vertical else (x + .44, y + .08, .12, .84)
            emitter.floor(f'{path}/tread/{key}', *box, name=name, slot=None,
                          paint='#c2b9a5' if style == 'stairs' else '#b69267')
    parts['floors'].extend(emitter.floors)
    parts['elements'].update(emitter.elements)


def approach(parts, layout, recipe, entry, project_id, labels, material):
    if not entry:
        return
    points = entry['path']
    # Check the actual opening and path, including the connector at the wall.
    segments = verify._blocking(parts['walls'])
    for a, b in zip(points, points[1:]):
        if any(verify.crosses(a, b, start, end) for start, end in segments):
            raise DungeonError('The exterior approach could not be verified. Try another side or seed.')
    cells = {layout.index(min(layout.columns - 1, max(0, int(x))), min(layout.rows - 1, max(0, int(y))))
             for x, y in points}
    paint(parts, layout, recipe, project_id, labels, material, cells, labels['access'], recipe['entranceStyle'], 'access')


def crossings(parts, layout, recipe, project_id, labels, material):
    style = recipe['waterCrossings']
    if style == 'none' or not layout.water_cells:
        return 0
    route = room_routes(layout, parts['walls'], layout.water_cells)
    wet = route & layout.water_cells
    groups = []
    while wet:
        first = min(wet)
        group, queue = {first}, deque([first])
        wet.remove(first)
        while queue:
            key = queue.popleft()
            x, y = key % layout.columns, key // layout.columns
            for dx, dy in DIRECTIONS:
                other = layout.index(x + dx, y + dy)
                if layout.inside(x + dx, y + dy) and other in wet:
                    wet.remove(other); group.add(other); queue.append(other)
        groups.append(group)
    for number, group in enumerate(groups, 1):
        paint(parts, layout, recipe, project_id, labels, material, group,
              labels['bridge' if style == 'bridge' else 'ford'].replace('{n}', str(number)), style, f'crossing/{number}')
    return len(groups)
