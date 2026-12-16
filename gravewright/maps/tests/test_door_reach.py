"""Direct door gestures require a nearby, visible token owned by the player."""
from copy import deepcopy
import uuid

from django.test import TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.actors.models import Actor
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps import objects, services
from gravewright.maps.models import Broadcast, Receipt, Scene, SceneObject, SceneState
from gravewright.tokens.models import Token


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DoorReachTests(TestCase):
    def setUp(self):
        self.gm = User.objects.create_user('door-gm@example.test', 'test-password', name='GM', role='owner')
        self.player = User.objects.create_user('door-player@example.test', 'test-password', name='Player')
        self.campaign = Campaign.objects.create(owner=self.gm, name='Door reach')
        Membership.objects.create(campaign=self.campaign, user=self.gm, role='gm')
        Membership.objects.create(campaign=self.campaign, user=self.player, role='player')
        self.scene = Scene.objects.create(campaign=self.campaign, name='Room', width=2000, height=2000,
                                          settings=deepcopy(services.DEFAULTS))
        Broadcast.objects.create(campaign=self.campaign, scene=self.scene)
        SceneState.objects.create(scene=self.scene)
        self.door = SceneObject.objects.create(scene=self.scene, kind='walls', data=objects.wall({
            'kind': 'door', 'x1': 210, 'y1': 210, 'x2': 280, 'y2': 210,
        }))
        self.actor = Actor.objects.create(campaign=self.campaign, name='Hero',
            permissions={str(self.player.pk): 'owner'}, data={'token': {'size': 1}})
        # Top of token is one full cell below the horizontal door.
        self.token = Token.objects.create(scene=self.scene, actor=self.actor, grid_x=3, grid_y=4)

    def operate(self, *, user=None, target='open', request_id=None, **extra):
        return services.command(self.campaign.pk, (user or self.player).pk, 'objects', {
            'mapId': str(self.scene.pk), 'area': 'walls', 'action': 'door',
            'data': {'wall_id': str(self.door.pk), 'door_state': target, **extra},
        }, request_id or uuid.uuid4())

    def denied(self, **extra):
        before = deepcopy(self.door.data)
        version = SceneState.objects.get(scene=self.scene).version
        receipts = Receipt.objects.count()
        with self.assertRaises(services.MapError) as error:
            self.operate(**extra)
        self.assertEqual(error.exception.code, 'door_out_of_reach')
        self.door.refresh_from_db()
        self.assertEqual(self.door.data, before)
        self.assertEqual(SceneState.objects.get(scene=self.scene).version, version)
        self.assertEqual(Receipt.objects.count(), receipts)

    def test_adjacent_player_opens_and_closes(self):
        self.assertEqual(self.operate()['wall']['door_state'], 'open')
        self.assertEqual(self.operate(target='closed')['wall']['door_state'], 'closed')

    def test_beyond_one_cell_is_denied_and_client_coordinates_are_not_authority(self):
        self.token.grid_y = 4.001
        self.token.save()
        self.denied(tokenId=str(self.token.pk), x=210, y=210, gridX=3, gridY=3)

    def test_no_token_and_token_on_another_scene_are_denied(self):
        other = Scene.objects.create(campaign=self.campaign, name='Elsewhere', width=2000, height=2000)
        self.token.scene = other
        self.token.save()
        self.denied()
        self.token.delete()
        self.denied()

    def test_hidden_token_and_read_only_actor_do_not_grant_reach(self):
        self.token.hidden = True
        self.token.save()
        self.denied()
        self.token.hidden = False
        self.token.save()
        for permission in ('read', 'limited', 'none'):
            with self.subTest(permission=permission):
                self.actor.permissions = {str(self.player.pk): permission}
                self.actor.save()
                self.denied()

    def test_another_players_nearby_token_does_not_grant_reach(self):
        self.actor.permissions = {str(self.gm.pk): 'owner'}
        self.actor.save()
        self.denied()

    def test_any_controlled_token_can_supply_reach_without_client_selection(self):
        self.token.grid_y = 10
        self.token.save()
        Token.objects.create(scene=self.scene, actor=self.actor, grid_x=3, grid_y=4)
        self.assertEqual(self.operate()['wall']['door_state'], 'open')

    def test_gm_does_not_need_a_token_but_cannot_open_a_locked_door(self):
        self.token.delete()
        self.assertEqual(self.operate(user=self.gm)['wall']['door_state'], 'open')
        self.door.refresh_from_db()
        self.door.data['door_state'] = 'locked'
        self.door.save()
        with self.assertRaisesMessage(services.MapError, 'This door cannot be operated.'):
            self.operate(user=self.gm)

    def test_grid_scale_offset_and_hidden_grid_preserve_the_same_physical_reach(self):
        self.scene.settings.update(gridSize=35, imageScale=2, gridOffsetX=11, gridOffsetY=17, gridVisible=False)
        self.scene.save()
        self.door.data.update(x1=232, x2=302, y1=244, y2=244)
        self.door.save()
        self.assertEqual(self.operate()['wall']['door_state'], 'open')

    def test_large_unlinked_token_uses_its_saved_footprint(self):
        self.token.linked = False
        self.token.snapshot = {'token': {'size': 3}}
        self.token.grid_x, self.token.grid_y = 0, 0
        self.token.save()
        self.assertEqual(self.operate()['wall']['door_state'], 'open')

    def test_diagonal_distance_is_euclidean_and_measured_from_the_segment(self):
        # Token ends at (140,140): the door corner (210,210) is sqrt(2) cells away.
        self.token.grid_x = self.token.grid_y = 1
        self.token.save()
        self.denied()
        self.door.data.update(x1=70, y1=70, x2=700, y2=700)
        self.door.save()
        self.assertEqual(self.operate()['wall']['door_state'], 'open')

    def test_long_and_zero_length_segments_use_the_closest_point(self):
        self.door.data.update(x1=210, y1=210, x2=1500, y2=210)
        self.door.save()
        self.assertEqual(self.operate()['wall']['door_state'], 'open')
        self.door.refresh_from_db()
        self.door.data.update(door_state='closed', x2=210)
        self.door.save()
        self.assertEqual(self.operate()['wall']['door_state'], 'open')

    def test_token_outside_door_vertical_bounds_cannot_supply_reach(self):
        self.door.data.update(vertical_bottom=0, vertical_top=3)
        self.door.save()
        self.token.elevation = 4
        self.token.save()
        self.denied()

    def test_blueprint_interaction_cannot_bypass_reach_with_a_closed_target(self):
        from .test_builder_blueprints import graph
        from gravewright.maps.blueprints import default_blueprint
        blueprint = default_blueprint()
        blueprint['graphs'] = {'interact': graph('interact', {'type': 'state', 'targetState': 'open'})}
        self.door.data['blueprint'] = blueprint
        self.door.save()
        self.token.grid_y = 10
        self.token.save()
        self.denied(target='closed')
        self.token.grid_y = 4
        self.token.save()
        self.assertEqual(self.operate(target='closed')['wall']['door_state'], 'open')

    def test_replaying_a_committed_gesture_does_not_open_again_after_moving_away(self):
        request = uuid.uuid4()
        first = self.operate(request_id=request)
        self.operate(target='closed', user=self.gm)
        self.token.grid_y = 10
        self.token.save()
        self.assertEqual(self.operate(request_id=request), first)
        self.door.refresh_from_db()
        self.assertEqual(self.door.data['door_state'], 'closed')
