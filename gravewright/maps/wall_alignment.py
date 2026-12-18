"""Fit connected walls to 0/45/90/135 degree lines and intersect their corners."""
import numpy as np


def align(lines, mask, supported, *, fixed=()):
    vertices = sorted({tuple(point) for line in lines for point in line})
    if not vertices:
        return lines
    data = np.asarray(vertices, dtype=float)
    lookup = {point: index for index, point in enumerate(vertices)}
    edges = [(lookup[tuple(a)], lookup[tuple(b)]) for a, b in lines]
    normals = np.array([[0, 1], [-1, 1], [1, 0], [1, 1]], dtype=float)
    normals[[1, 3]] /= np.sqrt(2)
    directions, weights = [], []
    incident = [[] for _ in vertices]
    for index, (i, j) in enumerate(edges):
        delta = data[j]-data[i]
        directions.append(int(np.floor(np.arctan2(delta[1], delta[0]) / (np.pi/4) + .5)) % 4)
        weights.append(float(np.linalg.norm(delta)))
        incident[i].append(index)
        incident[j].append(index)
    parents = list(range(len(edges)))

    def root(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    # Adjacent collinear fits share one offset, avoiding steps at a junction.
    for linked in incident:
        by_direction = {}
        for edge in linked:
            direction = directions[edge]
            if direction in by_direction:
                parents[root(edge)] = root(by_direction[direction])
            else:
                by_direction[direction] = edge
    groups = {}
    for index in range(len(edges)):
        groups.setdefault(root(index), []).append(index)
    equations = {}
    for group, members in groups.items():
        normal = normals[directions[members[0]]]
        offset = sum(weights[k] * float(normal @ ((data[edges[k][0]]+data[edges[k][1]])/2)) for k in members)
        equations[group] = (normal, offset / sum(weights[k] for k in members))
    result = data.copy()
    for index, linked in enumerate(incident):
        if vertices[index] in fixed:
            continue
        constraints = [equations[group] for group in sorted({root(k) for k in linked})]
        matrix = np.array([v[0] for v in constraints])
        offsets = np.array([v[1] for v in constraints])
        if np.linalg.matrix_rank(matrix) == 1:
            candidate = data[index] + matrix[0] * (offsets[0] - matrix[0] @ data[index])
        else:
            candidate = np.linalg.lstsq(matrix, offsets, rcond=None)[0]
        if (np.max(np.abs(candidate-data[index])) <= 6
                and np.max(np.abs(matrix @ candidate-offsets)) <= .1
                and 0 <= candidate[0] < mask.shape[1] and 0 <= candidate[1] < mask.shape[0]
                and supported(data[index], candidate, mask)):
            result[index] = candidate
    # Marks and connectivity outrank snapping. Revert unsafe corners together
    # across incident edges, including projections that would close a passage.
    result = result.round(9)
    for _ in range(8):
        invalid = set()
        for i, j in edges:
            a, b = result[i], result[j]
            if (not (0 <= a[0] < mask.shape[1] and 0 <= b[0] < mask.shape[1]
                     and 0 <= a[1] < mask.shape[0] and 0 <= b[1] < mask.shape[0])
                    or np.linalg.norm(a-b) < .5 or not supported(a, b, mask)):
                invalid.update((i, j))
        if not invalid:
            return [(result[i].tolist(), result[j].tolist()) for i, j in edges]
        if all(np.array_equal(result[i], data[i]) for i in invalid):
            break
        for i in invalid:
            result[i] = data[i]
    return lines
