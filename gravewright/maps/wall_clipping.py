"""Cut traced segments at exact annotation pixel boundaries without new edges."""
import numpy as np


def clip(lines, excluded):
    if not excluded.any():
        return lines
    result = []
    for first, last in lines:
        a, b = np.asarray(first, dtype=float), np.asarray(last, dtype=float)
        delta = b-a
        crossings = [np.array([0., 1.])]
        for axis in (0, 1):
            if abs(delta[axis]) < 1e-12:
                continue
            grid = np.arange(np.floor(min(a[axis], b[axis]))+1, np.ceil(max(a[axis], b[axis])))
            values = (grid-a[axis]) / delta[axis]
            crossings.append(values[(values > 0) & (values < 1)])
        positions = np.unique(np.concatenate(crossings).round(14))
        centers = a + ((positions[:-1]+positions[1:])/2)[:, None] * delta
        pixels = centers.astype(int)
        allowed = ~excluded[pixels[:, 1], pixels[:, 0]]
        start = None
        for index, keep in enumerate(allowed):
            if keep and start is None:
                start = positions[index]
            if start is not None and (not keep or index == len(allowed)-1):
                end = positions[index] if not keep else positions[index+1]
                first, last = a+start*delta, a+end*delta
                if np.linalg.norm(last-first) > 1e-8:
                    result.append((first.round(9).tolist(), last.round(9).tolist()))
                start = None
    return result
