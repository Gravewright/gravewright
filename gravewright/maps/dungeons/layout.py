"""The grid model shared by every generator, and its common grid operations.

A layout marks walkable cells and assigns each one a zone. Walls follow the
outline of the walkable area and every border between two zones, except borders
listed as open (doorways). Generators add rooms, connections, doors, painted
floors, free-standing obstacles, lights and mechanism regions. The contract with
geometry is this model; algorithms may change between generator versions.
"""

import heapq
import math

from .recipe import DungeonError

LAYOUT_ATTEMPTS = 64
PLACEMENT_TRIES = 300
MARGIN = 3
SEARCH_BUDGET = 600_000
SIDES = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}
CORRIDOR = 10_000


def edge(x1, y1, x2, y2):
    """A canonical cell-border segment."""
    return (x1, y1, x2, y2) if (x1, y1) <= (x2, y2) else (x2, y2, x1, y1)


class Layout:
    def __init__(self, columns, rows, kind):
        self.columns, self.rows, self.kind = columns, rows, kind
        self.floor = bytearray(columns * rows)
        self.room_of = [0] * (columns * rows)
        self.zone = [0] * (columns * rows)
        self.rooms, self.connections, self.runs = [], [], []
        self.protected, self.open_edges = set(), set()
        self.doors, self.extra_walls, self.extra_floors, self.regions = [], [], [], []
        self.warnings = []
        self.smooth = False          # simplify the outer outline (organic layouts)
        self.floor_mode = "zones"    # "zones", "runs" (rooms + corridor runs) or "outline"
        self.zone_paint, self.zone_names = {}, {}
        self.lights = None           # explicit light positions; rooms are lit by default
        self.walls = True            # outdoor maps without enclosing walls set this to False
        self.zone_walls = True       # walls on every border between two zones
        self.open_zones = set()      # open-air zones: no outline walls, no walls between them
        self.skip_zones = set()      # zones painted by extra floors instead of their own floor
        self.verify = True           # world maps have no rooms to walk between
        self.borders = None          # province labels drawn as pass-through border lines
        self.hexes = None            # the hexagons of a world map on a hexagonal grid
        self.extra_outlines = {}
        self.mechanisms = []         # planned pressure plates and shortcuts: door index, cell and room
        self.walkthrough = []        # puzzle steps: key room, then the two rooms its door joins
        self.corridor_cells = None
        self.props = []              # planned objects: slot, center, size, rotation, room, block, glow
        self.prop_cells = set()      # cells that already hold an object
        self.zone_slot = {}          # material slot of each zone's floor ("floor" by default)
        self.outer_zones = set()     # zones outside the walls; walls facing them are thicker
        self.role_names = True       # entrance and goal keep those names unless a room has a purpose label
        self.floor_paint = None      # floor color of the variant; None keeps the builder's default floor
        self.light = {"color": "#ffd8a8", "animation": "torch"}
        self.glows = []              # lights of glowing features (lava, fungi) placed even in dark maps
        self.field = None            # a continuous field whose zero contour is the outline (organic caves)
        self.trap_scale = 1          # gauntlet puzzles have more traps
        self.dry_cells = set()       # reserved walkable routes excluded from water
        self.water_cells = set()     # calibrated liquid mask for crossing placement
        self.water_exclusions = set()  # raised structures, such as piers, stay above liquid and banks
        self.water_field = None      # continuous water surface and its calibrated level
        self.wall_thickness = .2     # hedges are thicker than stone walls

    def index(self, x, y):
        return y * self.columns + x

    def inside(self, x, y):
        return 0 <= x < self.columns and 0 <= y < self.rows

    def is_floor(self, x, y):
        return self.inside(x, y) and self.floor[self.index(x, y)] == 1

    def carve(self, x, y, room=0, zone=None):
        if self.inside(x, y):
            key = self.index(x, y)
            self.floor[key] = 1
            if room:
                self.room_of[key] = room
            if zone is not None:
                self.zone[key] = zone
            elif not self.zone[key]:
                self.zone[key] = room or CORRIDOR

    def carve_room(self, room, number):
        for y in range(room["y"], room["y"] + room["height"]):
            for x in range(room["x"], room["x"] + room["width"]):
                if not room_contains(room, x + .5, y + .5):
                    continue
                self.carve(x, y, number, number)


def room_contains(room, x, y):
    """Test a room's footprint independently of its bounding box."""
    shape = room.get("shape", "rectangle")
    dx = abs((x - room["cx"]) / (room["width"] / 2))
    dy = abs((y - room["cy"]) / (room["height"] / 2))
    if shape in ("circle", "oval"):
        return dx * dx + dy * dy <= 1
    if shape == "octagon":
        return max(dx, dy) <= 1 and dx + dy <= 1.4
    if shape == "cross":
        return max(dx, dy) <= 1 and min(dx, dy) <= .45
    return max(dx, dy) <= 1


def rect_room(x, y, width, height, **extra):
    return {"x": x, "y": y, "width": width, "height": height, "cx": x + width / 2, "cy": y + height / 2, **extra}


def near_room(layout, x, y, allowed):
    """Whether a cell touches a room (including diagonally) other than the allowed ones."""
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if layout.inside(x + dx, y + dy):
                room = layout.room_of[layout.index(x + dx, y + dy)]
                if room and room not in allowed:
                    return True
    return False


def place_rectangles(columns, rows, count, side, rng, margin=MARGIN, low=3, spread=2):
    """Rejection-sample rectangles at least ``margin`` cells apart."""
    rooms = []
    for _ in range(count):
        for _ in range(PLACEMENT_TRIES):
            width = max(low, min(columns - 4, round(side) + rng.between(-spread, spread)))
            height = max(low, min(rows - 4, round(side) + rng.between(-spread, spread)))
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
    return rooms


def sockets(layout, room_number, target, used):
    """Door sockets on the room sides that face the target, best first."""
    room = layout.rooms[room_number - 1]
    dx, dy = target["cx"] - room["cx"], target["cy"] - room["cy"]
    order = sorted(SIDES, key=lambda side: (-(SIDES[side][0] * dx + SIDES[side][1] * dy), side))
    result = []
    for side in order[:2]:
        horizontal = side in ("N", "S")
        first = room["x"] if horizontal else room["y"]
        length = room["width"] if horizontal else room["height"]
        goal = target["cx"] if horizontal else target["cy"]
        for position in sorted(range(first + 1, first + length - 1), key=lambda value: (abs(value + .5 - goal), value)):
            if any(other[0] == room_number and other[1] == side and abs(other[2] - position) < 3 for other in used):
                continue
            if side == "N":
                outside, border = (position, room["y"] - 1), (position, room["y"], position + 1, room["y"])
            elif side == "S":
                bottom = room["y"] + room["height"]
                outside, border = (position, bottom), (position, bottom, position + 1, bottom)
            elif side == "W":
                outside, border = (room["x"] - 1, position), (room["x"], position, room["x"], position + 1)
            else:
                right = room["x"] + room["width"]
                outside, border = (right, position), (right, position, right, position + 1)
            if not layout.inside(*outside) or layout.room_of[layout.index(*outside)]:
                continue
            # A shaped room does not occupy the corners of its bounding box.
            # Only place sockets with a real room cell on their inner side.
            sx, sy = SIDES[side]
            inner = (outside[0] - sx, outside[1] - sy)
            if layout.room_of[layout.index(*inner)] != room_number:
                continue
            if near_room(layout, *outside, {room_number}):
                continue
            result.append({"room": room_number, "side": side, "position": position, "outside": outside, "edge": border})
    return result


class Search:
    """A* over the grid with a shared work budget for the whole request."""

    def __init__(self, budget=SEARCH_BUDGET):
        self.budget = budget

    def route(self, layout, start, goal, passable, cost, turn_penalty=0.0, *, diagonal=False):
        columns = layout.columns
        directions = ((0, -1), (1, 0), (0, 1), (-1, 0))
        if diagonal:
            directions += ((1, -1), (1, 1), (-1, 1), (-1, -1))
        initial_heading = len(directions)

        def remaining(x, y):
            dx, dy = abs(x - goal[0]), abs(y - goal[1])
            return max(dx, dy) + (math.sqrt(2) - 1) * min(dx, dy) if diagonal else dx + dy

        start_key, goal_key = start[1] * columns + start[0], goal[1] * columns + goal[0]
        best = {(start_key, initial_heading): 0.0}
        came = {}
        queue = [(remaining(*start), 0.0, start_key, initial_heading)]
        while queue:
            _, spent, key, heading = heapq.heappop(queue)
            if key == goal_key:
                path, state = [], (key, heading)
                while True:
                    path.append((state[0] % columns, state[0] // columns))
                    if state not in came:
                        return path[::-1]
                    state = came[state]
            if spent > best.get((key, heading), math.inf):
                continue
            self.budget -= 1
            if self.budget <= 0:
                raise DungeonError("The dungeon layout is too complex. Use a smaller map or fewer rooms.")
            x, y = key % columns, key // columns
            for direction, (dx, dy) in enumerate(directions):
                nx, ny = x + dx, y + dy
                if not layout.inside(nx, ny):
                    continue
                next_key = ny * columns + nx
                if next_key != goal_key and not passable(nx, ny):
                    continue
                if dx and dy and (not passable(x + dx, y) or not passable(x, y + dy)):
                    continue
                step = cost(nx, ny) * (math.sqrt(2) if dx and dy else 1)
                step += turn_penalty if heading not in (initial_heading, direction) else 0.0
                total = spent + step
                # Organic routes have no turn cost: visiting the same cell
                # from eight headings must not repeat the same search work.
                next_heading = initial_heading if diagonal and not turn_penalty else direction
                state = (next_key, next_heading)
                if total < best.get(state, math.inf):
                    best[state] = total
                    came[state] = (key, heading)
                    heapq.heappush(queue, (total + remaining(nx, ny), total, next_key, next_heading))
        return None


def noise_field(layout, rng):
    return [rng.random() for _ in range(layout.columns * layout.rows)]


def corridor_runs(path):
    """Split a cell path into straight runs of floor rectangles; turns overlap."""
    runs, start = [], 0
    for index in range(1, len(path)):
        if index + 1 < len(path):
            before = (path[index][0] - path[index - 1][0], path[index][1] - path[index - 1][1])
            after = (path[index + 1][0] - path[index][0], path[index + 1][1] - path[index][1])
            if before == after:
                continue
        cells = path[start:index + 1]
        xs, ys = [cell[0] for cell in cells], [cell[1] for cell in cells]
        runs.append((min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1))
        start = index
    if len(path) == 1:
        runs.append((path[0][0], path[0][1], 1, 1))
    return runs


def smooth(layout, iterations, editable):
    """Cellular-automaton smoothing that never removes protected cells."""
    for _ in range(iterations):
        changes = []
        for y in range(1, layout.rows - 1):
            for x in range(1, layout.columns - 1):
                if (x, y) in layout.protected or layout.room_of[layout.index(x, y)] or not editable(x, y):
                    continue
                walls = sum(1 for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                            if (dx or dy) and not layout.is_floor(x + dx, y + dy))
                if walls >= 5 and layout.is_floor(x, y):
                    changes.append((x, y, 0))
                elif walls <= 3 and not layout.is_floor(x, y):
                    changes.append((x, y, 1))
        for x, y, value in changes:
            key = layout.index(x, y)
            layout.floor[key] = value
            layout.zone[key] = (layout.zone[key] or CORRIDOR) if value else 0


def components(layout, accept):
    """4-connected groups of cell indices for which ``accept(index)`` holds."""
    seen = bytearray(layout.columns * layout.rows)
    result = []
    for start in range(layout.columns * layout.rows):
        if seen[start] or not accept(start):
            continue
        group, stack = [], [start]
        seen[start] = 1
        while stack:
            key = stack.pop()
            group.append(key)
            x, y = key % layout.columns, key // layout.columns
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if layout.inside(nx, ny):
                    other = layout.index(nx, ny)
                    if not seen[other] and accept(other):
                        seen[other] = 1
                        stack.append(other)
        result.append(group)
    return result


def fill_holes(layout, limit, editable=lambda x, y: True, zone=CORRIDOR):
    """Small enclosed rock islands become floor; open rock touching the edge stays.

    Islands next to a room stay rock, so a passage never bypasses its doorway.
    """
    for group in components(layout, lambda key: not layout.floor[key]):
        cells = [(key % layout.columns, key // layout.columns) for key in group]
        border = any(x in (0, layout.columns - 1) or y in (0, layout.rows - 1) for x, y in cells)
        if not border and len(group) < limit and all(editable(x, y) for x, y in cells):
            for key in group:
                layout.floor[key] = 1
                layout.zone[key] = zone


def keep_component(layout, start):
    """Remove floor cells that the starting cell cannot reach."""
    groups = components(layout, lambda key: layout.floor[key] == 1)
    keep = next((set(group) for group in groups if layout.index(*start) in group), set())
    for key in range(layout.columns * layout.rows):
        if layout.floor[key] and key not in keep:
            layout.floor[key] = 0
            layout.zone[key] = 0


def doors_at_deeper_end(layout, enabled):
    """One door per connection, at the room deeper along the route; sockets stay open."""
    for number, connection in enumerate(layout.connections):
        for socket in connection["sockets"]:
            layout.open_edges.add(edge(*socket["edge"]))
        if not enabled or len(connection["sockets"]) != 2:
            continue
        first, second = connection["sockets"]
        deeper = first if layout.rooms[first["room"] - 1]["depth"] >= layout.rooms[second["room"] - 1]["depth"] else second
        layout.doors.append({"edge": deeper["edge"], "room": deeper["room"], "connection": number})


def route_corridors(layout, rooms, edges, streams, *, passage=False, walk=False, separate=False, turn=.6, wobble=2.5):
    """Join rooms through sockets; returns ``False`` when a connection cannot be routed.

    ``separate`` keeps every corridor one cell away from the others, so each
    corridor joins exactly its two rooms and the room graph matches the map.
    """
    from .graphs import gallery_walk
    search = Search()
    noise = noise_field(layout, streams["corridors"]) if passage else None
    columns = layout.columns
    corridor = bytearray(columns * layout.rows)
    # Cells in or touching a room, and (when separate) cells touching a corridor.
    near, halo = _dilate(layout, [key for key in range(columns * layout.rows) if layout.room_of[key]]), None
    if separate:
        halo = bytearray(columns * layout.rows)
    used = []

    def crowded(x, y):
        return separate and halo[y * columns + x]

    for loop_edge, (a, b) in edges:
        first = sockets(layout, a + 1, rooms[b], used)
        second = sockets(layout, b + 1, rooms[a], used)
        path = start = goal = None
        for start in first[:4]:
            for goal in second[:4]:
                if crowded(*start["outside"]) or crowded(*goal["outside"]):
                    continue

                def passable(x, y, ends=(start["outside"], goal["outside"])):
                    if not (0 < x < columns - 1 and 0 < y < layout.rows - 1):
                        return False
                    key = y * columns + x
                    if layout.room_of[key] or (halo is not None and halo[key]):
                        return False
                    return not near[key] or (x, y) in ends

                if walk:
                    # Catacomb galleries wander toward their target in straight stretches before A* is needed.
                    path = gallery_walk(start["outside"], goal["outside"], streams["corridors"], passable,
                                        limit=(layout.columns + layout.rows) * 12)
                if not path:
                    path = search.route(
                        layout, start["outside"], goal["outside"], passable,
                        lambda x, y: (.6 if corridor[layout.index(x, y)] else 1.0)
                        + (noise[layout.index(x, y)] * wobble if noise else 0.0),
                        turn_penalty=0.0 if passage else turn)
                if path:
                    break
            if path:
                break
        if not path:
            return False
        used += [(start["room"], start["side"], start["position"]), (goal["room"], goal["side"], goal["position"])]
        for x, y in path:
            corridor[layout.index(x, y)] = 1
            layout.carve(x, y, zone=CORRIDOR)
        if separate:
            for key in _dilate(layout, [layout.index(x, y) for x, y in path], mask=True):
                halo[key] = 1
        layout.protected.update(path)
        layout.runs.extend(corridor_runs(path))
        layout.connections.append({"a": a, "b": b, "loop": loop_edge, "sockets": [start, goal], "path": path})
    layout.corridor_cells = corridor
    return True


def _dilate(layout, keys, mask=False):
    """The cells within one step (diagonals included) of the given cells."""
    result = bytearray(layout.columns * layout.rows)
    for key in keys:
        x, y = key % layout.columns, key // layout.columns
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if layout.inside(x + dx, y + dy):
                    result[(y + dy) * layout.columns + x + dx] = 1
    return [key for key, value in enumerate(result) if value] if mask else result


def shared_border(layout, first, second):
    """Unit borders between cells of two zones, grouped into straight runs."""
    vertical, horizontal = {}, {}
    for y in range(layout.rows):
        for x in range(layout.columns):
            zone = layout.zone[layout.index(x, y)]
            if zone not in (first, second) or not layout.floor[layout.index(x, y)]:
                continue
            other = second if zone == first else first
            if x + 1 < layout.columns and layout.zone[layout.index(x + 1, y)] == other and layout.floor[layout.index(x + 1, y)]:
                vertical.setdefault(x + 1, []).append(y)
            if y + 1 < layout.rows and layout.zone[layout.index(x, y + 1)] == other and layout.floor[layout.index(x, y + 1)]:
                horizontal.setdefault(y + 1, []).append(x)
    runs = []
    for line, values, is_vertical in ([(key, value, True) for key, value in vertical.items()]
                                      + [(key, value, False) for key, value in horizontal.items()]):
        values = sorted(set(values))
        start = previous = values[0]
        for value in values[1:] + [None]:
            if value is not None and value == previous + 1:
                previous = value
                continue
            runs.append((line, start, previous + 1, is_vertical))
            if value is not None:
                start = previous = value
    return sorted(runs, key=lambda run: (-(run[2] - run[1]), run))


def door_between(layout, first, second, width=1, door=True, **extra):
    """Open a doorway on the longest border between two zones; returns ``False`` if they do not touch."""
    runs = shared_border(layout, first, second)
    if not runs:
        return False
    line, start, end, is_vertical = runs[0]
    length = end - start
    width = max(1, min(width, length - 2 if length >= 3 else length))
    offset = start + (length - width) // 2
    for step in range(offset, offset + width):
        layout.open_edges.add(edge(line, step, line, step + 1) if is_vertical else edge(step, line, step + 1, line))
    segment = (line, offset, line, offset + width) if is_vertical else (offset, line, offset + width, line)
    if door:
        layout.doors.append({"edge": segment, "zones": (first, second), **extra})
    return True


def zone_depths(layout, entrance_zone):
    """Breadth-first depth of every zone through the open borders."""
    adjacency = {}
    for x1, y1, x2, y2 in layout.open_edges:
        if x1 == x2:
            a, b = (x1 - 1, y1), (x1, y1)
        else:
            a, b = (x1, y1 - 1), (x1, y1)
        if layout.inside(*a) and layout.inside(*b):
            za, zb = layout.zone[layout.index(*a)], layout.zone[layout.index(*b)]
            if za != zb:
                adjacency.setdefault(za, set()).add(zb)
                adjacency.setdefault(zb, set()).add(za)
    depth, frontier = {entrance_zone: 0}, [entrance_zone]
    while frontier:
        following = []
        for zone in frontier:
            for other in sorted(adjacency.get(zone, ())):
                if other not in depth:
                    depth[other] = depth[zone] + 1
                    following.append(other)
        frontier = following
    return depth, adjacency
