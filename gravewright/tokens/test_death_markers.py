"""The death marker API: who may change it, what is stored and who learns about it."""

import json
import uuid
from unittest.mock import patch

from channels.db import database_sync_to_async as db
from django.test import Client, TestCase, override_settings

from api import tokens as api
from gravewright.accounts.models import User
from gravewright.campaigns import system_api
from gravewright.campaigns.models import Campaign, Membership
from gravewright.combat.models import Encounter
from gravewright.maps.models import MapAsset, Scene
from gravewright.maps.services import MapError, member
from gravewright.modules import tests as module_fixtures
from gravewright.realtime.tests import test_sockets
from gravewright.realtime.tests.recipients import Recipient
from gravewright.table.tests import test_modules as fixtures

from . import death_markers, services
from .models import DeathMarkerPreference, Token

FAST = dict(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"], ALLOWED_HOSTS=["testserver"])
SKULL = "icon:game-icons/sbed/death-skull"


@override_settings(**FAST)
class DeathMarkerTests(TestCase):
    setUp = fixtures.TableModuleTests.setUp
    command = fixtures.TableModuleTests.command
    combat = fixtures.TableModuleTests.state

    def set(self, *rows, user=None, request_id=None, **options):
        return api.death_marker.set(self.campaign.pk, (user or self.gm).pk, [str(row.pk) for row in rows],
                                    options, request_id=request_id or uuid.uuid4())

    def clear(self, *rows, user=None, **kwargs):
        return api.death_marker.clear(self.campaign.pk, (user or self.gm).pk, [str(row.pk) for row in rows],
                                      request_id=uuid.uuid4(), **kwargs)

    def get(self, *rows, user=None):
        return api.death_marker.get(self.campaign.pk, (user or self.gm).pk, [str(row.pk) for row in rows])["markers"]

    def other(self, **values):
        return Token.objects.create(scene=self.scene, actor=self.actor, linked=False,
                                    snapshot=self.actor.data, **values)

    def denied(self, code, call, *args, **kwargs):
        with self.assertRaises(MapError) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.code, code, str(caught.exception))

    def events(self, call):
        with patch("gravewright.realtime.dispatch.send") as send, self.captureOnCommitCallbacks(execute=True):
            result = call()
        sent = [entry.args[1] for entry in send.call_args_list]
        return result, [entry for entry in sent if entry["type"] == "room.death_marker"], sent

    def test_defaults_options_and_clear(self):
        key = str(self.token.pk)
        self.assertEqual(self.get(self.token), {key: None})
        result = self.set(self.token)
        self.assertEqual(result["changed"], [key])
        self.assertEqual({k: result["markers"][key][k] for k in ("icon", "scale", "grayscale", "label")},
                         {"icon": SKULL, "scale": 0.6, "grayscale": True, "label": None})
        custom = self.set(self.token, icon="icon:game-icons/lorc/tombstone", scale=0.3, grayscale=False, label=" Ruined ")
        self.assertEqual((custom["markers"][key]["scale"], custom["markers"][key]["label"]), (0.3, "Ruined"))
        self.assertTrue(custom["markers"][key]["iconUrl"].endswith("lorc/tombstone.svg"))
        # Omitted options return to their defaults instead of keeping the previous call's.
        self.assertEqual(self.set(self.token)["markers"], result["markers"])
        self.assertEqual(self.clear(self.token), {"markers": {key: None}, "changed": [key]})

    def test_repeated_calls_change_and_announce_nothing(self):
        self.set(self.token, label="Down")
        version = Token.objects.get(pk=self.token.pk).version
        result, events, sent = self.events(lambda: self.set(self.token, label="Down"))
        self.assertEqual((result["changed"], sent), ([], []))
        self.clear(self.token)
        _, _, sent = self.events(lambda: self.clear(self.token))
        self.assertEqual(sent, [])
        self.assertEqual(Token.objects.get(pk=self.token.pk).version, version + 1)

    def test_retry_returns_the_first_result_and_foreign_request_ids_conflict(self):
        request_id = uuid.uuid4()
        first = self.set(self.token, request_id=request_id)
        self.clear(self.token)
        self.assertEqual(self.set(self.token, request_id=request_id), first)
        self.assertIsNone(self.get(self.token)[str(self.token.pk)])
        services.command(self.campaign.pk, self.gm.pk, "hidden",
                         {"mapId": str(self.scene.pk), "tokenIds": [str(self.token.pk)], "hidden": False}, other := uuid.uuid4())
        self.denied("conflict", self.set, self.token, request_id=other)

    def test_every_token_or_none(self):
        second = self.other()
        self.assertEqual(len(self.set(self.token, second)["changed"]), 2)
        self.clear(self.token, second)
        elsewhere = Campaign.objects.create(owner=self.gm, name="Elsewhere")
        Membership.objects.create(campaign=elsewhere, user=self.gm, role="gm")
        foreign = Token.objects.create(actor=self.actor, scene=Scene.objects.create(
            campaign=elsewhere, name="Other", width=100, height=100))
        missing = Token(pk=uuid.uuid4())
        for bad in (foreign, missing):
            self.denied("not_found", self.set, self.token, bad)
            self.denied("not_found", self.get, self.token, bad)
        self.assertIsNone(self.get(self.token)[str(self.token.pk)])
        for ids in ([], None, "x", [str(self.token.pk)] * 2, ["not-an-id"], [str(uuid.uuid4()) for _ in range(101)]):
            self.denied("invalid_data", api.death_marker.set, self.campaign.pk, self.gm.pk, ids, request_id=uuid.uuid4())

    def test_invalid_options_never_write(self):
        foreign = MapAsset.objects.create(campaign=Campaign.objects.create(owner=self.gm, name="Else"),
                                          name="x", file="x.png", width=1, height=1)
        for options in ({"scale": 0.1}, {"scale": 1.1}, {"scale": True}, {"scale": "0.5"}, {"scale": float("nan")},
                        {"grayscale": 1}, {"label": ""}, {"label": "x" * 81}, {"label": "a\nb"}, {"label": 3}, {"color": "red"},
                        {"icon": "https://example.test/skull.png"}, {"icon": "//example.test/a.svg"},
                        {"icon": "data:image/png;base64,AA"}, {"icon": "/game/map-assets/1"}, {"icon": "icon:../../x"},
                        {"icon": "icon:missing"}, {"icon": "asset:https://example.test"}, {"icon": f"asset:{foreign.pk}"},
                        {"icon": f"asset:{uuid.uuid4()}"}, {"icon": 5}, {"icon": ["icon:comigo/Skull"]}):
            with self.subTest(options=options):
                self.denied("invalid_data", self.set, self.token, **options)
        self.denied("invalid_data", api.death_marker.set, self.campaign.pk, self.gm.pk, [str(self.token.pk)], [1], request_id=uuid.uuid4())
        self.assertIsNone(self.get(self.token)[str(self.token.pk)])

    def test_players_read_visible_tokens_but_cannot_change_even_their_own(self):
        self.set(self.token)
        self.assertEqual(self.get(self.token, user=self.player)[str(self.token.pk)]["icon"], SKULL)
        self.denied("forbidden", self.clear, self.token, user=self.player)
        self.denied("forbidden", self.set, self.token, user=self.player)
        hidden = self.other(hidden=True)
        self.set(hidden)
        self.denied("not_found", self.get, self.token, hidden, user=self.player)

    def test_only_the_active_system_acts_for_a_player(self):
        enemy = self.other(hidden=True)
        system = services.resolve_system_id(self.campaign.system)
        _, events, _ = self.events(lambda: api.death_marker.set(
            self.campaign.pk, self.player.pk, [str(enemy.pk)], request_id=uuid.uuid4(), system_id=system))
        self.assertEqual(events[0]["origin"], {"type": "system"})
        self.assertIsNotNone(self.get(enemy)[str(enemy.pk)])
        self.denied("forbidden", self.clear, enemy, user=self.player, system_id="other-system")
        # Nothing a browser sends can claim the system's authority.
        client = Client()
        client.force_login(self.player)
        for payload in ({"tokenIds": [str(enemy.pk)], "system_id": system}, {"tokenIds": [str(self.token.pk)]}):
            response = client.post(f"/api/tables/{self.campaign.pk}/api", {"domain": "tokens", "method": "setDeathMarker",
                                   "payload": payload, "requestId": str(uuid.uuid4())}, content_type="application/json")
            self.assertGreaterEqual(response.status_code, 400, response.content)
        self.assertIsNone(self.get(self.token)[str(self.token.pk)])

    def test_system_operations_are_attributed_to_the_system(self):
        system = services.resolve_system_id(self.campaign.system)

        def handler(campaign_id, user_id, payload, request_id, scene_id):
            return api.death_marker.set(campaign_id, user_id, [str(self.token.pk)], request_id=request_id)
        with patch.dict(system_api._providers, {system: {"fell": {"effect": "write", "handler": handler}}}):
            _, events, _ = self.events(lambda: system_api.call(self.campaign.pk, self.gm.pk, "fell", {}, uuid.uuid4()))
        self.assertEqual(events[0]["origin"], {"type": "system"})

    def test_two_tokens_of_one_actor_are_independent_and_copies_start_alive(self):
        twin = self.other()
        self.set(self.token)
        self.assertIsNone(self.get(twin)[str(twin.pk)])
        result = services.command(self.campaign.pk, self.gm.pk, "duplicate",
                                  {"mapId": str(self.scene.pk), "tokenIds": [str(self.token.pk)]}, uuid.uuid4())
        copy = next(row for row in result["tokens"] if row["id"] == result["createdIds"][0])
        self.assertIsNone(copy["deathMarker"])

    def test_combat_reads_and_writes_the_same_state_and_stop_keeps_it(self):
        twin = self.other()
        for row in (self.token, twin):
            state = self.command("combat", "add", {"sceneId": str(self.scene.pk), "tokenId": str(row.pk),
                                                   "version": self.combat("combat").get("version", 1)})
        state = self.command("combat", "start", {"sceneId": str(self.scene.pk), "version": state["version"]})
        self.set(twin, label="Ruined")
        row = self.combat("combat", self.player)["combatants"][1]
        self.assertEqual((row["defeated"], row["death_marker"]["label"]), (True, "Ruined"))
        self.assertFalse(self.combat("combat")["combatants"][0]["defeated"])
        state = self.command("combat", "next", {"sceneId": str(self.scene.pk), "version": state["version"]})
        self.assertEqual((state["turn"], state["round"]), (0, 2))  # The marked token's turn is skipped.

        def toggle(token, defeated, state):
            return self.command("combat", "toggle", {"sceneId": str(self.scene.pk), "tokenId": str(token.pk),
                                                     "defeated": defeated, "version": state["version"]})
        state = toggle(twin, True, state)
        self.assertEqual(self.get(twin)[str(twin.pk)]["label"], "Ruined")
        state = toggle(self.token, True, state)
        self.assertIsNotNone(self.get(self.token)[str(self.token.pk)])
        state = toggle(twin, False, state)
        self.assertIsNone(self.get(twin)[str(twin.pk)])
        self.assertFalse(any("defeated" in row for row in Encounter.objects.get().combatants))
        self.command("combat", "stop", {"sceneId": str(self.scene.pk), "version": state["version"]})
        self.assertIsNotNone(self.get(self.token)[str(self.token.pk)])

    def test_a_participant_without_a_token_keeps_its_own_flag(self):
        scene = str(self.scene.pk)
        state = self.command("combat", "add", {"sceneId": scene, "actorId": str(self.actor.pk), "version": 1})
        state = self.command("combat", "toggle", {"sceneId": scene, "actorId": str(self.actor.pk), "defeated": True,
                                                  "version": state["version"]})
        self.assertEqual(state["combatants"][0]["death_marker"]["icon"], SKULL)
        self.assertTrue(Encounter.objects.get().combatants[0]["defeated"])
        self.assertIsNone(self.get(self.token)[str(self.token.pk)])

    def test_changing_scene_keeps_the_marker_and_reload_and_deltas_agree(self):
        hidden = self.other(hidden=True)
        who = member(self.campaign.pk, self.player.pk)
        before = services.rows(self.scene, who)
        self.set(self.token, hidden, label="SECRET_LABEL")
        after = services.rows(self.scene, who)
        self.assertEqual((before[0]["deathMarker"], after[0]["deathMarker"]["label"]), (None, "SECRET_LABEL"))
        self.assertEqual([row["id"] for row in after], [str(self.token.pk)])
        elsewhere = Scene.objects.create(campaign=self.campaign, name="Next", width=500, height=500)
        self.campaign.broadcast.scene = elsewhere
        self.campaign.broadcast.save()
        self.denied("not_found", self.get, self.token, user=self.player)
        self.assertIsNotNone(self.get(self.token)[str(self.token.pk)])

    def test_combat_hides_a_hidden_token_and_its_marker_from_players(self):
        hidden = self.other(hidden=True)
        Encounter.objects.create(scene=self.scene, active=True, round=1, combatants=[
            {"tokenId": str(row.pk), "initiative": 1, "hidden": False} for row in (self.token, hidden)])
        watcher = Recipient(self.campaign, self.player, self.scene)
        watcher.resource("combat")
        self.set(hidden, label="SECRET_LABEL")
        watcher.resource("combat")
        watcher.connect()
        watcher.resource("combat")
        self.assertNotIn("SECRET_LABEL", watcher.traffic())
        self.assertNotIn(str(hidden.pk), watcher.traffic())

    def test_change_events_reach_only_members_who_read_the_token(self):
        hidden = self.other(hidden=True)
        _, events, sent = self.events(lambda: self.set(self.token, hidden))
        self.assertEqual(len(events), 1)
        self.assertEqual(next(row for row in sent if row["type"] == "room.changes")["refresh"], ["tokens", "resources:combat"])
        event = {**events[0], "origin": {"type": "module", "moduleId": "secret.module"}}
        seen = death_markers.visible_changes(self.campaign.pk, self.player.pk, event)
        self.assertEqual(([row["tokenId"] for row in seen["changes"]], seen["origin"]), ([str(self.token.pk)], {"type": "module"}))
        everything = death_markers.visible_changes(self.campaign.pk, self.gm.pk, event)
        self.assertEqual((len(everything["changes"]), everything["origin"]["moduleId"]), (2, "secret.module"))
        only_hidden = {**event, "changes": [row for row in event["changes"] if row["tokenId"] == str(hidden.pk)]}
        self.assertIsNone(death_markers.visible_changes(self.campaign.pk, self.player.pk, only_hidden))

    def test_campaign_asset_is_downloadable_only_while_a_visible_token_shows_it(self):
        from django.core.files.base import ContentFile
        asset = MapAsset(campaign=self.campaign, name="Mark", width=1, height=1)
        asset.file.save("mark.png", ContentFile(b"png"))
        client = Client()
        client.force_login(self.player)
        status = lambda: client.get(f"/game/map-assets/{asset.pk}").status_code
        self.assertEqual(status(), 404)
        marker = self.set(self.token, icon=f"asset:{asset.pk}")["markers"][str(self.token.pk)]
        self.assertEqual((marker["iconUrl"], status()), (f"/game/map-assets/{asset.pk}", 200))
        Token.objects.filter(pk=self.token.pk).update(hidden=True)
        self.assertEqual(status(), 404)

    def test_campaign_mark_is_chosen_by_the_gm_and_redraws_default_markers(self):
        url = f"/api/containers/{self.campaign.pk}/death-marker"
        client = Client()
        self.assertEqual(client.get(url).status_code, 403)
        client.force_login(self.player)
        choice = {"icon": "icon:game-icons/lorc/tombstone", "requestId": str(uuid.uuid4())}
        self.assertEqual(client.post(url, choice, content_type="application/json").status_code, 403)
        self.assertEqual(client.get(url).json()["icon"], SKULL)
        client.force_login(self.gm)
        custom = self.other()
        self.set(self.token)
        self.set(custom, icon="icon:comigo/Skull")
        for bad in ({**choice, "icon": "https://example.test/x.svg"}, {**choice, "icon": "icon:game-icons/lorc/anvil"}, {"icon": SKULL}, []):
            self.assertEqual(client.post(url, bad, content_type="application/json").status_code, 400)
        _, _, sent = self.events(lambda: self.assertEqual(
            client.post(url, choice, content_type="application/json").status_code, 200))
        self.assertEqual(sent[0]["refresh"], ["tokens", "resources:combat"])
        markers = self.get(self.token, custom)
        self.assertEqual([row["icon"] for row in markers.values()], [choice["icon"], "icon:comigo/Skull"])
        self.assertEqual(death_markers.preference(self.campaign.pk)["icon"], choice["icon"])
        self.assertEqual(len(death_markers.CHOICES), 11)
        from pathlib import Path
        from django.contrib.staticfiles import finders
        for row in death_markers.preference(self.campaign.pk)["choices"]:
            self.assertTrue(Path(finders.find(row["url"].removeprefix("/static/"))).is_file(), row)

    def test_archives_keep_marks_and_adopt_older_defeated_flags(self):
        from gravewright.administration.archives import export_campaign, import_campaign, read_archive
        from gravewright.administration.test_clock_archives import ClockArchiveTests
        from gravewright.accounts.services import AuthError
        asset = MapAsset.objects.create(campaign=self.campaign, name="Mark", file="m.png", width=1, height=1)
        self.set(self.token, icon=f"asset:{asset.pk}", label="Ruined")
        DeathMarkerPreference.objects.create(campaign=self.campaign, icon="icon:comigo/Skull")
        Encounter.objects.create(scene=self.scene, combatants=[{"tokenId": str(self.token.pk), "initiative": 1, "hidden": False}])
        raw = export_campaign(self.campaign, include_files=False)
        clone = import_campaign(raw, self.gm, title="Cloned")
        copy = Token.objects.get(scene__campaign=clone)
        self.assertEqual(copy.death_marker["icon"], f"asset:{MapAsset.objects.get(campaign=clone).pk}")
        self.assertEqual(death_markers.campaign_icon(clone.pk), "icon:comigo/Skull")

        def older(data):
            data.pop("deathMarkerIcon")
            for row in data["records"]:
                if row["model"] == "gravewright_tokens.token":
                    row["fields"].pop("death_marker")
                if row["model"] == "gravewright_combat.encounter":
                    row["fields"]["combatants"][0]["defeated"] = True
        old = import_campaign(ClockArchiveTests.rewrite_archive(raw, older), self.gm, title="Older")
        self.assertEqual(Token.objects.get(scene__campaign=old).death_marker, death_markers.DEFAULTS)
        self.assertNotIn("defeated", Encounter.objects.get(scene__campaign=old).combatants[0])

        def broken(data):
            data["deathMarkerIcon"] = "https://example.test/x.svg"
        with self.assertRaises(AuthError):
            read_archive(ClockArchiveTests.rewrite_archive(raw, broken))

    def test_migration_moves_flags_to_tokens_and_back(self):
        from importlib import import_module
        from django.apps import apps
        migration = import_module("gravewright.tokens.migrations.0003_death_marker")
        alive = self.other()
        row = Encounter.objects.create(scene=self.scene, combatants=[
            {"tokenId": str(self.token.pk), "initiative": 3, "defeated": True, "hidden": False},
            {"tokenId": str(alive.pk), "initiative": 2, "defeated": False, "hidden": False},
            {"actorId": str(self.actor.pk), "initiative": 1, "defeated": True, "hidden": False}])
        before = row.combatants
        migration.adopt(apps, None)
        row.refresh_from_db()
        self.assertEqual([entry.get("defeated") for entry in row.combatants], [None, None, True])
        self.assertEqual([marker is not None for marker in self.get(self.token, alive).values()], [True, False])
        migration.restore(apps, None)
        row.refresh_from_db()
        self.assertEqual(row.combatants, before)


@override_settings(**FAST)
class MountedModuleTests(TestCase):
    package = module_fixtures.ModuleTests.package
    activate = module_fixtures.ModuleTests.activate

    def setUp(self):
        module_fixtures.ModuleTests.setUp(self)
        setting = override_settings(GRAVEWRIGHT_MODULES_ROOT=str(self.host.directory))
        setting.enable()
        self.addCleanup(setting.disable)
        from gravewright.actors.models import Actor
        self.scene = Scene.objects.create(campaign=self.campaign, name="Mounted", width=500, height=500)
        self.token = Token.objects.create(scene=self.scene, actor=Actor.objects.create(campaign=self.campaign, name="Foe", data={}))
        self.base = f"/api/tables/{self.campaign.pk}/modules/example.test"
        self.identity = {"mountId": "marker", "moduleSetRevision": self.activate()["moduleSetRevision"]}

    def post(self, path, **body):
        return self.client.post(self.base + path, {**self.identity, **body}, content_type="application/json")

    def call(self, method="setDeathMarker", **payload):
        return self.post("/api", domain="tokens", method=method, requestId=str(uuid.uuid4()),
                         payload={"tokenIds": [str(self.token.pk)], **payload})

    def test_active_module_of_the_gm_writes_with_its_own_attribution(self):
        self.assertEqual(self.call().status_code, 409)  # Not mounted.
        self.assertEqual(self.post("/context", action="open").status_code, 200)
        with patch("gravewright.realtime.dispatch.send") as send, self.captureOnCommitCallbacks(execute=True):
            response = self.call(options={"label": "Module"})
        self.assertEqual(response.status_code, 200, response.content)
        event = next(row.args[1] for row in send.call_args_list if row.args[1]["type"] == "room.death_marker")
        self.assertEqual(event["origin"], {"type": "module", "moduleId": "example.test"})
        # The GM and the module take turns; the last call wins without a version.
        death_markers.mark(self.campaign.pk, self.user.pk, [str(self.token.pk)], {"label": "GM"}, request_id=uuid.uuid4())
        self.assertEqual(self.call("deathMarkers").json()["value"]["markers"][str(self.token.pk)]["label"], "GM")
        self.assertEqual(self.call("clearDeathMarker").status_code, 200)
        self.assertIsNone(self.call("deathMarkers").json()["value"]["markers"][str(self.token.pk)])
        bad = self.call(options={"icon": "https://example.test/x.png"})
        self.assertEqual((bad.status_code, bad.json()["error"]), (400, "invalid_data"))
        self.assertIn("project icon", bad.json()["message"])

    def test_player_inactive_or_foreign_scene_mounts_are_refused(self):
        other = Scene.objects.create(campaign=self.campaign, name="Other", width=500, height=500)
        self.identity["sceneId"] = str(other.pk)
        self.assertEqual(self.post("/context", action="open").status_code, 200)
        wrong = self.call()
        self.assertEqual((wrong.status_code, wrong.json()["error"]), (409, "stale_context"))
        del self.identity["sceneId"]
        self.identity["mountId"] = "second"
        self.assertEqual(self.post("/context", action="open").status_code, 200)
        self.host.configure(self.campaign.pk, {}, {}, self.identity["moduleSetRevision"])
        self.assertGreaterEqual(self.call().status_code, 400)
        Membership.objects.filter(campaign=self.campaign, user=self.user).update(role="player")
        state = self.host.configure(self.campaign.pk, {"example.test": "1.0.0"}, {},
                                    self.host.state(self.campaign.pk)["moduleSetRevision"])
        self.identity.update(mountId="player", moduleSetRevision=state["moduleSetRevision"])
        self.assertEqual(self.post("/context", action="open").status_code, 200)
        denied = self.call()
        self.assertEqual((denied.status_code, denied.json()["error"]), (403, "permission_denied"))
        self.token.refresh_from_db()
        self.assertIsNone(self.token.death_marker)


class DeathMarkerSocketTests(test_sockets.SocketTests):
    """Only the scenario below; the inherited socket cases already run in their module."""

    async def test_visible_change_reaches_the_player_and_a_hidden_one_does_not(self):
        def prepare():
            from gravewright.actors.models import Actor
            from gravewright.maps.models import Broadcast
            scene = Scene.objects.create(campaign=self.campaign, name="Live", width=500, height=500)
            Broadcast.objects.create(campaign=self.campaign, scene=scene)
            actor = Actor.objects.create(campaign=self.campaign, name="Foe", data={})
            return [Token.objects.create(scene=scene, actor=actor, hidden=hidden, linked=False) for hidden in (True, False)]
        hidden, shown = await db(prepare)()
        gm, player = self.socket(self.gm), self.socket(self.player)
        try:
            for socket in (gm, player):
                self.assertTrue((await socket.connect(timeout=5))[0])
                await self.event(socket, "table.joined")
            for token in (hidden, shown):
                await db(death_markers.mark)(self.campaign.pk, self.gm.pk, [str(token.pk)], request_id=uuid.uuid4())
            for token in (hidden, shown):
                seen = await self.event(gm, "tokens.deathMarker.changed")
                self.assertEqual(seen["changes"][0]["tokenId"], str(token.pk))
            # Events arrive in order, so the first one the player gets proves the other was withheld.
            first = await self.event(player, "tokens.deathMarker.changed")
            self.assertEqual([row["tokenId"] for row in first["changes"]], [str(shown.pk)])
            self.assertNotIn(str(hidden.pk), json.dumps(first))
        finally:
            await self.finish()


for name in [name for name in dir(test_sockets.SocketTests) if name.startswith("test_")]:
    setattr(DeathMarkerSocketTests, name, None)
