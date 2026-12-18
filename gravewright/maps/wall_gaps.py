"""Conservative centerline joins across short, uncertain classification gaps."""
from collections import Counter

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from .wall_clipping import clip


def repair(tracks, mask, probability, annotations=None):
    """Join facing free ends only with wall evidence and no painted exclusion.

    Distance alone cannot distinguish a missed wall from a doorway. Require
    both local tangents, comparable thickness, and uncertain wall pixels over
    a short interruption. Never extrapolate a lone end or join to a junction.
    """
    degree = Counter(tuple(p) for track in tracks for p in (track[0], track[-1]))
    radius = ndimage.distance_transform_edt(np.pad(mask, 1))[1:-1, 1:-1]

    def pixel(point):
        # Reviewed lines can end exactly at an image/exclusion boundary.
        return np.clip(np.floor(point).astype(int), (0, 0), (mask.shape[1]-1, mask.shape[0]-1))

    ends = []
    for track in tracks:
        for points in (track, track[::-1]):
            tip = np.asarray(points[0], dtype=float)
            if degree[tuple(tip)] != 1:
                continue
            length, previous, widths = 0., tip, []
            for point in points[1:]:
                inside = np.asarray(point, dtype=float)
                distance = np.linalg.norm(inside-previous)
                if distance > 8-length:
                    inside = previous + (inside-previous) * ((8-length)/distance)
                length += np.linalg.norm(inside-previous)
                x, y = pixel(inside)
                widths.append(radius[y, x])
                previous = inside
                if length >= 8:
                    break
            delta = tip-inside
            if length >= 4 and np.linalg.norm(delta) >= 3:
                ends.append((tip, delta/np.linalg.norm(delta), float(np.median(widths))))
    if len(ends) < 2:
        return tracks, mask
    locations = np.array([end[0] for end in ends])
    pairs = cKDTree(locations).query_pairs(24)
    pairs = sorted(pairs, key=lambda pair: (np.linalg.norm(locations[pair[0]]-locations[pair[1]]), pair))
    confidence = ndimage.gaussian_filter(probability, .8)
    excluded = None if annotations is None else (annotations == 1) | (annotations == 3)
    used, bridges = set(), []
    repaired = mask.copy()
    for i, j in pairs:
        if i in used or j in used:
            continue
        a, direction_a, width_a = ends[i]
        b, direction_b, width_b = ends[j]
        distance = np.linalg.norm(b-a)
        if (distance < 1 or distance > max(6, 3*(width_a+width_b))
                or max(width_a, width_b) > 2.5*min(width_a, width_b)):
            continue
        direction = (b-a)/distance
        if direction @ direction_a < .9 or -direction @ direction_b < .9:
            continue
        line = [(a.tolist(), b.tolist())]
        if excluded is not None and clip(line, excluded) != line:
            continue
        pixels = np.linspace(a, b, int(np.ceil(distance*4))+1).astype(int)
        pixels = np.clip(pixels, (0, 0), (mask.shape[1]-1, mask.shape[0]-1))
        xs, ys = pixels[:, 0], pixels[:, 1]
        missing = ~mask[ys, xs]
        # Bound total unsupported length, not just the longest hole. A series
        # of uncertain dots must not become a wall across an open passage.
        if missing.any():
            scores = confidence[ys[missing], xs[missing]]
            if (missing.mean()*distance > min(8, max(2, width_a+width_b))
                    or scores.min() < .3 or scores.mean() < .4
                    or probability[ys[missing], xs[missing]].min() < .2):
                continue
        bridges.append(line[0])
        repaired[ys, xs] = True
        used.update((i, j))
    return tracks + bridges, repaired
