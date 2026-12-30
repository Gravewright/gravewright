"""Bounded, GM-only raster classification; scene walls require signed confirmation.

The classifier is a bounded Extra Trees ensemble with balanced class weights. Evaluation uses
entire held-out raster sources and reports mean per-source balanced accuracy.
Descriptors and annotations stay in the campaign database; no external service
or downloaded model is involved.
"""
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import math

from django.db import transaction
from django.core import signing
from PIL import Image, ImageStat, ImageDraw

from gravewright.campaigns.models import Campaign
from gravewright.journals.services import member
from .models import Scene, Tile, Receipt, WallTrainingSet, WallTrainingSample, SceneState, SceneObject
from .services import MapError, manage, scene, identifier
from .wall_classifier import ALGORITHM, fit, predict
from . import wall_pixels

MIN_WALL_REGIONS = 15
PATCH_SIZES = (16, 32, 64)
BRUSH_SIZES = range(1, 65)


def wall_region_count(samples):
    """Count separate green regions, merging cell boundaries and image copies."""
    import numpy as np
    from scipy.ndimage import label
    sources = defaultdict(list)
    for sample in samples:
        if sample.partition == 'train' and sample.label is True:
            sources[sample.source].append(sample)
    total = 0
    for group in sources.values():
        left = min(s.bounds[0] for s in group)
        top = min(s.bounds[1] for s in group)
        right = max(s.bounds[0] + s.bounds[2] for s in group)
        bottom = max(s.bounds[1] + s.bounds[2] for s in group)
        with Image.new('L', (right-left, bottom-top)) as mask:
            draw = ImageDraw.Draw(mask)
            for sample in group:
                x, y, width = sample.bounds
                x, y = x-left, y-top
                if sample.mask is None:
                    draw.rectangle((x, y, x+width-1, y+width-1), fill=1)
                else:
                    for dx, dy, length in sample.mask:
                        draw.line((x+dx, y+dy, x+dx+length-1, y+dy), fill=1)
            _, count = label(np.asarray(mask), structure=np.ones((3, 3), dtype=np.uint8))
            total += count
    return total


def annotation_mask(size, samples):
    """Reconstruct exclusive pixel labels, retaining legacy square annotations."""
    mask = Image.new('L', size)
    draw = ImageDraw.Draw(mask)
    for sample in samples:
        x, y, width = sample.bounds
        value = 3 if sample.label is None else 2 if sample.label else 1
        if sample.mask is None:
            draw.rectangle((x, y, x + width - 1, y + width - 1), fill=value)
        else:
            for dx, dy, length in sample.mask:
                draw.line((x + dx, y + dy, x + dx + length - 1, y + dy), fill=value)
    return mask


def masked_descriptor(image, mask):
    """Only painted pixels and adjacent pairs of that class contribute features."""
    stats = ImageStat.Stat(image, mask)
    selected = list(mask.get_flattened_data())
    with image.convert('L') as gray:
        values = list(gray.get_flattened_data())
    pixels = [v for v, take in zip(values, selected) if take]
    edges = []
    for step in (1, image.width):
        pairs = [abs(values[i] - values[i-step]) for i in range(step, len(values))
                 if selected[i] and selected[i-step] and (step != 1 or i % image.width)]
        edges.append(sum(pairs) / (255 * len(pairs)) if pairs else 0)
    return [v / 255 for v in stats.mean + stats.stddev] + edges + [
        sum(lo <= v < lo + 64 for v in pixels) / len(pixels) for lo in range(0, 256, 64)]


def paint_samples(dataset, row, source, image, samples, payload):
    points, diameter = payload.get('points'), payload.get('diameter')
    shape = payload.get('shape', 'brush')
    label, partition = payload.get('label'), payload.get('partition')
    if (type(diameter) is not int or diameter not in BRUSH_SIZES or type(label) is not int or label not in (0, 1, 2, 3)
            or partition not in ('train', 'evaluation') or not isinstance(points, list) or not 1 <= len(points) <= 2048
            or any(not isinstance(p, list) or len(p) != 2 or any(type(v) is not int for v in p)
                   or not 0 <= p[0] < image.width or not 0 <= p[1] < image.height for p in points)):
        raise MapError('Invalid wall training sample.')
    if (shape not in ('brush', 'rectangle', 'polygon', 'line')
            or shape in ('rectangle', 'line') and len(points) != 2
            or shape == 'rectangle' and (points[0][0] == points[1][0] or points[0][1] == points[1][1])
            or shape == 'line' and points[0] == points[1]
            or shape == 'polygon' and (not 3 <= len(points) <= 256 or len({tuple(p) for p in points}) < 3
                or not any((b[0]-points[0][0])*(c[1]-points[0][1]) != (b[1]-points[0][1])*(c[0]-points[0][0])
                           for b, c in zip(points[1:], points[2:])))):
        raise MapError('Invalid wall training sample.')
    if any(s.source == source and s.partition != partition for s in samples):
        raise MapError('Use a different map image for evaluation.')
    local = [s for s in samples if s.scene_id == row.pk and s.source == source]
    import numpy as np
    from .wall_history import changes
    with annotation_mask(image.size, local) as mask:
        before = np.asarray(mask).copy()
        draw = ImageDraw.Draw(mask)
        if shape == 'rectangle':
            a, b = points
            draw.rectangle((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])), fill=label)
        elif shape == 'polygon':
            draw.polygon([tuple(p) for p in points], fill=label)
        else:
            radius = (diameter - 1) / 2
            draw.line([tuple(p) for p in points], fill=label, width=diameter)
            for x, y in points:
                draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=label)
        edit = changes(before, np.asarray(mask), source, partition)
        generated = mask_samples(dataset, row, source, image, samples, mask, partition)
        return edit, generated


def mask_samples(dataset, row, source, image, samples, mask, partition):
    """Prepare compact numeric labels without holding a database write lock."""
    generated = []
    for y in range(0, image.height, 32):
        for x in range(0, image.width, 32):
            bounds = (x, y, min(x+32, image.width), min(y+32, image.height))
            with mask.crop(bounds) as part:
                for value in (1, 2, 3):
                    with part.point(lambda p: 255 if p == value else 0) as selection:
                        if not selection.getbbox():
                            continue
                        runs = []
                        for dy in range(part.height):
                            dx = 0
                            while dx < part.width:
                                if not selection.getpixel((dx, dy)):
                                    dx += 1
                                    continue
                                start = dx
                                while dx < part.width and selection.getpixel((dx, dy)):
                                    dx += 1
                                runs.append([start, dy, dx-start])
                        with image.crop(bounds) as crop:
                            features = [] if value == 3 else masked_descriptor(crop, selection)
                        generated.append(WallTrainingSample(dataset=dataset, scene=row, source=source,
                            label=None if value == 3 else value == 2, partition=partition, bounds=[x, y, 32], mask=runs, features=features))
    return generated


def authorize(map_id, user_id):
    row = Scene.objects.filter(pk=map_id).first()
    if row is None:
        raise MapError('Scene not found.', 'not_found')
    who = member(row.campaign_id, user_id)
    manage(who)
    authorized = scene(map_id, who, write=True)
    if getattr(authorized, '_level_id', None):
        raise MapError('Automatic wall detection is available on the base level only.')
    return authorized


def raster(row):
    """Read at most four bounded tiles at a level no larger than 1024 pixels."""
    lod = max(0, (max(row.width, row.height) - 1).bit_length() - 10)
    divisor = 2 ** lod
    width, height = math.ceil(row.width / divisor), math.ceil(row.height / divisor)
    if row.tile_size != 512 or lod > row.max_lod or max(width, height) > 1024:
        raise MapError('This map has no usable training image.')
    image = Image.new('RGB', (width, height))
    tiles = {(tile.x, tile.y): tile for tile in Tile.objects.filter(scene=row, lod=lod)}
    try:
        for y in range(math.ceil(height / 512)):
            for x in range(math.ceil(width / 512)):
                tile = tiles.get((x, y))
                if tile is None:
                    raise MapError('This map has no usable training image.')
                with tile.file.open('rb') as stream, Image.open(stream) as part:
                    expected = (min(512, width - x * 512), min(512, height - y * 512))
                    if part.size != expected:
                        raise MapError('This map has no usable training image.')
                    with part.convert('RGB') as rgb:
                        image.paste(rgb, (x * 512, y * 512))
        return image
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        image.close()
        raise MapError('Could not read the map image.') from error
    except Exception:
        image.close()
        raise


def source_key(image):
    return sha256(str(image.size).encode() + image.tobytes()).hexdigest()


def descriptor(image, bounds):
    """Colour, local contrast, edge strength and luminance histogram in [0, 1]."""
    x, y, size = bounds
    with image.crop((x, y, min(image.width, x + size), min(image.height, y + size))) as crop:
        with crop.resize((16, 16), Image.Resampling.BILINEAR) as patch:
            stats = ImageStat.Stat(patch)
            with patch.convert('L') as gray:
                pixels = list(gray.get_flattened_data())
                horizontal = sum(abs(pixels[i] - pixels[i - 1]) for i in range(256) if i % 16)
                vertical = sum(abs(pixels[i] - pixels[i - 16]) for i in range(16, 256))
                histogram = [sum(1 for v in pixels if lo <= v < lo + 64) / 256 for lo in range(0, 256, 64)]
                return [v / 255 for v in stats.mean + stats.stddev] + [horizontal / 61200, vertical / 61200] + histogram


def evaluate(model, samples):
    groups = defaultdict(list)
    for sample in samples:
        if sample.partition == 'evaluation' and sample.label is not None:
            groups[sample.source].append(sample)
    per_map, total = [], [0, 0, 0, 0]  # TN, FP, FN, TP
    for source, rows in sorted(groups.items()):
        if any(sum(s.label == label for s in rows) < 2 for label in (False, True)):
            continue
        counts = [0, 0, 0, 0]
        for sample in rows:
            counts[2 * int(sample.label) + int(predict(model, sample.features))] += 1
        recalls = [counts[0] / sum(counts[:2]), counts[3] / sum(counts[2:])]
        per_map.append({'source': source, 'balancedAccuracy': sum(recalls) / 2, 'confusion': counts})
        total = [a + b for a, b in zip(total, counts)]
    score = sum(v['balancedAccuracy'] for v in per_map) / len(per_map) if per_map else None
    return {'balancedAccuracy': score, 'target': .7, 'targetMet': score is not None and score >= .7,
            'maps': per_map, 'confusion': total, 'unevaluatedMaps': len(groups) - len(per_map)}


def signature(samples):
    return sha256('|'.join(sorted(str(s.pk) for s in samples)).encode()).hexdigest()


def local_samples(samples, row, source):
    return [s for s in samples if s.scene_id == row.pk and s.source == source]


def training_samples(samples, row, source):
    """Fit only this scene; explicitly reserved sources remain evaluation-only."""
    return [s for s in samples if (s.scene_id == row.pk and s.source == source)
            or (s.partition == 'evaluation' and s.source != source)]


def model_matches(row, dataset, samples, source):
    model = dataset.classifier if dataset else {}
    return (model.get('scene') == str(row.pk) and model.get('source') == source
            and model.get('algorithm') in (ALGORITHM, wall_pixels.ALGORITHM, *wall_pixels.PROFILE_ALGORITHMS)
            and model.get('samples') == signature(samples))


def projection(row, dataset, samples, source):
    trained = model_matches(row, dataset, samples, source)
    local = local_samples(samples, row, source)
    return {'version': dataset.version if dataset else 1, 'source': source,
            'pixelScale': 2 ** max(0, (max(row.width, row.height) - 1).bit_length() - 10),
            'trained': trained, 'evaluation': dataset.evaluation if trained else {},
            'wallRegions': wall_region_count(local), 'minimumWallRegions': MIN_WALL_REGIONS,
            'counts': {part: [sum(s.partition == part and s.label == label for s in local) for label in (False, True)]
                       for part in ('train', 'evaluation')},
            'partition': next((s.partition for s in local), None),
            'samples': [{'id': str(s.pk), 'label': s.label, 'bounds': s.bounds, 'mask': s.mask} for s in local]}


def state(map_id, user_id):
    row = authorize(map_id, user_id)
    with raster(row) as image:
        source = source_key(image)
        dataset = WallTrainingSet.objects.filter(campaign_id=row.campaign_id).first()
        samples = list(dataset.samples.all()) if dataset else []
        return {**projection(row, dataset, samples, source), 'width': image.width, 'height': image.height}


def preview(map_id, user_id, size, version):
    row = authorize(map_id, user_id)
    if type(size) is not int or size not in PATCH_SIZES:
        raise MapError('Invalid wall training sample.')
    dataset = WallTrainingSet.objects.filter(campaign_id=row.campaign_id).first()
    if not dataset or dataset.version != version or not dataset.classifier or dataset.classifier.get('samples') != signature(dataset.samples.all()):
        raise MapError('Train the classifier again before previewing.', 'conflict')
    with raster(row) as image:
        if not model_matches(row, dataset, list(dataset.samples.all()), source_key(image)):
            raise MapError('Train the classifier again before previewing.', 'conflict')
        if dataset.classifier.get('algorithm') in (wall_pixels.ALGORITHM, *wall_pixels.PROFILE_ALGORITHMS):
            architecture = dataset.classifier.get('architecture') if dataset.classifier['algorithm'] in wall_pixels.PROFILE_ALGORITHMS else None
            probability = wall_pixels.probabilities(dataset.classifier, wall_pixels.features(image, architecture))
            positives = [[x, y, size] for y in range(0, image.height, size) for x in range(0, image.width, size)
                         if probability[y:y+size, x:x+size].mean() > .5]
        else:
            positives = [[x, y, size] for y in range(0, image.height, size) for x in range(0, image.width, size)
                         if predict(dataset.classifier, descriptor(image, [x, y, size]))]
        return {'source': source_key(image), 'regions': positives, 'version': dataset.version}


def image_bytes(map_id, user_id):
    with raster(authorize(map_id, user_id)) as image:
        stream = BytesIO()
        image.save(stream, format='PNG')
        return stream.getvalue()


def pixel_training(samples, row, image, source, architecture=None, raster_inputs=None):
    import numpy as np
    groups = defaultdict(list)
    for sample in training_samples(samples, row, source):
        if sample.label is None:
            continue
        groups[(sample.scene_id, sample.source, sample.partition)].append(sample)
    scenes = Scene.objects.in_bulk({key[0] for key in groups})
    current = wall_pixels.features(image, architecture)
    rows = []
    for (scene_id, fingerprint, partition), annotations in groups.items():
        if scene_id == row.pk and fingerprint == source:
            with annotation_mask(image.size, annotations) as mask:
                rows.extend(wall_pixels.sample_rows(current, np.asarray(mask), partition, fingerprint))
        else:
            other_row = scenes.get(scene_id)
            if other_row is None:
                raise MapError('A training map changed. Remove its old samples before detecting again.', 'conflict')
            if raster_inputs is not None:
                raster_inputs[scene_id] = raster_revision(other_row)
            with raster(other_row) as other:
                if source_key(other) != fingerprint:
                    raise MapError('A training map changed. Remove its old samples before detecting again.', 'conflict')
                with annotation_mask(other.size, annotations) as mask:
                    rows.extend(wall_pixels.sample_rows(wall_pixels.features(other, architecture), np.asarray(mask), partition, fingerprint))
    return rows, current


def reviewed_preview(payload, row, dataset, samples, source, env):
    try:
        token = payload.get('token')
        if not isinstance(token, str) or len(token) > 60000:
            raise signing.BadSignature()
        ticket = signing.loads(token, salt='wall-detection', max_age=3600)
    except signing.BadSignature as error:
        raise MapError('Preview expired. Detect walls again.', 'conflict') from error
    if (ticket['scene'] != str(row.pk) or ticket['source'] != source
            or ticket['version'] != dataset.version or ticket['sceneVersion'] != env.version
            or not model_matches(row, dataset, samples, source)):
        raise MapError('Preview changed. Detect walls again.', 'conflict')
    return ticket, env


def raster_revision(row):
    """Cheap identity for immutable tile files; no decoding under a write lock."""
    lod = max(0, (max(row.width, row.height) - 1).bit_length() - 10)
    tiles = tuple(Tile.objects.filter(scene=row, lod=lod).order_by('pk').values_list('pk', 'x', 'y', 'file'))
    return row.campaign_id, row.version, row.width, row.height, row.tile_size, row.max_lod, tiles


def replay(map_id, user_id, receipt):
    if receipt.result.get('wallTraining') != str(map_id):
        raise MapError('Invalid command.')
    result = state(map_id, user_id)
    if receipt.result.get('preview') and (not result['trained'] or result['version'] != receipt.result['preview']['version']):
        raise MapError('Wall training changed. Reload and try again.', 'conflict')
    return {**result, **{key: receipt.result[key] for key in ('preview', 'confirmed', 'edit') if key in receipt.result}}


def prepare(payload, row, dataset, samples, image, source, user_id, env, raster_inputs):
    """Compute the complete candidate in memory; persistence is a separate phase."""
    action = payload.get('action')
    extra, edit, objects = {}, None, []
    if action == 'paint':
        edit, generated = paint_samples(dataset, row, source, image, samples, payload)
        samples = [s for s in samples if s.scene_id != row.pk or s.source != source] + generated
        dataset.classifier, dataset.evaluation = {}, {}
    elif action == 'restore':
        from .wall_history import restore
        edit, generated = restore(dataset, row, source, image, samples, payload, user_id)
        samples = [s for s in samples if s.scene_id != row.pk or s.source != source] + generated
        dataset.classifier, dataset.evaluation = {}, {}
    elif action == 'add':
        bounds, label, partition = payload.get('bounds'), payload.get('label'), payload.get('partition')
        if (type(label) is not bool or partition not in ('train', 'evaluation') or not isinstance(bounds, list)
                or len(bounds) != 3 or any(type(v) is not int for v in bounds)
                or bounds[2] not in PATCH_SIZES or not 0 <= bounds[0] < image.width or not 0 <= bounds[1] < image.height
                or bounds[0] % bounds[2] or bounds[1] % bounds[2]):
            raise MapError('Invalid wall training sample.')
        if any(s.source == source and s.partition != partition for s in samples):
            raise MapError('Use a different map image for evaluation.')
        x, y, size = bounds
        if any(s.scene_id == row.pk and s.source == source and x < s.bounds[0] + s.bounds[2] and x + size > s.bounds[0]
               and y < s.bounds[1] + s.bounds[2] and y + size > s.bounds[1] for s in samples):
            raise MapError('This region already has a sample. Remove it before relabelling.')
        samples = [*samples, WallTrainingSample(dataset=dataset, scene=row, source=source, label=label,
                                               partition=partition, bounds=bounds, features=descriptor(image, bounds))]
        dataset.classifier, dataset.evaluation = {}, {}
    elif action == 'remove':
        sample = next((s for s in samples if str(s.pk) == payload.get('sample_id') and s.scene_id == row.pk), None)
        if sample is None:
            raise MapError('Invalid wall training sample.')
        samples = [s for s in samples if s.pk != sample.pk]
        dataset.classifier, dataset.evaluation = {}, {}
    elif action in ('train', 'detect'):
        if wall_region_count(local_samples(samples, row, source)) < MIN_WALL_REGIONS:
            raise MapError('Mark at least 15 separate wall regions.')
        scoped = training_samples(samples, row, source)
        identity = {'samples': signature(samples), 'scene': str(row.pk), 'source': source}
        if action == 'train':
            dataset.classifier = {**fit(scoped), **identity}
            dataset.evaluation = evaluate(dataset.classifier, scoped)
        else:
            architecture = payload.get('architecture', 'hybrid')
            if not isinstance(architecture, str) or architecture not in wall_pixels.ARCHITECTURES:
                raise MapError('Invalid wall architecture.')
            pixels, planes = pixel_training(scoped, row, image, source, architecture, raster_inputs)
            dataset.classifier = {**fit(pixels, wall_pixels.PROFILE_ALGORITHM, ground_weight=1.25,
                                       architecture=architecture), **identity}
            dataset.evaluation = evaluate(dataset.classifier, pixels)
            scale = 2 ** max(0, (max(row.width, row.height) - 1).bit_length() - 10)
            import numpy as np
            local = [s for s in samples if s.scene_id == row.pk and s.source == source]
            with annotation_mask(image.size, local) as marked:
                segments = wall_pixels.segments(wall_pixels.probabilities(dataset.classifier, planes), scale,
                                                architecture, np.asarray(marked))
            segments = [[min(value, row.width if i % 2 == 0 else row.height)
                         for i, value in enumerate(segment)] for segment in segments]
            ticket = {'scene': str(row.pk), 'source': source, 'version': dataset.version + 1,
                      'sceneVersion': env.version, 'segments': segments}
            extra['preview'] = {'segments': segments, 'version': dataset.version + 1, 'architecture': architecture,
                                'token': signing.dumps(ticket, salt='wall-detection', compress=True)}
    elif action == 'refine':
        from .wall_refinement import refine
        import numpy as np
        ticket, _ = reviewed_preview(payload, row, dataset, samples, source, env)
        architecture = dataset.classifier['architecture']
        segments = ticket['segments']
        if not ticket.get('refined'):
            planes = wall_pixels.features(image, architecture)
            probability = wall_pixels.probabilities(dataset.classifier, planes)
            scale = 2 ** max(0, (max(row.width, row.height) - 1).bit_length() - 10)
            with annotation_mask(image.size, local_samples(samples, row, source)) as marked:
                segments = refine(segments, probability, scale, architecture, np.asarray(marked))
        ticket = {**ticket, 'segments': segments, 'version': dataset.version + 1, 'refined': True}
        extra['preview'] = {'segments': segments, 'version': dataset.version + 1,
                            'architecture': architecture, 'refined': True,
                            'token': signing.dumps(ticket, salt='wall-detection', compress=True)}
    elif action == 'confirm':
        ticket, env = reviewed_preview(payload, row, dataset, samples, source, env)
        from .objects import wall
        segments = ticket['segments']
        if len(segments) + row.elements.count() > 5000:
            raise MapError('Scene object limit reached.')
        # Add only reviewed geometry, leaving existing walls and authored properties intact.
        existing = {tuple(obj.data.get(k) for k in ('x1', 'y1', 'x2', 'y2')) for obj in row.elements.filter(kind='walls')}
        objects = []
        for values in segments:
            if tuple(values) in existing or tuple(values[2:] + values[:2]) in existing:
                continue
            objects.append(SceneObject(scene=row, kind='walls', data=wall(dict(zip(('x1','y1','x2','y2'), values)))))
        extra['confirmed'] = len(objects)
        # Pending annotations survive closing the tool, but confirmation retains
        # only scene walls. Discard older raster samples for this scene as well.
        samples = [s for s in samples if s.scene_id != row.pk]
        dataset.classifier, dataset.evaluation = {}, {}
    else:
        raise MapError('Invalid command.')
    return samples, extra, edit, objects


def command(map_id, user_id, payload):
    if not isinstance(payload, dict):
        raise MapError('Invalid wall training sample.')
    row = authorize(map_id, user_id)
    rid = identifier(payload.get('request_id'))
    receipts = Receipt.objects.filter(campaign_id=row.campaign_id, user_id=user_id, request_id=rid)
    receipt = receipts.first()
    if receipt:
        return replay(row.pk, user_id, receipt)
    dataset = WallTrainingSet.objects.filter(campaign_id=row.campaign_id).first()
    dataset = dataset or WallTrainingSet(campaign_id=row.campaign_id)
    version = dataset.version
    if type(payload.get('version')) is not int or payload['version'] != version:
        raise MapError('Wall training changed. Reload and try again.', 'conflict')
    samples = list(dataset.samples.all())
    original_ids = {s.pk for s in samples}
    env = SceneState.objects.filter(scene=row).first() or SceneState(scene=row)
    scene_version = env.version
    raster_inputs = {row.pk: raster_revision(row)}
    with raster(row) as image:
        source = source_key(image)
        if payload.get('source') != source:
            raise MapError('The map image changed. Reload and mark the sample again.', 'conflict')
        samples, extra, edit, objects = prepare(payload, row, dataset, samples, image, source, user_id, env, raster_inputs)
        dataset.version = version + 1
        # Region counting and response construction also stay outside the write lock.
        result = {**projection(row, dataset, samples, source), 'width': image.width, 'height': image.height}
    history = {}
    if edit:
        from .wall_history import SALT
        extra['edit'] = str(rid)
        history['trainingEdit'] = signing.dumps(edit, salt=SALT, compress=True)
    result.update(extra)
    with transaction.atomic():
        Campaign.objects.select_for_update().get(pk=row.campaign_id)
        current_row = authorize(row.pk, user_id)
        receipt = receipts.first()
        if not receipt:
            current = WallTrainingSet.objects.select_for_update().filter(campaign_id=row.campaign_id).first()
            if (current.version if current else 1) != version:
                raise MapError('Wall training changed. Reload and try again.', 'conflict')
            inputs = Scene.objects.select_for_update().in_bulk(raster_inputs)
            if any(pk not in inputs or raster_revision(inputs[pk]) != revision for pk, revision in raster_inputs.items()):
                raise MapError('The map image changed. Reload and mark the sample again.', 'conflict')
            if payload.get('action') in ('detect', 'refine', 'confirm'):
                current_env, _ = SceneState.objects.select_for_update().get_or_create(scene=current_row)
                if current_env.version != scene_version:
                    raise MapError('Preview changed. Detect walls again.', 'conflict')
            # Use the candidate only after checking its original revision, never a refreshed one.
            dataset.save(force_insert=current is None, force_update=current is not None)
            remaining = {s.pk for s in samples}
            deleted = original_ids - remaining
            if deleted:
                dataset.samples.filter(pk__in=deleted).delete()
            WallTrainingSample.objects.bulk_create([s for s in samples if s.pk not in original_ids])
            if payload.get('action') == 'confirm':
                SceneObject.objects.bulk_create(objects)
                current_env.version += 1
                current_env.save(update_fields=['version'])
                # Undo patches and preview receipts contain training data too.
                # Keep confirmation receipts for idempotent delivery of walls.
                Receipt.objects.filter(campaign_id=row.campaign_id,
                                       result__wallTraining=str(row.pk)).exclude(
                                           result__has_key='confirmed').delete()
                transaction.on_commit(lambda: notify_walls(row.campaign_id))
            Receipt.objects.create(campaign_id=row.campaign_id, user_id=user_id, request_id=rid,
                                   result={'wallTraining': str(row.pk), **extra, **history})
    # A simultaneous retry may already have committed; project its receipt without a lock.
    return replay(row.pk, user_id, receipt) if receipt else result


def notify_walls(campaign_id):
    from asgiref.sync import async_to_sync
    from channels.layers import get_channel_layer
    async_to_sync(get_channel_layer().group_send)(
        f'table.{campaign_id.hex}', {'type': 'room.map_layers', 'refresh_audio': False})
