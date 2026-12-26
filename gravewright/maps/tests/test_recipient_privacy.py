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

    def zone(self, action, **data):
        return services.command(self.campaign.pk, self.gm.pk, 'objects', {
            'mapId': str(self.scene.pk), 'area': 'zones', 'action': action, 'data': data}, uuid.uuid4())

    def test_shared_zones_omit_their_classification(self):
        geometry = {'shape': 'rect', 'x': 10, 'y': 10, 'width': 50, 'height': 50}
        self.zone('create', geometry=geometry, type='SECRET_TYPE', tags=['SECRET_TAG'], audience={'kind': 'campaign'})
        player, gm = (Recipient(self.campaign, user, self.scene) for user in (self.player, self.gm))
        shown, private = player.layers()['zones'][0], gm.layers()['zones'][0]
        self.assertEqual((private['type'], private['tags']), ('SECRET_TYPE', ['SECRET_TAG']))
        self.assertEqual(shown, {key: private[key] for key in (
            'id', 'version', 'geometry', 'vertical', 'enabled', 'sceneId')})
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

    def test_zone_audience_and_origin_stay_with_the_gm(self):
        data = {'geometry': {'shape': 'circle', 'x': 50, 'y': 50, 'radius': 10},
                'audience': {'kind': 'users', 'ids': [str(self.player.pk), str(self.gm.pk)]}}
        zone = self.zone('create', **data)['id']
        row = SceneObject.objects.get(pk=zone)
        row.data['packageProvenance'] = {'packageId': 'SECRET_PACKAGE', 'providerId': None}
        row.save()
        player, gm = (Recipient(self.campaign, user, self.scene) for user in (self.player, self.gm))
        private = gm.layers()['zones'][0]
        self.assertEqual(private['audience'], data['audience'])
        self.assertEqual(private['packageProvenance']['packageId'], 'SECRET_PACKAGE')
        self.assertEqual(len(player.layers()['zones']), 1)
        self.assertNotIn('SECRET', player.traffic())
        self.assertNotIn(str(self.gm.pk), json.dumps(player.layers()['zones']))

    def test_zones_reach_players_only_while_enabled(self):
        zone = self.zone('create', geometry={'shape': 'circle', 'x': 54321, 'y': 50, 'radius': 10}, enabled=False)
        player, gm = (Recipient(self.campaign, user, self.scene) for user in (self.player, self.gm))
        self.assertEqual(player.layers()['zones'], [])
        self.assertFalse(gm.layers()['zones'][0]['enabled'])
        player.connect()
        self.assertEqual(player.layers()['zones'], [])
        self.assertNotIn('54321', player.traffic())
        self.assertEqual(services.layer_state(self.campaign.pk, self.player.pk, str(self.scene.pk))['zones'], [])
        self.zone('update', zone_id=zone['id'], expected_version=1, patch={'enabled': True})
        self.assertEqual([row['id'] for row in player.layers()['zones']], [zone['id']])
        self.zone('update', zone_id=zone['id'], expected_version=2, patch={'enabled': False})
        self.assertEqual(player.layers()['zones'], [])
        self.assertEqual(len(gm.layers()['zones']), 1)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ConcealedBarrierTests(TestCase):
    """A secret barrier equals a common wall field by field; an invisible one is absent."""

    PLACEMENT = {'id', 'version', 'x1', 'y1', 'x2', 'y2'}
    OPEN_AIR = {'vision': 'pass', 'light': 'pass', 'sound': 'pass'}

    def setUp(self):
        fixtures.TableModuleTests.setUp(self)
        self.scene.visibility = 'players'
        self.scene.save(update_fields=['visibility'])
        self.asset = MapAsset.objects.create(campaign=self.campaign, name='asset', file='asset.png', width=70, height=70)

    def wall(self, x=300, **values):
        return SceneObject.objects.create(scene=self.scene, kind='walls', data=objects.wall(
            {'x1': x, 'y1': 0, 'x2': x, 'y2': 1000, **values}, campaign_id=self.campaign.pk, scene_id=self.scene.pk))

    def door(self, user, row, state='open'):
        return services.command(self.campaign.pk, user.pk, 'objects', {
            'mapId': str(self.scene.pk), 'area': 'walls', 'action': 'door',
            'data': {'wall_id': str(row.pk), 'door_state': state}}, uuid.uuid4())

    def secrets(self):
        """Every setting a GM can combine on a secret barrier."""
        from gravewright.maps.tests.test_blueprint_references import node
        from gravewright.maps.tests.test_blueprint_world import audience, chain
        passage = {'movement': 'pass', 'vision': 'block', 'light': 'block', 'sound': 'pass'}
        door = {'kind': 'door', 'presentation': 'secret', 'name': 'SECRET', 'asset_id': str(self.asset.pk),
                'thickness': 30, 'rotationAnchor': 'start'}
        return [{'presentation': 'secret'}, {'presentation': 'secret', 'behavior': passage},
                {'presentation': 'secret', 'behavior': self.OPEN_AIR}, door,
                *({**door, 'door_state': state} for state in ('open', 'closed', 'locked')),
                {**door, 'behavior': passage, 'interactionEnabled': False},
                {**door, 'interactionEnabled': True, 'blueprint': chain(node(
                    'show', 'showMessage', text='SECRET', audience=audience('players')), kind='door', event='interact')}]

    def test_secret_barrier_matches_a_common_wall_field_by_field(self):
        common = self.wall()
        for index, values in enumerate(self.secrets()):
            with self.subTest(index=index):
                secret = self.wall(500, **values)
                player = Recipient(self.campaign, self.player, self.scene)
                for state in (player.layers(), services.layer_state(self.campaign.pk, self.player.pk, str(self.scene.pk))):
                    rows = {row['id']: row for row in state['walls']}
                    shown, plain = rows[str(secret.pk)], rows[str(common.pk)]
                    self.assertEqual(list(shown), list(plain))
                    for field in set(plain) - self.PLACEMENT:
                        self.assertEqual((field, shown[field], type(shown[field])), (field, plain[field], type(plain[field])))
                self.assertNotIn('SECRET', player.traffic())
                secret.delete()

    def test_elevation_range_is_part_of_the_position(self):
        height = {'vertical': {'bottom': 10, 'top': 20}}
        self.wall(**height)
        self.wall(500, presentation='secret', kind='door', **height)
        plain, shown = Recipient(self.campaign, self.player, self.scene).layers()['walls']
        self.assertEqual((shown['vertical_bottom'], shown['vertical_top']), (10, 20))
        self.assertEqual(*[{key: value for key, value in row.items() if key not in self.PLACEMENT} for row in (plain, shown)])

    def test_discovery_reveals_and_concealing_disguises_again(self):
        secret = self.wall(kind='door', presentation='secret', door_state='open')
        player = Recipient(self.campaign, self.player, self.scene)

        def discover(value):
            secret.data['discovered'] = value
            secret.version += 1
            secret.save()
            return player.layers()['walls'][0]

        self.assertEqual(player.layers()['walls'][0]['kind'], 'wall')
        row = discover(True)
        self.assertEqual((row['kind'], row['presentation'], row['door_state']), ('door', 'secret', 'open'))
        disguised = discover(False)
        self.assertEqual({key: disguised[key] for key in objects.PLAIN_WALL}, objects.PLAIN_WALL)
        player.connect()
        self.assertEqual(player.layers()['walls'], [disguised])

    def test_opening_a_secret_door_by_any_path_discovers_it(self):
        from gravewright.maps import blueprint_controls
        from gravewright.maps.tests.test_blueprint_references import aim, blueprint, execution, node
        opener = self.wall(70, kind='door')

        def update(row):
            services.command(self.campaign.pk, self.gm.pk, 'objects', {
                'mapId': str(self.scene.pk), 'area': 'walls', 'action': 'update',
                'data': {'wall_id': str(row.pk), 'version': row.version, 'door_state': 'open'}}, uuid.uuid4())

        def control(action, **value):
            def run(row):
                blueprint_controls.control(self.campaign.pk, self.gm.pk, self.scene.pk, str(row.pk), {
                    'request_id': str(uuid.uuid4()), 'expected_version': row.version, 'action': action, **value})
            return run

        def paused(row):
            services.command(self.campaign.pk, self.gm.pk, 'objects', {'mapId': str(self.scene.pk),
                'area': 'automation', 'action': 'pause', 'data': {'paused': True}}, uuid.uuid4())
            update(row)
            services.command(self.campaign.pk, self.gm.pk, 'objects', {'mapId': str(self.scene.pk),
                'area': 'automation', 'action': 'pause', 'data': {'paused': False}}, uuid.uuid4())

        def linked(row):
            opener.refresh_from_db()
            opener.data['blueprint'] = blueprint(aim('interact', str(row.pk), 'open'))
            opener.save()
            self.door(self.player, opener)

        smart = {'blueprint': blueprint({'interact': (
            [node('act', 'state', targetState='open')], [execution('event', 'act')])})}
        paths = {
            'gm': (lambda row: self.door(self.gm, row), {}), 'gm smart': (lambda row: self.door(self.gm, row), smart),
            'edit': (update, {}), 'edit smart': (update, smart), 'edit paused': (paused, smart),
            'control': (control('state', value='open'), {'interactionEnabled': True, **smart}),
            'control interact': (control('interact'), smart), 'linked blueprint': (linked, {}),
        }
        for name, (path, values) in paths.items():
            with self.subTest(path=name):
                secret = self.wall(500, kind='door', presentation='secret', **values)
                player = Recipient(self.campaign, self.player, self.scene)
                shown = lambda: next(row for row in player.layers()['walls'] if row['id'] == str(secret.pk))
                self.assertEqual(shown()['kind'], 'wall')
                path(secret)
                secret.refresh_from_db()
                self.assertEqual((secret.data['door_state'], secret.data['discovered']), ('open', True))
                self.assertEqual((shown()['kind'], shown()['door_state']), ('door', 'open'))
                secret.delete()

    def test_only_opening_a_secret_door_discovers_it(self):
        secret = self.wall(500, kind='door', presentation='secret')
        for state in ('locked', 'closed'):
            services.command(self.campaign.pk, self.gm.pk, 'objects', {
                'mapId': str(self.scene.pk), 'area': 'walls', 'action': 'update',
                'data': {'wall_id': str(secret.pk), 'door_state': state}}, uuid.uuid4())
            secret.refresh_from_db()
            self.assertFalse(secret.data['discovered'])
        self.door(self.gm, secret)
        self.door(self.gm, secret, 'closed')
        secret.refresh_from_db()
        self.assertTrue(secret.data['discovered'])
        # The GM may conceal it again, even while it stands open.
        self.door(self.gm, secret)
        services.command(self.campaign.pk, self.gm.pk, 'objects', {
            'mapId': str(self.scene.pk), 'area': 'walls', 'action': 'update',
            'data': {'wall_id': str(secret.pk), 'discovered': False}}, uuid.uuid4())
        self.assertEqual(Recipient(self.campaign, self.player, self.scene).layers()['walls'][0]['kind'], 'wall')
        for other in (self.wall(600, kind='door'), self.wall(650, kind='door', presentation='invisible')):
            self.door(self.gm, other)
            other.refresh_from_db()
            self.assertFalse(other.data['discovered'])

    def test_commands_and_links_answer_like_a_common_wall(self):
        common = self.wall()
        answers = []
        for row in (common, *(self.wall(500, **values) for values in self.secrets())):
            with self.assertRaises(services.MapError) as raised:
                self.door(self.player, row)
            link = resource_links.resolve(member(self.campaign.pk, self.player.pk), {'kind': 'scene-object', 'id': str(row.pk)})
            answers.append((str(raised.exception), raised.exception.code,
                            json.dumps(link, sort_keys=True, default=str).replace(str(row.pk), 'ID')))
        self.assertEqual(set(answers), {answers[0]})

    def test_invisible_barrier_is_absent_but_still_stops_movement(self):
        from gravewright.tokens import services as tokens
        barrier = self.wall(presentation='invisible', behavior=self.OPEN_AIR)
        player = Recipient(self.campaign, self.player, self.scene)
        self.assertEqual(player.layers()['walls'], [])
        self.assertNotIn(str(barrier.pk), player.traffic())
        self.assertNotIn(str(barrier.pk), json.dumps(services.layer_state(
            self.campaign.pk, self.player.pk, str(self.scene.pk)), default=str))
        with self.assertRaisesMessage(services.MapError, 'Movement blocked by a wall.'):
            tokens.command(self.campaign.pk, self.player.pk, 'move', {
                'mapId': str(self.scene.pk), 'id': str(self.token.pk), 'gridX': 8, 'gridY': 0,
                'expectedVersion': self.token.version}, uuid.uuid4())
        self.token.refresh_from_db()
        self.assertEqual(self.token.grid_x, 0)
        barrier.data['discovered'] = True
        barrier.version += 1
        barrier.save()
        self.assertEqual(player.layers()['walls'][0]['presentation'], 'invisible')

    def test_invisible_barrier_that_blocks_sight_never_uncovers_the_area_behind(self):
        self.wall()
        for behavior in ({'vision': 'block', 'light': 'pass'}, {'vision': 'pass', 'light': 'block'}, {}):
            with self.subTest(behavior=behavior):
                barrier = self.wall(500, presentation='invisible', behavior=behavior)
                plain, shown = Recipient(self.campaign, self.player, self.scene).layers()['walls']
                self.assertEqual(*[{key: value for key, value in row.items() if key not in self.PLACEMENT} for row in (plain, shown)])
                barrier.delete()

    def test_gm_keeps_every_barrier_setting(self):
        rows = [self.wall(500, **values) for values in self.secrets()]
        rows.append(self.wall(presentation='invisible', behavior=self.OPEN_AIR))
        shown = {row['id']: row for row in Recipient(self.campaign, self.gm, self.scene).layers()['walls']}
        for row in rows:
            for field, value in row.data.items():
                if field != 'blueprint':
                    self.assertEqual(shown[str(row.pk)][field], value)
