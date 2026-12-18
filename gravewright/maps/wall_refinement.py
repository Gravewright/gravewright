"""Ordered, conservative cleanup of a reviewed wall centerline graph."""
from collections import defaultdict

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

from .wall_clipping import clip
from .wall_pixels import detection_mask, detail_support


def connected_edges(segments):
    """Split exact T contacts and overlaps before computing graph topology.

    Do not snap nearby tips: those may be doorways or exclusion boundaries.
    The preview is bounded to 1024 segments; vectorize the endpoint search.
    """
    if not segments:
        return []
    points = np.array(sorted({tuple(p) for edge in segments for p in edge}))
    result = set()
    for a, b in segments:
        delta = np.asarray(b)-a
        squared = delta @ delta
        if squared <= 1e-16:
            continue
        along = (points-a) @ delta / squared
        distance = np.linalg.norm(points-(a+along[:, None]*delta), axis=1)
        indices = np.flatnonzero((along >= -1e-10) & (along <= 1+1e-10) & (distance < 1e-7))
        chain = [tuple(points[i]) for i in indices[np.argsort(along[indices])]]
        result.update(tuple(sorted((p, q))) for p, q in zip(chain, chain[1:]) if p != q)
    return sorted(result)


def cyclic_blocks(segments):
    """Iterative biconnected edge decomposition, including chorded polygons."""
    graph = defaultdict(set)
    for a, b in segments:
        graph[a].add(b)
        graph[b].add(a)
    order, low, parent, pending, blocks = {}, {}, {}, [], []
    for root in sorted(graph):
        if root in order:
            continue
        order[root] = low[root] = len(order)
        stack = [(root, iter(sorted(graph[root])))]
        while stack:
            node, neighbors = stack[-1]
            following = next(neighbors, None)
            if following is not None:
                if following == parent.get(node):
                    continue
                edge = tuple(sorted((node, following)))
                if following not in order:
                    pending.append(edge)
                    parent[following] = node
                    order[following] = low[following] = len(order)
                    stack.append((following, iter(sorted(graph[following]))))
                elif order[following] < order[node]:
                    pending.append(edge)
                    low[node] = min(low[node], order[following])
                continue
            stack.pop()
            if node not in parent:
                continue
            ancestor = parent[node]
            low[ancestor] = min(low[ancestor], low[node])
            if low[node] >= order[ancestor]:
                boundary = tuple(sorted((ancestor, node)))
                block = []
                while pending:
                    edge = pending.pop()
                    block.append(edge)
                    if edge == boundary:
                        break
                if len(block) >= 3:
                    blocks.append(block)
    return blocks, graph


def outer_ring(graph):
    """Walk a planar block's outer face, retaining concave wall boundaries."""
    neighbors = {p: sorted(adjacent, key=lambda q: np.arctan2(q[1]-p[1], q[0]-p[0]))
                 for p, adjacent in graph.items()}
    visited, rings = set(), []
    for start in sorted(graph):
        for following in neighbors[start]:
            if (start, following) in visited:
                continue
            a, b, ring = start, following, []
            while (a, b) not in visited:
                visited.add((a, b))
                ring.append(a)
                adjacent = neighbors[b]
                a, b = b, adjacent[(adjacent.index(a)+1) % len(adjacent)]
            points = np.asarray(ring)
            area = abs(np.sum(points[:, 0]*np.roll(points[:, 1], 1)
                              - points[:, 1]*np.roll(points[:, 0], 1)))/2
            rings.append((float(area), ring))
    return max(rings, key=lambda item: item[0])


def simplify_supported(path, tolerance, supported, ring=False):
    """Split only the unsupported shortcut, instead of undoing the whole chain."""
    data = np.asarray(path)
    keep = {0, len(path)-1}
    stack = [(0, len(path)-1)]
    while stack:
        start, end = stack.pop()
        if end <= start+1:
            continue
        delta = data[end]-data[start]
        squared = delta @ delta
        part = data[start+1:end]-data[start]
        along = np.clip(part @ delta / squared, 0, 1) if squared else np.zeros(len(part))
        distances = np.linalg.norm(part-along[:, None]*delta, axis=1)
        offset = int(np.argmax(distances))
        bend = distances[offset]
        if bend > tolerance or (ring and start == 0 and end == len(path)-1 and bend > 1e-7):
            middle = start+1+offset
        elif bend > 1e-7 and not supported(path[start], path[end]):
            # Bisect unsupported shortcuts instead of repeatedly selecting
            # their first point; other supported subchains still simplify.
            middle = (start+end)//2
        else:
            continue
        keep.add(middle)
        stack.extend(((start, middle), (middle, end)))
    return [path[i] for i in sorted(keep)]


def tracks(segments):
    """Trace chains between fixed junctions; retain independent closed rings."""
    graph = defaultdict(set)
    for a, b in segments:
        a, b = tuple(a), tuple(b)
        if a != b:
            graph[a].add(b)
            graph[b].add(a)
    visited, result = set(), []

    def trace(start, following):
        path = [start]
        previous, current = start, following
        visited.add(frozenset((previous, current)))
        while True:
            path.append(current)
            if current == start or len(graph[current]) != 2:
                break
            following = next(p for p in graph[current] if p != previous)
            previous, current = current, following
            visited.add(frozenset((previous, current)))
        result.append(path)

    starts = sorted(graph, key=lambda p: (len(graph[p]) == 2, p))
    for start in starts:
        for following in sorted(graph[start]):
            if frozenset((start, following)) not in visited:
                trace(start, following)
    return result, {point: len(neighbors) for point, neighbors in graph.items()}


def length(path):
    return float(np.linalg.norm(np.diff(np.asarray(path), axis=0), axis=1).sum())


def edges(paths):
    return [(a, b) for path in paths for a, b in zip(path, path[1:]) if a != b]


def intact(a, b, excluded):
    pieces = clip([(a, b)], excluded)
    return len(pieces) == 1 and np.allclose(pieces[0], (a, b), atol=1e-8, rtol=0)


def filled_wall(ring, mask, excluded):
    """Only solid predicted wall interiors qualify as redundant little loops."""
    points = np.asarray(ring)
    low = np.maximum(0, np.floor(points.min(axis=0)).astype(int))
    high = np.minimum((mask.shape[1]-1, mask.shape[0]-1), np.ceil(points.max(axis=0)).astype(int))
    with Image.new('L', tuple((high-low+1).tolist())) as image:
        ImageDraw.Draw(image).polygon([tuple(p-low) for p in points], fill=1)
        inside = np.asarray(image).astype(bool)
        ys, xs = slice(low[1], high[1]+1), slice(low[0], high[0]+1)
        return bool(inside.any() and not excluded[ys, xs][inside].any() and mask[ys, xs][inside].mean() >= .9)


def resample(path, count):
    points = np.asarray(path)
    distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    along = np.linspace(0, distance[-1], count)
    return np.column_stack([np.interp(along, distance, points[:, axis]) for axis in (0, 1)])


def loop_centerline(graph, ports, supported):
    """Collapse a bent two-sided link along its middle, not across its bend."""
    if any(len(neighbors) != 2 for neighbors in graph.values()):
        return None
    start, end = ports
    sides = []
    for following in sorted(graph[start]):
        path, previous, current = [start], start, following
        while current != end:
            if current == start or len(path) > len(graph):
                return None
            path.append(current)
            previous, current = current, next(p for p in graph[current] if p != previous)
        sides.append(path + [end])
    count = max(3, int(np.ceil(max(length(path) for path in sides)/2))+1)
    middle = [tuple(p) for p in (resample(sides[0], count)+resample(sides[1], count))/2]
    if not all(supported(a, b) for a, b in zip(middle, middle[1:])):
        # A solid link can contain a small confidence defect. Keep the shorter
        # existing route instead of retaining both sides or inventing a chord
        # through unsupported pixels. This fallback only removes geometry.
        return edges([min(sides, key=length)])
    return edges([simplify_supported(middle, 1.5, supported)])


def refine(segments, probability, scale, architecture, annotations):
    """Remove isolates, collapse links, prune spurs, repair gaps, then simplify.

    Independent rings survive; only small attached loops with solid wall
    interiors may collapse. Marks and evidence of passages outrank cleanup.
    All thresholds are in bounded classifier pixels, independent of scene zoom.
    """
    mask, forced = detection_mask(probability, annotations)
    detail = detail_support(mask, probability, annotations)
    excluded = (annotations == 1) | (annotations == 3)
    lines = [(tuple(v/scale for v in s[:2]), tuple(v/scale for v in s[2:])) for s in segments]
    paths, degree = tracks(connected_edges(lines))
    radius = ndimage.distance_transform_edt(np.pad(mask, 1))[1:-1, 1:-1]

    def supported(a, b):
        count = max(2, int(np.ceil(np.linalg.norm(np.asarray(b)-a)*2))+1)
        pixels = np.floor(np.linspace(a, b, count)).astype(int)
        pixels[:, 0] = np.clip(pixels[:, 0], 0, mask.shape[1]-1)
        pixels[:, 1] = np.clip(pixels[:, 1], 0, mask.shape[0]-1)
        return bool(detail[pixels[:, 1], pixels[:, 0]].all() and intact(a, b, excluded))

    def protected(path):
        return any(not intact(a, b, forced) for a, b in zip(path, path[1:]))

    def cut_end(path):
        # Keep short wall pieces that stop at a painted exclusion boundary.
        return any(excluded[max(0,int(y)-1):int(y)+2, max(0,int(x)-1):int(x)+2].any()
                   for x, y in (path[0], path[-1]))

    def thickness(path):
        pixels = np.floor(resample(path, max(2, int(length(path)/2)+1))).astype(int)
        pixels = np.clip(pixels, (0, 0), (mask.shape[1]-1, mask.shape[0]-1))
        return float(np.median(radius[pixels[:, 1], pixels[:, 0]]))

    # 1. Remove small disconnected trees as a whole, including forked noise.
    # Any cycle, painted wall or exclusion boundary protects its component.
    lines = edges(paths)
    _, graph = cyclic_blocks(lines)
    visited, discarded = set(), set()
    for root in sorted(graph):
        if root in visited:
            continue
        pending, nodes = [root], set()
        while pending:
            node = pending.pop()
            if node in nodes:
                continue
            nodes.add(node)
            pending.extend(graph[node] - nodes)
        visited.update(nodes)
        component = [(a, b) for a in nodes for b in graph[a] if a < b]
        if (len(component) == len(nodes)-1
                and np.ptp(np.asarray(list(nodes)), axis=0).max() < 24
                and sum(length(edge) for edge in component) < 48
                and not any(protected(edge) or cut_end(edge) for edge in component)):
            discarded.update(nodes)
    paths = [path for path in paths if path[0] not in discarded]
    # Longer components can still contain a short standalone stroke.
    paths = [path for path in paths if not (
        degree[path[0]] == degree[path[-1]] == 1 and length(path) < np.clip(4*thickness(path), 18, 24)
        and not protected(path) and not cut_end(path))]

    # 2. Collapse each small solid cyclic block, including adjacent triangles
    # and polygons whose attachment meets the middle of another segment.
    lines = edges(paths)
    blocks, graph = cyclic_blocks(lines)
    removed, replacements = set(), []
    for block in blocks:
        nodes = sorted({p for edge in block for p in edge})
        local = defaultdict(set)
        for a, b in block:
            local[a].add(b)
            local[b].add(a)
        ports = [p for p in nodes if graph[p] - local[p]]
        if not ports or any(protected(edge) for edge in block):
            continue
        points = np.asarray(nodes)
        span = float(np.ptp(points, axis=0).max())
        width = float(np.median([thickness(edge) for edge in block]))
        if span > np.clip(12*width, 48, 64):
            continue
        area, ring = outer_ring(local)
        # Boundary segments underestimate thickness at a bent solid link.
        # Its area/perimeter also estimates the width of the filled interior.
        width = max(width, area/max(length(ring + [ring[0]]), 1))
        # Area/span bounds the width of the blob, independently of how many
        # diagonals it contains. Hollow rooms and painted exclusions survive.
        if area/max(span, 1) > np.clip(4*width, 8, 24):
            continue
        if not filled_wall(ring, detail, excluded):
            continue
        if len(ports) == 1:
            replacement = []
        elif len(ports) == 2 and supported(*ports):
            replacement = [tuple(ports)]
        elif len(ports) == 2 and all(len(adjacent) == 2 for adjacent in local.values()):
            replacement = loop_centerline(local, ports, supported)
            if replacement is None:
                continue
        else:
            # Keep the dominant through-line straight when a side branch joins
            # it; an average of all ports would bend the trunk toward the spur.
            locations = np.asarray(ports)
            distances = np.linalg.norm(locations[:, None]-locations[None, :], axis=2)
            i, j = np.unravel_index(np.argmax(distances), distances.shape)
            center = tuple((locations[i]+locations[j])/2)
            replacement = [(p, center) for p in ports if p != center]
            if not all(supported(a, b) for a, b in replacement):
                continue
        # A chain of blobs can extend a real wall beyond its external ports.
        # Keep that substantial terminal arm as a centerline instead of erasing
        # the whole extension when contracting the cycles. Tiny lobes disappear.
        candidates = []
        for index, (a, b) in enumerate(replacement or [(ports[0], ports[0])]):
            delta = np.asarray(b)-a
            squared = delta @ delta
            along = np.clip((points-a) @ delta/squared, 0, 1) if squared else np.zeros(len(points))
            projections = a+along[:, None]*delta
            candidates.append((np.linalg.norm(points-projections, axis=1), projections, index))
        distances = np.array([item[0] for item in candidates])
        nearest = distances.argmin(axis=0)
        farthest = int(np.argmax(distances[nearest, np.arange(len(points))]))
        distance = distances[nearest[farthest], farthest]
        if distance > max(10, 2*width):
            _, projections, index = candidates[nearest[farthest]]
            attachment = tuple(projections[farthest])
            direction = (points[farthest]-attachment)/distance
            along = (points-attachment) @ direction
            rim = points[along >= along.max()-max(2*width, 1)]
            tip = tuple(rim.mean(axis=0)-direction*min(width/2, distance/3))
            if supported(attachment, tip):
                if replacement:
                    a, b = replacement.pop(index)
                    replacement.extend((p, q) for p, q in ((a, attachment), (attachment, b)) if p != q)
                replacement.append((attachment, tip))
        removed.update(tuple(sorted(edge)) for edge in block)
        replacements.extend(replacement)
    kept, _ = tracks([edge for edge in lines if tuple(sorted(edge)) not in removed] + replacements)

    # 3. Peel short branched spurs until stable. Re-tracing joins the surviving
    # arm to its stem, charging their full length on the next pass.
    for _ in range(len(edges(kept))):
        paths, degree = tracks(edges(kept))
        candidates = defaultdict(list)
        for index, path in enumerate(paths):
            tip, joint = path[0], path[-1]
            if degree[joint] == 1:
                tip, joint = joint, tip
            if degree[tip] != 1 or degree[joint] < 3:
                continue
            cost = length(path)
            if (cost < np.clip(4*thickness(path), 12, 18)
                    and not protected(path) and not cut_end(path)):
                candidates[joint].append((cost, index))
        removed = set()
        for joint, branches in candidates.items():
            # Retain at least two arms of a junction, including at the end of
            # a real wall. Never replace a small Y with an arbitrary lone tip.
            for cost, index in sorted(branches)[:degree[joint]-2]:
                removed.add(index)
        kept = [path for index, path in enumerate(paths) if index not in removed]
        if not removed:
            break

    # 4. Join facing ends only where the classifier supports a short interruption.
    # Reuse detection's doorway/exclusion checks, then trace the joined graph.
    from .wall_gaps import repair
    paths, _ = tracks(edges(kept))
    paths, mask = repair(paths, mask, probability, annotations)
    detail |= mask & ~excluded
    kept, _ = tracks(edges(paths))
    # A painted cycle must not turn into two identical shortcuts and disappear.
    protected_cycles = set()
    for block in cyclic_blocks(edges(kept))[0]:
        if any(protected(edge) for edge in block):
            protected_cycles.update(p for edge in block for p in edge)

    # 5. Simplify within supported wall pixels, keeping junctions and green anchors.
    result = []
    fixed = set()
    tolerance = {'straight': 5., 'organic': 4., 'hybrid': 4.5}[architecture]
    for path in kept:
        if path[0] == path[-1] and length(path) < 28:
            result.extend(edges([path]))
            fixed.update(path)
            continue
        # Fix junctions and the boundaries of painted runs, not every raster
        # subdivision within a continuous brush stroke. Shortcuts in a green
        # run must remain entirely inside that stroke.
        pins = {0, len(path)-1}
        painted = [not intact(a, b, forced) for a, b in zip(path, path[1:])]
        for i, marked in enumerate(painted):
            if marked:
                fixed.update((path[i], path[i+1]))
                if i == 0 or not painted[i-1]:
                    pins.add(i)
                if i == len(painted)-1 or not painted[i+1]:
                    pins.add(i+1)
        if path[0] == path[-1]:
            pins.add(max(range(len(path)), key=lambda i: np.linalg.norm(np.asarray(path[i])-path[0])))
        points = []
        ordered = sorted(pins)
        for start, end in zip(ordered, ordered[1:]):
            part = path[start:end+1]
            support = (lambda a, b: supported(a, b) and intact(a, b, ~forced)) if painted[start] else supported
            preserve_bend = path[0] == path[-1] or any(p in protected_cycles for p in part)
            simplified = simplify_supported(part, tolerance, support, ring=preserve_bend)
            points.extend(simplified[:-1])
        points.append(path[-1])
        result.extend((a, b) for a, b in zip(points, points[1:]) if a != b)
    if architecture == 'straight':
        from .wall_alignment import align
        result = align(result, mask, lambda a, b, _: supported(a, b), fixed=fixed)
    # Collinear subdivisions do not add geometry, even on painted stretches.
    # Keep junctions, corners and closed pillars while reducing wall objects.
    paths, _ = tracks(result)
    result = edges([simplify_supported(path, 1e-7, supported) for path in paths])
    # Cutting is the last step: ignored areas never acquire an outline or bridge.
    result = clip(result, excluded)
    if len(result) > 1024:
        from .services import MapError
        raise MapError('Detection is too complex. Add more samples.')
    return [[a[0]*scale, a[1]*scale, b[0]*scale, b[1]*scale] for a, b in result]
