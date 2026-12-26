"""Committed scene changes reach the board before dependent resource refreshes."""

import asyncio
from unittest.mock import AsyncMock, patch
import uuid

from channels.db import database_sync_to_async as db
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.test import Client, TransactionTestCase, override_settings
from django.db import transaction

from gravewright.accounts.models import User
from gravewright.audio.models import Playback, Track
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps.models import Broadcast, Scene, SceneObject
from gravewright.realtime.consumers import TableConsumer
from gravewright.realtime.dispatch import changed
from config.asgi import application


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}},
                   ALLOWED_HOSTS=["testserver"])
class SceneUpdatePriorityTests(TransactionTestCase):
    def setUp(self):
        self.gm = User.objects.create_user("scene-priority-gm@example.test", "synthetic-password", name="GM")
        self.player = User.objects.create_user("scene-priority-player@example.test", "synthetic-password", name="Player")
        self.campaign = Campaign.objects.create(owner=self.gm, name="Scene delivery")
        Membership.objects.create(campaign=self.campaign, user=self.gm, role="gm")
        self.player_membership = Membership.objects.create(campaign=self.campaign, user=self.player, role="player")
        self.scene = Scene.objects.create(campaign=self.campaign, name="Room", width=512, height=512)
        Broadcast.objects.create(campaign=self.campaign, scene=self.scene)
        self.visible = SceneObject.objects.create(scene=self.scene, kind="images", data={"name": "Visible", "layer": "image-layer"})
        self.hidden = SceneObject.objects.create(scene=self.scene, kind="images", data={"name": "Private", "layer": "gm-image-layer"})
        self.sessions = {}
        for user in (self.gm, self.player):
            client = Client()
            client.force_login(user)
            self.sessions[user.pk] = client.cookies[settings.SESSION_COOKIE_NAME].value

    def consumer(self, user):
        consumer = TableConsumer()
        consumer.campaign_id = self.campaign.pk
        consumer.user_id = user.pk
        consumer.session_key = self.sessions[user.pk]
        consumer.map_layer_id = str(self.scene.pk)
        consumer.token_map_id = str(self.scene.pk)
        consumer.api_watching = True
        consumer.table_modules = {"audio": str(self.scene.pk), "combat": str(self.scene.pk)}
        consumer.emit = AsyncMock()
        consumer.close = AsyncMock()
        return consumer

    async def test_scene_projection_is_delivered_before_a_slow_audio_refresh(self):
        consumer = self.consumer(self.player)
        refreshing, resume = asyncio.Event(), asyncio.Event()

        async def refresh(_event):
            refreshing.set()
            await resume.wait()

        consumer.room_resources = AsyncMock(side_effect=refresh)
        task = asyncio.create_task(consumer.room_map_layers({}))
        try:
            await asyncio.wait_for(refreshing.wait(), timeout=3)
            deliveries = consumer.emit.await_args_list
            self.assertEqual(deliveries[0].args[0], "maps.layers")
            projection = deliveries[0].args[1]
            self.assertEqual([row["id"] for row in projection["images"]], [str(self.visible.pk)])
            self.assertNotIn(str(self.hidden.pk), str(projection))
            self.assertIn("api.changed", [call.args[0] for call in deliveries])
        finally:
            resume.set()
            await task

    async def test_tokens_are_delivered_before_audio_and_combat_refreshes(self):
        consumer = self.consumer(self.player)
        order = []

        async def emit(kind, _payload):
            order.append(kind)

        async def refresh(event):
            order.append(event["module"])

        consumer.emit.side_effect = emit
        consumer.room_resources = AsyncMock(side_effect=refresh)
        await consumer.room_tokens({})
        self.assertEqual(order[0], "tokens.state")
        self.assertEqual(order[-2:], ["audio", "combat"])
        self.assertIn("api.changed", order)

    async def test_live_socket_pushes_the_scene_before_waiting_on_dependent_audio(self):
        socket = WebsocketCommunicator(application, f"/ws/tables/{self.campaign.pk}/", headers=[
            (b"host", b"testserver"), (b"origin", b"http://testserver"),
            (b"cookie", f"{settings.SESSION_COOKIE_NAME}={self.sessions[self.player.pk]}".encode())])
        refreshing, resume = asyncio.Event(), asyncio.Event()
        original = TableConsumer.deliver_resource

        async def next_event(*kinds):
            for _ in range(30):
                message = await socket.receive_json_from(timeout=3)
                if message["type"] in kinds:
                    return message
            self.fail(f"Missing socket event: {kinds}")

        async def refresh(consumer, area, notify=None):
            if area == "audio":
                refreshing.set()
                await resume.wait()
            await original(consumer, area, notify)

        try:
            self.assertTrue((await socket.connect(timeout=5))[0])
            await next_event("chat.history")
            await socket.send_json_to({"type": "maps.layers", "payload": {"mapId": str(self.scene.pk)}})
            await next_event("maps.layers")
            await socket.send_json_to({"type": "api.watch"})
            await socket.send_json_to({"type": "resources.sync", "payload": {
                "module": "audio", "sceneId": str(self.scene.pk)}})
            await next_event("resources.state")
            await next_event("api.changed")  # This subscription's notice follows its state.
            arrival = await db(SceneObject.objects.create)(scene=self.scene, kind="images",
                                                           data={"name": "Arrival", "layer": "image-layer"})
            sound = await db(Track.objects.create)(campaign=self.campaign, name="Rain", duration=60, loop=True)
            await db(Playback.objects.create)(scene=self.scene, data={"ambient": [{
                "trackId": str(sound.pk), "status": "playing", "position": 0, "startedAt": 0,
                "loop": True, "volume": .5, "playId": "one"}]})
            with patch.object(TableConsumer, "deliver_resource", refresh):
                await db(changed)(self.campaign.pk, self.gm.pk, "maps", "objects", uuid.uuid4())
                await asyncio.wait_for(refreshing.wait(), timeout=3)
                message = await next_event("maps.layers", "api.changed")
                self.assertEqual(message["type"], "maps.layers")
                # Only the new object travels: a delta of this socket's previous layers.
                self.assertTrue(message["payload"]["delta"])
                self.assertEqual([row["id"] for row in message["payload"]["upserts"]["images"]], [str(arrival.pk)])
                self.assertNotIn(str(self.hidden.pk), str(message))
                resume.set()
                await next_event("resources.state")
        finally:
            resume.set()
            await socket.disconnect()

    async def test_scene_refresh_still_rechecks_authorization_for_later_deliveries(self):
        consumer = self.consumer(self.player)

        async def revoke(kind, _payload):
            if kind == "maps.layers":
                await db(Membership.objects.filter(pk=self.player_membership.pk).delete)()

        consumer.emit.side_effect = revoke
        await consumer.room_map_layers({})
        self.assertEqual([call.args[0] for call in consumer.emit.await_args_list], ["maps.layers"])
        consumer.close.assert_awaited()

    async def test_revoked_membership_receives_no_scene_or_token_projection(self):
        consumer = self.consumer(self.player)
        await db(Membership.objects.filter(pk=self.player_membership.pk).delete)()
        await consumer.room_map_layers({})
        await consumer.room_tokens({})
        consumer.emit.assert_not_awaited()
        consumer.close.assert_awaited()

    async def test_scene_access_is_rechecked_without_suppressing_resource_invalidations(self):
        consumer = self.consumer(self.player)
        await db(Scene.objects.filter(pk=self.scene.pk).update)(visibility="gm")
        await consumer.room_map_layers({})
        self.assertIsNone(consumer.map_layer_id)
        deliveries = [call.args for call in consumer.emit.await_args_list]
        self.assertNotIn("maps.layers", [kind for kind, _ in deliveries])
        self.assertIn(("api.changed", {"domain": "maps.layers"}), deliveries)
        self.assertIn(("api.changed", {"domain": "audio"}), deliveries)

    def test_scene_event_is_first_and_all_resource_notifications_still_wait_for_commit(self):
        for resource, action in (("tokens", "move"), ("actors", "update")):
            with self.subTest(resource=resource), patch("gravewright.realtime.dispatch.send") as send:
                with transaction.atomic():
                    changed(self.campaign.pk, self.gm.pk, resource, action, uuid.uuid4())
                    send.assert_not_called()
                [event] = [call.args[1] for call in send.call_args_list]
                # The board comes first; dependent resources (audio, combat) come last.
                self.assertEqual(event["type"], "room.changes")
                self.assertEqual(event["refresh"][:2], ["maps.layers", "tokens"])
                resources = [name for name in event["refresh"] if name.startswith("resources:")]
                self.assertEqual(event["refresh"][-len(resources):], resources)
                self.assertEqual("resources:combat" in resources, resource == "actors")
