"""Reversible numeric label runs; no image snapshots or client-supplied masks."""
import numpy as np
from django.core import signing
from PIL import Image

from .models import Receipt
from .services import MapError, identifier

SALT = 'wall-training-edit'


def changes(before, after, source, partition):
    runs = []
    for y in np.flatnonzero(np.any(before != after, axis=1)):
        old, new = before[y], after[y]
        boundaries = np.flatnonzero((old[1:] != old[:-1]) | (new[1:] != new[:-1])) + 1
        edges = np.concatenate(([0], boundaries, [len(old)]))
        for start, end in zip(edges, edges[1:]):
            if old[start] != new[start]:
                runs.append([int(start), int(y), int(end-start), int(old[start]), int(new[start])])
    return {'source': source, 'partition': partition, 'runs': runs} if runs else None


def restore(dataset, row, source, image, samples, payload, user_id):
    from .wall_training import annotation_mask, mask_samples
    receipt = Receipt.objects.filter(campaign_id=row.campaign_id, user_id=user_id,
                                     request_id=identifier(payload.get('edit'))).first()
    if not receipt or receipt.result.get('wallTraining') != str(row.pk) or not receipt.result.get('trainingEdit'):
        raise MapError('Invalid command.')
    edit = signing.loads(receipt.result['trainingEdit'], salt=SALT)
    if edit['source'] != source or any(s.source == source and s.partition != edit['partition'] for s in samples):
        raise MapError('Wall training changed. Reload and try again.', 'conflict')
    local = [s for s in samples if s.scene_id == row.pk and s.source == source]
    with annotation_mask(image.size, local) as mask:
        labels = np.asarray(mask).copy()
    for x, y, length, old, new in edit['runs']:
        if not np.all(labels[y, x:x+length] == new):
            raise MapError('Wall training changed. Reload and try again.', 'conflict')
        labels[y, x:x+length] = old
    with Image.fromarray(labels) as mask:
        generated = mask_samples(dataset, row, source, image, samples, mask, edit['partition'])
    return {**edit, 'runs': [[x, y, length, new, old] for x, y, length, old, new in edit['runs']]}, generated
