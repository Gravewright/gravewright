"""Scene floors, authorized viewing selections and revision-checked placement."""
import hashlib
import json
import math
from copy import deepcopy

from django.db import transaction
from django.db.models import Exists, OuterRef, Subquery

from gravewright.campaigns.models import Campaign
from gravewright.campaigns.read_scope import reuse
from gravewright.journals.services import identifier, member
from .models import Scene, SceneLevel, SceneLevelSelection, SceneObject, SceneState, Receipt
from .services import MapError, manage, title

MAX_LEVELS = 32
MAX_ASSIGNMENTS = 128


def key(scene):
    return (scene.pk, getattr(scene, '_level_id', None))


def elements(scene):
    return scene.elements.filter(level_id=getattr(scene, '_level_id', None))


def selected_query(query, who):
    selected = SceneLevelSelection.objects.filter(membership=who, scene_id=OuterRef('pk'), level__scene_id=OuterRef('pk'))
    if who.role != 'gm':
        selected = selected.filter(level__visibility='players')
    return query.annotate(_selected_level_id=Subquery(selected.values('level_id')[:1]),
                          _has_spatial_surfaces=Exists(SceneObject.objects.filter(scene_id=OuterRef('pk'), kind='surfaces', data__enabled=True)))


def bind(scene, who, *, refresh=False):
    """Bind this scene instance, never a global cache, to an authorized viewing floor."""
    def selected():
        if not refresh and getattr(scene, '_selected_level_reader', None) == (who.pk, who.role):
            return SceneLevel.objects.filter(pk=scene._selected_level_id, scene=scene).first() if scene._selected_level_id else None
        row = SceneLevelSelection.objects.select_related('level').filter(scene=scene, membership=who).first()
        level = row.level if row and row.level_id else None
        return level if level and level.scene_id == scene.pk and (who.role == 'gm' or level.visibility == 'players') else None
    level = selected() if refresh else reuse(('view-level', scene.pk, who.pk, who.role), selected)
    scene._level_id = level.pk if level else None
    scene._view_level = level
    return scene


def at(scene, level):
    """Bind a private service instance to a token's floor for geometry and persistence."""
    scene._level_id = level.pk if level else None
    scene._view_level = level
    return scene


def environment(scene, create=False):
    if getattr(scene, '_level_id', None):
        return getattr(scene, '_view_level', None) or SceneLevel.objects.get(pk=scene._level_id, scene=scene)
    if create:
        return SceneState.objects.get_or_create(scene=scene)[0]
    # Reuse explicitly joined data without populating Django's relation cache
    # on a caller-owned scene that may survive several independent reads.
    if 'environment' in scene._state.fields_cache:
        return scene._state.fields_cache['environment']
    return SceneState.objects.filter(scene=scene).first()


def catalog(scenes, who):
    """Read directory metadata in two bounded queries, without environment blobs."""
    result = {scene.pk: {'selected': None, 'levels': []} for scene in scenes}
    query = SceneLevel.objects.filter(scene_id__in=result).only('id', 'scene_id', 'name', 'bottom', 'top', 'visibility', 'version')
    if who.role != 'gm':
        query = query.filter(visibility='players')
    selected = dict(SceneLevelSelection.objects.filter(membership=who, scene_id__in=result).values_list('scene_id', 'level_id'))
    for row in query:
        item = result[row.scene_id]
        item['levels'].append({'id': str(row.pk), 'name': row.name, 'bottom': row.bottom, 'top': row.top,
                               'visibility': row.visibility, 'version': row.version})
        if selected.get(row.scene_id) == row.pk:
            item['selected'] = str(row.pk)
    return result


def readable(scene, who, value):
    if value is None:
        return None
    row = SceneLevel.objects.filter(scene=scene, pk=identifier(value)).first()
    if row is None or who.role != 'gm' and row.visibility != 'players':
        raise MapError('Scene not found or access denied.', 'not_found')
    return row


def projection(scene, who, *, refresh=False):
    bind(scene, who, refresh=refresh)
    query = scene.floors.only('id', 'scene_id', 'name', 'bottom', 'top', 'visibility', 'version')
    if who.role != 'gm':
        query = query.filter(visibility='players')
    return {'sceneId': str(scene.pk), 'version': scene.version,
            'selected': str(scene._level_id) if scene._level_id else None,
            'levels': [{'id': str(row.pk), 'name': row.name, 'bottom': row.bottom, 'top': row.top,
                        'visibility': row.visibility, 'version': row.version} for row in query]}


def state(campaign_id, user_id, scene_id):
    from .services import scene as get_scene
    who = member(campaign_id, user_id)
    return projection(get_scene(scene_id, who), who)


def _revision(value, version):
    if type(value) is not int:
        raise MapError('Invalid scene command.')
    if value != version:
        raise MapError('The scene changed. Reload it and try again.', 'conflict')


def _bounds(p, row=None):
    name = title(p.get('name', row.name if row else ''))
    bottom, top = p.get('bottom', row.bottom if row else None), p.get('top', row.top if row else None)
    if any(type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1e6 for value in (bottom, top)) or bottom >= top:
        raise MapError('Invalid scene command.')
    visibility = p.get('visibility', row.visibility if row else 'gm')
    if visibility not in ('gm', 'players'):
        raise MapError('Invalid visibility.')
    return name, bottom, top, visibility


def validate_archive(records):
    """Reject cross-scene floor links and malformed floor catalogs before import."""
    from .exploration import validate as validate_exploration
    floors, scenes = {}, {}
    for row in records:
        if row['model'] != 'gravewright_maps.scenelevel':
            continue
        fields = row['fields']
        _, bottom, top, _ = _bounds(fields)
        if type(fields.get('version')) is not int or fields['version'] < 1:
            raise MapError('Invalid scene command.')
        if any(not isinstance(fields.get(key), dict) for key in ('lighting', 'fog', 'drawings')):
            raise MapError('Invalid scene command.')
        validate_exploration(fields)
        scene_id = str(fields['scene'])
        floors[str(row['pk'])] = scene_id
        scenes.setdefault(scene_id, []).append((bottom, top))
    for bounds in scenes.values():
        bounds.sort()
        if len(bounds) > MAX_LEVELS or any(left[1] > right[0] for left, right in zip(bounds, bounds[1:])):
            raise MapError('Invalid scene command.')
    surface_counts = {}
    for row in records:
        if row['model'] == 'gravewright_maps.sceneobject' and row['fields'].get('kind') == 'surfaces':
            from .surfaces import MAX_SURFACES, validate
            fields = row['fields']
            fields['data'] = validate(fields.get('data'))
            scene_id = str(fields.get('scene'))
            surface_counts[scene_id] = surface_counts.get(scene_id, 0) + 1
            if surface_counts[scene_id] > MAX_SURFACES:
                raise MapError('Scene object limit reached.')
        if row['model'] == 'gravewright_tokens.token':
            fields = row['fields']
            body, eye = fields.get('body_height', 0), fields.get('observer_height', 0)
            if (any(type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1e6 for value in (body, eye))
                    or eye > body):
                raise MapError('Invalid token configuration.')
        if row['model'] in ('gravewright_maps.sceneobject', 'gravewright_tokens.token', 'gravewright_cards.card'):
            floor_id = row['fields'].get('level')
            if floor_id is not None and floors.get(str(floor_id)) != str(row['fields'].get('scene')):
                raise MapError('Invalid scene command.')


def command(campaign_id, user_id, action, payload, request_id):
    from .services import scene as get_scene
    from gravewright.tokens.models import Token
    allowed = {
        'select': {'sceneId', 'levelId'},
        'create': {'sceneId', 'expectedVersion', 'name', 'bottom', 'top', 'visibility'},
        'update': {'sceneId', 'levelId', 'expectedVersion', 'name', 'bottom', 'top', 'visibility'},
        'remove': {'sceneId', 'levelId', 'expectedVersion', 'destinationId', 'discardState'},
        'assign': {'sceneId', 'levelId', 'objects', 'tokens'},
    }
    if (action not in allowed or not isinstance(payload, dict) or set(payload) - allowed[action]
            or 'sceneId' not in payload or action != 'create' and 'levelId' not in payload):
        raise MapError('Invalid scene command.')
    rid = identifier(request_id)
    try:
        digest = hashlib.sha256(json.dumps([action, payload], sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    except (ValueError, TypeError):
        raise MapError('Invalid scene command.') from None
    with transaction.atomic():
        Campaign.objects.select_for_update().get(pk=campaign_id)
        who = member(campaign_id, user_id)
        if who.role == 'streamer':
            raise MapError('Streamers have read-only access.', 'forbidden')
        scene = get_scene(payload.get('sceneId'), who)
        if action != 'select':
            manage(who)
        previous = Receipt.objects.filter(campaign_id=campaign_id, user_id=user_id, request_id=rid).first()
        if previous:
            if previous.result.get('levelOperation') != digest:
                raise MapError('The request identifier belongs to another operation.', 'conflict')
            return projection(scene, who)
        level = readable(scene, who, payload.get('levelId'))
        affected = set()
        if action == 'select':
            row, _ = SceneLevelSelection.objects.get_or_create(scene=scene, membership=who)
            row.level = level; row.version += 1; row.save()
        elif action == 'create':
            _revision(payload.get('expectedVersion'), scene.version)
            if scene.floors.count() >= MAX_LEVELS:
                raise MapError('Scene object limit reached.', 'limit')
            name, bottom, top, visible = _bounds(payload)
            if scene.floors.filter(bottom__lt=top, top__gt=bottom).exists():
                raise MapError('Invalid scene command.')
            level = SceneLevel.objects.create(scene=scene, name=name, bottom=bottom, top=top, visibility=visible)
        elif action in ('update', 'remove'):
            if level is None:
                raise MapError('Scene not found or access denied.', 'not_found')
            _revision(payload.get('expectedVersion'), level.version)
            if action == 'update':
                name, bottom, top, visible = _bounds(payload, level)
                if scene.floors.exclude(pk=level.pk).filter(bottom__lt=top, top__gt=bottom).exists():
                    raise MapError('Invalid scene command.')
                level.name, level.bottom, level.top, level.visibility = name, bottom, top, visible
                level.version += 1; level.save()
            else:
                if 'destinationId' not in payload:
                    raise MapError('Invalid scene command.')
                destination = readable(scene, who, payload['destinationId'])
                if destination and destination.pk == level.pk:
                    raise MapError('Invalid scene command.')
                # Moving content preserves its identity. Discarding the remaining
                # floor environment requires an explicit, confirmed instruction.
                if type(payload.get('discardState', False)) is not bool:
                    raise MapError('Invalid scene command.')
                if (level.fog or level.drawings or level.cells or level.lighting) and not payload.get('discardState', False):
                    raise MapError('The scene changed. Reload it and try again.', 'conflict')
                for token in level.tokens.all():
                    token.level = destination
                    token.elevation = destination.bottom if destination else 0
                    token.version += 1; token.save()
                for obj in level.elements.all():
                    obj.level = destination; obj.version += 1; obj.save()
                for card in level.cards.all():
                    card.level = destination; card.version += 1; card.save()
                SceneLevelSelection.objects.filter(level=level).update(level=destination)
                affected.add(destination.pk if destination else None)
                level.delete()
        else:
            requested = payload.get('objects', []), payload.get('tokens', [])
            if any(not isinstance(rows, list) for rows in requested) or not 1 <= sum(map(len, requested)) <= MAX_ASSIGNMENTS:
                raise MapError('Invalid scene command.')
            # A composed torch and its children cannot be split across floors.
            selected = {str(item.get('id')) for item in requested[0] if isinstance(item, dict)}
            for parent in scene.elements.filter(kind='images', data__torch__isnull=False):
                group = {str(parent.pk), *(str(child['id']) for child in parent.data.get('torch', {}).get('components', {}).values())}
                if selected & group and not group <= selected:
                    raise MapError('Invalid scene command.')
            for model, rows in zip((SceneObject, Token), requested, strict=True):
                seen = set()
                for item in rows:
                    if not isinstance(item, dict) or set(item) != {'id', 'expectedVersion'}:
                        raise MapError('Invalid scene command.')
                    pk = identifier(item['id'])
                    if pk in seen:
                        raise MapError('Invalid scene command.')
                    seen.add(pk)
                    obj = model.objects.filter(scene=scene, pk=pk).first()
                    if obj is None:
                        raise MapError('Scene object not found.', 'not_found')
                    _revision(item['expectedVersion'], obj.version)
                    affected.add(obj.level_id)
                    obj.level = level; obj.version += 1
                    if model is Token:
                        obj.elevation = level.bottom if level else 0
                    obj.save()
            affected.add(level.pk if level else None)
        # Authoring a floor placement establishes a quiet presence baseline;
        # it does not replay gameplay enter/exit actions while reorganizing art.
        if affected:
            from . import regions
            for floor_id in affected:
                frame = at(Scene.objects.get(pk=scene.pk), SceneLevel.objects.get(pk=floor_id) if floor_id else None)
                rows = list(regions.presence_rows(frame))
                before = {row.pk: deepcopy(row.data) for row in rows}
                for row in regions.baseline(frame, rows):
                    if row.data != before[row.pk]:
                        row.version += 1
                        row.save(update_fields=['data', 'version'])
        if action != 'select':
            scene.version += 1; scene.save(update_fields=['version', 'updated_at'])
        Receipt.objects.create(campaign_id=campaign_id, user_id=user_id, request_id=rid, result={'levelOperation': digest})
        from gravewright.realtime.dispatch import changed
        changed(campaign_id, user_id, 'maps', 'update', rid, {'id': str(scene.pk), 'levels': True})
    # A write must not reuse a projection captured earlier in this request.
    return projection(Scene.objects.get(pk=scene.pk), who, refresh=True)
