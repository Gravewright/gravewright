"""Pixel-aligned ensemble inference and bounded wall centerline extraction.

Images and feature planes are transient. Only numeric trees and the existing
annotation runs are persisted. Training and inference use identical features.
"""
import numpy as np
from scipy import ndimage
from scipy.special import expit

from .services import MapError
from .wall_features import ALGORITHM as PROFILE_ALGORITHM, PROFILE_ALGORITHMS, FEATURE_COUNTS, specialize
from .wall_classifier import model_kind

ALGORITHM = 'extra-trees-pixels-v2'
ARCHITECTURES = {'hybrid': (4, 5, 6, 8), 'straight': (5, 6, 8), 'organic': (2, 3, 4, 5, 6)}


def features(image, architecture=None):
    rgb = np.asarray(image, dtype=np.float32) / 255
    gray = rgb @ np.array([.299, .587, .114], dtype=np.float32)
    # Stable variance avoids orientation-dependent cancellation near flat areas.
    precise_gray = gray.astype(np.float64) if architecture is not None else None
    planes = [rgb]
    for sigma in (1, 2, 4):
        mean = ndimage.gaussian_filter(rgb, (sigma, sigma, 0), mode='nearest')
        planes.append(mean)
        if precise_gray is None:
            luminance = mean @ np.array([.299, .587, .114], dtype=np.float32)
            variance = ndimage.gaussian_filter(gray * gray, sigma, mode='nearest') - luminance ** 2
        else:
            luminance = ndimage.gaussian_filter(precise_gray, sigma, mode='nearest')
            variance = ndimage.gaussian_filter(precise_gray * precise_gray, sigma, mode='nearest') - luminance ** 2
        planes.append(np.sqrt(np.maximum(0, variance)).astype(np.float32)[..., None])
    smooth = ndimage.gaussian_filter(gray, 1, mode='nearest')
    dx, dy = ndimage.sobel(smooth, axis=1) / 8, ndimage.sobel(smooth, axis=0) / 8
    planes.extend([np.hypot(dx, dy)[..., None], ndimage.laplace(smooth)[..., None]])
    for size in ((1, 9), (9, 1)):
        planes.append((gray - ndimage.uniform_filter(gray, size, mode='nearest'))[..., None])
    base = np.concatenate(planes, axis=2)
    return base if architecture is None else specialize(base, architecture)


def sample_rows(planes, labels, partition, source, limit=32):
    """Sample each annotated cell/class evenly without storing feature images."""
    from types import SimpleNamespace
    rows = []
    for y in range(0, labels.shape[0], 32):
        for x in range(0, labels.shape[1], 32):
            cell = labels[y:y+32, x:x+32]
            data = planes[y:y+32, x:x+32].reshape(-1, planes.shape[-1])
            for value in (1, 2):
                indices = np.flatnonzero(cell.reshape(-1) == value)
                if len(indices) > limit:
                    indices = indices[np.linspace(0, len(indices)-1, limit, dtype=int)]
                rows.extend(SimpleNamespace(features=data[i].tolist(), label=value == 2,
                                            partition=partition, source=source) for i in indices)
    return rows


def probabilities(model, planes):
    """Traverse portable numeric trees in bounded vector batches."""
    if model.get('algorithm') not in (ALGORITHM, *PROFILE_ALGORITHMS):
        raise MapError('Train the classifier again before previewing.', 'conflict')
    if model.get('algorithm') in PROFILE_ALGORITHMS:
        expected = FEATURE_COUNTS.get(model.get('architecture'))
        if expected is None or model.get('featureCount') != expected or planes.shape[-1] != expected:
            raise MapError('Train the classifier again before previewing.', 'conflict')
    data = planes.reshape(-1, planes.shape[-1])
    boosted = model_kind(model) == 'gradient-boosting'
    result = np.zeros(len(data), dtype=np.float64)
    for tree in model['trees']:
        left, right = np.asarray(tree['left']), np.asarray(tree['right'])
        feature, threshold = np.asarray(tree['feature']), np.asarray(tree['threshold'])
        values = np.asarray(tree['value' if boosted else 'probability'], dtype=np.float64)
        for start in range(0, len(data), 65536):
            batch = data[start:start+65536]
            nodes = np.zeros(len(batch), dtype=np.int32)
            for _ in range(13):
                active = np.flatnonzero(left[nodes] != -1)
                if not len(active):
                    break
                current = nodes[active]
                nodes[active] = np.where(batch[active, feature[current]] <= threshold[current], left[current], right[current])
            result[start:start+len(batch)] += values[nodes]
    if boosted:
        result = expit(model['bias'] + model['learningRate'] * result)
    else:
        result /= len(model['trees'])
    return result.astype(np.float32).reshape(planes.shape[:2])


def supported(a, b, mask):
    """Sample at half-pixel intervals so simplified lines stay inside the wall."""
    count = max(2, int(np.ceil(np.linalg.norm(np.asarray(b)-a) * 2)) + 1)
    values = np.linspace(a, b, count).astype(int)
    return bool(mask[values[:, 1], values[:, 0]].all())


def simplify(points, tolerance=3, mask=None):
    """Iterative Ramer–Douglas–Peucker with optional wall support checks."""
    data = np.asarray(points, dtype=float)
    keep = {0, len(data)-1}
    stack = [(0, len(data)-1)]
    while stack:
        start, end = stack.pop()
        if end <= start + 1:
            continue
        delta = data[end] - data[start]
        length = np.dot(delta, delta)
        part = data[start+1:end] - data[start]
        projection = np.clip(part @ delta / length, 0, 1) if length else np.zeros(len(part))
        distance = np.linalg.norm(part - projection[:, None] * delta, axis=1)
        index = int(np.argmax(distance))
        if distance[index] > tolerance or (mask is not None and not supported(data[start], data[end], mask)):
            middle = start+1+index
            keep.add(middle); stack.extend(((start, middle), (middle, end)))
    return [points[i] for i in sorted(keep)]


def simplify_arc(points, tolerance, mask=None):
    """Keep a bend on each side of a ring so thin walls cannot collapse."""
    path = simplify(points, tolerance, mask)
    if len(path) == 2 and len(points) > 2:
        data = np.asarray(points, dtype=float)
        delta = data[-1] - data[0]
        part = data - data[0]
        distance = np.abs(delta[0] * part[:, 1] - delta[1] * part[:, 0])
        index = int(np.argmax(distance))
        if distance[index] > 0:
            path = simplify(points[:index+1], tolerance, mask)[:-1] + simplify(points[index:], tolerance, mask)
    return path


def straighten(lines, mask):
    from .wall_alignment import align
    return align(lines, mask, supported)


def detection_mask(probability, annotations=None):
    """Apply authoritative marks after smoothing, then remove isolated debris."""
    mask = ndimage.gaussian_filter(probability, .8) > .5
    forced = np.zeros(mask.shape, dtype=bool) if annotations is None else annotations == 2
    if annotations is not None:
        mask[annotations == 1] = False
        mask[forced] = True
    labels, count = ndimage.label(mask, structure=np.ones((3, 3)))
    if not count:
        return mask, forced
    sizes = np.bincount(labels.ravel())
    spans = np.zeros(count+1)
    for index, box in enumerate(ndimage.find_objects(labels), 1):
        spans[index] = max(s.stop-s.start for s in box)
    protected = np.zeros(count+1, dtype=bool)
    protected[np.unique(labels[forced])] = True
    protected[0] = False
    substantial = (sizes >= 64) | (spans >= 18) | protected
    substantial[0] = False
    if substantial.any():
        distance = ndimage.distance_transform_edt(~substantial[labels])
        near = np.zeros(count+1, dtype=bool)
        near[1:] = ndimage.minimum(distance, labels, np.arange(1, count+1)) <= 3
    else:
        near = np.zeros(count+1, dtype=bool)
    keep = ((sizes >= 12) & (substantial | near)) | protected
    keep[0] = False
    return mask & keep[labels], forced


def detail_support(mask, probability, annotations=None):
    """Allow uncertain pixel-scale texture when simplifying existing walls.

    This is not a detection or gap-joining mask. Keep confident floor pixels
    and painted negatives out; only tolerate narrow uncertain notches and
    one-pixel irregularities beside an existing wall. Ignore still cuts the
    final lines, so it cannot manufacture extra nodes around its boundary.
    """
    nearby = ndimage.binary_closing(mask, structure=np.ones((5, 5))) | ndimage.binary_dilation(mask)
    support = mask | (nearby & (probability >= .2))
    if annotations is not None:
        support[annotations == 1] = False
    return support


def segments(probability, scale, architecture='hybrid', annotations=None):
    """Extract single internal lines with connected junctions and bounded detail."""
    if not isinstance(architecture, str) or architecture not in ARCHITECTURES:
        raise MapError('Invalid wall architecture.')
    mask, forced = detection_mask(probability, annotations)
    if not mask.any():
        return []
    from .wall_centerlines import paths
    from .wall_gaps import repair
    tracks = paths(mask, forced)
    tracks, mask = repair(tracks, mask, probability, annotations)
    detail = detail_support(mask, probability, annotations)
    for tolerance in ARCHITECTURES[architecture]:
        lines = []
        for points in tracks:
            if points[0] == points[-1]:
                start = points[0]
                middle = max(range(len(points)), key=lambda i: (points[i][0]-start[0])**2 + (points[i][1]-start[1])**2)
                path = simplify_arc(points[:middle+1], tolerance, detail)[:-1] + simplify_arc(points[middle:], tolerance, detail)
            else:
                path = simplify(points, tolerance, detail)
            for a, b in zip(path, path[1:]):
                if a != b:
                    lines.append((a, b))
        if architecture == 'straight':
            lines = straighten(lines, mask)
        if annotations is not None:
            from .wall_clipping import clip
            lines = clip(lines, (annotations == 3) | (annotations == 1))
        if len(lines) <= 1024:
            return [[a[0]*scale, a[1]*scale, b[0]*scale, b[1]*scale] for a, b in lines]
    raise MapError('Detection is too complex. Add more samples.')
