"""Campaign rolls and selected-scene rolls share receipts, not delivery scope."""
import uuid

from channels.db import database_sync_to_async as db
from django.test import TransactionTestCase, override_settings

from gravewright.accounts.services import AuthError
from gravewright.campaigns.models import Membership
from gravewright.chat import services as chat
from gravewright.chat.models import Message
from gravewright.dice import services as dice
from gravewright.dice.engine import RollError
from gravewright.maps.models import Broadcast, Scene, SceneAssignment
from gravewright.realtime.tests import test_sockets as fixtures


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
    GRAVEWRIGHT_HEARTBEAT_SECONDS=.1, ALLOWED_HOSTS=['testserver'])
class RollScopeTests(TransactionTestCase):
    socket = fixtures.SocketTests.socket
    event = fixtures.SocketTests.event
    finish = fixtures.SocketTests.finish

    def setUp(self):
        fixtures.SocketTests.setUp(self)
        self.first = Scene.objects.create(campaign=self.campaign, name='First', width=512, height=512)
        self.second = Scene.objects.create(campaign=self.campaign, name='Second', width=512, height=512)
        self.private = Scene.objects.create(campaign=self.campaign, name='Private', visibility='gm', width=512, height=512)
        self.foreign = Scene.objects.create(campaign=self.other, name='Foreign', width=512, height=512)
        Broadcast.objects.create(campaign=self.campaign, scene=self.first)
        other = Membership.objects.create(campaign=self.campaign, user=self.outsider)
        SceneAssignment.objects.create(membership=other, scene=self.second)

    def payload(self, **values):
        return {'expression': '1d1', 'requestId': str(uuid.uuid4()), **values}

    async def test_live_scope_and_history_agree_with_explicit_and_default_destinations(self):
        author, gm_first, gm_default = self.socket(self.gm), self.socket(self.gm), self.socket(self.gm)
        first, second = self.socket(self.player), self.socket(self.outsider)
        try:
            for socket in (author, gm_first, gm_default, first, second):
                self.assertTrue((await socket.connect())[0])
                await self.event(socket, 'chat.history')
            for socket, scene in ((author, self.second), (gm_first, self.first)):
                await socket.send_json_to({'type': 'chat.sync', 'payload': {'mapId': str(scene.pk)}})
                await self.event(socket, 'chat.history')

            await author.send_json_to({'type': 'dice.roll', 'payload': self.payload(scope='scene', mapId=str(self.second.pk))})
            local = (await self.event(author, 'dice.ack'))['message']
            self.assertEqual(local['sceneId'], str(self.second.pk))
            payload = self.payload(scope='campaign')
            await author.send_json_to({'type': 'dice.roll', 'payload': payload})
            global_roll = (await self.event(author, 'dice.ack'))['message']
            self.assertIsNone(global_roll['sceneId'])
            self.assertEqual((await self.event(second, 'chat.message'))['id'], local['id'])
            for socket in (gm_first, gm_default, first, second):
                # A scene message must never reach a client on another map,
                # including sockets using their default destination.
                self.assertEqual((await self.event(socket, 'chat.message'))['id'], global_roll['id'])

            for socket, scene, ids in (
                (first, None, [global_roll['id']]),
                (second, None, [local['id'], global_roll['id']]),
                (gm_first, str(self.second.pk), [local['id'], global_roll['id']]),
                (gm_first, str(self.first.pk), [global_roll['id']]),
            ):
                await socket.send_json_to({'type': 'chat.sync', 'payload': {'mapId': scene}})
                self.assertEqual([row['id'] for row in (await self.event(socket, 'chat.history'))['messages']], ids)

            # A retry retains the committed scope, even after navigation.
            await author.send_json_to({'type': 'dice.roll', 'payload': {**payload, 'scope': 'scene', 'mapId': str(self.second.pk)}})
            replay = (await self.event(author, 'dice.ack'))['message']
            self.assertEqual(replay['id'], global_roll['id'])
            self.assertIsNone(replay['sceneId'])
            self.assertEqual(await db(Message.objects.count)(), 2)
        finally:
            await self.finish()

    def test_invalid_scope_and_denied_scenes_create_no_roll(self):
        for scope in (None, True, [], {}, 'other'):
            with self.subTest(scope=scope), self.assertRaises(RollError):
                dice.validate(self.payload(scope=scope))
        for fields in (
            {'scope': 'scene'},
            {'scope': 'scene', 'mapId': str(self.second.pk)},
            {'scope': 'scene', 'mapId': str(self.private.pk)},
            {'scope': 'scene', 'mapId': str(self.foreign.pk)},
            {'scope': 'campaign', 'mapId': str(self.first.pk)},
            {'scope': 'campaign', 'block_id': str(self.first.block_id)},
        ):
            with self.subTest(fields=fields), self.assertRaises(AuthError):
                dice.claim(self.player_member.pk, dice.validate(self.payload(**fields)))
        self.assertFalse(Message.objects.exists())

    def test_campaign_roll_does_not_resolve_a_scene_and_legacy_rolls_stay_scoped(self):
        data = dice.validate(self.payload(scope='campaign'))
        reservation, _ = dice.claim(self.player_member.pk, data)
        entry, _ = dice.complete(reservation, data, {'value': {'value': 1}}, None,
                                 self.campaign.pk, self.player.pk)
        self.assertIsNone(entry['sceneId'])
        self.assertEqual(chat.history(self.campaign.pk, self.outsider.pk)[0]['id'], entry['id'])
        legacy = dice.roll(self.campaign.pk, self.player.pk, '1d1', uuid.uuid4())
        self.assertEqual(legacy['sceneId'], str(self.first.pk))
        self.assertEqual(len(chat.history(self.campaign.pk, self.outsider.pk)), 1)
