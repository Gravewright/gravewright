"""Every existing map source can produce a floor without replacing its base."""
import json
import uuid
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from gravewright.maps import services, empty_maps, universal_vtt
from gravewright.maps.models import Scene, SceneObject
from . import test_builder_projects as builder_fixtures
from . import test_universal_vtt as uvtt_fixtures


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
                   GRAVEWRIGHT_MAP_TILER='pillow', ALLOWED_HOSTS=['testserver'])
class FloorCreationTests(TestCase):
    asset = builder_fixtures.BuilderProjectTests.asset
    post = builder_fixtures.BuilderProjectTests.post
    save = builder_fixtures.BuilderProjectTests.save
    generate = builder_fixtures.BuilderProjectTests.generate
    files = builder_fixtures.BuilderProjectTests.files

    def setUp(self):
        builder_fixtures.BuilderProjectTests.setUp(self)
        self.building = Scene.objects.create(campaign=self.campaign, name='Existing base',
            width=513, height=257, settings=services.settings({'measureUnit': 'm', 'measureValue': 2}))
        self.anchor = SceneObject.objects.create(scene=self.building, kind='walls',
            data={'x1': 1, 'y1': 1, 'x2': 2, 'y2': 2})
        self.placement = {'parentId': str(self.building.pk), 'expectedParentVersion': 1,
                          'floor': {'bottom': 3, 'top': 6, 'offsetX': 0, 'offsetY': 0}}

    def assert_floor(self, value):
        scene = Scene.objects.get(pk=value['id'])
        self.assertEqual(scene.parent_id, self.building.pk)
        self.assertEqual(scene.floor, self.placement['floor'])
        self.building.refresh_from_db(); self.anchor.refresh_from_db()
        self.assertEqual((self.building.width, self.building.height), (513, 257))
        self.assertEqual(self.anchor.scene_id, self.building.pk)
        return scene

    def test_empty_map_is_attached_atomically_and_retry_does_not_create_another_floor(self):
        payload = {'name': 'Blank floor', 'width': 128, 'height': 96, 'color': '#123456',
                   'gridVisible': True, 'activate': False, 'requestId': str(uuid.uuid4()), 'layer': self.placement}
        result = empty_maps.create(self.campaign.pk, self.gm.pk, payload)
        self.assert_floor(result)
        self.assertEqual(empty_maps.create(self.campaign.pk, self.gm.pk, payload), result)
        self.assertEqual(Scene.objects.count(), 2)

    def test_upload_uses_its_own_raster_and_existing_scene_settings(self):
        output = BytesIO(); Image.new('RGB', (91, 73), '#fedcba').save(output, 'PNG')
        response = self.client.post(f'/api/containers/{self.campaign.pk}/scene-upload', {
            'name': 'Uploaded floor', 'map': SimpleUploadedFile('floor.png', output.getvalue(), content_type='image/png'),
            'settings': json.dumps({'gridSize': 35, 'measureUnit': 'm', 'measureValue': 2}),
            'layer': json.dumps(self.placement), 'activate': 'false'})
        self.assertEqual(response.status_code, 201, response.content)
        scene = self.assert_floor(response.json())
        self.assertEqual((scene.width, scene.height, scene.settings['gridSize']), (91, 73, 35))

    def test_uvtt_preserves_portals_and_lights_on_the_new_floor(self):
        raw = json.dumps(uvtt_fixtures.UniversalVttTests.document(self)).encode()
        request_id = str(uuid.uuid4())
        result = universal_vtt.import_map(self.campaign.pk, self.gm.pk, raw,
            name='Imported floor', request_id=request_id, layer=self.placement)
        scene = self.assert_floor(result['scene'])
        self.assertTrue(scene.elements.filter(kind='lights').exists())
        self.assertTrue(scene.elements.filter(kind='walls', data__kind='door').exists())
        self.assertEqual(universal_vtt.import_map(self.campaign.pk, self.gm.pk, raw,
            name='Imported floor', request_id=request_id, layer=self.placement), result)
        self.assertEqual(Scene.objects.count(), 2)
        with self.assertRaises(services.MapError) as error:
            universal_vtt.import_map(self.campaign.pk, self.gm.pk, raw,
                name='Imported floor', request_id=request_id,
                layer={**self.placement, 'floor': {**self.placement['floor'], 'offsetX': 9}})
        self.assertEqual(error.exception.code, 'conflict')

    def test_builder_generates_and_updates_the_floor_map_without_touching_the_base(self):
        saved = self.save(layer=self.placement)
        self.assertEqual(saved.status_code, 200, saved.content)
        generated = self.generate()
        self.assertEqual(generated.status_code, 200, generated.content)
        scene = self.assert_floor(generated.json()['scene'])
        self.assertEqual(scene.settings['measureUnit'], 'm')
        updated = self.post(self.url + '/update', {'request_id': str(uuid.uuid4()), 'expected_version': 1,
                                                  'expected_scene_version': scene.version})
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assert_floor(updated.json()['scene'])

    def test_conflicting_creation_does_not_leave_an_unlinked_map_or_files(self):
        before = self.files()
        self.placement['expectedParentVersion'] = 99
        with self.assertRaises(services.MapError):
            empty_maps.create(self.campaign.pk, self.gm.pk, {'name': 'Stale floor', 'width': 128, 'height': 128,
                'gridVisible': True, 'color': '#123456', 'requestId': str(uuid.uuid4()), 'layer': self.placement})
        self.assertEqual(Scene.objects.count(), 1)
        self.assertEqual(self.files(), before)
