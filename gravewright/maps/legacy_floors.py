"""Explicit, atomic conversion of legacy scene levels into ordinary child maps."""

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from io import BytesIO
import logging
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db.models import F
from PIL import Image

from . import services, tiling
from .models import (AutomationDelay, Broadcast, Exploration, MapAsset, Scene, SceneAssignment,
                     SceneLevelSelection, SceneNavigation, SceneObject, SceneState, Tile)

_stored = ContextVar('legacy_floor_conversion_files', default=None)
_ASSET_KEYS = frozenset({'asset_id', 'assetId', 'maskId', 'materialId'})


@contextmanager
def conversion_files(action):
    """Keep raster writes recoverable until the surrounding command commits."""
    if action != 'convert-levels':
        yield
        return
    paths = []
    token = _stored.set(paths)
    try:
        yield
    except BaseException:
        # A failing after-commit callback must not remove already committed data.
        # If the database is unavailable, keep the files for recovery.
        retained = set()
        try:
            for offset in range(0, len(paths), 500):
                batch = paths[offset:offset + 500]
                for model in (Tile, MapAsset):
                    retained.update(model.objects.filter(file__in=batch).values_list('file', flat=True))
        except Exception:
            logging.getLogger(__name__).exception('Could not verify conversion files after a failed command; files were preserved.')
            retained.update(paths)
        for path in paths:
            if path in retained:
                continue
            try:
                default_storage.delete(path)
            except Exception:
                logging.getLogger(__name__).exception('Could not remove conversion file %s.', path)
        raise
    finally:
        _stored.reset(token)


def _tiles(scene):
    """Encode a transparent raster using at most one tile's worth of pixels."""
    stored = _stored.get()
    if stored is None:
        raise RuntimeError('Floor conversion requires the command storage scope.')
    tiling._validate_size(scene.width, scene.height)
    encoded_sizes, tiles = {}, []
    for lod in range(scene.max_lod + 1):
        width, height = tiling.level_size(scene.width, scene.height, lod)
        for y in range((height + tiling.TILE_SIZE - 1) // tiling.TILE_SIZE):
            for x in range((width + tiling.TILE_SIZE - 1) // tiling.TILE_SIZE):
                size = (min(tiling.TILE_SIZE, width - x * tiling.TILE_SIZE),
                        min(tiling.TILE_SIZE, height - y * tiling.TILE_SIZE))
                if size not in encoded_sizes:
                    with Image.new('RGBA', size, (0, 0, 0, 0)) as image, BytesIO() as encoded:
                        image.save(encoded, format='WEBP', lossless=True)
                        encoded_sizes[size] = encoded.getvalue()
                candidate = 'maps/tiles/' + uuid.uuid4().hex + '.webp'
                existed = default_storage.exists(candidate)
                with ContentFile(encoded_sizes[size]) as content:
                    try:
                        path = default_storage.save(candidate, content)
                    except Exception:
                        # Some backends write successfully before reporting a failure.
                        if not existed and default_storage.exists(candidate):
                            stored.append(candidate)
                        raise
                    stored.append(path)
                    tiles.append(Tile(scene=scene, lod=lod, x=x, y=y, file=path,
                                      byte_size=content.size))
    Tile.objects.bulk_create(tiles)


def _asset_references(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in _ASSET_KEYS and isinstance(item, str):
                yield item
            else:
                yield from _asset_references(item)
    elif isinstance(value, list):
        for item in value:
            yield from _asset_references(item)


def _generated_assets(scene):
    assets = {str(row.pk): row for row in MapAsset.objects.filter(generated_for=scene)}
    consumers = {key: set() for key in assets}
    if assets:
        for scene_id, level_id, data in SceneObject.objects.filter(scene__campaign_id=scene.campaign_id).values_list('scene_id', 'level_id', 'data').iterator():
            for key in set(_asset_references(data)) & assets.keys():
                consumers[key].add((scene_id, level_id))
    return assets, consumers


def _copy_asset(source, child):
    """A shared generated image needs its own file and scene ownership."""
    stored = _stored.get()
    candidate = 'maps/assets/' + uuid.uuid4().hex + '.png'
    existed = default_storage.exists(candidate)
    with source.file.open('rb') as content:
        try:
            path = default_storage.save(candidate, content)
        except Exception:
            if not existed and default_storage.exists(candidate):
                stored.append(candidate)
            raise
    stored.append(path)
    return MapAsset.objects.create(campaign_id=source.campaign_id, generated_for=child,
                                   folder_id=source.folder_id, name=source.name, file=path,
                                   width=source.width, height=source.height,
                                   builder_metadata=deepcopy(source.builder_metadata))


def _rewrite_asset_references(value, replacements):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key in _ASSET_KEYS and isinstance(item, str):
                result[key] = replacements.get(item, item)
            elif key == 'src' and isinstance(item, str):
                result[key] = next((f'/game/map-assets/{new}' for old, new in replacements.items()
                                    if item == f'/game/map-assets/{old}'), item)
            else:
                result[key] = _rewrite_asset_references(item, replacements)
        return result
    if isinstance(value, list):
        return [_rewrite_asset_references(item, replacements) for item in value]
    return value


def _move_artwork(scene, floor, child, assets, consumers):
    replacements = {}
    identity = (scene.pk, floor.pk)
    for key, source in assets.items():
        if identity not in consumers[key]:
            continue
        if consumers[key] == {identity}:
            source.generated_for = child
            source.save(update_fields=['generated_for'])
        else:
            replacements[key] = str(_copy_asset(source, child).pk)
    for row in SceneObject.objects.filter(scene=scene, level=floor):
        data = _rewrite_asset_references(row.data, replacements)
        if row.kind == 'images' and data.get('scene_id') == str(scene.pk):
            data['scene_id'] = str(child.pk)
        if data != row.data:
            row.data = data
            row.save(update_fields=['data'])


def _viewing_members(scene):
    """Ignore old floor preferences belonging to members now on another map."""
    from .audience import destination
    from gravewright.table.ownership import resource_allows
    broadcast = Broadcast.objects.filter(campaign_id=scene.campaign_id).values_list('scene_id', flat=True).first()
    result = []
    for selection in SceneLevelSelection.objects.filter(scene=scene, level__isnull=False).select_related('membership', 'level'):
        member = selection.membership
        if member.campaign_id != scene.campaign_id:
            continue
        if member.role == 'gm':
            chosen = SceneNavigation.objects.filter(membership=member).values_list('scene_id', flat=True).first()
            visible = (chosen or broadcast) == scene.pk
        elif member.role == 'player' and selection.level.visibility == 'players' and scene.visibility == 'players':
            chosen = destination(member)
            visible = chosen is not None and chosen.pk == scene.pk and resource_allows(member, 'scenes', scene, default='read')
        else:
            visible = False
        if visible:
            result.append((member, selection.level_id))
    return result


def convert(scene, who, payload):
    """Run inside the map command's campaign lock, receipt and storage scope."""
    from gravewright.cards.models import Card
    from gravewright.table.models import DocumentAccess
    from gravewright.tokens.models import Token
    from . import scene_floors

    services.manage(who)
    if (scene.campaign_id != who.campaign_id or set(payload) - {'mapId', 'sceneId', 'expectedVersion'}
            or ('sceneId' in payload and str(payload['sceneId']) != str(scene.pk))
            or type(payload.get('expectedVersion')) is not int):
        raise services.MapError('Invalid scene command.')
    if payload['expectedVersion'] != scene.version:
        raise services.MapError('The scene changed. Reload it and try again.', 'conflict')
    floors = list(scene.floors.all())
    if not floors:
        raise services.MapError('No existing levels to convert.')
    viewing = _viewing_members(scene)
    assets, consumers = _generated_assets(scene)
    policy = DocumentAccess.objects.filter(campaign_id=scene.campaign_id, kind='scenes', resource_id=str(scene.pk)).first()
    converted = {}
    for floor in floors:
        child = Scene.objects.create(
            campaign_id=scene.campaign_id, folder_id=scene.folder_id, name=floor.name,
            width=scene.width, height=scene.height, tile_size=tiling.TILE_SIZE,
            max_lod=tiling.max_lod(scene.width, scene.height), settings=deepcopy(scene.settings),
            visibility=floor.visibility if scene.visibility == 'players' else 'gm',
            soundscape_id=scene.soundscape_id,
        )
        scene_floors.attach(child, scene, {'bottom': floor.bottom, 'top': floor.top, 'offsetX': 0, 'offsetY': 0})
        _tiles(child)
        SceneState.objects.create(scene=child, lighting=deepcopy(floor.lighting),
                                  fog=deepcopy(floor.fog), drawings=deepcopy(floor.drawings),
                                  version=floor.version)
        Exploration.objects.create(scene=child, cells=deepcopy(floor.cells), moving=floor.moving, sight=floor.sight)
        if policy:
            DocumentAccess.objects.create(campaign_id=scene.campaign_id, kind='scenes',
                                          resource_id=str(child.pk), grants=deepcopy(policy.grants))
        _move_artwork(scene, floor, child, assets, consumers)
        for model in (SceneObject, Token, Card):
            model.objects.filter(scene=scene, level=floor).update(scene=child, level=None, version=F('version') + 1)
        AutomationDelay.objects.filter(scene=scene, element__scene=child).update(scene=child)
        converted[floor.pk] = child
    for member, level_id in viewing:
        child = converted.get(level_id)
        if child is None:
            continue
        if member.role == 'gm':
            SceneNavigation.objects.update_or_create(membership=member, defaults={'scene': child})
        else:
            SceneAssignment.objects.update_or_create(membership=member, defaults={'scene': child})
            SceneNavigation.objects.filter(membership=member).delete()
    SceneLevelSelection.objects.filter(scene=scene).delete()
    scene.floors.all().delete()
    scene.refresh_from_db(fields=['version'])
    return {'mapId': str(scene.pk), 'version': scene.version, 'levels': True, 'layers': True,
            'convertedLevels': [{'levelId': str(key), 'mapId': str(child.pk)} for key, child in converted.items()]}
