import tempfile
import uuid
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import RequestFactory, TestCase, override_settings
from PIL import Image

from gravewright.accounts.models import User
from gravewright.actors.models import Actor
from gravewright.campaigns.models import Campaign, Membership
from gravewright.cards.models import Card, Deck
from gravewright.maps import services, tiling
from gravewright.maps.models import (Broadcast, Exploration, MapAsset, Receipt, Scene, SceneAssignment,
                                    SceneLevel, SceneLevelSelection, SceneNavigation, SceneObject,
                                    SceneState, Tile)
from gravewright.table.models import DocumentAccess
from gravewright.tokens.models import Token


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'], ALLOWED_HOSTS=['testserver'])
class LegacyFloorConversionTests(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        override = override_settings(MEDIA_ROOT=self.media.name)
        override.enable()
        self.addCleanup(override.disable)
        self.gm = User.objects.create_user('floor-convert-gm@example.test', 'password-123')
        self.player = User.objects.create_user('floor-convert-player@example.test', 'password-123')
        self.campaign = Campaign.objects.create(owner=self.gm, name='Conversion')
        self.owner = Membership.objects.create(campaign=self.campaign, user=self.gm, role='gm')
        self.member = Membership.objects.create(campaign=self.campaign, user=self.player, role='player')
        self.scene = Scene.objects.create(campaign=self.campaign, name='Keep', width=513, height=257,
                                          settings={'gridSize': 80, 'gridOffsetX': 4, 'automationVariables': {'door': 2}})
        Broadcast.objects.create(campaign=self.campaign, scene=self.scene)
        self.floor = SceneLevel.objects.create(scene=self.scene, name='Upper', bottom=3, top=6,
                                               visibility='players', lighting={'mode': 'dynamic'},
                                               fog={'enabled': True}, drawings={'version': 4, 'rows': []},
                                               cells={'square': {'explored': [[1, 2, 3]]}}, moving=False, sight=3,
                                               version=5)
        self.secret = SceneLevel.objects.create(scene=self.scene, name='Secret', bottom=6, top=9)
        self.base = SceneObject.objects.create(scene=self.scene, kind='walls', data={'name': 'Base wall'})
        self.wall = SceneObject.objects.create(scene=self.scene, level=self.floor, kind='walls',
                                               data={'name': 'Upper wall', 'x1': 10, 'y1': 15})
        actor = Actor.objects.create(campaign=self.campaign, name='Hero', data={})
        self.token = Token.objects.create(scene=self.scene, level=self.floor, actor=actor,
                                          grid_x=4, grid_y=7, elevation=3, snapshot={'name': 'Snapshot'})
        deck = Deck.objects.create(campaign=self.campaign, name='Cards')
        self.card = Card.objects.create(deck=deck, scene=self.scene, level=self.floor,
                                        zone='scene', name='Card', x=12, y=20)
        self.payload = {'mapId': str(self.scene.pk), 'expectedVersion': self.scene.version}

    def convert(self, *, user=None, request_id=None, **changes):
        return services.command(self.campaign.pk, (user or self.gm).pk, 'convert-levels',
                                {**self.payload, **changes}, request_id or uuid.uuid4())

    def test_preserves_content_environment_permissions_and_selection_as_child_maps(self):
        for member in (self.owner, self.member):
            SceneLevelSelection.objects.create(scene=self.scene, level=self.floor, membership=member)
        grants = {'default': 'none', str(self.player.pk): 'read'}
        DocumentAccess.objects.create(campaign=self.campaign, kind='scenes', resource_id=str(self.scene.pk), grants=grants)
        result = self.convert()
        self.assertEqual(len(result['convertedLevels']), 2)
        children = {row.name: row for row in Scene.objects.filter(parent=self.scene)}
        upper = children['Upper']
        self.assertEqual(upper.floor, {'bottom': 3, 'top': 6, 'offsetX': 0, 'offsetY': 0})
        self.assertEqual(upper.settings, self.scene.settings)
        self.assertEqual((upper.width, upper.height, upper.visibility), (513, 257, 'players'))
        self.assertEqual(children['Secret'].visibility, 'gm')
        environment = SceneState.objects.get(scene=upper)
        self.assertEqual((environment.lighting, environment.fog, environment.drawings, environment.version),
                         (self.floor.lighting, self.floor.fog, self.floor.drawings, self.floor.version))
        exploration = Exploration.objects.get(scene=upper)
        self.assertEqual((exploration.cells, exploration.moving, exploration.sight), (self.floor.cells, False, 3))
        for resource in (self.wall, self.token, self.card):
            resource.refresh_from_db()
            self.assertEqual(resource.scene_id, upper.pk)
            self.assertIsNone(resource.level_id)
            self.assertEqual(resource.version, 2)
        self.assertEqual(self.wall.data, {'name': 'Upper wall', 'x1': 10, 'y1': 15})
        self.assertEqual((self.token.grid_x, self.token.grid_y, self.token.elevation), (4, 7, 3))
        self.assertEqual(self.token.snapshot, {'name': 'Snapshot'})
        self.assertEqual((self.card.x, self.card.y, self.card.zone), (12, 20, 'scene'))
        self.base.refresh_from_db()
        self.assertEqual((self.base.scene_id, self.base.version), (self.scene.pk, 1))
        self.assertEqual(DocumentAccess.objects.get(resource_id=str(upper.pk)).grants, grants)
        self.assertEqual(SceneNavigation.objects.get(membership=self.owner).scene_id, upper.pk)
        self.assertEqual(SceneAssignment.objects.get(membership=self.member).scene_id, upper.pk)
        self.assertEqual(Broadcast.objects.get(campaign=self.campaign).scene_id, self.scene.pk)
        self.assertFalse(SceneLevel.objects.filter(scene=self.scene).exists())
        self.assertFalse(SceneLevelSelection.objects.filter(scene=self.scene).exists())
        self.assertEqual(upper.tiles.count(), tiling.tile_count(513, 257))
        for tile in upper.tiles.all():
            with tile.file.open('rb') as stream, Image.open(stream) as image:
                self.assertEqual(image.convert('RGBA').getchannel('A').getextrema(), (0, 0))

    def test_retry_does_not_duplicate_and_request_identity_is_checked(self):
        rid = uuid.uuid4()
        first = self.convert(request_id=rid)
        files = sorted(Path(self.media.name).rglob('*.webp'))
        self.assertEqual(self.convert(request_id=rid), first)
        self.assertEqual(Scene.objects.filter(parent=self.scene).count(), 2)
        self.assertEqual(sorted(Path(self.media.name).rglob('*.webp')), files)
        with self.assertRaises(services.MapError):
            self.convert(request_id=rid, expectedVersion=self.scene.version + 1)

    def test_stale_denied_and_foreign_requests_do_not_modify_data(self):
        other = Campaign.objects.create(owner=self.gm, name='Foreign')
        foreign = Scene.objects.create(campaign=other, name='Foreign', width=20, height=20)
        for kwargs in ({'expectedVersion': 99}, {'expectedVersion': True},
                       {'user': self.player}, {'mapId': str(foreign.pk)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(services.MapError):
                self.convert(**kwargs)
        self.assertEqual(SceneLevel.objects.filter(scene=self.scene).count(), 2)
        self.assertFalse(Scene.objects.filter(parent=self.scene).exists())
        self.assertFalse(list(Path(self.media.name).rglob('*.webp')))

    def test_old_selection_does_not_move_members_from_another_scene_or_expose_private_floor(self):
        other = Scene.objects.create(campaign=self.campaign, name='Elsewhere', width=20, height=20)
        SceneNavigation.objects.create(membership=self.owner, scene=other)
        SceneAssignment.objects.create(membership=self.member, scene=other)
        SceneLevelSelection.objects.create(scene=self.scene, level=self.floor, membership=self.owner)
        SceneLevelSelection.objects.create(scene=self.scene, level=self.secret, membership=self.member)
        self.convert()
        self.assertEqual(SceneNavigation.objects.get(membership=self.owner).scene_id, other.pk)
        self.assertEqual(SceneAssignment.objects.get(membership=self.member).scene_id, other.pk)

    def test_conversion_keeps_floors_of_a_private_scene_private(self):
        from gravewright.maps.audience import open_maps
        root = Scene.objects.create(campaign=self.campaign, name='Public root', width=20, height=20,
                                    settings={'playerNavigation': True})
        self.scene.parent = root
        self.scene.visibility = 'gm'
        self.scene.settings['playerNavigation'] = True
        self.scene.save()
        SceneAssignment.objects.create(membership=self.member, scene=root)
        self.convert()
        children = Scene.objects.filter(parent=self.scene)
        self.assertTrue(children.exists())
        self.assertFalse(children.exclude(visibility='gm').exists())
        self.assertEqual([row.pk for row in open_maps(self.member)], [root.pk])

    def test_storage_failure_rolls_back_all_objects_and_removes_partial_files(self):
        save = default_storage.save
        calls = 0

        def failing_save(path, content):
            nonlocal calls
            saved = save(path, content)
            calls += 1
            if calls == 2:
                raise OSError('Storage failed after writing')
            return saved

        with patch('gravewright.maps.legacy_floors.default_storage.save', side_effect=failing_save):
            with self.assertRaises(OSError):
                self.convert()
        self.assert_rolled_back()

    def test_receipt_failure_after_conversion_rolls_back_data_and_files(self):
        with patch('gravewright.maps.services.Receipt.objects.create', side_effect=RuntimeError('Receipt failed')):
            with self.assertRaises(RuntimeError):
                self.convert()
        self.assert_rolled_back()

    def artwork(self):
        with BytesIO() as output, Image.new('RGBA', (2, 2), '#876b42') as image:
            image.save(output, 'PNG')
            picture = output.getvalue()
        assets = [MapAsset.objects.create(campaign=self.campaign, generated_for=self.scene,
                                          name=name, width=2, height=2,
                                          file=ContentFile(picture, name='synthetic.png'))
                  for name in ('Artwork', 'Mask')]
        artwork, mask = assets
        data = {'asset_id': str(artwork.pk), 'scene_id': str(self.scene.pk), 'src': f'/game/map-assets/{artwork.pk}',
                'natural_width': 2, 'natural_height': 2, 'x': 1, 'y': 1, 'scale': 1, 'rotation': 0,
                'layer': 'map', 'z_index': -9000,
                'surfacePlane': {'group': str(uuid.uuid4()), 'order': 0, 'operation': 'paint'},
                'surface': {'kind': 'floor', 'cellSize': 80, 'left': 0, 'top': 0, 'rotation': 0,
                            'maskId': str(mask.pk)}}
        upper = SceneObject.objects.create(scene=self.scene, level=self.floor, kind='images', data=data)
        base_data = deepcopy(data)
        base_data.pop('surface')
        base = SceneObject.objects.create(scene=self.scene, kind='images', data=base_data)
        return artwork, mask, upper, base

    def test_generated_artwork_is_readable_and_survives_deleting_the_original_map(self):
        from gravewright.maps.surface_validation import validate_campaign_surfaces
        artwork, mask, upper, base = self.artwork()
        self.floor.fog, self.floor.lighting = {}, {'mode': 'none'}
        self.floor.save(update_fields=['fog', 'lighting'])
        SceneLevelSelection.objects.create(scene=self.scene, level=self.floor, membership=self.member)
        self.convert(sceneId=str(self.scene.pk))
        upper.refresh_from_db(); base.refresh_from_db(); mask.refresh_from_db(); artwork.refresh_from_db()
        child = upper.scene
        self.assertEqual(upper.data['scene_id'], str(child.pk))
        copied = MapAsset.objects.get(pk=upper.data['asset_id'])
        self.assertNotEqual(copied.pk, artwork.pk)
        self.assertNotEqual(copied.file.name, artwork.file.name)
        self.assertEqual((copied.generated_for_id, mask.generated_for_id), (child.pk, child.pk))
        self.assertEqual(upper.data['surface']['maskId'], str(mask.pk))
        self.assertEqual((base.data['asset_id'], artwork.generated_for_id), (str(artwork.pk), self.scene.pk))
        validate_campaign_surfaces(self.campaign)
        from gravewright.maps.assets import file as asset_file
        request = RequestFactory().get(f'/game/map-assets/{copied.pk}')
        request.user = self.player
        response = asset_file(request, copied.pk)
        self.assertEqual(response.status_code, 200)
        response.file_to_stream.close()
        with self.captureOnCommitCallbacks(execute=True):
            self.scene.delete()
        self.assertTrue(MapAsset.objects.filter(pk=copied.pk, generated_for=child).exists())
        self.assertTrue(MapAsset.objects.filter(pk=mask.pk, generated_for=child).exists())
        self.assertTrue(copied.file.storage.exists(copied.file.name))
        self.assertTrue(mask.file.storage.exists(mask.file.name))
        self.assertFalse(artwork.file.storage.exists(artwork.file.name))

    def test_generated_artwork_copies_and_ownership_roll_back_with_late_failure(self):
        artwork, mask, upper, base = self.artwork()
        data = deepcopy(upper.data)
        files = sorted(path for path in Path(self.media.name).rglob('*') if path.is_file())
        with patch('gravewright.maps.services.Receipt.objects.create', side_effect=RuntimeError('Receipt failed')):
            with self.assertRaises(RuntimeError):
                self.convert()
        self.assert_rolled_back()
        upper.refresh_from_db(); mask.refresh_from_db()
        self.assertEqual(upper.data, data)
        self.assertEqual(mask.generated_for_id, self.scene.pk)
        self.assertEqual(MapAsset.objects.count(), 2)
        self.assertEqual(sorted(path for path in Path(self.media.name).rglob('*') if path.is_file()), files)

    def assert_rolled_back(self):
        self.assertEqual(SceneLevel.objects.filter(scene=self.scene).count(), 2)
        self.assertFalse(Scene.objects.filter(parent=self.scene).exists())
        for resource in (self.wall, self.token, self.card):
            resource.refresh_from_db()
            self.assertEqual((resource.scene_id, resource.level_id, resource.version), (self.scene.pk, self.floor.pk, 1))
        self.assertFalse(Receipt.objects.exists())
        self.assertFalse(Tile.objects.exists())
        self.assertFalse(list(Path(self.media.name).rglob('*.webp')))
