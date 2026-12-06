"""Graph and spatial building blocks shared by the generators.

Delaunay triangulation, minimum spanning trees, BSP partitions, Voronoi labels,
Poisson-disk sampling and random walks. Every function is deterministic for the
streams it receives.
"""

import math


def delaunay(points):
    """Bowyer–Watson triangulation; returns sorted index pairs of its edges."""
    count = len(points)
    if count < 2:
        return []
    if count == 2:
        return [(0, 1)]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1) * 20
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    vertices = list(points) + [(cx - span, cy - span), (cx + span, cy - span), (cx, cy + span)]
    triangles = [(count, count + 1, count + 2)]

    def circumcircle(triangle):
        (ax, ay), (bx, by), (qx, qy) = (vertices[i] for i in triangle)
        d = 2 * (ax * (by - qy) + bx * (qy - ay) + qx * (ay - by))
        if abs(d) < 1e-12:
            return (0, 0, math.inf)
        ux = ((ax * ax + ay * ay) * (by - qy) + (bx * bx + by * by) * (qy - ay) + (qx * qx + qy * qy) * (ay - by)) / d
        uy = ((ax * ax + ay * ay) * (qx - bx) + (bx * bx + by * by) * (ax - qx) + (qx * qx + qy * qy) * (bx - ax)) / d
        return (ux, uy, (ax - ux) ** 2 + (ay - uy) ** 2)

    circles = {triangles[0]: circumcircle(triangles[0])}
    for index in range(count):
        px, py = vertices[index]
        bad = [t for t in triangles if (px - circles[t][0]) ** 2 + (py - circles[t][1]) ** 2 < circles[t][2] - 1e-9]
        edges = {}
        for triangle in bad:
            for a, b in ((triangle[0], triangle[1]), (triangle[1], triangle[2]), (triangle[2], triangle[0])):
                key = (min(a, b), max(a, b))
                edges[key] = edges.get(key, 0) + 1
        for triangle in bad:
            triangles.remove(triangle)
            del circles[triangle]
        for (a, b), seen in sorted(edges.items()):
            if seen == 1:
                triangle = (a, b, index)
                triangles.append(triangle)
                circles[triangle] = circumcircle(triangle)
    result = set()
    for triangle in triangles:
        for a, b in ((triangle[0], triangle[1]), (triangle[1], triangle[2]), (triangle[2], triangle[0])):
            if a < count and b < count:
                result.add((min(a, b), max(a, b)))
    if not result:
        # Collinear points: chain them in order.
        order = sorted(range(count), key=lambda i: points[i])
        result = {(min(a, b), max(a, b)) for a, b in zip(order, order[1:])}
    return sorted(result)


def kruskal(count, edges, weight):
    """A minimum spanning tree over the candidate edges, plus the unused ones."""
    parent = list(range(count))

    def find(value):
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    tree, spare = [], []
    for a, b in sorted(edges, key=lambda edge: (weight(*edge), edge)):
        if find(a) != find(b):
            parent[find(a)] = find(b)
            tree.append((a, b))
        else:
            spare.append((a, b))
    return tree, spare


def hops(adjacency, start, goal):
    seen, frontier, depth = {start}, [start], 0
    while frontier:
        if goal in frontier:
            return depth
        following = []
        for node in frontier:
            for other in sorted(adjacency[node]):
                if other not in seen:
                    seen.add(other); following.append(other)
        frontier, depth = following, depth + 1
    return math.inf


def connect(rooms, loops, rng, candidates=None):
    """MST over room centers (Delaunay edges by default) plus short loop edges."""
    points = [(room["cx"], room["cy"]) for room in rooms]
    edges = candidates if candidates is not None else delaunay(points)
    weight = lambda a, b: (points[a][0] - points[b][0]) ** 2 + (points[a][1] - points[b][1]) ** 2  # noqa: E731
    tree, spare = kruskal(len(rooms), edges, weight)
    if len(tree) < len(rooms) - 1:
        # Degenerate triangulations fall back to every pair.
        tree, spare = kruskal(len(rooms), [(a, b) for a in range(len(rooms)) for b in range(a + 1, len(rooms))], weight)
    adjacency = {index: set() for index in range(len(rooms))}
    for a, b in tree:
        adjacency[a].add(b); adjacency[b].add(a)
    pool = [edge for edge in sorted(spare, key=lambda edge: (weight(*edge), edge)) if hops(adjacency, *edge) >= 3]
    pool = pool[:max(loops * 3, loops)]
    rng.shuffle(pool)
    chosen = sorted(pool[:loops])
    return tree, chosen, max(0, loops - len(chosen))


def assign_roles(rooms, edges, rng):
    """The entrance and goal are the two ends of the graph's longest path."""
    adjacency = {index: set() for index in range(len(rooms))}
    for a, b in edges:
        adjacency[a].add(b); adjacency[b].add(a)

    def farthest(start):
        distances, frontier = {start: 0}, [start]
        while frontier:
            following = []
            for node in frontier:
                for other in sorted(adjacency[node]):
                    if other not in distances:
                        distances[other] = distances[node] + 1; following.append(other)
            frontier = following
        best = max(distances.values())
        return min(node for node, value in distances.items() if value == best), distances

    first, _ = farthest(0)
    second, _ = farthest(first)
    entrance, goal = (first, second) if rng.chance(.5) else (second, first)
    _, depth = farthest(entrance)
    for index, room in enumerate(rooms):
        if not room.get("role"):
            room["role"] = ("entrance" if index == entrance else "goal" if index == goal
                            else "hub" if len(adjacency[index]) >= 3 else "ordinary")
        room["depth"] = depth.get(index, 0)
    return entrance, goal


def bsp(x, y, width, height, leaves, rng, minimum=4, axis=None):
    """Split the largest splittable area until there are ``leaves`` parts.

    ``axis`` ("horizontal" or "vertical") fixes the direction of every cut.
    """
    parts = [(x, y, width, height)]
    while len(parts) < leaves:
        order = sorted(range(len(parts)), key=lambda i: (-(parts[i][2] * parts[i][3]), i))
        for index in order:
            px, py, pw, ph = parts[index]
            if axis:
                vertical = axis == "vertical"
            else:
                vertical = pw > ph if abs(pw - ph) > 2 else rng.chance(.5)
            size = pw if vertical else ph
            if size < minimum * 2 and axis:
                continue
            if size < minimum * 2:
                vertical = not vertical
                size = pw if vertical else ph
            if size < minimum * 2:
                continue
            cut = rng.between(minimum, size - minimum)
            first = (px, py, cut, ph) if vertical else (px, py, pw, cut)
            second = (px + cut, py, pw - cut, ph) if vertical else (px, py + cut, pw, ph - cut)
            parts[index:index + 1] = [first, second]
            break
        else:
            return None
    return parts


def voronoi(columns, rows, seeds):
    """Label each cell with its nearest seed (ties go to the lower index)."""
    labels = [0] * (columns * rows)
    for y in range(rows):
        for x in range(columns):
            best, label = math.inf, 0
            for index, (sx, sy) in enumerate(seeds):
                distance = (x + .5 - sx) ** 2 + (y + .5 - sy) ** 2
                if distance < best:
                    best, label = distance, index
            labels[y * columns + x] = label
    return labels


def poisson_disk(width, height, radius, rng, accept=lambda x, y: True, limit=4000, tries=24):
    """Bridson sampling: points at least ``radius`` apart inside the area."""
    size = radius / math.sqrt(2)
    grid_w, grid_h = math.ceil(width / size), math.ceil(height / size)
    grid = [-1] * (grid_w * grid_h)
    points, active = [], []

    def place(px, py):
        grid[int(py / size) * grid_w + int(px / size)] = len(points)
        points.append((px, py)); active.append(len(points) - 1)

    start = (rng.random() * width, rng.random() * height)
    place(*start)
    while active and len(points) < limit:
        slot = rng.below(len(active))
        base = points[active[slot]]
        for _ in range(tries):
            angle, distance = rng.random() * math.tau, radius * (1 + rng.random())
            px, py = base[0] + math.cos(angle) * distance, base[1] + math.sin(angle) * distance
            if not (0 <= px < width and 0 <= py < height):
                continue
            gx, gy = int(px / size), int(py / size)
            if all(grid[ny * grid_w + nx] < 0 or math.hypot(points[grid[ny * grid_w + nx]][0] - px,
                                                             points[grid[ny * grid_w + nx]][1] - py) >= radius
                   for ny in range(max(0, gy - 2), min(grid_h, gy + 3)) for nx in range(max(0, gx - 2), min(grid_w, gx + 3))):
                place(px, py)
                break
        else:
            active.pop(slot)
    return [point for point in points if accept(*point)]


def random_walk(start, goal, rng, passable, bias=.6, limit=4000):
    """A walk that drifts toward the goal; returns the visited path or ``None``."""
    x, y = start
    path, seen = [start], {start}
    for _ in range(limit):
        if (x, y) == goal:
            return path
        dx, dy = goal[0] - x, goal[1] - y
        options = [(1, 0), (-1, 0), (0, 1), (0, -1)]
        if rng.chance(bias):
            toward = [step for step in options if step[0] * dx > 0 or step[1] * dy > 0]
            options = toward or options
        step = rng.choice(options)
        nx, ny = x + step[0], y + step[1]
        if (nx, ny) != goal and not passable(nx, ny):
            continue
        x, y = nx, ny
        if (x, y) not in seen:
            seen.add((x, y))
        path.append((x, y))
    return None


def gallery_walk(start, goal, rng, passable, limit=4000):
    """A loop-erased random walk in straight stretches that drifts toward the goal.

    Each stretch runs two to six cells; a turn prefers directions toward the goal
    and never reverses. Erasing loops leaves a simple, winding gallery with long
    straight runs and square bends, as dug tunnels have. Returns ``None`` when the
    walk does not arrive within ``limit`` steps.
    """
    directions = ((1, 0), (-1, 0), (0, 1), (0, -1))
    path, index = [start], {start: 0}
    x, y = start
    heading = None
    steps = 0
    while steps < limit:
        dx, dy = goal[0] - x, goal[1] - y
        options = [step for step in directions if heading is None or step != (-heading[0], -heading[1])]
        toward = [step for step in options if step[0] * dx > 0 or step[1] * dy > 0]
        heading = rng.choice(toward if toward and rng.chance(.7) else options)
        for _ in range(rng.between(2, 6)):
            steps += 1
            nx, ny = x + heading[0], y + heading[1]
            if (nx, ny) != goal and not passable(nx, ny):
                break
            x, y = nx, ny
            if (x, y) in index:
                # Loop erasure: cut the path back to where it first visited this cell.
                del path[index[(x, y)] + 1:]
                index = {cell: number for number, cell in enumerate(path)}
            else:
                index[(x, y)] = len(path)
                path.append((x, y))
            if (x, y) == goal:
                return path
    return None
