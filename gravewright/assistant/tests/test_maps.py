"""MCP map edits exercise native validation, rehearsals, receipts and undo."""
from copy import deepcopy
from unittest.mock import patch
import uuid

from django.test import TestCase, override_settings

from gravewright.assistant import chat, tools
from gravewright.assistant.models import AssistantChange
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps import builder_services, blueprints
from gravewright.maps.models import MapAsset, MapBuilderProject, Receipt, Scene, SceneObject
from gravewright.maps.services import MapError
from . import CampaignFixture


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class MapToolTests(CampaignFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.layer, self.door, self.lever = [str(uuid.uuid4()) for _ in range(3)]
        self.asset = MapAsset.objects.create(campaign=self.campaign, name='Lever off', width=32, height=64, file='synthetic.png')
        self.second = MapAsset.objects.create(campaign=self.campaign, name='Lever on', width=64, height=64, file='synthetic2.png')
        self.doc = {'schemaVersion': 3, 'name': 'Test mechanism', 'columns': 12, 'rows': 12, 'cellSize': 32,
                    'background': '#112233', 'layers': [{'id': self.layer, 'name': 'Base', 'visible': True, 'locked': False}],
                    'assets': [{'assetId': str(self.asset.pk), 'role': 'decoration'}, {'assetId': str(self.second.pk), 'role': 'decoration'}],
                    'floors': [], 'walls': [], 'lights': [],
                    'doors': [{'id': self.door, 'name': 'Exit', 'assetId': None, 'layerId': self.layer,
                               'x1': 3, 'y1': 3, 'x2': 4, 'y2': 3, 'thickness': .2, 'state': 'closed'}],
                    'decorations': [{'id': self.lever, 'name': 'Switch', 'assetId': str(self.asset.pk), 'layerId': self.layer,
                                     'x': 5, 'y': 5, 'width': 1, 'height': 2, 'rotation': 0, 'lever': {'state': 'off'}}]}
        self.pid = str(uuid.uuid4())
        self.saved = builder_services.save(self.campaign.pk, self.gm.pk, self.pid,
            {'request_id': str(uuid.uuid4()), 'expected_version': 0, 'folder_id': None, 'document': self.doc})['project']

    def behavior(self):
        bp = blueprints.default_blueprint('lever')
        bp['graphs']['interact'] = {'nodes': [
            {'id': 'start', 'type': 'event', 'event': 'interact', 'x': 0, 'y': 0},
            {'id': 'door', 'type': 'reference', 'targetId': self.door, 'x': 0, 'y': 100},
            {'id': 'open', 'type': 'state', 'targetState': 'open', 'x': 200, 'y': 0}],
            'edges': [{'from': 'start', 'to': 'open', 'output': 'next', 'kind': 'execution'},
                      {'from': 'door', 'to': 'open', 'output': 'door', 'input': 'target', 'kind': 'data'}]}
        return bp

    def edit(self, operations=None, version=1):
        args = {'projectId': self.pid, 'expectedVersion': version,
                'operations': operations or [{'action': 'properties', 'elementId': self.lever, 'values': {'blueprint': self.behavior()}}]}
        preview = self.ok('preview_map_changes', args)
        return {**args, 'previewHash': preview['previewHash'], 'requestId': self.new_request_id()}

    def test_context_capabilities_and_pagination(self):
        result = self.ok('read_map_context', {'projectId': self.pid, 'limit': 1})
        self.assertEqual(result['nextOffset'], 1)
        self.assertEqual(result['version'], 1)
        one = self.ok('read_map_context', {'projectId': self.pid, 'elementId': self.lever})['element']
        self.assertEqual(one['name'], 'Switch')
        catalog = self.ok('list_map_resources', {'kind': 'assets', 'projectId': self.pid, 'query': 'Lever', 'limit': 1})
        self.assertEqual(catalog['items'][0]['role'], 'decoration')
        caps = self.ok('map_behavior_capabilities')
        bp = caps['kinds']['door']['emptyBlueprint']
        bp['graphs']['interact'] = caps['graphFormat']
        self.assertEqual(blueprints.clean_blueprint(bp), bp)

    def test_create_all_native_types_update_effects_and_undo_atomically(self):
        examples = self.ok('map_behavior_capabilities')['mapAuthoring']['elementExamples']
        ids = {kind: self.new_request_id() for kind in examples}
        operations = [{'action': 'createElement', 'kind': kind,
                       'element': {**element, 'id': ids[kind], 'layerId': self.layer}}
                      for kind, element in examples.items()]
        original = deepcopy(MapBuilderProject.objects.get(pk=self.pid).document)
        args = self.edit(operations)
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).document, original)
        result = self.ok('apply_map_changes', args)
        self.assertEqual(len(result['changes']), 8)
        self.assertTrue(all(change['action'] == 'created' for change in result['changes']))
        self.assertEqual(self.ok('apply_map_changes', args), result)
        for kind, key in ids.items():
            element = self.ok('read_map_context', {'projectId': self.pid, 'elementId': key})['element']
            self.assertEqual(element['elementType'], kind)
        updates = {'lights': {'animation': 'pulse', 'angle': 90, 'elevation': 2},
                   'particles': {'kind': 'snow', 'density': .25},
                   'shaders': {'opacity': .4, 'speed': 2}, 'regions': {'enabled': False},
                   'floors': {'width': 3}, 'walls': {'artwork': False}, 'doors': {'state': 'locked'},
                   'decorations': {'presenceRadius': 3}}
        changed = self.ok('apply_map_changes', self.edit([
            {'action': 'properties', 'elementId': ids[kind], 'values': values}
            for kind, values in updates.items()], version=2))
        document = MapBuilderProject.objects.get(pk=self.pid).document
        for kind, values in updates.items():
            item = next(item for item in document[kind] if item['id'] == ids[kind])
            for field, value in values.items():
                self.assertEqual(item[field], value)
        for edit in (changed, result):
            self.ok('undo_map_change', {'editId': edit['editId'], 'requestId': self.new_request_id()})
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).document, original)

    def test_native_catalog_presets_and_custom_nodes_control_new_shader(self):
        from gravewright.maps import blueprint_templates
        catalog = self.ok('read_map_catalog', {'kind': 'smartObjects', 'limit': 50})
        self.assertEqual(len(catalog['items']), 14)
        for row in catalog['items']:
            preset = self.ok('read_map_catalog', {'kind': 'smartObjects', 'catalogId': row['id']})
            blueprint_templates.clean_definition(preset['definition'])
        examples = self.ok('map_behavior_capabilities')['mapAuthoring']['elementExamples']
        switch, shader = self.new_request_id(), self.new_request_id()
        operations = [
            {'action': 'createElement', 'kind': 'decorations',
             'element': {**examples['decorations'], 'id': switch, 'layerId': self.layer}},
            {'action': 'preset', 'elementId': switch, 'presetId': 'door-button', 'bindings': {'door': self.door}},
            {'action': 'createElement', 'kind': 'shaders',
             'element': {**examples['shaders'], 'id': shader, 'layerId': self.layer}},
        ]
        report = self.ok('test_map_behavior', {'projectId': self.pid, 'expectedVersion': 1,
                         'operations': operations, 'elementId': switch, 'event': 'interact'})
        self.assertTrue(report['ok'], report)
        self.assertEqual(next(item for item in report['items'] if item['sourceId'] == self.door)['after']['data']['door_state'], 'open')
        bp = self.behavior()
        bp['graphs']['interact']['nodes'].append({'id': 'glow', 'type': 'shaderControl', 'targetId': shader,
                                                 'property': 'opacity', 'value': .2, 'x': 400, 'y': 0})
        bp['graphs']['interact']['edges'].append({'from': 'open', 'to': 'glow', 'output': 'next', 'kind': 'execution'})
        operations.append({'action': 'properties', 'elementId': switch, 'values': {'blueprint': bp}})
        report = self.ok('test_map_behavior', {'projectId': self.pid, 'expectedVersion': 1,
                         'operations': operations, 'elementId': switch, 'event': 'interact'})
        self.assertTrue(report['ok'], report)
        self.assertEqual(next(item for item in report['items'] if item['sourceId'] == shader)['after']['data']['opacity'], .2)
        self.ok('apply_map_changes', self.edit(operations))
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).document['shaders'][0]['opacity'], 1)

    def test_effect_catalog_payloads_are_valid_and_campaign_resources_are_scoped(self):
        from gravewright.maps import assistant_editing
        for kind in ('lights', 'particles', 'shaders'):
            entries, offset = [], 0
            while offset is not None:
                catalog = self.ok('read_map_catalog', {'kind': kind, 'offset': offset, 'limit': 10})
                entries.extend(catalog['items']); offset = catalog['nextOffset']
            self.assertTrue(entries)
            for entry in entries:
                self.edit([{'action': 'createElement', 'kind': kind,
                            'element': {**entry['element'], 'id': self.new_request_id(), 'layerId': self.layer}}])
        for kind in ('sounds', 'handouts', 'users', 'clocks', 'clues', 'mindmaps', 'objectPresets'):
            response = self.ok('list_map_resources', {'kind': kind, 'projectId': self.pid, 'limit': 1})
            self.assertLessEqual(len(response['items']), 1)
        self.assertTrue(self.tool('read_map_catalog', {'kind': 'objectPresets', 'catalogId': self.new_request_id()})['isError'])
        self.assertTrue(self.tool('read_map_catalog', {'kind': 'smartObjects', 'catalogId': 'missing'})['isError'])
        self.assertEqual(set(assistant_editing.PROPERTIES), set(assistant_editing.KINDS))

    def test_new_elements_reject_invalid_values_references_and_locked_source_layers(self):
        examples = self.ok('map_behavior_capabilities')['mapAuthoring']['elementExamples']
        for kind, fields in [('lights', {'intensity': 2}), ('particles', {'kind': 'unknown'}),
                             ('shaders', {'source': ''}), ('regions', {'width': 20}),
                             ('decorations', {'blueprint': self.behavior() | {'kind': 'door'}})]:
            with self.subTest(kind=kind):
                result = self.tool('preview_map_changes', {'projectId': self.pid, 'expectedVersion': 1,
                    'operations': [{'action': 'createElement', 'kind': kind,
                        'element': {**examples[kind], **fields, 'id': self.new_request_id(), 'layerId': self.layer}}]})
                self.assertTrue(result['isError'], result)
        current = MapBuilderProject.objects.get(pk=self.pid)
        current.document['layers'][0]['locked'] = True
        other_layer = self.new_request_id()
        current.document['layers'].append({'id': other_layer, 'name': 'Unlocked', 'visible': True, 'locked': False})
        current.save()
        result = self.tool('preview_map_changes', {'projectId': self.pid, 'expectedVersion': 1,
            'operations': [{'action': 'properties', 'elementId': self.lever, 'values': {'layerId': other_layer}}]})
        self.assertTrue(result['isError'], result)
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).version, 1)

    def test_catalog_switch_works_without_an_optional_door(self):
        definition = self.ok('read_map_catalog', {'kind': 'smartObjects', 'catalogId': 'switch'})['withoutDoor']
        self.assertEqual(definition['bindings'], [])
        operations = [{'action': 'preset', 'elementId': self.lever, 'presetId': 'switch'}]
        report = self.ok('test_map_behavior', {'projectId': self.pid, 'expectedVersion': 1,
            'operations': operations, 'elementId': self.lever, 'event': 'interact'})
        self.assertTrue(report['ok'], report)
        self.assertEqual(report['state']['after'], 'on')
        self.assertFalse(any(row.get('sourceId') == self.door for row in report['items']))

    def test_image_preview_is_bounded_and_rejects_missing_media(self):
        import base64
        from io import BytesIO
        from PIL import Image
        from django.core.files.base import ContentFile
        self.assertTrue(self.tool('preview_map_asset', {'assetId': str(self.asset.pk)})['isError'])
        output = BytesIO()
        Image.new('RGBA', (1000, 500), '#224466').save(output, format='PNG')
        self.asset.file.save('mcp-synthetic.png', ContentFile(output.getvalue()))
        self.addCleanup(self.asset.file.delete, save=False)
        response = self.tool('preview_map_asset', {'assetId': str(self.asset.pk)})
        self.assertFalse(response['isError'], response)
        image = response['content'][1]
        self.assertEqual(image['type'], 'image')
        with Image.open(BytesIO(base64.b64decode(image['data']))) as thumbnail:
            self.assertEqual(thumbnail.size, (384, 192))
        self.assertNotIn('_image', response['structuredContent'])

    def test_template_and_family_use_current_library_and_keep_state_images(self):
        from gravewright.maps import blueprint_templates
        bp = blueprints.default_blueprint('lever')
        template_id = self.new_request_id()
        blueprint_templates.mutate(self.campaign.pk, self.gm.pk, template_id, {
            'request_id': self.new_request_id(), 'expected_version': 0, 'name': 'Simple lever', 'description': '',
            'definition': {'version': 1, 'blueprint': bp, 'bindings': [], 'parameters': []}})
        found = self.ok('list_map_resources', {'kind': 'templates'})['items']
        self.assertEqual(found[0]['id'], template_id)
        self.assertEqual(self.ok('read_behavior_template', {'templateId': template_id})['template']['definition']['blueprint'], bp)
        current = MapBuilderProject.objects.get(pk=self.pid)
        document = deepcopy(current.document)
        for asset in document['assets']:
            asset['family'] = 'Switches'
        builder_services.save(self.campaign.pk, self.gm.pk, self.pid,
            {'request_id': self.new_request_id(), 'expected_version': 1, 'folder_id': None, 'document': document})
        args = self.edit([{'action': 'template', 'elementId': self.lever, 'templateId': template_id},
                          {'action': 'asset', 'elementIds': [self.lever], 'family': 'Switches'}], version=2)
        self.ok('apply_map_changes', args)
        element = self.ok('read_map_context', {'projectId': self.pid, 'elementId': self.lever})['element']
        self.assertEqual(element['blueprint'], bp)
        bp['states']['on'] = {'appearance': 'asset', 'assetId': str(self.second.pk)}
        self.ok('apply_map_changes', self.edit([{'action': 'properties', 'elementId': self.lever,
                                              'values': {'blueprint': bp}}], version=3))
        changed = MapBuilderProject.objects.get(pk=self.pid).document['decorations'][0]
        self.assertEqual(changed['blueprint']['states']['on']['assetId'], str(self.second.pk))

    def test_preview_rehearsal_apply_retry_and_undo(self):
        args = self.edit()
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).version, 1)
        before = (Scene.objects.count(), SceneObject.objects.count(), Receipt.objects.count())
        with patch('gravewright.realtime.dispatch.send') as send, self.captureOnCommitCallbacks(execute=True):
            report = self.ok('test_map_behavior', {key: args[key] for key in ('projectId', 'expectedVersion', 'operations')} |
                             {'elementId': self.lever, 'event': 'interact'})
        self.assertTrue(report['ok'], report)
        door = next(item for item in report['items'] if item.get('sourceId') == self.door)
        self.assertEqual(door['after']['data']['door_state'], 'open')
        self.assertEqual(before, (Scene.objects.count(), SceneObject.objects.count(), Receipt.objects.count()))
        send.assert_not_called()
        applied = self.ok('apply_map_changes', args)
        self.assertEqual(applied['version'], 2)
        self.assertEqual(self.ok('apply_map_changes', args), applied)
        self.assertEqual(AssistantChange.objects.filter(kind='map_edit').count(), 1)
        self.assertEqual(self.ok('undo_map_change', {'editId': applied['editId'], 'requestId': self.new_request_id()})['version'], 3)
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).document, self.saved['document'])

    def test_assets_keep_geometry_behavior_and_batch_is_atomic(self):
        args = self.edit([{'action': 'properties', 'elementId': self.lever, 'values': {'blueprint': self.behavior()}},
                          {'action': 'asset', 'elementIds': [self.lever], 'assetId': str(self.second.pk)}])
        self.ok('apply_map_changes', args)
        item = MapBuilderProject.objects.get(pk=self.pid).document['decorations'][0]
        self.assertEqual(item['assetId'], str(self.second.pk))
        for key in ('id', 'x', 'y', 'width', 'height', 'rotation'):
            self.assertEqual(item[key], self.doc['decorations'][0][key])
        self.assertEqual(item['blueprint'], self.behavior())
        broken = deepcopy(args)
        broken['expectedVersion'] = 2
        broken['operations'].append({'action': 'properties', 'elementId': self.door, 'values': {'x1': 99}})
        self.assertTrue(self.tool('preview_map_changes', {key: broken[key] for key in ('projectId', 'expectedVersion', 'operations')})['isError'])
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).version, 2)

    def test_materials_replace_solid_paint_and_enable_collision_wall_art(self):
        floor, wall = self.new_request_id(), self.new_request_id()
        document = deepcopy(self.saved['document'])
        document['floors'] = [{'id': floor, 'layerId': self.layer, 'assetId': None,
                               'x': 0, 'y': 0, 'width': 3, 'height': 3,
                               'paint': {'color': '#336633', 'opacity': .75}}]
        document['walls'] = [{'id': wall, 'layerId': self.layer, 'assetId': None,
                              'x1': 1, 'y1': 1, 'x2': 3, 'y2': 1, 'thickness': .2, 'artwork': False}]
        document = builder_services.save(self.campaign.pk, self.gm.pk, self.pid,
            {'request_id': self.new_request_id(), 'expected_version': 1, 'folder_id': None,
             'document': document})['project']['document']
        floor_asset = MapAsset.objects.create(campaign=self.campaign, name='Grass', width=32, height=32, file='grass.png')
        wall_asset = MapAsset.objects.create(campaign=self.campaign, name='Stone', width=32, height=32, file='stone.png')
        summary = self.ok('read_map_context', {'projectId': self.pid})
        indexed = {item['id']: item for item in summary['items']}
        self.assertFalse(indexed[wall]['artwork'])
        self.assertEqual(indexed[floor]['paint']['color'], '#336633')
        args = self.edit([{'action': 'asset', 'elementIds': [floor], 'assetId': str(floor_asset.pk)},
                          {'action': 'asset', 'elementIds': [wall], 'assetId': str(wall_asset.pk)}], version=2)
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).document, document)
        result = self.ok('apply_map_changes', args)
        edited = MapBuilderProject.objects.get(pk=self.pid).document
        self.assertEqual(edited['floors'][0]['paint'], {'color': None, 'opacity': .75})
        self.assertTrue(edited['walls'][0]['artwork'])
        for kind in ('floors', 'walls'):
            for key, value in document[kind][0].items():
                if key not in ('paint', 'artwork', 'assetId'):
                    self.assertEqual(edited[kind][0][key], value)
        fields = {item['id']: item['fields'] for item in result['changes']}
        self.assertIn('artwork', fields[wall])
        self.assertIn('paint', fields[floor])
        self.ok('undo_map_change', {'editId': result['editId'], 'requestId': self.new_request_id()})
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).document, document)

    def test_create_decoration_preview_retry_and_undo(self):
        key = self.new_request_id()
        operation = {'action': 'createDecoration', 'id': key, 'assetId': str(self.asset.pk),
                     'layerId': self.layer, 'name': 'New tree', 'x': 8, 'y': 8, 'width': 1, 'height': 2}
        args = self.edit([operation])
        self.assertEqual(len(MapBuilderProject.objects.get(pk=self.pid).document['decorations']), 1)
        result = self.ok('apply_map_changes', args)
        self.assertEqual(result['changes'][0]['action'], 'created')
        self.assertEqual(self.ok('apply_map_changes', args), result)
        current = self.ok('read_map_context', {'projectId': self.pid, 'elementId': key})['element']
        self.assertEqual((current['assetId'], current['name'], current['x']), (str(self.asset.pk), 'New tree', 8))
        self.assertEqual(len(MapBuilderProject.objects.get(pk=self.pid).document['decorations']), 2)
        self.ok('undo_map_change', {'editId': result['editId'], 'requestId': self.new_request_id()})
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).document, self.saved['document'])

    def test_create_decoration_rejects_invalid_bounds_ids_assets_and_layers_atomically(self):
        foreign = Campaign.objects.create(owner=self.gm, name='Other map')
        asset = MapAsset.objects.create(campaign=foreign, name='Private', width=32, height=32, file='private.png')
        document = deepcopy(self.saved['document'])
        hidden, locked = self.new_request_id(), self.new_request_id()
        document['layers'] += [{'id': hidden, 'name': 'Hidden', 'visible': False, 'locked': False},
                               {'id': locked, 'name': 'Locked', 'visible': True, 'locked': True}]
        builder_services.save(self.campaign.pk, self.gm.pk, self.pid,
            {'request_id': self.new_request_id(), 'expected_version': 1, 'folder_id': None, 'document': document})
        operation = {'action': 'createDecoration', 'id': self.new_request_id(), 'assetId': str(self.asset.pk),
                     'layerId': self.layer, 'x': 8, 'y': 8, 'width': 1, 'height': 2}
        before = MapBuilderProject.objects.get(pk=self.pid).document
        for invalid in ({'id': self.lever}, {'assetId': str(asset.pk)}, {'layerId': hidden}, {'layerId': locked},
                        {'layerId': self.new_request_id()}, {'x': 12}, {'width': -1}, {'assetId': None}):
            with self.subTest(invalid=invalid):
                result = self.tool('preview_map_changes', {'projectId': self.pid, 'expectedVersion': 2,
                    'operations': [{'action': 'properties', 'elementId': self.door, 'values': {'name': 'Must not save'}},
                                   {**operation, **invalid}]})
                self.assertTrue(result['isError'], result)
                self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).document, before)

    def test_unchanged_edit_is_not_recorded_as_a_successful_change(self):
        args = self.edit([{'action': 'asset', 'elementIds': [self.lever], 'assetId': str(self.asset.pk)}])
        result = self.tool('apply_map_changes', args)
        self.assertTrue(result['isError'], result)
        self.assertEqual(result['structuredContent']['error'], 'no_changes')
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).version, 1)
        self.assertFalse(AssistantChange.objects.exists())

    def test_conflicts_hash_reuse_and_manual_edits_are_preserved(self):
        args = self.edit()
        altered = deepcopy(args)
        altered['operations'][0]['values']['name'] = 'Different'
        self.assertTrue(self.tool('apply_map_changes', altered)['isError'])
        applied = self.ok('apply_map_changes', args)
        self.assertTrue(self.tool('apply_map_changes', altered)['isError'])
        stale = {**args, 'requestId': self.new_request_id()}
        self.assertTrue(self.tool('apply_map_changes', stale)['isError'])
        current = MapBuilderProject.objects.get(pk=self.pid)
        manual = deepcopy(current.document)
        manual['name'] = 'Manually renamed'
        builder_services.save(self.campaign.pk, self.gm.pk, self.pid,
            {'request_id': self.new_request_id(), 'expected_version': 2, 'folder_id': None, 'document': manual})
        self.assertTrue(self.tool('undo_map_change', {'editId': applied['editId'], 'requestId': self.new_request_id()})['isError'])
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).document, manual)

    def test_locked_layers_and_undo_receipts(self):
        current = MapBuilderProject.objects.get(pk=self.pid)
        document = deepcopy(current.document)
        document['layers'][0]['locked'] = True
        builder_services.save(self.campaign.pk, self.gm.pk, self.pid,
            {'request_id': self.new_request_id(), 'expected_version': 1, 'folder_id': None, 'document': document})
        args = {'projectId': self.pid, 'expectedVersion': 2, 'operations': [
            {'action': 'properties', 'elementId': self.door, 'values': {'name': 'Blocked'}}]}
        self.assertTrue(self.tool('preview_map_changes', args)['isError'])
        document['layers'][0]['locked'] = False
        builder_services.save(self.campaign.pk, self.gm.pk, self.pid,
            {'request_id': self.new_request_id(), 'expected_version': 2, 'folder_id': None, 'document': document})
        changed = self.ok('apply_map_changes', self.edit(version=3))
        args = {'editId': changed['editId'], 'requestId': self.new_request_id()}
        first = self.ok('undo_map_change', args)
        self.assertEqual(self.ok('undo_map_change', args), first)
        self.assertTrue(self.tool('undo_map_change', {**args, 'editId': self.new_request_id()})['isError'])

    @override_settings(GRAVEWRIGHT_MAP_TILER='pillow')
    def test_linked_scene_changes_only_after_explicit_mcp_update(self):
        import tempfile
        with tempfile.TemporaryDirectory(prefix='mcp-map-scene-') as directory, override_settings(MEDIA_ROOT=directory):
            generated = builder_services.generate(self.campaign.pk, self.gm.pk, self.pid,
                {'request_id': self.new_request_id(), 'expected_version': 1})
            scene = Scene.objects.get(pk=generated['scene']['id'])
            native = scene.elements.get(kind='walls', data__kind='door')
            original = deepcopy(native.data)
            bp = blueprints.default_blueprint('door')
            bp['graphs']['interact'] = self.ok('map_behavior_capabilities')['graphFormat']
            args = self.edit([{'action': 'properties', 'elementId': self.door, 'values': {'blueprint': bp}}])
            self.ok('apply_map_changes', args)
            native.refresh_from_db()
            self.assertEqual(native.data, original)
            manual = SceneObject.objects.create(scene=scene, kind='lights', data={'x': 20, 'y': 20})
            context = self.ok('read_map_context', {'projectId': self.pid})
            self.assertTrue(context['canUpdateScene'])
            payload = {'requestId': self.new_request_id(), 'projectId': self.pid, 'expectedVersion': context['version'],
                       'expectedSceneId': context['sceneId'], 'expectedSceneVersion': context['sceneVersion']}
            result = self.ok('update_map_scene', payload)
            native.refresh_from_db()
            self.assertEqual(native.data['blueprint'], bp)
            self.assertEqual(result['sceneId'], str(scene.pk))
            self.assertTrue(result['sceneUpdated'])
            self.assertEqual(result['sceneVersion'], scene.version + 1)
            self.assertEqual(self.ok('update_map_scene', payload), result)
            self.assertEqual(AssistantChange.objects.filter(kind='map_scene').count(), 1)
            self.assertFalse(next(row for row in tools.changes(self.token.pk) if row['kind'] == 'map_scene')['undoable'])
            self.assertTrue(SceneObject.objects.filter(pk=manual.pk).exists())
            self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).version, 2)
            self.assertTrue(self.tool('update_map_scene', {**payload, 'requestId': self.new_request_id()})['isError'])
            self.assertTrue(self.tool('update_map_scene', {**payload, 'expectedVersion': 1})['isError'])

    @override_settings(GRAVEWRIGHT_MAP_TILER='pillow')
    def test_scene_publication_rejects_manual_geometry_conflicts_and_stale_project(self):
        import tempfile
        with tempfile.TemporaryDirectory(prefix='mcp-publish-') as directory, override_settings(MEDIA_ROOT=directory):
            result = builder_services.generate(self.campaign.pk, self.gm.pk, self.pid,
                {'request_id': self.new_request_id(), 'expected_version': 1})
            scene = Scene.objects.get(pk=result['scene']['id'])
            payload = {'requestId': self.new_request_id(), 'projectId': self.pid, 'expectedVersion': 1,
                       'expectedSceneId': str(scene.pk), 'expectedSceneVersion': scene.version}
            self.ok('apply_map_changes', self.edit())
            for overrides in ({}, {'expectedVersion': 2, 'expectedSceneId': self.new_request_id()}):
                self.assertTrue(self.tool('update_map_scene', {**payload, **overrides})['isError'])
            native = scene.elements.get(kind='walls', data__kind='door')
            native.data['x1'] += 1
            native.save()
            self.assertTrue(self.tool('update_map_scene', {**payload, 'expectedVersion': 2})['isError'])
            original = deepcopy(native.data)
            native.refresh_from_db(); scene.refresh_from_db()
            self.assertEqual(native.data, original)
            self.assertEqual(scene.version, payload['expectedSceneVersion'])
            self.assertFalse(AssistantChange.objects.filter(kind='map_scene').exists())

    def test_scene_publication_requires_a_linked_scene_and_campaign_gm(self):
        payload = {'requestId': self.new_request_id(), 'projectId': self.pid, 'expectedVersion': 1,
                   'expectedSceneId': self.new_request_id(), 'expectedSceneVersion': 1}
        self.assertTrue(self.tool('update_map_scene', payload)['isError'])
        self.assertFalse(Scene.objects.exists())
        success, result = tools.call(self.campaign.pk, self.player.pk, 'update_map_scene', payload)
        self.assertFalse(success)
        self.assertEqual(result['error'], 'permission_denied')
        foreign = Campaign.objects.create(owner=self.gm, name='Other publishing campaign')
        Membership.objects.create(campaign=foreign, user=self.gm, role='gm')
        success, result = tools.call(foreign.pk, self.gm.pk, 'update_map_scene', payload)
        self.assertFalse(success)

    def test_foreign_projects_assets_targets_and_players_are_rejected(self):
        foreign = Campaign.objects.create(owner=self.gm, name='Other')
        asset = MapAsset.objects.create(campaign=foreign, name='Private', width=32, height=32, file='private.png')
        invalid = [{'action': 'asset', 'elementIds': [self.lever], 'assetId': str(asset.pk)}]
        self.assertTrue(self.tool('preview_map_changes', {'projectId': self.pid, 'expectedVersion': 1, 'operations': invalid})['isError'])
        bp = self.behavior()
        bp['graphs']['interact']['nodes'][1]['targetId'] = str(uuid.uuid4())
        self.assertTrue(self.tool('preview_map_changes', {'projectId': self.pid, 'expectedVersion': 1,
                        'operations': [{'action': 'properties', 'elementId': self.lever, 'values': {'blueprint': bp}}]})['isError'])
        success, value = tools.call(self.campaign.pk, self.player.pk, 'read_map_context', {'projectId': self.pid})
        self.assertFalse(success)
        self.assertEqual(value['error'], 'permission_denied')
        Membership.objects.create(campaign=foreign, user=self.gm, role='gm')
        success, value = tools.call(foreign.pk, self.gm.pk, 'read_map_context', {'projectId': self.pid})
        self.assertFalse(success)

    def test_chat_context_rejects_stale_selection_and_undoes_multiple_edits(self):
        context = chat.map_context(self.campaign.pk, self.gm.pk,
            {'projectId': self.pid, 'expectedVersion': 1, 'elementIds': [self.lever]})
        self.assertEqual(context['selectedElementIds'], [self.lever])
        self.ok('apply_map_changes', self.edit())
        self.ok('apply_map_changes', self.edit([{'action': 'properties', 'elementId': self.lever,
                                              'values': {'name': 'Changed twice'}}], version=2))
        with self.assertRaises(MapError):
            chat.map_context(self.campaign.pk, self.gm.pk, {'projectId': self.pid, 'expectedVersion': 1, 'elementIds': [self.lever]})
        done, skipped = tools.undo(self.campaign.pk, self.gm.pk, self.token.pk)
        self.assertEqual(len(done), 2)
        self.assertEqual(skipped, [])
        self.assertEqual(MapBuilderProject.objects.get(pk=self.pid).document, self.saved['document'])
