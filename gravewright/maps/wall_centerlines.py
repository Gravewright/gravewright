"""In-memory thinning and connected paths through predicted wall interiors."""
import numpy as np
from scipy import ndimage

from .services import MapError


def skeleton(mask):
    """Two-pass Zhang–Suen thinning; update each pass simultaneously.

    Algorithm: doi:10.1145/357994.358023. Implementation uses NumPy arrays;
    no reference implementation or additional image dependency is bundled.
    """
    padded = np.pad(mask.astype(bool), 1)
    center = padded[1:-1, 1:-1]
    neighbors = (padded[:-2, 1:-1], padded[:-2, 2:], padded[1:-1, 2:], padded[2:, 2:],
                 padded[2:, 1:-1], padded[2:, :-2], padded[1:-1, :-2], padded[:-2, :-2])
    for _ in range(max(mask.shape)):
        changed = False
        for second in (False, True):
            count = np.zeros(mask.shape, dtype=np.uint8)
            transitions = np.zeros_like(count)
            for i, neighbor in enumerate(neighbors):
                count += neighbor
                transitions += ~neighbor & neighbors[(i+1) % 8]
            north, east, south, west = neighbors[0::2]
            if second:
                protected = (north & east & west) | (north & south & west)
            else:
                protected = (north & east & south) | (east & south & west)
            remove = center & (count >= 2) & (count <= 6) & (transitions == 1) & ~protected
            if remove.any():
                center[remove] = False
                changed = True
        if not changed:
            return center.copy()
    raise MapError('Detection is too complex. Add more samples.')


def graph(mask):
    """Connect skeleton pixels, excluding diagonal shortcuts around a corner."""
    ys, xs = np.nonzero(mask)
    if len(xs) > 100000:
        raise MapError('Detection is too complex. Add more samples.')
    points = set(zip(xs.tolist(), ys.tolist()))
    result = {point: set() for point in sorted(points)}
    for x, y in result:
        for dx, dy in ((1, 0), (0, 1), (1, 1), (1, -1)):
            other = (x+dx, y+dy)
            if other not in points:
                continue
            if dx and dy and ((x+dx, y) in points or (x, y+dy) in points):
                continue
            result[x, y].add(other)
            result[other].add((x, y))
    return result


def prune(network, radius, forced):
    """Remove short terminal spurs; never bridge a gap or remove a closed loop."""
    for _ in range(8):
        remove = set()
        for start in network:
            if len(network[start]) != 1:
                continue
            points = [start]
            previous, current = start, next(iter(network[start]))
            length = float(np.hypot(current[0]-start[0], current[1]-start[1]))
            while len(network[current]) == 2:
                points.append(current)
                following = next(p for p in network[current] if p != previous)
                length += float(np.hypot(following[0]-current[0], following[1]-current[1]))
                previous, current = current, following
            trunk_radius = radius[current[1], current[0]]
            limit = min(8, max(3, 1.5 * trunk_radius))
            # Thin terminal whiskers can extend beyond the ordinary end-cap
            # threshold. Keep substantial short branches and marked wall tips.
            branch_radius = np.median([radius[y, x] for x, y in points])
            if branch_radius < .65 * trunk_radius:
                limit = min(12, max(limit, 3 * trunk_radius))
            if any(forced[y, x] for x, y in points + [current]):
                continue
            if len(network[current]) >= 3 and length < limit:
                remove.update(points)
            elif len(network[current]) == 1 and length < 6:
                remove.update(points + [current])
        if not remove:
            break
        for point in remove:
            for neighbor in network[point]:
                if neighbor not in remove:
                    network[neighbor].discard(point)
        for point in remove:
            del network[point]


def paths(mask, forced=None):
    """Trace each centerline once, sharing exact coordinates at every junction."""
    thin = skeleton(mask)
    network = graph(thin)
    radius = ndimage.distance_transform_edt(np.pad(mask, 1))[1:-1, 1:-1]
    prune(network, radius, np.zeros(mask.shape, dtype=bool) if forced is None else forced)
    # Adjacent junction pixels represent one intersection, not a tiny polygon.
    junctions = {p for p, neighbors in network.items() if len(neighbors) >= 3}
    representatives = {}
    while junctions:
        seed = min(junctions)
        junctions.remove(seed)
        group, pending = [seed], [seed]
        while pending:
            for neighbor in network[pending.pop()]:
                if neighbor in junctions:
                    junctions.remove(neighbor)
                    group.append(neighbor)
                    pending.append(neighbor)
        mean = np.mean(group, axis=0)
        pixel = min(group, key=lambda p: (np.sum((np.asarray(p)-mean)**2), p))
        center = (pixel[0]+.5, pixel[1]+.5)
        representatives.update((point, center) for point in group)
    for point, neighbors in network.items():
        if len(neighbors) != 2 and point not in representatives:
            representatives[point] = (point[0]+.5, point[1]+.5)
    visited = set()
    result = []

    def trace(start, following):
        points = [representatives.get(start, (start[0]+.5, start[1]+.5))]
        previous, current = start, following
        visited.add(frozenset((previous, current)))
        while current not in representatives and current != start:
            points.append((current[0]+.5, current[1]+.5))
            following = next(p for p in network[current] if p != previous)
            previous, current = current, following
            visited.add(frozenset((previous, current)))
        points.append(representatives.get(current, (current[0]+.5, current[1]+.5)))
        if len(points) >= 3 or points[0] != points[-1]:
            result.append(points)

    for start in sorted(representatives):
        for following in sorted(network[start]):
            edge = frozenset((start, following))
            if edge in visited:
                continue
            if representatives.get(following) == representatives[start]:
                visited.add(edge)
            else:
                trace(start, following)
    # Remaining edges belong to loops with no junctions or endpoints.
    for start in network:
        for following in sorted(network[start]):
            if frozenset((start, following)) not in visited:
                trace(start, following)
    return result
