"""Scene layers give players what their board draws, never the GM's authoring data."""

import json
import uuid

from django.test import TestCase, override_settings

from gravewright.maps import objects, services
from gravewright.maps.extra_objects import effect
from gravewright.maps.models import MapAsset, SceneObject
from gravewright.maps.services import member
from gravewright.realtime.tests.recipients import Recipient
from gravewright.table import resource_links
from gravewright.table.tests import test_modules as fixtures


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class LayerPrivacyTests(TestCase):
    setUp0 = fixtures.TableModuleTests.setUp

    def setUp(self):
        self.setUp0()
        self.scene.visibility = 'players'
        self.scene.save(update_fields=['visibility'])
        asset = MapAsset.objects.create(campaign=self.campaign, name='asset', file='asset.png', width=70, height=70)
        image = {'asset_id': str(asset.pk), 'scene_id': str(self.scene.pk), 'src': f'/game/map-assets/{asset.pk}',
                 'natural_width': 70, 'natural_height': 70, 'x': 70, 'y': 70, 'rotation': 0, 'scale': 1,
                 'z_index': 0, 'layer': 'map'}
        self.objects = {kind: SceneObject.objects.create(scene=self.scene, kind=kind, data={
            **data, 'name': f'SECRET_{kind}', 'futureField': 'SECRET_FIELD'}) for kind, data in {
                'walls': objects.wall({'x1': 0, 'y1': 0, 'x2': 70, 'y2': 0, 'kind': 'door', 'asset_id': str(asset.pk)}),
                'lights': objects.light({'x': 10, 'y': 10}),
                'particles': effect('particles', {'x': 10, 'y': 10}),
                'shaders': effect('shaders', {'x': 10, 'y': 10, 'source': 'void mainImage(){}'}),
                'images': {**image, 'presenceRadius': 3, 'automationVariables': {'SECRET_VARIABLE': 1},
                           'lever': {'state': 'off', 'baseAssetId': 'SECRET_ASSET'}},
            }.items()}

    def test_names_and_unlisted_fields_never_reach_players(self):
        player, gm = (Recipient(self.campaign, user, self.scene) for user in (self.player, self.gm))
        rows, source = player.layers(), gm.layers()
        self.assertNotIn('SECRET', player.traffic())
        for kind, row in self.objects.items():
            with self.subTest(kind=kind):
                shown, private = rows[kind][0], source[kind][0]
                self.assertEqual(shown['id'], str(row.pk))
                self.assertEqual(private['name'], f'SECRET_{kind}')
                self.assertEqual(private['futureField'], 'SECRET_FIELD')
                self.assertEqual({key: value for key, value in shown.items() if key != 'lever'},
                                 {key: private[key] for key in shown if key != 'lever'})
        self.assertEqual(rows['images'][0]['lever'], {'state': 'off'})
        self.assertEqual((rows['walls'][0]['asset_id'], rows['walls'][0]['thickness']),
                         (source['walls'][0]['asset_id'], 14))

    def test_every_valid_drawing_field_stays_available(self):
        """The list may omit authoring data only, so a board never loses geometry or art."""
        private = {'name', 'futureField', 'presenceRadius', 'automationVariables', 'lever'}
        rows = Recipient(self.campaign, self.player, self.scene).layers()
        for kind, row in self.objects.items():
            with self.subTest(kind=kind):
                self.assertEqual(set(row.data) - private - set(rows[kind][0]), set())

    def test_renaming_sends_no_name_in_updates_reconnection_or_http(self):
        player = Recipient(self.campaign, self.player, self.scene)
        player.layers()
        for row in self.objects.values():
            row.data['name'] = 'SECRET_RENAMED'
            row.version += 1
            row.save()
        player.layers()
        player.connect()
        player.layers()
        self.assertEqual(len(player.frames), 3)
        self.assertNotIn('SECRET', player.traffic())
        state = services.layer_state(self.campaign.pk, self.player.pk, str(self.scene.pk))
        self.assertNotIn('SECRET', json.dumps(state, default=str))
        self.client.force_login(self.player)
        response = self.client.post(f'/api/tables/{self.campaign.pk}/api', {
            'domain': 'maps', 'method': 'layers', 'payload': {'mapId': str(self.scene.pk)}}, content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn(str(self.objects['walls'].pk), response.content.decode())
        self.assertNotIn('SECRET', response.content.decode())

    def test_operating_a_door_does_not_return_its_name(self):
        def operate(user, state):
            return services.command(self.campaign.pk, user.pk, 'objects', {
                'mapId': str(self.scene.pk), 'area': 'walls', 'action': 'door',
                'data': {'wall_id': str(self.objects['walls'].pk), 'door_state': state}}, uuid.uuid4())

        result = operate(self.player, 'open')
        self.assertEqual(result['wall']['door_state'], 'open')
        self.assertNotIn('SECRET', json.dumps(result))
        self.assertEqual(operate(self.gm, 'closed')['wall']['name'], 'SECRET_walls')

    def test_resource_links_use_generic_labels_for_players(self):
        for kind, row in self.objects.items():
            with self.subTest(kind=kind):
                reference = {'kind': 'scene-object', 'id': str(row.pk)}
                shown = resource_links.resolve(member(self.campaign.pk, self.player.pk), reference)
                self.assertIsNotNone(shown)
                self.assertNotIn('SECRET', json.dumps(shown))
                private = resource_links.resolve(member(self.campaign.pk, self.gm.pk), reference)
                self.assertEqual(private['label'], f'SECRET_{kind}')
        def found(user):
            return json.dumps(resource_links.catalog(member(self.campaign.pk, user.pk), query='SECRET_', kinds=['scene-object']))

        self.assertNotIn(str(self.objects['lights'].pk), found(self.player))
        self.assertIn(str(self.objects['lights'].pk), found(self.gm))

    def test_switched_off_effects_arrive_when_enabled_and_leave_when_disabled(self):
        kinds = ('lights', 'particles', 'shaders')

        def switch(enabled):
            for kind in kinds:
                row = self.objects[kind]
                row.data['enabled'] = enabled
                row.version += 1
                row.save()

        def shown(state):
            return [[row['id'] for row in state[kind]] for kind in kinds]

        present = [[str(self.objects[kind].pk)] for kind in kinds]
        switch(False)
        player = Recipient(self.campaign, self.player, self.scene)
        self.assertEqual(shown(player.layers()), [[], [], []])
        for (identifier,) in present:
            self.assertNotIn(identifier, player.traffic())
        for kind in kinds:
            self.assertIsNone(resource_links.resolve(member(self.campaign.pk, self.player.pk),
                                                     {'kind': 'scene-object', 'id': str(self.objects[kind].pk)}))
        self.assertEqual(shown(Recipient(self.campaign, self.gm, self.scene).layers()), present)
        switch(True)
        self.assertEqual(shown(player.layers()), present)
        switch(False)
        self.assertEqual(shown(player.layers()), [[], [], []])
        self.assertEqual(set(player.frames[-1]['removes']), set(kinds))
        player.connect()
        player.frames.clear()
        self.assertEqual(shown(player.layers()), [[], [], []])
        for (identifier,) in present:
            self.assertNotIn(identifier, player.traffic())
        state = services.layer_state(self.campaign.pk, self.player.pk, str(self.scene.pk))
        self.assertEqual(shown(state), [[], [], []])

    def test_shared_zones_omit_their_classification(self):
        def command(action, **data):
            return services.command(self.campaign.pk, self.gm.pk, 'objects', {
                'mapId': str(self.scene.pk), 'area': 'zones', 'action': action, 'data': data}, uuid.uuid4())

        geometry = {'shape': 'rect', 'x': 10, 'y': 10, 'width': 50, 'height': 50}
        command('create', geometry=geometry, type='SECRET_TYPE', tags=['SECRET_TAG'], audience={'kind': 'campaign'})
        player, gm = (Recipient(self.campaign, user, self.scene) for user in (self.player, self.gm))
        shown, private = player.layers()['zones'][0], gm.layers()['zones'][0]
        self.assertEqual((private['type'], private['tags']), ('SECRET_TYPE', ['SECRET_TAG']))
        self.assertEqual(shown, {key: value for key, value in private.items() if key not in ('type', 'tags')})
        zone = SceneObject.objects.get(pk=shown['id'])
        zone.data['tags'] = ['SECRET_OTHER']
        zone.version += 1
        zone.save()
        player.layers()
        player.connect()
        self.assertEqual(len(player.layers()['zones']), 1)
        self.assertNotIn('SECRET', player.traffic())
        state = services.layer_state(self.campaign.pk, self.player.pk, str(self.scene.pk))
        self.assertNotIn('SECRET', json.dumps(state, default=str))
