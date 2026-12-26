"""Unseen tokens never leave the server, whichever path a member uses to ask."""
import asyncio
import json
import uuid

from channels.db import database_sync_to_async as db
from django.conf import settings
from django.core.files.base import ContentFile
from django.test import Client, TestCase, TransactionTestCase, override_settings

from gravewright.accounts.models import User
from gravewright.actors import services as actors
from gravewright.actors.models import Actor, Asset
from gravewright.audio.models import Playback, Track
from gravewright.campaigns import streamer
from gravewright.campaigns.models import Membership
from gravewright.journals.services import member
from gravewright.maps import services as maps
from gravewright.maps.models import MapAsset
from gravewright.maps.services import MapError
from gravewright.realtime import projections
from gravewright.realtime.tests import test_sockets as sockets
from gravewright.table import resource_links
from gravewright.table.tests import test_modules as fixtures

from . import death_markers, services
from .models import Token
from .test_visibility import SightScene


class SnapshotTests(SightScene, TestCase):
    def setUp(self):
        super().setUp()
        self.wall(3)
        self.unseen = self.enemy(5)
        self.near = self.enemy(2)

    def rows(self, user=None):
        return services.state(self.campaign.pk, (user or self.player).pk, str(self.scene.pk))

    def command(self, action, data, user=None):
        return services.command(self.campaign.pk, (user or self.player).pk, action,
                                {"mapId": str(self.scene.pk), **data}, uuid.uuid4())

    def test_a_token_behind_a_wall_is_absent_from_every_snapshot(self):
        client = Client()
        client.force_login(self.player)
        answers = {
            "state": self.rows(),
            "http": client.get(f"/api/containers/{self.campaign.pk}/maps/{self.scene.pk}/tokens").json(),
            "command": self.command("move", {"id": str(self.token.pk), "gridX": 1, "gridY": 2, "expectedVersion": self.token.version}),
        }
        for name, answer in answers.items():
            with self.subTest(path=name):
                text = json.dumps(answer, default=str)
                self.assertNotIn(str(self.unseen.pk), text)
                self.assertIn(str(self.near.pk), text)
                self.assertIn(str(self.token.pk), text)

    def test_the_game_master_keeps_every_token(self):
        self.assertEqual(len(self.rows(self.gm)["tokens"]), 3)

    def test_asking_for_an_unseen_token_looks_like_asking_for_a_missing_one(self):
        def failure(token_id):
            with self.assertRaises(MapError) as caught:
                self.command("move", {"id": token_id, "gridX": 1, "gridY": 1, "expectedVersion": 1})
            return caught.exception.code, str(caught.exception)
        self.assertEqual(failure(str(self.unseen.pk)), failure(str(uuid.uuid4())))
        self.assertEqual(failure(str(self.near.pk))[0], "forbidden")

    def test_crossing_the_line_of_sight_travels_as_a_removal_and_a_complete_row(self):
        before = json.loads(json.dumps(self.rows(), default=str))
        self.near.grid_x, self.unseen.grid_x = 6, 2
        self.near.save()
        self.unseen.save()
        after = json.loads(json.dumps(self.rows(), default=str))
        frame = projections.delta("tokens.state", before, after)
        self.assertEqual(frame["removes"]["tokens"], [str(self.near.pk)])
        self.assertEqual([row["id"] for row in frame["upserts"]["tokens"]], [str(self.unseen.pk)])
        self.assertEqual(frame["upserts"]["tokens"][0]["gridX"], 2)
        self.assertNotIn(6, [row["gridX"] for row in after["tokens"]])

    def test_pictures_and_death_markers_of_unseen_tokens_are_refused(self):
        client = Client()
        client.force_login(self.player)
        for token, status in ((self.unseen, 404), (self.near, 200)):
            asset = Asset(campaign=self.campaign, actor=token.actor, kind="token")
            asset.file.save("token.webp", ContentFile(b"picture"))
            library = MapAsset(campaign=self.campaign, name="Mark", width=1, height=1)
            library.file.save("mark.png", ContentFile(b"mark"))
            token.death_marker = {**death_markers.DEFAULTS, "icon": f"asset:{library.pk}"}
            token.save()
            with self.subTest(seen=status == 200):
                self.assertEqual(client.get(f"/game/actors/asset/{asset.pk}").status_code, status)
                self.assertEqual(client.get(f"/game/map-assets/{library.pk}").status_code, status)
        event = {"changes": [{"tokenId": str(token.pk)} for token in (self.unseen, self.near)], "origin": {"type": "gm"}}
        self.assertEqual(death_markers.visible_changes(self.campaign.pk, self.player.pk, event)["changes"],
                         [{"tokenId": str(self.near.pk)}])
        with self.assertRaises(MapError) as caught:
            death_markers.read(self.campaign.pk, self.player.pk, [str(self.unseen.pk)])
        self.assertEqual(caught.exception.code, "not_found")

    def test_search_and_sheets_do_not_reach_unseen_tokens(self):
        found = resource_links.catalog(member(self.campaign.pk, self.player.pk), kinds=["token"], scene_id=str(self.scene.pk))
        ids = {row["id"] for row in found["resources"]}
        self.assertIn(str(self.near.pk), ids)
        self.assertNotIn(str(self.unseen.pk), ids)
        with self.assertRaises(MapError) as caught:
            actors.sheet(self.campaign.pk, self.player.pk, str(self.unseen.actor_id), str(self.unseen.pk))
        self.assertEqual(caught.exception.code, "not_found")

    def motion(self, token, x, user=None):
        return services.motion_for(self.campaign.pk, (user or self.player).pk, str(self.scene.pk),
                                   [{"id": str(token.pk), "gridX": x, "gridY": 1, "version": token.version}])

    def test_a_drag_is_followed_only_while_both_places_are_in_sight(self):
        self.assertEqual(len(self.motion(self.near, 1.5)), 1)
        self.assertEqual(self.motion(self.near, 5), [])
        self.assertEqual(self.motion(self.unseen, 2), [], "Its saved place is still out of sight")
        self.assertEqual(self.motion(self.unseen, 6), [])
        self.assertEqual(len(self.motion(self.token, 5)), 1, "The member's own token always moves")
        self.assertEqual(len(self.motion(self.unseen, 6, self.gm)), 1)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}},
                   ALLOWED_HOSTS=["testserver"])
class SocketTests(SightScene, TransactionTestCase):
    """What crosses a real socket when doors, lights and tokens change."""
    socket = sockets.SocketTests.socket

    def setUp(self):
        super().setUp()
        self.cookies, self.sockets = {}, []
        for user in (self.gm, self.player):
            client = Client()
            client.force_login(user)
            name = settings.SESSION_COOKIE_NAME
            self.cookies[user.pk] = f"{name}={client.cookies[name].value}".encode()
        self.door = self.wall(3, kind="door")
        self.unseen = self.enemy(5)

    async def joined(self, user):
        socket = self.socket(user)
        self.assertTrue((await socket.connect(timeout=5))[0])
        for kind, payload in (("maps.layers", {"mapId": str(self.scene.pk)}), ("tokens.sync", {"mapId": str(self.scene.pk)}),
                              ("resources.sync", {"module": "combat", "sceneId": str(self.scene.pk)})):
            await socket.send_json_to({"type": kind, "payload": payload})
        return socket, await self.collect(socket)

    async def collect(self, socket, seconds=.8):
        frames, end = [], asyncio.get_running_loop().time() + seconds
        while asyncio.get_running_loop().time() < end:
            if await socket.receive_nothing(timeout=.05, interval=.01):
                continue
            message = await socket.receive_json_from(timeout=1)
            if message["type"] == "session.ping":
                await socket.send_json_to({"type": "session.pong"})
            else:
                frames.append(message)
        return frames

    def map_command(self, area, action, **data):
        return maps.command(self.campaign.pk, self.gm.pk, "objects", {
            "mapId": str(self.scene.pk), "area": area, "action": action, "data": data}, uuid.uuid4())

    def token_command(self, action, data, user=None):
        return services.command(self.campaign.pk, (user or self.gm).pk, action,
                                {"mapId": str(self.scene.pk), **data}, uuid.uuid4())

    def holds(self, frames, token):
        return str(token.pk) in json.dumps(frames)

    async def test_an_unseen_movement_reaches_the_player_in_no_form(self):
        sound = await db(Track.objects.create)(campaign=self.campaign, name="Rain", duration=60, loop=True)
        playing = {"trackId": str(sound.pk), "status": "playing", "position": 0, "startedAt": 0,
                   "loop": True, "volume": .5, "playId": "one"}
        await db(Playback.objects.create)(scene=self.scene, data={"ambient": [playing]})
        moves, received = {}, {}
        for user in (self.gm, self.player):
            socket, _ = await self.joined(user)
            try:
                await socket.send_json_to({"type": "api.watch", "payload": {}})
                await socket.send_json_to({"type": "resources.sync", "payload": {
                    "module": "audio", "sceneId": str(self.scene.pk)}})
                await self.collect(socket)
                await db(self.unseen.refresh_from_db)()
                await db(self.token_command)("move", {"id": str(self.unseen.pk), "gridX": 5, "gridY": self.unseen.grid_y + 1,
                                                      "expectedVersion": self.unseen.version})
                received[user.pk] = await self.collect(socket)
                await db(self.token.refresh_from_db)()
                await db(self.token_command)("move", {"id": str(self.token.pk), "gridX": 1, "gridY": self.token.grid_y + 1,
                                                      "expectedVersion": self.token.version})
                moves[user.pk] = [f["payload"]["domain"] for f in await self.collect(socket) if f["type"] == "api.changed"]
            finally:
                await socket.disconnect()
        self.assertEqual(received[self.player.pk], [])
        self.assertIn("tokens", [f["payload"].get("domain") for f in received[self.gm.pk]])
        # A movement the player does see still notifies the modules.
        self.assertIn("tokens", moves[self.player.pk])

    async def audience(self):
        """The GM, a player with a token, one elsewhere, one without a token and a streamer."""
        def create():
            people = {"gm": self.gm, "seer": self.player}
            for name in ("far", "bare"):
                people[name] = User.objects.create_user(email=f"{name}@example.test", name=name, password="password-long-enough")
                Membership.objects.create(campaign=self.campaign, user=people[name], role="player")
            streamer.issue(self.gm, self.campaign.pk)
            people["streamer"] = Membership.objects.get(campaign=self.campaign, role="streamer").user
            for name in ("far", "bare", "streamer"):
                client = Client()
                client.force_login(people[name])
                cookie = settings.SESSION_COOKIE_NAME
                self.cookies[people[name].pk] = f"{cookie}={client.cookies[cookie].value}".encode()
            actor = Actor.objects.create(campaign=self.campaign, name="Far", data=fixtures.normalize({}),
                                         permissions={str(people["far"].pk): "owner"})
            Token.objects.create(scene=self.scene, actor=actor, grid_x=1, grid_y=3, vision_enabled=True)
            return people
        people, joined = await db(create)(), {}
        for name, user in people.items():
            joined[name], _ = await self.joined(user)
            await joined[name].send_json_to({"type": "actors.sync", "payload": {}})
            await joined[name].send_json_to({"type": "resources.sync", "payload": {
                "module": "audio", "sceneId": str(self.scene.pk)}})
            await joined[name].send_json_to({"type": "api.watch", "payload": {}})
        await self.gathered(joined, .8)
        return joined

    async def gathered(self, joined, seconds=.5):
        """What every member received meanwhile, except the periodic presence roster."""
        frames = await asyncio.gather(*(self.collect(socket, seconds) for socket in joined.values()))
        return {name: [frame for frame in rows if frame["type"] != "table.presence"]
                for name, rows in zip(joined, frames, strict=True)}

    async def unseen_life(self, x, hidden=False):
        """Run every kind of change on a token; answers what each member received for each."""
        joined, received = await self.audience(), {}

        async def step(name, call):
            result = await db(call)()
            received[name] = await self.gathered(joined)
            return result

        def token():
            return Token.objects.select_related("actor").get(pk=self.subject)

        def sheet():
            row = token()
            source = row.actor if row.linked else row
            return actors.command(self.campaign.pk, self.gm.pk, "sheet.save", {
                "tokenId": str(row.pk), "actorId": str(row.actor_id), "name": row.actor.name, "version": row.actor.version,
                "sheetVersion": source.sheet_version, "data": services.data(row)}, uuid.uuid4())

        def mark(value):
            return death_markers.apply(member(self.campaign.pk, self.gm.pk), [token()],
                                       dict(death_markers.DEFAULTS) if value else None, uuid.uuid4())

        try:
            actor = await step("actor", lambda: actors.command(
                self.campaign.pk, self.gm.pk, "actor.create", {"name": "Lurker", "data": {}}, uuid.uuid4())["id"])
            created = await step("place", lambda: self.token_command("place", {"actorId": actor, "gridX": x, "gridY": 1}))
            self.subject = created["createdIds"][0]
            select = {"tokenIds": [self.subject]}
            if hidden:
                await db(self.token_command)("hidden", {**select, "hidden": True})
                await self.gathered(joined)
            await step("move", lambda: self.token_command("move", {
                "id": self.subject, "gridX": x, "gridY": 2, "expectedVersion": token().version}))
            await step("configure", lambda: self.token_command("configure", {
                **select, "values": {"rotation": 90}, "expectedVersion": token().version}))
            await step("vision", lambda: self.token_command("vision", {**select, "enabled": True, "range": 3}))
            await step("sheet", sheet)
            await step("dead", lambda: mark(True))
            await step("alive", lambda: mark(False))
            await step("condition", lambda: self.token_command("condition-add", {
                **select, "label": "Prone", "kind": "negative", "visibility": "everyone"}))
            await step("condition-gone", lambda: self.token_command("condition-remove", {
                **select, "conditionId": token().conditions[0]["condition_id"]}))
            copies = await step("duplicate", lambda: self.token_command("duplicate", select))
            await step("remove", lambda: self.token_command("remove", {"tokenIds": copies["createdIds"]}))
            await step("actor-delete", lambda: actors.command(
                self.campaign.pk, self.gm.pk, "actor.delete", {"id": actor}, uuid.uuid4()))
        finally:
            for socket in joined.values():
                await socket.disconnect()
        return received

    def assert_silent(self, received):
        for name, by_member in received.items():
            for who, frames in by_member.items():
                with self.subTest(change=name, member=who):
                    if who == "gm":
                        self.assertIn("api.changed", [frame["type"] for frame in frames])
                    else:
                        self.assertEqual(frames, [])

    async def test_nothing_that_happens_behind_a_wall_reaches_players_or_modules(self):
        self.assert_silent(await self.unseen_life(5))

    async def test_nothing_that_happens_to_a_hidden_token_reaches_players_or_modules(self):
        received = await self.unseen_life(2, hidden=True)
        del received["place"]  # In sight until the GM hides it.
        self.assert_silent(received)

    async def test_changes_to_a_token_in_sight_still_reach_players_and_modules(self):
        for name, by_member in (await self.unseen_life(0)).items():
            if name == "actor":
                continue
            with self.subTest(change=name):
                domains = [frame["payload"]["domain"] for frame in by_member["seer"] if frame["type"] == "api.changed"]
                self.assertIn("tokens", domains)

    async def test_placing_an_unseen_copy_leaves_the_visible_token_as_it_was(self):
        near = await db(self.enemy)(2)
        socket, _ = await self.joined(self.player)
        try:
            await socket.send_json_to({"type": "api.watch", "payload": {}})
            await self.collect(socket, .3)
            await db(self.token_command)("place", {"actorId": str(near.actor_id), "gridX": 6, "gridY": 1})
            self.assertEqual(await self.collect(socket), [])
            await db(self.token_command)("duplicate", {"tokenIds": [str(near.pk)]})
            self.assertEqual(await self.collect(socket), [])
        finally:
            await socket.disconnect()

    async def test_folding_keeps_what_each_commit_touched(self):
        from gravewright.realtime.consumers import TableConsumer
        def folded(*extras):
            consumer = TableConsumer()
            events = [{"type": "room.changes", "refresh": ["tokens"], "revision": number, **extra}
                      for number, extra in enumerate(extras, 1)]
            consumer.last_queued = events[0]
            for event in events[1:]:
                self.assertTrue(consumer.merge_changes(event))
            return {key: events[0].get(key) for key in ("about", "state_only")}
        one, two = {"about": {"tokens": ["a"]}}, {"about": {"tokens": ["b"], "actors": ["c"]}}
        self.assertEqual(folded(one, two), {"about": {"tokens": ["a", "b"], "actors": ["c"]}, "state_only": None})
        self.assertEqual(folded({"state_only": True}, one), {"about": {"tokens": ["a"], "actors": []}, "state_only": None})
        self.assertEqual(folded({"state_only": True}, {"state_only": True}), {"about": None, "state_only": True})
        self.assertEqual(folded(one, {}), {"about": None, "state_only": None})
        self.assertEqual(folded({}, one), {"about": None, "state_only": None})

    async def test_a_door_reveals_and_removes_the_token_behind_it(self):
        socket, first = await self.joined(self.player)
        try:
            self.assertFalse(self.holds(first, self.unseen))
            await db(self.map_command)("walls", "door", wall_id=str(self.door.pk), door_state="open")
            opened = [f["payload"] for f in await self.collect(socket) if f["type"] == "tokens.state"]
            self.assertEqual([row["id"] for row in opened[0]["upserts"]["tokens"]], [str(self.unseen.pk)])
            await db(self.map_command)("walls", "door", wall_id=str(self.door.pk), door_state="closed")
            closed = [f["payload"] for f in await self.collect(socket) if f["type"] == "tokens.state"]
            self.assertEqual(closed[0]["removes"]["tokens"], [str(self.unseen.pk)])
            await db(self.token_command)("move", {"id": str(self.unseen.pk), "gridX": 6, "gridY": 1,
                                                  "expectedVersion": self.unseen.version})
            self.assertFalse(self.holds(await self.collect(socket), self.unseen))
        finally:
            await socket.disconnect()

    async def test_scene_darkness_and_reconnection_follow_the_same_rule(self):
        socket, _ = await self.joined(self.player)
        try:
            await db(self.map_command)("lighting", "update", mode="dynamic", darkness=1, lights_out=False,
                                      remember_exploration=False, restrict_gm_movement=False)
            self.assertTrue(self.holds(await self.collect(socket), self.unseen))
            await db(self.map_command)("lighting", "update", mode="dynamic", darkness=1, lights_out=True,
                                      remember_exploration=False, restrict_gm_movement=False)
            removed = [f["payload"] for f in await self.collect(socket) if f["type"] == "tokens.state"]
            self.assertEqual(removed[0]["removes"]["tokens"], [str(self.unseen.pk)])
        finally:
            await socket.disconnect()
        socket, again = await self.joined(self.player)
        await socket.disconnect()
        self.assertFalse(self.holds(again, self.unseen))
        self.assertTrue(self.holds(again, self.token))

    async def test_the_gm_is_warned_while_the_protection_is_off_and_players_are_not(self):
        with override_settings(TOKEN_SIGHT_ENABLED=False):
            for user, expected in ((self.gm, ["off"]), (self.player, [])):
                socket, frames = await self.joined(user)
                await socket.disconnect()
                self.assertEqual([f["payload"]["status"] for f in frames if f["type"] == "tokens.sight"], expected)
        socket, frames = await self.joined(self.gm)
        await socket.disconnect()
        self.assertNotIn("tokens.sight", [f["type"] for f in frames])
