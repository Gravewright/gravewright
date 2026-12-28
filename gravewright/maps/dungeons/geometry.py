"""Turn a layout into Map Builder layers, floors, walls, doors, lights and regions."""

import math
from collections import Counter

from .layout import CORRIDOR, edge
from .recipe import DungeonError
from .rng import element_id

WALL_THICKNESS = .2
HEAVY_THICKNESS = .5
DOOR_THICKNESS = .2
BORDER_THICKNESS = .1
MAX_RING_POINTS = 256
MAX_RINGS = 128
BLOCK = 64                 # shaped floors are split into blocks of at most 64 × 64 cells
SPREAD = 2.5               # a shaped floor's box may cover at most 2.5 × its own area
OVERLAP = .05
EXTRA_EPSILON = .6         # simplification for painted areas that are not organic
TURN = {(1, 0): 0, (0, 1): 1, (-1, 0): 2, (0, -1): 3}
# Organic outlines: segments are split to at most this length, rounded by Chaikin
# corner cutting and simplified again. Painted organic areas use EXTRA_ORGANIC.
SEGMENT = 1.5
EXTRA_ORGANIC = (3, .15)
COLLISION = {"movement": "block", "vision": "pass", "light": "pass", "sound": "pass"}
# Shapes drawn when an object slot has no image: (paint, opacity, polygon points).
# Room labels named after their purpose; unlabelled rooms use the map type's default.
DEFAULT_ROOM_LABEL = {"forest": "clearing", "world": "province", "labyrinth": "plaza"}
OUTLINE_NAMES = {"cave": "cave", "labyrinth": "maze", "ruins": "ruins"}
PASS_ALL = {"movement": "pass", "vision": "pass", "light": "pass", "sound": "pass"}
THICKET = {"movement": "pass", "vision": "block", "light": "block", "sound": "pass"}


def boundary_loops(layout, accept=None, cells=None):
    """Closed outlines of the accepted cells (walkable by default), as corner-only vertex lists.

    Edges run clockwise around each cell (y grows downwards), so outer outlines
    have a positive area and holes a negative one. At a vertex where two cells
    touch diagonally the tracer turns right, keeping their outlines apart.
    """
    columns, rows = layout.columns, layout.rows
    accept = accept or layout.is_floor
    inside = lambda x, y: 0 <= x < columns and 0 <= y < rows and accept(x, y)  # noqa: E731
    outgoing = {}
    scan = ((key % columns, key // columns) for key in sorted(cells)) if cells is not None else (
        (x, y) for y in range(rows) for x in range(columns))
    for x, y in scan:
        if inside(x, y):
            for (nx, ny), start, end in (((x, y - 1), (x, y), (x + 1, y)), ((x + 1, y), (x + 1, y), (x + 1, y + 1)),
                                         ((x, y + 1), (x + 1, y + 1), (x, y + 1)), ((x - 1, y), (x, y + 1), (x, y))):
                if not inside(nx, ny):
                    outgoing.setdefault(start, []).append(end)
    loops = []
    while outgoing:
        origin = min(outgoing)
        loop, vertex, heading = [origin], origin, None
        while True:
            ends = outgoing[vertex]
            if len(ends) == 1 or heading is None:
                end = ends[0] if len(ends) == 1 else min(ends)
            else:
                # Prefer a right turn, then straight on, then a left turn.
                rank = {(TURN[heading] + offset) % 4: order for order, offset in enumerate((1, 0, 3))}
                end = min(ends, key=lambda point: rank.get(TURN[(point[0] - vertex[0], point[1] - vertex[1])], 9))
            ends.remove(end)
            if not ends:
                del outgoing[vertex]
            heading = (end[0] - vertex[0], end[1] - vertex[1])
            vertex = end
            if vertex == origin:
                break
            loop.append(vertex)
        loops.append(corners(loop))
    return loops


def corners(loop):
    """Drop vertices in the middle of straight runs."""
    result = []
    count = len(loop)
    for index, point in enumerate(loop):
        before, after = loop[index - 1], loop[(index + 1) % count]
        if (point[0] - before[0]) * (after[1] - point[1]) != (point[1] - before[1]) * (after[0] - point[0]):
            result.append(point)
    return result


def area(loop):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(loop, loop[1:] + loop[:1])) / 2


def _distance(point, start, end):
    dx, dy = end[0] - start[0], end[1] - start[1]
    if dx == dy == 0:
        return math.hypot(point[0] - start[0], point[1] - start[1])
    return abs(dy * point[0] - dx * point[1] + end[0] * start[1] - end[1] * start[0]) / math.hypot(dx, dy)


def _reduce(points, epsilon):
    """Ramer–Douglas–Peucker on an open chain, keeping both ends."""
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        best, index = 0.0, None
        for middle in range(first + 1, last):
            distance = _distance(points[middle], points[first], points[last])
            if distance > best:
                best, index = distance, middle
        if index is not None and best > epsilon:
            keep[index] = True
            stack += [(first, index), (index, last)]
    return [point for point, kept in zip(points, keep) if kept]


def simplify(loop, epsilon, fixed=frozenset()):
    """Smooth a closed outline while keeping its fixed vertices exactly."""
    if epsilon <= 0 or len(loop) < 5:
        return loop
    anchors = [index for index, point in enumerate(loop) if point in fixed]
    if len(anchors) < 2:
        far = max(range(len(loop)), key=lambda index: (loop[index][0] - loop[0][0]) ** 2 + (loop[index][1] - loop[0][1]) ** 2)
        anchors = sorted({0, far, *anchors})
    result = []
    for position, start in enumerate(anchors):
        end = anchors[(position + 1) % len(anchors)]
        chain = loop[start:end + 1] if end > start else loop[start:] + loop[:end + 1]
        result.extend(_reduce(chain, epsilon)[:-1])
    if len(result) < 3 or abs(area(result)) < .5:
        return loop
    return result


def _split_long(points, closed):
    """Insert points so no segment is longer than ``SEGMENT``; rounding then stays local."""
    result = []
    count = len(points)
    for index in range(count if closed else count - 1):
        start, end = points[index], points[(index + 1) % count]
        result.append(start)
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        pieces = math.ceil(length / SEGMENT)
        for step in range(1, pieces):
            result.append((start[0] + (end[0] - start[0]) * step / pieces, start[1] + (end[1] - start[1]) * step / pieces))
    if not closed:
        result.append(points[-1])
    return result


def chaikin(points, iterations, closed):
    """Corner cutting; an open chain keeps both ends exactly."""
    for _ in range(iterations):
        if len(points) < 3:
            return points
        result = [] if closed else [points[0]]
        count = len(points)
        for index in range(count if closed else count - 1):
            (ax, ay), (bx, by) = points[index], points[(index + 1) % count]
            result += [(ax * .75 + bx * .25, ay * .75 + by * .25), (ax * .25 + bx * .75, ay * .25 + by * .75)]
        if not closed:
            result.append(points[-1])
        points = result
    return points


def organic(loop, iterations, epsilon, fixed=frozenset()):
    """Round a closed grid outline into a natural curve; fixed vertices stay exact."""
    if iterations <= 0 or len(loop) < 4:
        return simplify(loop, epsilon, fixed)
    anchors = [index for index, point in enumerate(loop) if point in fixed]
    if not anchors:
        smooth = chaikin(_split_long(loop, True), iterations, True)
    else:
        smooth = []
        for position, start in enumerate(anchors):
            end = anchors[(position + 1) % len(anchors)]
            chain = loop[start:end + 1] if end > start else loop[start:] + loop[:end + 1]
            smooth.extend(chaikin(_split_long(chain, False), iterations, False)[:-1])
    rounded = [(round(x, 4), round(y, 4)) for x, y in smooth]
    result = simplify(rounded, epsilon, fixed) if epsilon > 0 else rounded
    if len(result) < 3 or abs(area(result)) < .5:
        return loop
    return result


def polygon(cx, cy, radius, points, rng=None, jitter=0.0, phase=0.0):
    """A closed outline around a center with a positive area; ``jitter`` varies its radius."""
    result = []
    for index in range(points):
        angle = phase + math.tau * index / points
        scale = 1 + (rng.random() * 2 - 1) * jitter if rng is not None and jitter else 1
        result.append((round(cx + math.cos(angle) * radius * scale, 4), round(cy + math.sin(angle) * radius * scale, 4)))
    return result


def ring(points):
    return [(float(x), float(y)) for x, y in points]


def intersect_outlines(subject, boundary):
    """Intersect oriented polygon regions, preserving outer rings and holes.

    Split boundary segments at crossings, retain the parts inside the other
    region and reconnect them. Spatial buckets bound intersection searches;
    no rasterization or snapping to the map's cells changes the actual edge.
    """
    def segments(loops):
        return [(a, b) for loop in loops for a, b in zip(loop, loop[1:] + loop[:1]) if a != b]

    first, second = segments(subject), segments(boundary)
    if not first or not second:
        return []
    bucket = 4

    def keys(a, b):
        return ((x, y) for x in range(math.floor(min(a[0], b[0]) / bucket), math.floor(max(a[0], b[0]) / bucket) + 1)
                for y in range(math.floor(min(a[1], b[1]) / bucket), math.floor(max(a[1], b[1]) / bucket) + 1))

    def inside_test(edges):
        rows = {}
        for a, b in edges:
            for y in range(math.floor(min(a[1], b[1]) / bucket), math.floor(max(a[1], b[1]) / bucket) + 1):
                rows.setdefault(y, []).append((a, b))

        def inside(point):
            x, y = point
            winding = 0
            for a, b in rows.get(math.floor(y / bucket), ()):
                if (a[1] > y) != (b[1] > y):
                    cross = a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
                    if cross > x:
                        winding += 1 if b[1] > a[1] else -1
            return winding > 0
        return inside

    # Rings can share portions of their edges (a bank and its water cut).
    # Split within each region as well, so those opposite edges cancel exactly.
    all_edges = first + second
    spatial = {}
    for index, (a, b) in enumerate(all_edges):
        for key in keys(a, b):
            spatial.setdefault(key, []).append(index)
    splits = [set((0., 1.)) for _ in all_edges]
    cross = lambda ax, ay, bx, by: ax * by - ay * bx  # noqa: E731
    for index, (a, b) in enumerate(all_edges):
        dx, dy = b[0] - a[0], b[1] - a[1]
        candidates = {other for key in keys(a, b) for other in spatial.get(key, ())}
        for other in candidates:
            if other <= index:
                continue
            c, d = all_edges[other]
            ex, ey = d[0] - c[0], d[1] - c[1]
            denominator = cross(dx, dy, ex, ey)
            length, other_length = math.hypot(dx, dy), math.hypot(ex, ey)
            # Measure rounding error against the longer edge. Extrapolating a
            # tiny clipped segment magnifies its last-decimal direction error.
            collinear = (max(abs(cross(p[0] - a[0], p[1] - a[1], dx, dy)) for p in (c, d)) < 1e-7 * length
                         if length >= other_length else
                         max(abs(cross(p[0] - c[0], p[1] - c[1], ex, ey)) for p in (a, b)) < 1e-7 * other_length)
            if not collinear and abs(denominator) > 1e-12:
                t = cross(c[0] - a[0], c[1] - a[1], ex, ey) / denominator
                u = cross(c[0] - a[0], c[1] - a[1], dx, dy) / denominator
                if -1e-9 <= t <= 1 + 1e-9 and -1e-9 <= u <= 1 + 1e-9:
                    splits[index].add(max(0., min(1., t)))
                    splits[other].add(max(0., min(1., u)))
            elif collinear:
                # Shared boundaries must be split at both sets of endpoints.
                for p in (c, d):
                    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)
                    if 0 <= t <= 1:
                        splits[index].add(t)
                for p in (a, b):
                    u = ((p[0] - c[0]) * ex + (p[1] - c[1]) * ey) / (ex * ex + ey * ey)
                    if 0 <= u <= 1:
                        splits[other].add(u)
    retained = set()
    inside_first, inside_second = inside_test(first), inside_test(second)
    for edges, pieces, own_inside, inside in ((first, splits[:len(first)], inside_first, inside_second),
                                             (second, splits[len(first):], inside_second, inside_first)):
        for (a, b), values in zip(edges, pieces):
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dx, dy)
            values = sorted(values)
            for low, high in zip(values, values[1:]):
                if (high - low) * length < 1e-7:
                    continue
                middle = (low + high) / 2
                # Sample infinitesimally inside this region. Oppositely facing
                # coincident edges only touch and must not paint an area.
                point = (a[0] + dx * middle - dy / length * 1e-6,
                         a[1] + dy * middle + dx / length * 1e-6)
                outside = (a[0] + dx * middle + dy / length * 1e-6,
                           a[1] + dy * middle - dx / length * 1e-6)
                if own_inside(point) and not own_inside(outside) and inside(point):
                    start = (round(a[0] + dx * low, 8), round(a[1] + dy * low, 8))
                    end = (round(a[0] + dx * high, 8), round(a[1] + dy * high, 8))
                    if start != end:
                        retained.add((start, end))
    # A shared crossing computed along two nearly collinear edges can differ
    # in its final decimal. Join only sub-microscopic numeric discrepancies,
    # far below the builder's normalized coordinate precision.
    vertices = {}
    def vertex(point):
        x, y = math.floor(point[0] * 1e6), math.floor(point[1] * 1e6)
        for nx in (x - 1, x, x + 1):
            for ny in (y - 1, y, y + 1):
                for previous in vertices.get((nx, ny), ()):
                    if math.dist(point, previous) < 1e-6:
                        return previous
        vertices.setdefault((x, y), []).append(point)
        return point
    retained = {(vertex(start), vertex(end)) for start, end in sorted(retained)}
    outgoing = {}
    for start, end in sorted(retained):
        if start != end:
            outgoing.setdefault(start, set()).add(end)
    result = []
    while outgoing:
        start = min(outgoing)
        loop, current, previous = [], start, None
        while True:
            loop.append(current)
            choices = outgoing.get(current)
            if not choices:
                raise DungeonError("The generated cave is too detailed. Use a smaller map or another seed.")
            if previous is None or len(choices) == 1:
                following = min(choices)
            else:
                dx, dy = current[0] - previous[0], current[1] - previous[1]
                following = max(choices, key=lambda p: (math.atan2(cross(dx, dy, p[0] - current[0], p[1] - current[1]),
                                                                 dx * (p[0] - current[0]) + dy * (p[1] - current[1])), p))
            choices.remove(following)
            if not choices:
                del outgoing[current]
            previous, current = current, following
            if current == start:
                break
        if len(loop) >= 3 and abs(area(loop)) > 1e-7:
            result.append(loop)
    return result


def clip(points, left, top, right, bottom):
    """Sutherland–Hodgman clipping of a closed outline to a rectangle."""
    def edge_pass(points, inside, cross):
        result = []
        for index, current in enumerate(points):
            previous = points[index - 1]
            if inside(current):
                if not inside(previous):
                    result.append(cross(previous, current))
                result.append(current)
            elif inside(previous):
                result.append(cross(previous, current))
        return result

    def at_x(value):
        return lambda a, b: (value, a[1] + (b[1] - a[1]) * (value - a[0]) / (b[0] - a[0]))

    def at_y(value):
        return lambda a, b: (a[0] + (b[0] - a[0]) * (value - a[1]) / (b[1] - a[1]), value)

    for inside, cross in ((lambda p: p[0] >= left, at_x(left)), (lambda p: p[0] <= right, at_x(right)),
                          (lambda p: p[1] >= top, at_y(top)), (lambda p: p[1] <= bottom, at_y(bottom))):
        points = edge_pass(points, inside, cross)
        if not points:
            return []
    unique = [point for index, point in enumerate(points) if point != points[index - 1]]
    return unique if len(unique) >= 3 and abs(area(unique)) > 1e-6 else []


def floor_blocks(outlines, columns, rows, smallest=8, overlap=OVERLAP):
    """Shaped floors covering the outlines: outer outlines are contours, holes are cuts.

    Blocks split until each one stays within the ring limits and its box is not
    much larger than the area it paints, which bounds the document's paint work.
    """
    # Each outline's orientation and box are measured once; a block only clips the outlines it touches.
    measured = [(outline, area(outline) > 0, min(point[0] for point in outline), min(point[1] for point in outline),
                 max(point[0] for point in outline), max(point[1] for point in outline))
                for outline in outlines if outline]
    if not any(outer for _, outer, *_ in measured):
        raise DungeonError("The generated dungeon has no walkable area. Try another seed.")
    pending = [(left, top, min(columns, left + BLOCK), min(rows, top + BLOCK))
               for top in range(0, rows, BLOCK) for left in range(0, columns, BLOCK)]
    result = []
    while pending:
        left, top, right, bottom = pending.pop()
        # Opaque blocks overlap to avoid raster seams; translucent paints must
        # share exact edges or their alpha is applied twice along every split.
        box = (max(0, left - overlap), max(0, top - overlap), min(columns, right + overlap), min(rows, bottom + overlap))
        pieces = [(clip(outline, *box), outer) for outline, outer, x0, y0, x1, y1 in measured
                  if x0 < box[2] and x1 > box[0] and y0 < box[3] and y1 > box[1]]
        contours = [piece for piece, outer in pieces if piece and outer]
        cuts = [piece for piece, outer in pieces if piece and not outer]
        if not contours:
            continue
        xs = [point[0] for piece in contours for point in piece]
        ys = [point[1] for piece in contours for point in piece]
        x, y = min(xs), min(ys)
        width, height = max(xs) - x, max(ys) - y
        covered = sum(area(piece) for piece in contours) - sum(abs(area(piece)) for piece in cuts)
        too_large = (len(contours) + len(cuts) > MAX_RINGS or any(len(piece) > MAX_RING_POINTS for piece in contours + cuts)
                     or sum(len(piece) for piece in contours + cuts) > 4000)
        sparse = width * height > SPREAD * covered + 16
        if (too_large or sparse and min(right - left, bottom - top) >= smallest) and min(right - left, bottom - top) >= 8:
            middle_x, middle_y = (left + right) // 2, (top + bottom) // 2
            pending += [(left, top, middle_x, middle_y), (middle_x, top, right, middle_y),
                        (left, middle_y, middle_x, bottom), (middle_x, middle_y, right, bottom)]
            continue
        if too_large:
            raise DungeonError("The generated cave is too detailed. Use a smaller map or another seed.")
        if width < .05 or height < .05 or covered < .05:
            continue

        def normalize(piece):
            return [[round(min(1, max(0, (px - x) / width)), 6), round(min(1, max(0, (py - y) / height)), 6)]
                    for px, py in piece]

        # Slivers that rounding flattens into a line are dropped; the builder rejects collinear rings.
        shape = {"contours": [ring for ring in map(normalize, contours) if _spans_area(ring)],
                 "cuts": [ring for ring in map(normalize, cuts) if _spans_area(ring)]}
        if shape["contours"]:
            result.append(((x, y, width, height), shape))
    # Blocks pop from the end of the queue; order them by position for stable output.
    return sorted(result, key=lambda item: (item[0][1], item[0][0]))


def _spans_area(ring):
    """The builder's own test: at least three points that are not all on one line."""
    origin = ring[0]
    other = next((point for point in ring[1:] if point != origin), None)
    return other is not None and any((other[0] - origin[0]) * (point[1] - origin[1])
                                     != (other[1] - origin[1]) * (point[0] - origin[0]) for point in ring)


def unit_runs(edges):
    """Merge unit cell borders into maximal straight segments."""
    horizontal, vertical = {}, {}
    for x1, y1, x2, y2 in edges:
        if y1 == y2:
            horizontal.setdefault(y1, set()).add(min(x1, x2))
        else:
            vertical.setdefault(x1, set()).add(min(y1, y2))
    segments = []
    for line, values in sorted(horizontal.items()):
        for start, end in _spans(values):
            segments.append((start, line, end, line))
    for line, values in sorted(vertical.items()):
        for start, end in _spans(values):
            segments.append((line, start, line, end))
    return segments


def _spans(values):
    ordered = sorted(values)
    start = previous = ordered[0]
    for value in ordered[1:]:
        if value != previous + 1:
            yield start, previous + 1
            start = value
        previous = value
    yield start, previous + 1


def chains(edges):
    """Join unit borders that share endpoints into polylines."""
    links = {}
    for x1, y1, x2, y2 in edges:
        links.setdefault((x1, y1), []).append((x2, y2))
        links.setdefault((x2, y2), []).append((x1, y1))
    result, used = [], set()
    starts = sorted(point for point, ends in links.items() if len(ends) != 2) + sorted(links)
    for start in starts:
        for following in sorted(links[start]):
            if edge(*start, *following) in used:
                continue
            line, previous, current = [start], start, following
            used.add(edge(*start, *following))
            while True:
                line.append(current)
                options = [point for point in sorted(links[current]) if edge(*current, *point) not in used]
                if len(links[current]) != 2 or not options:
                    break
                previous, current = current, options[0]
                used.add(edge(*previous, *current))
            result.append(line)
    return result


class Emitter:
    """Accumulates document rows with stable IDs and their provenance."""

    def __init__(self, layout, recipe, project_id, labels, material):
        self.layout, self.recipe, self.pid, self.labels, self.material = layout, recipe, project_id, labels, material
        self.layer_ids = {key: element_id(project_id, f"layer/{key}")
                          for key in ("floors", "walls", "objects", "lights", "mechanisms")}
        self.layers = [{"id": self.layer_ids["floors"], "name": labels["layerFloors"], "visible": True, "locked": False},
                       {"id": self.layer_ids["walls"], "name": labels["layerWalls"], "visible": True, "locked": False}]
        self.floors, self.walls, self.doors, self.decorations, self.lights, self.regions = [], [], [], [], [], []
        self.rooms, self.elements = [], {}

    def floor(self, path, x, y, width, height, *, name=None, shape=None, room=None, socket="floor", paint=None,
              slot="floor", opacity=1):
        if slot in self.recipe["omit"]:
            return
        asset = self.material(slot, path) if slot else None
        row = {"id": element_id(self.pid, path), "layerId": self.layer_ids["floors"], "assetId": asset,
               "x": x, "y": y, "width": width, "height": height, "rotation": 0}
        if name:
            row["name"] = name
        if shape:
            row["shape"] = shape
        if paint and asset is None:
            row["paint"] = {"color": paint, "opacity": opacity}
        self.floors.append(row)
        self.elements[row["id"]] = {"room": room, "socket": socket}

    def wall(self, path, start, end, *, behavior=None, thickness=WALL_THICKNESS, slot=True, artwork=True):
        if "wall" in self.recipe["omit"]:
            return
        if math.hypot(end[0] - start[0], end[1] - start[1]) < .1:
            return
        row = {"id": element_id(self.pid, path), "layerId": self.layer_ids["walls"],
               "assetId": self.material("wall", path) if slot and artwork else None,
               "x1": start[0], "y1": start[1], "x2": end[0], "y2": end[1], "thickness": thickness}
        if behavior:
            row["behavior"] = dict(behavior)
        if not artwork:
            # Collision outlines of objects: they block without painting a wall line.
            row["artwork"] = False
        self.walls.append(row)
        self.elements[row["id"]] = {"room": None, "socket": "wall"}

    def decoration(self, path, asset, x, y, width, height, rotation, room=None):
        if not self.decorations:
            self.layers.append({"id": self.layer_ids["objects"], "name": self.labels["layerObjects"], "visible": True,
                                "locked": False})
        row = {"id": element_id(self.pid, path), "layerId": self.layer_ids["objects"], "assetId": asset,
               "x": x, "y": y, "width": width, "height": height, "rotation": rotation}
        self.decorations.append(row)
        self.elements[row["id"]] = {"room": room, "socket": "decoration"}


def name_rooms(layout, labels):
    def label_of(room):
        if layout.role_names and room["role"] in ("entrance", "goal"):
            return None
        return room.get("label") or DEFAULT_ROOM_LABEL.get(layout.kind)

    counts = Counter(label_of(room) for room in layout.rooms)
    seen, numbered = Counter(), 0
    for room in layout.rooms:
        label = label_of(room)
        if label in labels:
            seen[label] += 1
            room["name"] = labels[label] if counts[label] == 1 else f"{labels[label]} {seen[label]}"
        elif room["role"] in ("entrance", "goal"):
            room["name"] = labels[room["role"]]
        else:
            numbered += 1
            room["name"] = labels["room"].replace("{n}", str(numbered))


def emit(layout, recipe, project_id, labels, smoothing, material, lighting, decor=None):
    """Build document rows.

    ``smoothing`` is ``(iterations, epsilon)`` for the outline of organic layouts;
    ``material(slot, path)`` picks a floor, wall or door image and ``decor(slot, path)``
    an object image with its aspect ratio, or ``None`` for the slot's default.
    """
    out = Emitter(layout, recipe, project_id, labels, material)
    name_rooms(layout, labels)
    for index, room in enumerate(layout.rooms):
        room["id"] = element_id(project_id, f"room/{index}")
        out.rooms.append({"id": room["id"], "name": room["name"], "role": room["role"], "x": room["x"], "y": room["y"],
                          "width": room["width"], "height": room["height"]})
    fixed = set()
    for room in layout.rooms:
        if room.get("rect"):
            x, y, w, h = room["x"], room["y"], room["width"], room["height"]
            fixed.update(((x, y), (x + w, y), (x + w, y + h), (x, y + h)))
    for door in layout.doors:
        fixed.update((door["edge"][:2], door["edge"][2:]))
    for connection in layout.connections:
        for socket in connection["sockets"]:
            fixed.update((socket["edge"][:2], socket["edge"][2:]))
    iterations, epsilon = smoothing if layout.smooth else (0, 0)
    loops = layout.field.loops() if layout.field is not None else boundary_loops(layout)
    outlines = [ring(organic(loop, iterations, epsilon, fixed)) for loop in loops]
    chambers = _chamber_outlines(layout)
    placed = _resolve_props(layout, decor or (lambda slot, path: None))
    _floors(out, layout, outlines, chambers)
    _walls(out, layout, outlines, chambers)
    _doors(out, layout, recipe)
    _decorations(out, layout, placed)
    # Braziers, lamps and candles light themselves only when they are placed.
    glows = [{**prop["glow"], "x": prop["x"], "y": prop["y"], "room": prop.get("room")}
             for _, prop, *_ in placed if prop.get("glow")]
    _lights(out, layout, recipe, lighting, glows)
    _regions(out, layout)
    return {"layers": out.layers, "floors": out.floors, "walls": out.walls, "doors": out.doors,
            "decorations": out.decorations, "lights": out.lights, "regions": out.regions, "rooms": out.rooms,
            "elements": out.elements}


def _resolve_props(layout, decor):
    """Objects become decorations only with an image; without art nothing is drawn."""
    placed = []
    for index, prop in enumerate(layout.props):
        chosen = decor(prop["slot"], f"prop/{index}")
        if chosen is not None:
            asset, aspect, *default_size = chosen
            if default_size:
                # Preserve the image ratio while meeting native minimum dimensions.
                size = max(default_size[0], .05 * max(aspect, 1 / aspect))
                width, height = (size, size / aspect) if aspect >= 1 else (size * aspect, size)
                angle = math.radians(round(prop.get("rotation", 0) % 360, 2))
                reach_x = max(width, abs(math.cos(angle)) * width + abs(math.sin(angle)) * height)
                reach_y = max(height, abs(math.sin(angle)) * width + abs(math.cos(angle)) * height)
                shrink = min(1, (layout.columns - .004) / reach_x, (layout.rows - .004) / reach_y)
                # Extremely long artwork may have no legal box on this map.
                # Omit that object and its light/collision instead of distorting it.
                if size > 100 or min(width, height) * shrink < .05 - 1e-9:
                    continue
                prop = {**prop, "size": size, "preferred_size": True}
                if prop.get("block"):
                    # Planned blockers already passed route checks. A preferred
                    # image size can shrink their footprint, never expand it.
                    prop["block"] = min(prop["block"], size * .42)
            placed.append((index, prop, asset, aspect))
    return placed


def _decorations(out, layout, placed):
    columns, rows = layout.columns, layout.rows
    blockers = []
    for index, prop, asset, aspect in placed:
        size = prop["size"]
        width, height = (size, size / aspect) if aspect >= 1 else (size * aspect, size)
        rotation = round(prop.get("rotation", 0) % 360, 2)
        angle = math.radians(rotation)
        half_x = (abs(math.cos(angle)) * width + abs(math.sin(angle)) * height) / 2
        half_y = (abs(math.sin(angle)) * width + abs(math.cos(angle)) * height) / 2
        inset = .004 if prop.get("preferred_size") else 0
        shrink = min(1, (columns - inset) / (2 * max(half_x, width / 2)), (rows - inset) / (2 * max(half_y, height / 2)))
        width, height, half_x, half_y = width * shrink, height * shrink, half_x * shrink, half_y * shrink
        # Objects near the map edge move inwards so both their box and its rotated outline stay inside the map.
        reach_x, reach_y = max(half_x, width / 2), max(half_y, height / 2)
        cx = min(max(prop["x"], reach_x + .001), columns - reach_x - .001)
        cy = min(max(prop["y"], reach_y + .001), rows - reach_y - .001)
        room = prop.get("room")
        out.decoration(f"prop/{index}", asset, round(cx - width / 2, 4), round(cy - height / 2, 4), round(width, 4),
                       round(height, 4), rotation, room=layout.rooms[room - 1]["id"] if room else None)
        if prop.get("block"):
            blockers.append(prop)
    for number, prop in enumerate(blockers):
        outline = polygon(prop["x"], prop["y"], prop["block"], 6, phase=math.pi / 6)
        # Columns block sight like walls; rocks, fountains and statues only stop movement.
        behavior = None if prop.get("blocks") == "all" else COLLISION
        for index, start in enumerate(outline):
            out.wall(f"pillar/{number}/{index}", start, outline[(index + 1) % 6], thickness=.1, artwork=False,
                     behavior=behavior)


def _cells_outline(layout, cells, epsilon, iterations=0):
    members = set(cells)
    loops = boundary_loops(layout, lambda x, y: y * layout.columns + x in members, members)
    return [ring(organic(loop, iterations, epsilon)) for loop in loops]


def _extra_floor(out, layout, number, extra, boundary=None):
    """A painted area: a box, grid cells (optionally rounded) or ready outlines.

    ``slot`` names the material slot whose image replaces the paint.
    """
    name = out.labels.get(extra.get("label"))
    path = extra.get("path", f"extra/{number}")
    options = {"name": name, "paint": extra["paint"], "slot": extra.get("slot"), "opacity": extra.get("opacity", 1)}
    if "box" in extra:
        # Open ground is the map background unless the GM chose a texture for it.
        if extra.get("backdrop") and out.material(extra.get("slot"), path) is None:
            return []
        out.floor(path, *extra["box"], **options)
        return []
    if "polygons" in extra:
        # Outer outlines have a positive area; holes (a negative one) are cut out of them.
        outlines = [ring(outline) for outline in extra["polygons"] if abs(area(outline)) > .02]
        if not any(area(outline) > 0 for outline in outlines):
            return []
    else:
        if extra.get("organic"):
            iterations, epsilon = EXTRA_ORGANIC if extra["organic"] is True else extra["organic"]
        else:
            iterations, epsilon = 0, extra.get("epsilon", EXTRA_EPSILON if extra.get("smooth") or extra.get("walls") else 0)
        outlines = _cells_outline(layout, extra["cells"], epsilon, iterations)
    if boundary is not None:
        outlines = intersect_outlines(outlines, boundary)
    if path == "water/surface":
        layout.emitted_water_area = sum(area(outline) for outline in outlines)
    if not any(area(outline) > 0 for outline in outlines):
        return []
    # Painted areas tolerate looser boxes than walkable floors, which keeps their block count low.
    for piece, (box, shape) in enumerate(floor_blocks(outlines, layout.columns, layout.rows,
                                                      smallest=extra.get("blocks", 16),
                                                      overlap=0 if options["opacity"] < 1 else OVERLAP)):
        out.floor(f"{path}/{piece}", *box, shape=shape, **options)
    return outlines


def _chamber_outlines(layout):
    """Use the same shaped chamber boundary for its floor and collision walls.

    Cross-shaped chambers retain square corners. Their door endpoints can lie
    inside a long straight run removed by the cell tracer; inserting them
    retains the full opening, including when doors are disabled.
    """
    result = {}
    fixed = {point for border in layout.open_edges for point in (border[:2], border[2:])}
    for number, room in enumerate(layout.rooms, 1):
        shape = room.get("shape", "rectangle")
        if shape == "rectangle":
            continue
        if shape in ("circle", "oval", "octagon"):
            result[number] = [_curved_chamber(layout, room, number)]
            continue
        cells = {layout.index(x, y) for y in range(room["y"], room["y"] + room["height"])
                 for x in range(room["x"], room["x"] + room["width"])
                 if layout.room_of[layout.index(x, y)] == number}
        loops = boundary_loops(layout, lambda x, y: layout.index(x, y) in cells, cells)
        anchored = []
        for loop in loops:
            points = []
            for start, end in zip(loop, loop[1:] + loop[:1]):
                points.append(start)
                middle = [point for point in fixed if point not in (start, end)
                          and min(start[0], end[0]) <= point[0] <= max(start[0], end[0])
                          and min(start[1], end[1]) <= point[1] <= max(start[1], end[1])]
                points.extend(sorted(middle, key=lambda p: (p[0] - start[0]) ** 2 + (p[1] - start[1]) ** 2))
            anchored.append(ring(points))
        result[number] = anchored
    return result


def _curved_chamber(layout, room, number):
    """An analytic chamber with short, flat approaches at its real door sockets.

    Rasterizing and then rounding an ellipse preserves visible cell steps.
    Extend each corridor side to its intersection with the curve. A radial
    splice at the socket would dip back into the passage before joining it.
    The same outline paints and blocks the chamber and its short approaches.
    """
    cx, cy = room["cx"], room["cy"]
    rx, ry = room["width"] / 2, room["height"] / 2
    if room["shape"] == "octagon":
        outline = [(cx + x * rx, cy + y * ry) for x, y in
                   ((1, -.4), (1, .4), (.4, 1), (-.4, 1), (-1, .4), (-1, -.4), (-.4, -1), (.4, -1))]
    else:
        # Small enough chords to follow the curve without multiplying walls
        # by the map's pixel resolution. The grid's cell centers stay inside.
        count = max(32, math.ceil(math.tau * max(rx, ry) / .7))
        outline = [(cx + rx * math.cos(math.tau * i / count), cy + ry * math.sin(math.tau * i / count))
                   for i in range(count)]
    angle = lambda p: math.atan2((p[1] - cy) / ry, (p[0] - cx) / rx) % math.tau  # noqa: E731
    openings = [socket["edge"] for connection in layout.connections for socket in connection["sockets"]
                if socket["room"] == number]
    # Other consumers may open a room edge without adding a connection record.
    for border in layout.open_edges:
        ax, ay, bx, by = border
        adjacent = ((ax - 1, ay), (ax, ay)) if ax == bx else ((ax, ay - 1), (ax, ay))
        if border not in openings and any(layout.inside(x, y) and layout.room_of[layout.index(x, y)] == number
                                         for x, y in adjacent):
            openings.append(border)
    approaches = []
    for border in openings:
        first, last = border[:2], border[2:]
        def project(point):
            x, y = point
            vertical = border[0] == border[2]
            offset = abs((y - cy) / ry if vertical else (x - cx) / rx)
            reach = min(1, 1.4 - offset) if room["shape"] == "octagon" else math.sqrt(max(0, 1 - offset ** 2))
            return ((cx + math.copysign(rx * reach, x - cx), y) if vertical
                    else (x, cy + math.copysign(ry * reach, y - cy)))

        entry, exit = project(first), project(last)
        start, end = angle(entry), angle(exit)
        if (end - start) % math.tau > math.pi:
            first, last, entry, exit, start, end = last, first, exit, entry, end, start
        span = (end - start) % math.tau
        outline = [point for point in outline if (angle(point) - start) % math.tau > span + 1e-9]
        approaches.append((start, [entry, first, last, exit]))
    # Keep a useful chord at each junction. Sub-.1-cell wall segments are not
    # valid builder objects, so retaining such a sample would leave a gap.
    junctions = [point for _, approach in approaches for point in (approach[0], approach[-1])]
    outline = [point for point in outline if all(math.dist(point, joint) >= .11 for joint in junctions)]
    ordered = sorted([(angle(point), [point]) for point in outline] + approaches, key=lambda item: item[0])
    result = []
    for _, points in ordered:
        for x, y in points:
            point = (round(x, 4), round(y, 4))
            if not result or point != result[-1]:
                result.append(point)
    if len(result) > 1 and result[-1] == result[0]:
        result.pop()
    return result


def _floors(out, layout, outlines, chambers):
    edges_of = {}
    layout.emitted_water_area = None
    for number, extra in enumerate(layout.extra_floors):
        if extra.get("order", "under") == "under":
            edges_of[number] = _extra_floor(out, layout, number, extra)
    rooms = {number: room for number, room in enumerate(layout.rooms, 1)}
    if layout.floor_mode == "runs":
        for number, room in rooms.items():
            if number in chambers:
                for piece, (box, shape) in enumerate(floor_blocks(chambers[number], layout.columns, layout.rows)):
                    out.floor(f"room/{number - 1}/floor" + (f"/{piece}" if piece else ""), *box, shape=shape,
                              name=room["name"], room=room["id"], paint=layout.zone_paint.get(number, layout.floor_paint))
                continue
            out.floor(f"room/{number - 1}/floor", room["x"], room["y"], room["width"], room["height"],
                      name=room["name"], room=room["id"], paint=layout.zone_paint.get(number, layout.floor_paint))
        for number, run in enumerate(layout.runs):
            out.floor(f"corridor/{number}", *run, socket="corridor",
                      paint=layout.zone_paint.get(CORRIDOR, layout.floor_paint))
    elif layout.floor_mode == "outline":
        # Caves and passages are shaped floors cut from the wall outlines, so floor and walls coincide.
        name = out.labels[OUTLINE_NAMES.get(layout.kind, "passages")]
        for number, (box, shape) in enumerate(floor_blocks(outlines, layout.columns, layout.rows)):
            out.floor(f"cave/floor/{number}", *box, name=name, shape=shape, socket="corridor", paint=layout.floor_paint)
        for number, room in rooms.items():
            if room.get("rect"):
                out.floor(f"room/{number - 1}/floor", room["x"], room["y"], room["width"], room["height"],
                          name=room["name"], room=room["id"], paint=layout.zone_paint.get(number, layout.floor_paint))
    else:
        cells = {}
        for key in range(layout.columns * layout.rows):
            if layout.floor[key] and layout.zone[key] not in layout.skip_zones:
                cells.setdefault(layout.zone[key], []).append(key)
        for zone in sorted(cells):
            members = cells[zone]
            room = rooms.get(zone)
            xs = [key % layout.columns for key in members]
            ys = [key // layout.columns for key in members]
            x, y, w, h = min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
            name = room["name"] if room else out.labels["passages"] if zone == CORRIDOR else None
            options = {"name": name, "room": room["id"] if room else None,
                       "socket": "floor" if room else "corridor", "paint": layout.zone_paint.get(zone, layout.floor_paint),
                       "slot": layout.zone_slot.get(zone, "floor")}
            path = f"room/{zone - 1}/floor" if room else f"zone/{zone}"
            if len(members) == w * h:
                out.floor(path, x, y, w, h, **options)
                continue
            shapes = floor_blocks(_cells_outline(layout, members, 0), layout.columns, layout.rows)
            for piece, (box, shape) in enumerate(shapes):
                out.floor(path if piece == 0 else f"{path}/{piece}", *box, shape=shape, **options)
    for number, extra in enumerate(layout.extra_floors):
        if extra.get("order") == "over":
            # Cell masks describe navigable centers, not the continuous cave
            # edge. Water and its banks/depth must use the actual wall boundary.
            boundary = outlines if layout.field is not None and (extra.get("slot") == "water"
                                                                 or extra.get("feature") == "water") else None
            edges_of[number] = _extra_floor(out, layout, number, extra, boundary)
    layout.extra_outlines = edges_of


def _joined_chamber_walls(segments):
    """Join axial approaches to corridor walls, including sub-cell extensions.

    The short extension between a grid socket and an ellipse can be below the
    builder's minimum wall length. Merging it before emission keeps that whole
    side continuous without moving the doorway or dropping part of the wall.
    """
    axes, other = {}, []
    for path, start, end in segments:
        if start == end:
            continue
        if start[0] == end[0] or start[1] == end[1]:
            vertical = start[0] == end[0]
            coordinate = start[0] if vertical else start[1]
            low, high = sorted((start[1], end[1]) if vertical else (start[0], end[0]))
            axes.setdefault((vertical, coordinate), []).append((low, high, path))
        else:
            other.append((path, start, end))
    for (vertical, coordinate), intervals in sorted(axes.items()):
        merged = []
        for low, high, path in sorted(intervals):
            if merged and low <= merged[-1][1] + 1e-7:
                previous = merged[-1]
                merged[-1] = (previous[0], max(previous[1], high), previous[2])
            else:
                merged.append((low, high, path))
        for low, high, path in merged:
            other.append((path, (coordinate, low) if vertical else (low, coordinate),
                          (coordinate, high) if vertical else (high, coordinate)))
    return other


def _walls(out, layout, outlines, chambers):
    columns, rows = layout.columns, layout.rows
    chamber_walls = []
    if layout.walls:
        for number, loops in chambers.items():
            for loop_number, outline in enumerate(loops):
                for index, start in enumerate(outline):
                    end = outline[(index + 1) % len(outline)]
                    if edge(*start, *end) not in layout.open_edges:
                        chamber_walls.append((f"wall/room/{number}/{loop_number}/{index}", start, end))
    if layout.walls and layout.smooth:
        for loop_number, outline in enumerate(outlines):
            for index, start in enumerate(outline):
                out.wall(f"wall/{loop_number}/{index}", start, outline[(index + 1) % len(outline)])
    borders, heavy = set(), set()
    outer = layout.outer_zones
    for y in range(rows):
        for x in range(columns):
            if not layout.is_floor(x, y):
                continue
            zone = layout.zone[layout.index(x, y)]
            for nx, ny in ((x + 1, y), (x, y + 1), (x - 1, y), (x, y - 1)):
                border = (edge(max(x, nx), y, max(x, nx), y + 1) if nx != x else edge(x, max(y, ny), x + 1, max(y, ny)))
                if border in layout.open_edges:
                    continue
                if not layout.is_floor(nx, ny):
                    if layout.walls and not layout.smooth and zone not in layout.open_zones and zone not in chambers:
                        borders.add(border)
                elif layout.zone_walls and (nx, ny) > (x, y):
                    other = layout.zone[layout.index(nx, ny)]
                    if zone in chambers or other in chambers:
                        continue
                    if other != zone and not (zone in layout.open_zones and other in layout.open_zones):
                        # Outer walls (a castle's curtain) are thicker than the walls inside.
                        (heavy if outer and (zone in outer) != (other in outer) else borders).add(border)
    for number, (x1, y1, x2, y2) in enumerate(unit_runs(borders)):
        chamber_walls.append((f"wall/run/{number}", (x1, y1), (x2, y2)))
    for path, start, end in _joined_chamber_walls(chamber_walls) if chambers else chamber_walls:
        out.wall(path, start, end, thickness=layout.wall_thickness)
    for number, (x1, y1, x2, y2) in enumerate(unit_runs(heavy) if heavy else ()):
        out.wall(f"wall/outer/{number}", (x1, y1), (x2, y2), thickness=HEAVY_THICKNESS)
    for number, outlines_of in sorted(layout.extra_outlines.items()):
        if layout.extra_floors[number].get("walls"):
            for loop_number, outline in enumerate(outlines_of):
                for index, start in enumerate(outline):
                    # The painted thicket is its look; its edge only blocks sight.
                    out.wall(f"extra/{number}/wall/{loop_number}/{index}", start, outline[(index + 1) % len(outline)],
                             behavior=THICKET, artwork=False)
    for number, item in enumerate(layout.extra_walls):
        points = item["points"]
        pairs = zip(points, points[1:] + points[:1]) if item.get("closed") else zip(points, points[1:])
        for index, (start, end) in enumerate(pairs):
            out.wall(f"obstacle/{number}/{index}", (round(start[0], 3), round(start[1], 3)),
                     (round(end[0], 3), round(end[1], 3)))
    if layout.borders is not None:
        _province_borders(out, layout)


def _province_borders(out, layout):
    """Province borders are thin lines that block nothing."""
    if layout.hexes:
        for pair, lines in layout.hexes.borders(layout.borders).items():
            for index, (start, end) in enumerate(lines):
                out.wall(f"border/{pair[0]}/{pair[1]}/{index}", start, end, behavior=PASS_ALL,
                         thickness=BORDER_THICKNESS, slot=False)
        return
    columns, labels = layout.columns, layout.borders
    pairs = {}
    for y in range(layout.rows):
        for x in range(columns):
            if not layout.is_floor(x, y):
                continue
            for nx, ny in ((x + 1, y), (x, y + 1)):
                if layout.is_floor(nx, ny) and labels[layout.index(nx, ny)] != labels[layout.index(x, y)]:
                    pair = tuple(sorted((labels[layout.index(x, y)], labels[layout.index(nx, ny)])))
                    border = edge(nx, y, nx, y + 1) if nx != x else edge(x, ny, x + 1, ny)
                    pairs.setdefault(pair, set()).add(border)
    for pair, edges in sorted(pairs.items()):
        for number, line in enumerate(chains(edges)):
            # Borders bend with the land instead of following the grid.
            points = _reduce([(round(x, 4), round(y, 4)) for x, y in chaikin(_split_long(line, False), 3, False)], .3)
            for index, (start, end) in enumerate(zip(points, points[1:])):
                out.wall(f"border/{pair[0]}/{pair[1]}/{number}/{index}", start, end, behavior=PASS_ALL,
                         thickness=BORDER_THICKNESS, slot=False)


def _doors(out, layout, recipe):
    if not recipe["doors"]:
        return
    depth = {number: room.get("depth", 0) for number, room in enumerate(layout.rooms, 1)}
    for number, door in enumerate(layout.doors):
        if "room" in door:
            room = door["room"]
        else:
            numbered = [zone for zone in door.get("zones", ()) if zone in depth]
            room = max(numbered, key=lambda zone: (depth[zone], zone)) if numbered else None
        x1, y1, x2, y2 = door["edge"]
        row = {"id": element_id(out.pid, f"door/{number}"), "layerId": out.layer_ids["walls"],
               "assetId": out.material("door", f"door/{number}"),
               "x1": x1, "y1": y1, "x2": x2, "y2": y2, "thickness": DOOR_THICKNESS,
               "state": "locked" if door.get("locked") else "closed"}
        if door.get("locked"):
            # A mechanism opens it; players cannot open or unlock it by hand.
            row["interactionEnabled"] = False
        if door.get("secret"):
            row.update(presentation="secret", discovered=False)
        out.doors.append(row)
        door["id"] = row["id"]
        out.elements[row["id"]] = {"room": layout.rooms[room - 1]["id"] if room else None, "socket": "door"}


def _lights(out, layout, recipe, lighting, glows=()):
    if recipe["lighting"] == "none":
        return
    glows = list(layout.glows) + list(glows)
    unlit = recipe["lighting"] == "dark" or layout.lights == []
    if unlit and not glows:
        return
    out.layers.append({"id": out.layer_ids["lights"], "name": out.labels["layerLights"], "visible": True, "locked": False})
    if unlit:
        candidates = []
    elif layout.lights is not None:
        candidates = [(light, light.get("room")) for light in layout.lights]
    else:
        candidates = []
        for number, room in enumerate(layout.rooms, 1):
            if recipe["lighting"] == "sparse" and room["role"] not in ("entrance", "goal") and not lighting.chance(.35):
                continue
            x, y = (room["anchor"][0] + .5, room["anchor"][1] + .5) if "anchor" in room else (room["cx"], room["cy"])
            candidates.append(({"x": x, "y": y, "radius": max(room["width"], room["height"]) / 2 + .5}, number))
    # Glowing features (lava, fungi, braziers) light themselves even in a dark map.
    candidates += [(glow, glow.get("room")) for glow in glows]
    for index, (light, room) in enumerate(candidates):
        radius = min(light["radius"], 30)
        row = {"id": element_id(out.pid, f"light/{index}"), "layerId": out.layer_ids["lights"],
               "x": light["x"], "y": light["y"], "brightRadius": round(radius, 2), "dimRadius": round(radius * 1.6, 2),
               "color": light.get("color", layout.light["color"]), "intensity": light.get("intensity", .8),
               "enabled": True, "rotation": 0, "angle": 360,
               "animation": light.get("animation", layout.light["animation"])}
        out.lights.append(row)
        out.elements[row["id"]] = {"room": layout.rooms[room - 1]["id"] if room else None, "socket": "light"}


def _regions(out, layout):
    """Mechanism regions; their graphs name doors by index until the IDs exist."""
    if not layout.regions:
        return
    out.layers.append({"id": out.layer_ids["mechanisms"], "name": out.labels["layerMechanisms"], "visible": True,
                       "locked": False})
    for index, region in enumerate(layout.regions):
        blueprint = region["blueprint"]
        for graph in blueprint["graphs"].values():
            for node in graph["nodes"]:
                if node["type"] == "reference" and isinstance(node.get("targetId"), int):
                    node["targetId"] = layout.doors[node["targetId"]]["id"]
        row = {"id": element_id(out.pid, f"region/{index}"), "layerId": out.layer_ids["mechanisms"],
               "name": out.labels[region["label"]].replace("{n}", str(region["number"])),
               "x": region["x"], "y": region["y"], "width": region["width"], "height": region["height"],
               "enabled": True, "blueprint": blueprint}
        out.regions.append(row)
        room = region.get("room")
        out.elements[row["id"]] = {"room": layout.rooms[room - 1]["id"] if room else None, "socket": "mechanism"}
