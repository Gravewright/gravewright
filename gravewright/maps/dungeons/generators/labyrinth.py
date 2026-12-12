"""Mazes from a randomized Prim or Kruskal spanning tree, with open plazas as rooms."""

from collections import deque

from ..capacity import maze_cell_size
from ..layout import LAYOUT_ATTEMPTS, Layout, edge, rect_room
from ..props import place, prop
from ..recipe import DungeonError
from ..themes import theme

# Each maze cell is at least two grid cells wide; large maps widen the corridors so
# the maze keeps a playable number of walls.
MAZE_ZONES = 20_000


def labyrinth(recipe, streams):
    columns, rows, count = recipe["columns"], recipe["rows"], recipe["rooms"]
    CELL = maze_cell_size(columns, rows)
    width, height = (columns - 2) // CELL, (rows - 2) // CELL
    if width < 5 or height < 5 or count * 9 > width * height // 2:
        raise DungeonError("{rooms} rooms do not fit in a {columns} × {rows} map. Use fewer rooms or a larger map.",
                           rooms=count, columns=columns, rows=rows)
    ox, oy = (columns - width * CELL) // 2, (rows - height * CELL) // 2
    rng = streams["rooms"]
    look = theme(recipe)
    for attempt in range(LAYOUT_ATTEMPTS if recipe.get("_reserved") else 0, LAYOUT_ATTEMPTS + 1):
        # Plazas are 2 × 2 maze cells kept at least one maze cell apart.
        # The goal plaza lies at the heart of the maze and the entrance plaza on its south edge.
        plazas = [((width - 2) // 2, (height - 2) // 2), (rng.between(0, width - 2), height - 2)]
        if abs(plazas[1][0] - plazas[0][0]) < 3 and abs(plazas[1][1] - plazas[0][1]) < 3:
            plazas = plazas[:1]
        plazas = plazas[:count]
        if attempt == LAYOUT_ATTEMPTS:
            plazas = [(x, y) for y in range(0, height - 1, 3) for x in range(0, width - 1, 3)][:count]
        for _ in range(count - len(plazas)):
            for _ in range(300):
                px, py = rng.between(0, width - 2), rng.between(0, height - 2)
                if all(abs(px - qx) >= 3 or abs(py - qy) >= 3 for qx, qy in plazas):
                    plazas.append((px, py))
                    break
            else:
                plazas = None
                break
        if plazas is None:
            continue
        group = list(range(width * height))
        for number, (px, py) in enumerate(plazas):
            for dy in (0, 1):
                for dx in (0, 1):
                    group[(py + dy) * width + px + dx] = -(number + 1)

        def node(cell):
            return group[cell] if group[cell] < 0 else cell

        neighbours = []
        for y in range(height):
            for x in range(width):
                if x + 1 < width:
                    neighbours.append((y * width + x, y * width + x + 1))
                if y + 1 < height:
                    neighbours.append((y * width + x, (y + 1) * width + x))
        candidates = [pair for pair in neighbours if node(pair[0]) != node(pair[1])]
        links = set()
        if recipe.get("algorithm", "prim") == "kruskal":
            parent = {}

            def find(value):
                parent.setdefault(value, value)
                while parent[value] != value:
                    parent[value] = parent[parent[value]]
                    value = parent[value]
                return value

            for a, b in rng.shuffle(list(candidates)):
                if find(node(a)) != find(node(b)):
                    parent[find(node(a))] = find(node(b))
                    links.add((a, b))
        else:
            # Randomized Prim: grow one tree, picking a random frontier wall each step.
            members = {node(rng.below(width * height))}
            adjacent = {}
            for a, b in candidates:
                adjacent.setdefault(node(a), []).append((a, b))
                adjacent.setdefault(node(b), []).append((a, b))
            frontier = list(adjacent[next(iter(members))])
            while frontier:
                a, b = frontier.pop(rng.below(len(frontier)))
                inside, outside = (node(a) in members), (node(b) in members)
                if inside == outside:
                    continue
                links.add((a, b))
                fresh = node(b) if inside else node(a)
                members.add(fresh)
                frontier.extend(adjacent.get(fresh, ()))
        spare = [pair for pair in candidates if pair not in links]
        braid = min(len(spare), recipe["loops"] * max(1, width * height // 40))
        links.update(rng.shuffle(spare)[:braid])
        layout = Layout(columns, rows, "labyrinth")
        for cell in range(width * height):
            mx, my = cell % width, cell // width
            zone = (-node(cell)) if node(cell) < 0 else MAZE_ZONES + cell
            for dy in range(CELL):
                for dx in range(CELL):
                    layout.carve(ox + mx * CELL + dx, oy + my * CELL + dy, room=zone if zone <= count else 0, zone=zone)
        for a, b in links:
            ax, ay, bx, by = a % width, a // width, b % width, b // width
            for step in range(CELL):
                if ay == by:
                    line = ox + max(ax, bx) * CELL
                    layout.open_edges.add(edge(line, oy + ay * CELL + step, line, oy + ay * CELL + step + 1))
                else:
                    line = oy + max(ay, by) * CELL
                    layout.open_edges.add(edge(ox + ax * CELL + step, line, ox + ax * CELL + step + 1, line))
        layout.rooms = [rect_room(ox + px * CELL, oy + py * CELL, CELL * 2, CELL * 2, rect=True) for px, py in plazas]
        _roles(layout, plazas, links, width, height, node, recipe["loops"])
        layout.floor_mode = "outline"
        layout.wall_thickness = look.get("wallThickness", layout.wall_thickness)
        entrance = next(room for room in layout.rooms if room["role"] == "entrance")
        if entrance["y"] + entrance["height"] == oy + height * CELL:
            # A gate in the outer hedge or wall in front of the entrance plaza.
            bottom = entrance["y"] + entrance["height"]
            for x in range(entrance["x"] + 1, entrance["x"] + entrance["width"] - 1):
                layout.open_edges.add(edge(x, bottom, x + 1, bottom))
        _plazas(layout, rng, look, recipe.get("detail", 1))
        return layout
    raise DungeonError("{rooms} rooms do not fit in a {columns} × {rows} map. Use fewer rooms or a larger map.",
                       rooms=count, columns=columns, rows=rows)


def _roles(layout, plazas, links, width, height, node, loops):
    """Entrance and goal are the plazas farthest apart along the maze."""
    graph = {}
    for a, b in links:
        graph.setdefault(node(a), set()).add(node(b))
        graph.setdefault(node(b), set()).add(node(a))

    def distances(start):
        seen, queue = {start: 0}, deque([start])
        while queue:
            current = queue.popleft()
            for other in sorted(graph.get(current, ()), key=str):
                if other not in seen:
                    seen[other] = seen[current] + 1
                    queue.append(other)
        return seen

    keys = [-(number + 1) for number in range(len(plazas))]
    second = keys[0]
    first = keys[1] if len(keys) > 1 and keys[1] != keys[0] else max(
        keys, key=lambda key: (distances(keys[0]).get(key, -1), key))
    depth = distances(first)
    for number, room in enumerate(layout.rooms, 1):
        key = -number
        room["role"] = "entrance" if key == first else "goal" if key == second else "ordinary"
        room["depth"] = depth.get(key, 0)
    ordered = sorted(range(len(plazas)), key=lambda index: depth.get(-(index + 1), 0))
    layout.connections = [{"a": a, "b": b, "loop": False, "sockets": [], "path": []} for a, b in zip(ordered, ordered[1:])]
    layout.connections += [{"a": 0, "b": 0, "loop": True, "sockets": [], "path": []} for _ in range(loops)]


def _plazas(layout, rng, look, detail):
    """A fountain at the heart, statues and benches in the other plazas, flowers along the paths."""
    for number, room in enumerate(layout.rooms, 1):
        cx, cy = room["x"] + room["width"] / 2, room["y"] + room["height"] / 2
        if room["role"] == "goal":
            layout.props.append(prop("fountain", cx, cy, 1.6, room=number))
        elif room["role"] != "entrance":
            layout.props.append(prop("statue", cx, cy, 1.2, rotation=rng.choice((0, 90, 180, 270)), room=number))
        # Benches face the plaza from two of its sides.
        for side in rng.shuffle([0, 1, 2, 3])[:2]:
            offset = room["width"] / 2 - .6
            bx, by, rotation = ((cx, cy - offset, 180), (cx + offset, cy, 270), (cx, cy + offset, 0),
                                (cx - offset, cy, 90))[side]
            place(layout, prop("bench", bx, by, 1.6, rotation=rotation, room=number))
    corridors = [(x, y) for key in range(layout.columns * layout.rows) if layout.floor[key] and not layout.room_of[key]
                 for x, y in [(key % layout.columns, key // layout.columns)]]
    rng.shuffle(corridors)
    for x, y in corridors[:round(len(corridors) * look.get("flowers", .015) * detail)]:
        place(layout, prop("flower", x + .5, y + .5, .6 + rng.random() * .3, rotation=rng.random() * 360))
