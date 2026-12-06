"""Bounded authoring changes shared by assistant transports and the Builder.

Only saved project source is edited. Runtime publication remains an explicit
Builder operation. Native document validation owns geometry and capabilities.
"""
from copy import deepcopy
import hashlib
import json

from . import blueprint_templates, builder_services, services
from .models import MapAsset

KINDS = ('floors', 'walls', 'doors', 'decorations', 'lights', 'particles', 'shaders', 'regions')
ROLES = dict(floors='floor', walls='wall', doors='door', decorations='decoration')
PROPERTIES = {
    'floors': {'assetId', 'x', 'y', 'width', 'height', 'rotation', 'shape', 'paint', 'brush', 'dynamic'},
    'walls': {'assetId', 'x1', 'y1', 'x2', 'y2', 'thickness', 'artwork', 'dynamic', *builder_services.WALL_PROPERTY_FIELDS},
    'doors': {'assetId', 'x1', 'y1', 'x2', 'y2', 'thickness', 'artwork', 'rotationAnchor',
              'blueprint', 'state', 'interactionEnabled', *builder_services.WALL_PROPERTY_FIELDS},
    'decorations': {'assetId', 'x', 'y', 'width', 'height', 'rotation', 'blueprint', 'lever', 'torch',
                    'presenceRadius', 'interactionEnabled', 'empty'},
    'regions': {'x', 'y', 'width', 'height', 'blueprint', 'enabled', 'filters', 'vertical'},
    'lights': {'x', 'y', 'color', 'intensity', 'enabled', 'brightRadius', 'dimRadius',
               'rotation', 'angle', 'animation', 'elevation'},
    **{kind: {'x', 'y', *fields} for kind, fields in builder_services.NATIVE_EFFECT_FIELDS.items()},
}
PROPERTIES = {kind: fields | {'name', 'layerId'} for kind, fields in PROPERTIES.items()}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def elements(document):
    return {item['id']: (kind, item) for kind in KINDS for item in document.get(kind, [])}


def plan(who, row, expected_version, operations):
    builder_services.expected(expected_version, row)
    if not isinstance(operations, list) or not 1 <= len(operations) <= 100:
        raise services.MapError('Choose between 1 and 100 map changes.')
    document = builder_services.view(row, who)['document']
    original = deepcopy(document)
    original_elements = elements(original)
    indexed = elements(document)
    checked_assets = set()
    touched = set()

    def writable_layer(layer_id):
        layer = next((entry for entry in document.get('layers', []) if entry['id'] == layer_id), None)
        if layer is None or not layer['visible'] or layer['locked']:
            raise services.MapError('Choose a visible, unlocked map layer for the new object.')

    def register_asset(asset_id, role):
        from gravewright.journals.services import identifier
        asset_id = str(identifier(asset_id))
        if asset_id not in checked_assets and not MapAsset.objects.filter(
                pk=asset_id, campaign_id=who.campaign_id, generated_for__isnull=True).exists():
            raise services.MapError('Choose an image from this campaign.')
        checked_assets.add(asset_id)
        entry = next((entry for entry in document['assets'] if entry['assetId'] == asset_id), None)
        if entry and entry['role'] != role:
            raise services.MapError('The asset has a different role in this project.')
        if entry is None:
            document['assets'].append({'assetId': asset_id, 'role': role})
        return asset_id

    for operation in operations:
        if not isinstance(operation, dict):
            raise services.MapError('Invalid map change.')
        action = operation.get('action')
        if action == 'createElement':
            from gravewright.journals.services import identifier
            builder_services.fields(operation, ('action', 'kind', 'element'), 'map change')
            kind, item = operation.get('kind'), deepcopy(operation.get('element'))
            if kind not in KINDS or not isinstance(item, dict):
                raise services.MapError('Choose a supported map element type.')
            builder_services.fields(item, ('id', *PROPERTIES[kind]), 'map element')
            key = str(identifier(item.get('id')))
            if key in indexed:
                raise services.MapError('Map object identifiers must be unique.')
            writable_layer(item.get('layerId'))
            item['id'] = key
            if kind in ROLES and item.get('assetId') is not None:
                item['assetId'] = register_asset(item['assetId'], ROLES[kind])
            document.setdefault(kind, []).append(item)
            indexed[key] = (kind, item)
            touched.add(key)
        elif action == 'createDecoration':
            from gravewright.journals.services import identifier
            builder_services.fields(operation, ('action', 'id', 'assetId', 'layerId', 'name',
                                                'x', 'y', 'width', 'height', 'rotation'), 'map change')
            key = str(identifier(operation.get('id')))
            if key in indexed:
                raise services.MapError('Map object identifiers must be unique.')
            layer = next((entry for entry in document.get('layers', []) if entry['id'] == operation.get('layerId')), None)
            if layer is None or not layer['visible'] or layer['locked']:
                raise services.MapError('Choose a visible, unlocked map layer for the new object.')
            item = deepcopy({key: value for key, value in operation.items() if key != 'action'})
            item['id'] = key
            item['assetId'] = register_asset(operation.get('assetId'), 'decoration')
            document.setdefault('decorations', []).append(item)
            indexed[key] = ('decorations', item)
            touched.add(key)
        elif action == 'properties':
            builder_services.fields(operation, ('action', 'elementId', 'values'), 'map change')
            kind, item = indexed.get(operation.get('elementId'), (None, None))
            values = operation.get('values')
            if item is None or not isinstance(values, dict) or not values or values.keys() - PROPERTIES.get(kind, set()):
                raise services.MapError('Choose supported properties of an existing map element.')
            if 'layerId' in values and values['layerId'] != item.get('layerId'):
                writable_layer(values['layerId'])
            values = deepcopy(values)
            if kind in ROLES and values.get('assetId') is not None:
                values['assetId'] = register_asset(values['assetId'], ROLES[kind])
            item.update(deepcopy(values))
            touched.add(item['id'])
        elif action == 'preset':
            from .assistant_catalog import smart_object
            builder_services.fields(operation, ('action', 'elementId', 'presetId', 'bindings', 'parameters'), 'map change')
            kind, item = indexed.get(operation.get('elementId'), (None, None))
            if kind != 'decorations' or 'torch' in item:
                raise services.MapError('Choose an interactive decoration for this preset.')
            bindings = operation.get('bindings', {})
            if not isinstance(bindings, dict):
                raise services.MapError('Invalid blueprint template values.')
            preset = smart_object(operation.get('presetId'), linked='door' in bindings)
            item['blueprint'] = blueprint_templates.resolve_definition(
                preset['definition'], bindings, operation.get('parameters', {}), owner_id=item['id'])
            item['lever'] = {'state': preset['initialState']}
            touched.add(item['id'])
        elif action == 'template':
            builder_services.fields(operation, ('action', 'elementId', 'templateId', 'bindings', 'parameters'), 'map change')
            kind, item = indexed.get(operation.get('elementId'), (None, None))
            if item is None or kind not in ('doors', 'decorations', 'regions'):
                raise services.MapError('Choose a Smart Object from this map.')
            template = blueprint_templates.detail(who.campaign_id, who.user_id, operation.get('templateId'))['template']
            item['blueprint'] = blueprint_templates.resolve_definition(
                template['definition'], operation.get('bindings', {}), operation.get('parameters', {}), owner_id=item['id'])
            touched.add(item['id'])
        elif action == 'asset':
            builder_services.fields(operation, ('action', 'elementIds', 'assetId', 'family'), 'map change')
            targets = operation.get('elementIds')
            if (not isinstance(targets, list) or not 1 <= len(targets) <= 100
                    or any(not isinstance(key, str) or key not in indexed for key in targets)
                    or len(set(targets)) != len(targets)
                    or ('assetId' in operation) == ('family' in operation)):
                raise services.MapError('Choose map elements and one asset or family.')
            for key in targets:
                kind, item = indexed[key]
                role = ROLES.get(kind)
                if role is None or item.get('empty'):
                    raise services.MapError('This element cannot receive an image.')
                if 'family' in operation:
                    family = operation['family']
                    if not isinstance(family, str) or not family.strip():
                        raise services.MapError('Choose an asset family from this project.')
                    candidates = sorted(entry['assetId'] for entry in document['assets']
                                        if entry.get('role') == role and entry.get('family') == family)
                    if not candidates:
                        raise services.MapError('Choose an asset family from this project.')
                    asset_id = candidates[int(hashlib.sha256(key.encode()).hexdigest(), 16) % len(candidates)]
                else:
                    asset_id = operation['assetId']
                if asset_id is not None:
                    asset_id = register_asset(asset_id, role)
                    # Selecting a material replaces solid paint and enables the
                    # art of collision-only walls, as in the native editor.
                    if kind == 'floors' and item.get('paint'):
                        item['paint']['color'] = None
                    if kind in ('walls', 'doors') and item.get('artwork') is False:
                        item['artwork'] = True
                item['assetId'] = asset_id
                touched.add(key)
        else:
            raise services.MapError('Unknown map change action.')
    document = builder_services.clean_document(document, who, scene_id=row.scene_id)
    locked = {layer['id'] for layer in document.get('layers', []) if layer.get('locked')}
    if any(indexed[key][1].get('layerId') in locked or
           original_elements.get(key, (None, {}))[1].get('layerId') in locked for key in touched):
        raise services.MapError('Unlock the layer in the Builder before editing these elements.')
    # Authoring must resolve new references, even where runtime tolerates missing
    # historical references. Check only edited blueprints to preserve legacy work.
    indexed = elements(document)
    for key in touched:
        item = indexed[key][1]
        if item.get('blueprint') == original_elements.get(key, (None, {}))[1].get('blueprint'):
            continue
        for parent, field, resource in blueprint_templates.resource_slots(item.get('blueprint', {})):
            value = parent[field]
            if resource in ('element', 'light', 'shader') and (value not in indexed or
                    resource in ('light', 'shader') and indexed[value][0] != resource + 's'):
                raise services.MapError('A behavior target is missing from this map.')
            if resource == 'asset' and value not in {entry['assetId'] for entry in document['assets']}:
                raise services.MapError('Choose a behavior image from the project library.')
    before = original_elements
    changes = [{'id': key, 'kind': indexed[key][0], 'name': indexed[key][1].get('name', ''),
                'action': 'updated' if key in before else 'created',
                'fields': sorted(field for field in set(before.get(key, (None, {}))[1]) | set(indexed[key][1])
                                 if before.get(key, (None, {}))[1].get(field) != indexed[key][1].get(field))}
               for key in sorted(touched) if before.get(key, (None, {}))[1] != indexed[key][1]]
    return document, {'projectId': str(row.pk), 'expectedVersion': row.version, 'changes': changes,
                      'previewHash': digest({'project': str(row.pk), 'version': row.version, 'document': document}),
                      'sceneUpdated': False}
