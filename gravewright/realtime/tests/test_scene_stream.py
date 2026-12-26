import asyncio
from unittest.mock import patch

from channels.layers import get_channel_layer
from django.test import TransactionTestCase, override_settings

from gravewright.maps.models import Broadcast, Scene
from gravewright.maps.services import DEFAULTS

from . import test_sockets as fixtures


@override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}},
    ALLOWED_HOSTS=["testserver"],
    GRAVEWRIGHT_HEARTBEAT_SECONDS=0.1,
)
class StreamTests(TransactionTestCase):
    socket = fixtures.SocketTests.socket
    event = fixtures.SocketTests.event
    finish = fixtures.SocketTests.finish

    def setUp(self):
        fixtures.SocketTests.setUp(self)
        self.scene = Scene.objects.create(
            campaign=self.campaign,
            name="Map",
            width=8192,
            height=8192,
            max_lod=4,
            settings=DEFAULTS,
        )
        Broadcast.objects.create(campaign=self.campaign, scene=self.scene)
        self.region = dict(
            mapId=str(self.scene.pk),
            lod=0,
            firstColumn=2,
            firstRow=2,
            lastColumn=3,
            lastRow=3,
            generation=1,
        )

    async def viewport(self, socket, **changes):
        await socket.send_json_to(
            {"type": "scene.viewport", "payload": self.region | changes}
        )

    async def test_priority_batches_bounds_and_stale_generation(self):
        socket = self.socket(self.player)
        try:
            self.assertTrue((await socket.connect())[0])
            await self.event(socket, "table.joined")
            await self.viewport(socket)
            ready = await self.event(socket, "scene.viewport.ready")
            self.assertEqual(len(ready["tiles"]), 16)
            self.assertEqual([v["priority"] for v in ready["tiles"][:4]], [1] * 4)
            self.assertEqual(ready["tiles"][-1]["priority"], 3)
            self.assertNotIn("url", str(ready))
            await self.viewport(socket, firstColumn=True)
            self.assertEqual(
                (await self.event(socket, "scene.viewport.error"))["code"],
                "invalid_input",
            )
            await self.viewport(socket, lastColumn=10000)
            await self.event(socket, "scene.viewport.error")
            await self.viewport(socket, firstColumn=4, lastColumn=5)
            await self.event(socket, "scene.viewport.error")
            await asyncio.sleep(0.21)
            await self.viewport(socket, generation=2, firstColumn=4, lastColumn=5)
            self.assertEqual(
                (await self.event(socket, "scene.viewport.ready"))["region"][
                    "generation"
                ],
                2,
            )
            await socket.send_json_to({"type": "scene.viewport.stop"})
        finally:
            await self.finish()

    async def test_gm_camera_reaches_no_player(self):
        """Where the GM looks, and for how long, stays with the GM's own socket."""
        gm, player = self.socket(self.gm), self.socket(self.player)
        try:
            for socket in (gm, player):
                self.assertTrue((await socket.connect())[0])
                await self.event(socket, "table.joined")
            # The GM settles on the chunks next to the ones the player sees.
            await self.viewport(player, firstColumn=0, lastColumn=1)
            own = await self.event(player, "scene.viewport.ready")
            self.assertEqual(own["region"]["lastColumn"], 1)
            layer, shared = get_channel_layer(), []
            send = layer.group_send

            async def group_send(group, event):
                shared.append(event)
                await send(group, event)

            # Nothing about the camera may leave the GM's socket, even before it adds
            # up to anything a player would be sent.
            with patch.object(layer, "group_send", group_send):
                for generation in range(1, 6):
                    await self.viewport(gm, generation=generation, firstColumn=2, lastColumn=2 + generation % 2,
                                        camera_speed=1, camera_deceleration=1, interaction_count=2)
                    await self.event(gm, "scene.viewport.ready")
                    await asyncio.sleep(0.21)
            for name in ("firstColumn", "region", "camera"):
                self.assertNotIn(name, str(shared))
            await player.send_json_to({"type": "chat.sync"})
            while True:
                message = await player.receive_json_from(timeout=2)
                if message["type"] == "session.ping":
                    await player.send_json_to({"type": "session.pong"})
                self.assertFalse(message["type"].startswith("scene."), message)
                for name in ("camera", "dwell", "prefetch", "firstColumn", "tiles"):
                    self.assertNotIn(name, str(message))
                if message["type"] == "chat.history":
                    break
        finally:
            await self.finish()
