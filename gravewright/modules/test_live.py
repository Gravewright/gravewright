"""Live data reaches its audience and leaves no trace for anyone else."""
import json
import uuid
from datetime import timedelta
from unittest.mock import AsyncMock, patch

from asgiref.sync import async_to_sync, sync_to_async
from django.core.files.base import ContentFile
from django.test import Client, TestCase
from django.utils import timezone

from gravewright.accounts.models import User
from gravewright.actors.models import Asset
from gravewright.campaigns.models import Membership
from gravewright.maps.models import Scene
from gravewright.realtime import dispatch, projections
from gravewright.realtime.consumers import TableConsumer
from gravewright.tokens import services as tokens
from gravewright.tokens.test_visibility import SightScene

from . import live
from .models import LiveEntry, ModuleSet, Package
from .packages import CONTRACT, host

MODULE = "example.live"


def activate(campaign, *modules, sdk=">=1.0.0 <2.0.0"):
    """Turn declared modules on without archives; their code never runs here."""
    selected = {}
    for module_id in modules:
        Package.objects.update_or_create(module_id=module_id, version="1.0.0", defaults={
            "digest": "0" * 64, "record": {},
            "manifest": {"id": module_id, "name": module_id, "version": "1.0.0", "entry": "main.js",
                         "sdk": {"requires": sdk, "tested": "1.0.0"}}})
        selected[module_id] = "1.0.0"
    row, _ = ModuleSet.objects.update_or_create(campaign=campaign, defaults={
        "modules": selected, "revision": uuid.uuid4().hex})
    return row.revision


class LiveCase(SightScene, TestCase):
    """A dark scene: the player's token at column 1, an enemy behind a wall at column 5."""

    def setUp(self):
        super().setUp()
        self.scene.visibility = "players"
        self.scene.save()
        self.wall(3)
        self.far, self.near = self.enemy(5), self.enemy(2)
        self.other = self.join("other", "player")
        self.watcher = self.join("watcher", "streamer")
        for patcher in (patch.object(live, "pace", live.Pace(1000)),
                        patch("gravewright.campaigns.streamer.active", return_value=True)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.revision = activate(self.campaign, MODULE)

    def join(self, name, role):
        user = User.objects.create_user(email=f"{name}-live@example.test", password="a-long-password", name=name)
        Membership.objects.create(campaign=self.campaign, user=user, role=role)
        return user

    def post(self, action, name="note", user=None, module=MODULE, listed=False, **data):
        client = Client()
        client.force_login(user or self.gm)
        return client.post(f"/api/tables/{self.campaign.pk}/modules/{module}/live", json.dumps(
            {"action": action, "name": name, "list": listed, "moduleSetRevision": self.revision, **data}),
            content_type="application/json")

    def write(self, action, name="note", **data):
        response = self.post(action, name, **data)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["value"]

    def set(self, value, audience=None, **data):
        return self.write("set", value=value, audience=audience, expectedRevision=None, **data)

    def receives(self, user):
        return [row["value"] for row in live.state(self.campaign.pk, user.pk)["entries"]]


class AudienceTests(LiveCase):
    def assertReaders(self, audience, *readers):
        LiveEntry.objects.all().delete()
        self.set("secret", audience)
        for name in ("gm", "player", "other", "watcher"):
            with self.subTest(audience=audience, reader=name):
                self.assertEqual(self.receives(getattr(self, name)), ["secret"] if name in readers else [])

    def test_each_audience_reaches_only_its_readers(self):
        self.assertReaders(None, "gm")
        self.assertReaders("gm", "gm")
        self.assertReaders("everyone", "gm", "player", "other", "watcher")
        self.assertReaders({"players": [str(self.other.pk)]}, "gm", "other")
        self.assertReaders({"scene": str(self.scene.pk)}, "gm", "player", "other", "watcher")
        self.assertReaders({"scene": str(Scene.objects.create(
            campaign=self.campaign, name="Other", width=10, height=10).pk)}, "gm")

    def test_a_token_audience_follows_walls_darkness_and_hiding(self):
        # Members without a token there see nothing in total darkness.
        self.assertReaders({"seesToken": str(self.token.pk)}, "gm", "player")
        self.assertReaders({"seesToken": str(self.near.pk)}, "gm", "player")
        self.assertReaders({"seesToken": str(self.far.pk)}, "gm")
        self.near.hidden = True
        self.near.save()
        self.assertReaders({"seesToken": str(self.near.pk)}, "gm")

    def test_only_the_gm_learns_the_audience(self):
        self.set("x", {"players": [str(self.player.pk)]})
        self.assertNotIn("audience", live.state(self.campaign.pk, self.player.pk)["entries"][0])
        self.assertEqual(live.state(self.campaign.pk, self.gm.pk)["entries"][0]["audience"],
                         {"players": [str(self.player.pk)]})

    def test_a_removed_token_takes_its_entries_along(self):
        self.set("x", {"seesToken": str(self.near.pk)})
        self.near.delete()
        self.assertEqual(self.receives(self.gm), [])
        self.write("clear", "unrelated")
        self.assertEqual(LiveEntry.objects.count(), 0)

    def test_foreign_and_malformed_audiences_are_refused(self):
        for audience, status in ((
                {"seesToken": str(uuid.uuid4())}, 404), ({"scene": str(uuid.uuid4())}, 404),
                ({"players": [str(uuid.uuid4())]}, 404), ({"players": []}, 400), ("all", 400),
                ({"scene": str(self.scene.pk), "seesToken": str(self.token.pk)}, 400), (["gm"], 400)):
            with self.subTest(audience=audience):
                self.assertEqual(self.post("set", value=1, audience=audience, expectedRevision=None).status_code, status)
        self.assertEqual(LiveEntry.objects.count(), 0)


class TrafficTests(LiveCase):
    """What crosses the socket, rather than what a page would show."""

    def follow(self, user):
        consumer = TableConsumer()
        consumer.campaign_id, consumer.user_id = self.campaign.pk, user.pk
        consumer.member = Membership.objects.get(campaign=self.campaign, user=user)
        consumer.api_watching, consumer.token_map_id = True, str(self.scene.pk)
        consumer.emit, consumer.authorized = AsyncMock(return_value=True), AsyncMock(return_value=True)
        return consumer

    def deliver(self, consumer, refresh=("live",)):
        consumer.emit.reset_mock()
        with patch("gravewright.realtime.consumers.db", sync_to_async):
            async_to_sync(consumer.deliver_changes)(refresh, {"state_only": True})
        return [call.args for call in consumer.emit.await_args_list if call.args[0] == "live.state"]

    def test_the_speech_of_an_unseen_token_never_crosses_the_players_socket(self):
        player, gm = self.follow(self.player), self.follow(self.gm)
        first = self.deliver(player)
        self.assertEqual(first[0][1]["entries"], [])
        self.write("add", "speech", listed=True, value={"text": "The vault is open"},
                   audience={"seesToken": str(self.far.pk)})
        self.assertEqual(self.deliver(player), [])
        self.assertIn("The vault is open", json.dumps(self.deliver(gm)))
        # It arrives when the token comes into sight, and leaves with it.
        tokens.Token.objects.filter(pk=self.far.pk).update(grid_x=2, grid_y=2)
        self.assertIn("The vault is open", json.dumps(self.deliver(player)))
        tokens.Token.objects.filter(pk=self.far.pk).update(grid_x=5)
        gone = self.deliver(player)
        self.assertEqual(list(gone[0][1]["removes"]), ["entries"])
        self.assertNotIn("The vault", json.dumps(gone))

    def test_a_page_rebuilds_the_state_from_what_it_received(self):
        player = self.follow(self.player)
        state = self.deliver(player)[0][1]
        first = self.write("add", "speech", listed=True, value=1, audience="everyone")
        self.write("add", "speech", listed=True, value=2, audience="everyone")
        for change in (lambda: None, lambda: self.write("update", "speech", listed=True, id=first["id"], value=3,
                                                         expectedRevision=1),
                       lambda: self.write("remove", "speech", listed=True, id=first["id"])):
            change()
            for _, frame in self.deliver(player):
                state = projections.apply(state, frame) if frame.get("delta") else frame
            self.assertEqual(state, live.state(self.campaign.pk, self.player.pk))
        self.assertEqual([row["value"] for row in state["entries"]], [2])

    def test_moves_read_live_data_again_only_while_something_follows_the_board(self):
        def refreshed():
            with patch.object(dispatch, "send") as send, self.captureOnCommitCallbacks(execute=True):
                dispatch.changed(self.campaign.pk, self.gm.pk, "tokens", "move", uuid.uuid4())
            return send.call_args.args[1]["refresh"]
        self.assertNotIn("live", refreshed())
        self.set("x", "everyone")
        self.assertNotIn("live", refreshed())
        self.write("add", "speech", listed=True, value=1, audience={"seesToken": str(self.near.pk)})
        self.assertEqual(refreshed()[-1], "live")

    def test_a_write_announces_live_data_alone(self):
        with patch.object(dispatch, "send") as send, self.captureOnCommitCallbacks(execute=True):
            self.set("x", "gm")
        event = send.call_args.args[1]
        self.assertEqual((event["refresh"], event["resource"]), (["live"], "live"))
        self.assertIsInstance(event["revision"], int)


class WriteTests(LiveCase):
    def test_only_the_gm_writes(self):
        for user in (self.player, self.watcher):
            for action in ("set", "clear"):
                extra = {"value": 1, "expectedRevision": None} if action == "set" else {}
                self.assertEqual(self.post(action, user=user, **extra).status_code, 403)
        outsider = User.objects.create_user(email="outsider@example.test", password="a-long-password", name="Out")
        self.assertIn(self.post("read", user=outsider).status_code, (403, 404))

    def test_two_writers_meet_a_conflict_instead_of_losing_a_change(self):
        first = self.set({"step": 1})
        self.assertEqual(first["revision"], 1)
        self.assertEqual(self.post("set", value={"step": 9}, expectedRevision=None).status_code, 409)
        self.assertEqual(self.write("set", value={"step": 2}, expectedRevision=1)["revision"], 2)
        self.assertEqual(self.post("set", value={"step": 9}, expectedRevision=1).status_code, 409)
        self.assertEqual(self.receives(self.gm), [{"step": 2}])

    def test_an_update_keeps_the_audience_it_does_not_name(self):
        row = self.write("add", listed=True, value=1, audience="everyone")
        self.write("update", listed=True, id=row["id"], value=2, expectedRevision=1)
        self.assertEqual(self.receives(self.player), [2])
        self.write("update", listed=True, id=row["id"], value=3, expectedRevision=2, audience="gm")
        self.assertEqual(self.receives(self.player), [])

    def test_lists_and_values_do_not_mix(self):
        for action, listed in (("add", False), ("update", False), ("set", True)):
            data = {"id": str(uuid.uuid4())} if action == "update" else {}
            if action != "add":
                data["expectedRevision"] = None
            self.assertIn(self.post(action, listed=listed, value=1, **data).status_code, (400, 404))

    def test_entries_expire(self):
        self.write("add", listed=True, value="brief", audience="everyone", expires=8000)
        self.write("add", listed=True, value="lasting", audience="everyone")
        self.assertEqual(self.receives(self.player), ["brief", "lasting"])
        later = timezone.now() + timedelta(seconds=9)
        with patch("gravewright.modules.live.timezone.now", return_value=later):
            self.assertEqual(self.receives(self.player), ["lasting"])
        # A page may see a value end a moment before the server does, and write the next one.
        self.write("set", value="ending", audience="everyone", expires=900, expectedRevision=None)
        self.write("set", value="next", audience="everyone", expectedRevision=None)
        self.assertIn("next", self.receives(self.player))
        self.assertEqual(self.post("set", value="other", expectedRevision=None).status_code, 409)
        for value in (0, -1, True, "soon", 10 ** 12):
            self.assertEqual(self.post("add", listed=True, value=1, expires=value).status_code, 400)

    def test_limits_answer_with_their_own_code(self):
        limits = CONTRACT["modules"]["limits"]
        response = self.post("set", value="x" * limits["liveValueBytes"], expectedRevision=None)
        self.assertEqual((response.status_code, response.json()["error"]), (429, "limit"))
        self.assertIn("A live value takes", response.json()["message"])
        with patch.dict(live.LIMITS, {"liveItems": 1}):
            self.write("add", listed=True, value=1)
            self.assertEqual(self.post("add", listed=True, value=1).json()["error"], "limit")
        with patch.dict(live.LIMITS, {"liveTotalBytes": 10}):
            self.assertEqual(self.post("set", value="more than that", expectedRevision=None).json()["error"], "limit")

    def test_the_pace_belongs_to_the_gm(self):
        with patch.object(live, "pace", live.Pace(1)):
            self.assertEqual(self.post("clear", user=self.player).status_code, 403)
            self.assertEqual(self.post("clear").status_code, 200)
            self.assertEqual(self.post("clear").json()["error"], "limit")

    def test_a_module_turned_off_keeps_its_data_and_shares_none(self):
        self.set("kept", "everyone")
        self.revision = activate(self.campaign, "example.other")
        self.assertEqual(self.receives(self.gm), [])
        self.assertEqual(self.post("clear").status_code, 409)
        self.revision = activate(self.campaign, MODULE, "example.other")
        self.assertEqual(self.receives(self.player), ["kept"])
        # Neither reads nor clears what belongs to another module.
        self.assertEqual(self.write("read", module="example.other"), [])
        self.write("clear", module="example.other")
        self.assertEqual(self.receives(self.player), ["kept"])


class ImageTests(LiveCase):
    def setUp(self):
        super().setUp()
        Asset.objects.create(campaign=self.campaign, actor=self.near.actor, kind="portrait", name="secret-name.png",
                             file=ContentFile(b"picture", name="secret-name.png"))

    def get(self, url, user):
        client = Client()
        client.force_login(user)
        response = client.get(url)
        return response.status_code, b"".join(response.streaming_content) if response.streaming else b""

    def test_a_picture_opens_for_the_audience_while_the_entry_lasts(self):
        marker = {"$image": {"actor": str(self.near.actor_id)}}
        url = self.set({"image": marker}, {"players": [str(self.player.pk)]})["value"]["image"]
        self.assertEqual(self.receives(self.player), [{"image": url}])
        self.assertNotIn("secret-name", url)
        self.assertNotIn(str(self.near.actor_id), url)
        self.assertEqual(self.get(url, self.player), (200, b"picture"))
        for user in (self.other, self.watcher):
            self.assertEqual(self.get(url, user)[0], 404)
        # Writing the received value back keeps the same picture.
        again = self.write("set", value={"image": url, "step": 2}, expectedRevision=1)
        self.assertEqual(again["value"]["image"], url)
        self.assertEqual(self.get(url, self.player)[0], 200)
        self.write("clear")
        self.assertEqual(self.get(url, self.gm)[0], 404)

    def test_unknown_pictures_are_refused(self):
        for marker, status in (({"actor": str(uuid.uuid4())}, 404), ({"file": "x"}, 400), ("x", 400)):
            self.assertEqual(self.post("set", value={"$image": marker}, expectedRevision=None).status_code, status)


class ActivationTests(LiveCase):
    def test_a_module_for_another_api_is_listed_and_never_started(self):
        activate(self.campaign, MODULE, sdk=">=1.4.0 <2.0.0")
        descriptor, = host().state(self.campaign.pk)["modules"]
        self.assertEqual(descriptor, {"id": MODULE, "version": "1.0.0", "incompatible": ">=1.4.0 <2.0.0"})
        self.assertEqual(live.running(self.campaign.pk), set())

    def test_replacement_choices_of_the_previous_api_are_left_out(self):
        ModuleSet.objects.update(replacements={"actor.sheet": MODULE, "sheet": MODULE})
        self.assertEqual(host().state(self.campaign.pk)["replacements"], {"sheet": MODULE})
