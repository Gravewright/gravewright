"""One refresh envelope per commit, delivered once per projection."""

from collections import Counter
import asyncio
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace
import uuid

import msgpack
from channels.db import database_sync_to_async as db
from django.db import transaction
from django.test import TransactionTestCase, override_settings

from gravewright.campaigns.models import Membership
from gravewright.realtime import dispatch
from gravewright.realtime.tests import test_scene_update_priority as priority

MODULES = ("items", "combat", "cards", "audio", "compendiums")


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   ALLOWED_HOSTS=["testserver"])
class DispatchEnvelopeTests(TransactionTestCase):
    setUp = priority.SceneUpdatePriorityTests.setUp
    consumer = priority.SceneUpdatePriorityTests.consumer

    def subscribed(self, user):
        consumer = self.consumer(user)
        consumer.actors_subscribed = consumer.journals_subscribed = True
        consumer.table_modules = {name: str(self.scene.pk) for name in MODULES}
        return consumer

    def commit(self, resource, action, result=None, fail=False, about=None):
        sent = []
        with patch.object(dispatch, "send", side_effect=lambda _campaign, event: sent.append(event)), \
                patch("gravewright.table.events.resource_changed.send_robust", return_value=[]) as notify:
            try:
                with transaction.atomic():
                    dispatch.changed(self.campaign.pk, self.gm.pk, resource, action, uuid.uuid4(), result, about=about)
                    self.assertEqual((sent, notify.call_count), ([], 0))
                    if fail:
                        raise RuntimeError("rolled back")
            except RuntimeError:
                pass
        return sent, notify.call_count

    def test_one_envelope_per_commit(self):
        sent, notified = self.commit("audio", "play")
        from gravewright.realtime.models import NotificationOutbox
        delivery = NotificationOutbox.objects.get(campaign=self.campaign)
        self.assertEqual(sent, [{"type": "room.changes", "resource": "audio", "action": "play",
                                 "refresh": ["resources:audio"], "state_only": True, "revision": 1,
                                 "delivery_id": str(delivery.pk)}])
        self.assertIsNotNone(delivery.delivered_at)
        self.assertEqual(notified, 1)

    def test_rollback_sends_nothing(self):
        self.assertEqual(self.commit("tokens", "move", fail=True), ([], 0))

    def test_handouts_keep_their_own_event_before_the_envelope(self):
        presentation = {"issuer": str(self.gm.pk), "target": None}
        sent, _ = self.commit("journals", "present", {"presentation": presentation})
        self.assertEqual([event["type"] for event in sent], ["room.handout", "room.changes"])
        self.assertEqual(sent[1]["refresh"], ["journals"])

    def test_envelope_survives_msgpack_round_trip(self):
        marker = {"id": str(uuid.uuid4()), "version": 4}
        [envelope], _ = self.commit("tokens", "teleport", {"mapId": str(self.scene.pk), "teleports": [marker]})
        # channels_redis serializes events with msgpack: only plain types may cross.
        self.assertEqual(msgpack.unpackb(msgpack.packb(envelope)), envelope)

    async def test_each_projection_is_delivered_once(self):
        [envelope], _ = await db(self.commit)("actors", "sheet.save")
        consumer = self.subscribed(self.gm)
        await consumer.room_changes(envelope)
        kinds = Counter(call.args[0] for call in consumer.emit.await_args_list)
        modules = Counter(call.args[1]["module"] for call in consumer.emit.await_args_list
                          if call.args[0] == "resources.state")
        self.assertEqual((kinds["maps.layers"], kinds["tokens.state"], kinds["actors.state"]), (1, 1, 1))
        self.assertEqual(modules, Counter({"audio": 1, "combat": 1}))
        domains = Counter(call.args[1]["domain"] for call in consumer.emit.await_args_list
                          if call.args[0] == "api.changed")
        self.assertEqual(set(domains.values()), {1})
        self.assertEqual(set(domains), {"maps.layers", "tokens", "actors", "audio", "combat"})

    async def test_heartbeat_repairs_the_last_dropped_refresh_without_another_write(self):
        await db(self.commit)("actors", "sheet.save")
        consumer = self.subscribed(self.gm)
        consumer.revision = 0
        consumer.group, consumer.channel_name = 'synthetic.table', 'synthetic.channel'
        consumer.channel_layer = SimpleNamespace(group_add=AsyncMock())
        consumer.remove_expired_leases = AsyncMock()
        consumer.replay_deferred = AsyncMock()
        self.assertTrue(await consumer.heartbeat_upkeep())
        self.assertEqual(consumer.revision, 1)
        self.assertIn('actors.state', [call.args[0] for call in consumer.emit.await_args_list])

    async def test_heartbeat_and_channel_replay_of_one_revision_deliver_once(self):
        [envelope], _ = await db(self.commit)("actors", "sheet.save")
        consumer = self.consumer(self.gm)
        consumer.revision = 0
        consumer.authorized = AsyncMock(return_value=True)
        async def yield_delivery(*args):
            await asyncio.sleep(0)
        consumer.deliver_changes = AsyncMock(side_effect=yield_delivery)
        await asyncio.gather(consumer.room_changes(envelope), consumer.room_changes({**envelope, 'recovery': True}))
        consumer.deliver_changes.assert_awaited_once()
        self.assertEqual(consumer.revision, envelope['revision'])

    async def test_heartbeat_replay_does_not_reveal_hidden_activity_to_bare_api_watchers(self):
        from gravewright.actors.models import Actor
        from gravewright.tokens.models import Token
        actor = await db(Actor.objects.create)(campaign=self.campaign, name='Private', data={})
        token = await db(Token.objects.create)(scene=self.scene, actor=actor, hidden=True)
        await db(self.commit)('tokens', 'configure', about={'actors': [actor.pk], 'tokens': [token.pk]})
        consumer = self.consumer(self.player)
        consumer.revision = 0
        consumer.map_layer_id = consumer.token_map_id = None
        consumer.table_modules = {}
        consumer.group, consumer.channel_name = 'synthetic.table', 'synthetic.channel'
        consumer.channel_layer = SimpleNamespace(group_add=AsyncMock())
        consumer.remove_expired_leases = AsyncMock()
        consumer.replay_deferred = AsyncMock()
        self.assertTrue(await consumer.heartbeat_upkeep())
        self.assertEqual(consumer.revision, 1)
        self.assertNotIn('api.changed', [call.args[0] for call in consumer.emit.await_args_list])
        # Even when history was pruned, recovery compares visible projections
        # instead of turning the campaign counter into a secret-activity signal.
        from gravewright.realtime.models import NotificationOutbox
        await db(NotificationOutbox.objects.filter(campaign=self.campaign).delete)()
        consumer.revision = 0
        consumer.emit.reset_mock()
        self.assertTrue(await consumer.heartbeat_upkeep())
        self.assertEqual(consumer.revision, 1)
        self.assertNotIn('api.changed', [call.args[0] for call in consumer.emit.await_args_list])

    async def test_queued_message_rechecks_current_audience_before_delivery(self):
        from gravewright.chat.models import Message
        from gravewright.chat.services import public_message
        message = await db(Message.objects.create)(campaign=self.campaign, author=self.gm, author_name='GM',
                                                   text='Synthetic', visibility='public', request_id=uuid.uuid4())
        entry = await db(public_message)(message)
        await db(Message.objects.filter(pk=message.pk).update)(visibility='gm')
        consumer = self.subscribed(self.player)
        await consumer.room_message({'type': 'room.message', 'message': entry, 'audience': None})
        self.assertEqual(consumer.emit.await_args_list, [])

    async def test_board_is_delivered_before_dependent_resources(self):
        [envelope], _ = await db(self.commit)("tokens", "move")
        consumer = self.subscribed(self.player)
        await consumer.room_changes(envelope)
        kinds = [call.args[0] for call in consumer.emit.await_args_list if call.args[0] != "api.changed"]
        self.assertEqual(kinds, ["maps.layers", "tokens.state", "resources.state"])

    async def test_revocation_during_delivery_stops_dependent_resources(self):
        [envelope], _ = await db(self.commit)("tokens", "move")
        consumer = self.subscribed(self.player)

        async def emit(kind, _payload):
            if kind == "tokens.state":
                await db(Membership.objects.filter(pk=self.player_membership.pk).delete)()
        consumer.emit.side_effect = emit
        await consumer.room_changes(envelope)
        self.assertNotIn("resources.state", [call.args[0] for call in consumer.emit.await_args_list])
        consumer.close.assert_awaited()

    async def test_a_package_change_refreshes_what_open_pages_show_from_it(self):
        consumer = self.subscribed(self.gm)
        await consumer.room_modules({"type": "room.modules", "state": {"modules": []}})
        sent = [call.args for call in consumer.emit.await_args_list]
        self.assertEqual(sent[0], ("modules.updated", {"modules": []}))
        self.assertTrue({"maps.layers", "tokens.state", "actors.state"} <= {kind for kind, _ in sent})
        self.assertEqual({payload["module"] for kind, payload in sent if kind == "resources.state"},
                         {"items", "compendiums", "combat"})
        consumer.emit.reset_mock()
        await consumer.room_modules({"type": "room.modules", "state": {"modules": []}})
        self.assertNotIn("resources.state", [call.args[0] for call in consumer.emit.await_args_list])

    async def test_revoked_member_receives_nothing(self):
        [envelope], _ = await db(self.commit)("actors", "sheet.save")
        await db(Membership.objects.filter(pk=self.player_membership.pk).delete)()
        consumer = self.subscribed(self.player)
        await consumer.room_changes(envelope)
        self.assertEqual(consumer.emit.await_args_list, [])
        consumer.close.assert_awaited()

    async def notices(self, consumer, envelope):
        consumer.emit.reset_mock()
        await consumer.room_changes(envelope)
        return {call.args[1]["domain"]: call.args[1] for call in consumer.emit.await_args_list
                if call.args[0] == "api.changed"}

    async def test_only_commits_confined_to_their_projections_may_be_skipped(self):
        consumer = self.subscribed(self.gm)
        [move], _ = await db(self.commit)("tokens", "move")
        notice = (await self.notices(consumer, move))["tokens"]
        self.assertEqual(notice, {"domain": "tokens", "sceneId": str(self.scene.pk), "stateOnly": True})
        # A sheet edit may change what a module reads besides the tokens.
        [sheet], _ = await db(self.commit)("actors", "sheet.save")
        self.assertNotIn("stateOnly", (await self.notices(consumer, sheet))["tokens"])
        # A lost envelope could have been any commit.
        await db(self.commit)("actors", "sheet.save")
        [move], _ = await db(self.commit)("tokens", "move")
        self.assertNotIn("stateOnly", (await self.notices(consumer, move))["tokens"])

    def test_folding_a_wider_commit_removes_the_mark(self):
        [move], _ = self.commit("tokens", "move")
        [again], _ = self.commit("tokens", "move")
        [sheet], _ = self.commit("actors", "sheet.save")
        consumer = self.subscribed(self.gm)
        consumer.last_queued = move
        self.assertTrue(consumer.merge_changes(again))
        self.assertTrue(move["state_only"])
        self.assertTrue(consumer.merge_changes(sheet))
        self.assertNotIn("state_only", move)
