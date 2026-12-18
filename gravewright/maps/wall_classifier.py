"""Bounded tree ensembles and portable numeric models (no pickle or images)."""
import numpy as np
from scipy.special import expit, logit
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier, GradientBoostingClassifier
from .services import MapError
from .wall_features import ALGORITHM as PROFILE_ALGORITHM, PROFILE_ALGORITHMS, FEATURE_COUNTS

ALGORITHM = 'extra-trees-v1'
ARCHITECTURE_MODELS = {'straight': 'extra-trees', 'organic': 'random-forest', 'hybrid': 'gradient-boosting'}


def make_estimator(kind, weights):
    if kind == 'gradient-boosting':
        return GradientBoostingClassifier(n_estimators=64, max_depth=3, max_leaf_nodes=8,
                                          learning_rate=.1, random_state=0)
    estimator = RandomForestClassifier if kind == 'random-forest' else ExtraTreesClassifier
    return estimator(n_estimators=64, max_depth=12, max_leaf_nodes=128,
                     class_weight=weights, random_state=0, n_jobs=1)


def model_kind(model):
    if model.get('algorithm') == PROFILE_ALGORITHM:
        kind = model.get('estimator')
        if kind not in ARCHITECTURE_MODELS.values():
            raise MapError('Train the classifier again before previewing.', 'conflict')
        return kind
    return 'extra-trees'


def fit(samples, algorithm=ALGORITHM, ground_weight=1, architecture=None):
    rows = [sample for sample in samples if sample.partition == 'train' and sample.label is not None]
    profile = {}
    if algorithm in PROFILE_ALGORITHMS:
        if not isinstance(architecture, str) or architecture not in FEATURE_COUNTS:
            raise MapError('Invalid wall architecture.')
        count = FEATURE_COUNTS[architecture]
        if any(len(row.features) != count for row in rows):
            raise MapError('Train the classifier again before previewing.', 'conflict')
        profile = {'architecture': architecture, 'featureCount': count}
    if any(not any(sample.label == label for sample in rows) for label in (False, True)):
        raise MapError('Paint wall and non-wall samples first.')
    counts = {label: sum(sample.label == label for sample in rows) for label in (False, True)}
    weights = {int(label): len(rows) / (2 * count) * (1 if label else ground_weight)
               for label, count in counts.items()}
    kind = ARCHITECTURE_MODELS[architecture] if algorithm == PROFILE_ALGORITHM else 'extra-trees'
    estimator = make_estimator(kind, weights)
    x = np.asarray([sample.features for sample in rows], dtype=np.float32)
    y = np.asarray([int(sample.label) for sample in rows])
    boosted = kind == 'gradient-boosting'
    estimator.fit(x, y, **({'sample_weight': np.array([weights[label] for label in y])} if boosted else {}))
    if algorithm == PROFILE_ALGORITHM:
        profile['estimator'] = kind
    if boosted:
        prior = estimator.init_.predict_proba(x[:1])[0, 1]
        profile.update(bias=float(logit(prior)), learningRate=float(estimator.learning_rate))
    trees = []
    for estimator_tree in (estimator.estimators_[:, 0] if boosted else estimator.estimators_):
        tree = estimator_tree.tree_
        values = tree.value[:, 0, :]
        trees.append({'left': tree.children_left.tolist(), 'right': tree.children_right.tolist(),
                      'feature': tree.feature.tolist(), 'threshold': tree.threshold.tolist(),
                      **({'value': values[:, 0].tolist()} if boosted else
                         {'probability': (values[:, 1] / values.sum(axis=1)).tolist()})})
    return {'algorithm': algorithm, 'trees': trees, 'groundWeight': ground_weight, **profile}


def probability(model, features):
    if model.get('algorithm') not in (ALGORITHM, 'extra-trees-pixels-v2', *PROFILE_ALGORITHMS):
        raise MapError('Train the classifier again before previewing.', 'conflict')
    if model.get('algorithm') in PROFILE_ALGORITHMS:
        expected = FEATURE_COUNTS.get(model.get('architecture'))
        if expected is None or model.get('featureCount') != expected or len(features) != expected:
            raise MapError('Train the classifier again before previewing.', 'conflict')
    boosted = model_kind(model) == 'gradient-boosting'
    total = 0
    for tree in model['trees']:
        node = 0
        while tree['left'][node] != -1:
            node = tree['left'][node] if features[tree['feature'][node]] <= tree['threshold'][node] else tree['right'][node]
        total += tree['value' if boosted else 'probability'][node]
    if boosted:
        return float(expit(model['bias'] + model['learningRate'] * total))
    return total / len(model['trees'])


def predict(model, features):
    return probability(model, features) > .5


def outline(regions, width, height, scale):
    """Merge exposed cell edges into exact preview/apply wall segments."""
    from collections import defaultdict
    cells = {(x, y) for x, y, _ in regions}
    lines = defaultdict(list)
    for x, y, size in regions:
        right, bottom = min(width, x + size), min(height, y + size)
        if (x, y-size) not in cells: lines[('h', y)].append((x, right))
        if (x, y+size) not in cells: lines[('h', bottom)].append((x, right))
        if (x-size, y) not in cells: lines[('v', x)].append((y, bottom))
        if (x+size, y) not in cells: lines[('v', right)].append((y, bottom))
    segments = []
    for (axis, fixed), intervals in sorted(lines.items()):
        start, end = sorted(intervals)[0]
        merged = []
        for left, right in sorted(intervals)[1:]:
            if left == end: end = right
            else: merged.append((start, end)); start, end = left, right
        merged.append((start, end))
        for start, end in merged:
            points = [start, fixed, end, fixed] if axis == 'h' else [fixed, start, fixed, end]
            segments.append([value * scale for value in points])
    if len(segments) > 1024:
        raise MapError('Detection is too complex. Add more samples.')
    return segments
