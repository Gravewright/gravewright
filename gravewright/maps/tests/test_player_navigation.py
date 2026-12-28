"""Players move by themselves between the maps that the GM opened to them, and nowhere else."""

import json
import uuid

from django.test import TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps import services
from gravewright.maps.audience import destination
from gravewright.maps.models import Broadcast, Scene, SceneNavigation


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PlayerNavigationTests(TestCase):
    def setUp(self):
        self.gm = User.objects.create_user("trail-gm@example.test", "test-password", name="GM", role="owner")
        self.campaign = Campaign.objects.create(owner=self.gm, name="Wilds")
        self.gm_member = Membership.objects.create(campaign=self.campaign, user=self.gm, role="gm")
        self.players = []
        for name in ("One", "Two"):
            user = User.objects.create_user(f"trail-{name}@example.test", "test-password", name=name)
            self.players.append(Membership.objects.create(campaign=self.campaign, user=user, role="player"))
        self.one, self.two = self.players
        # World > Secret land (closed) > Forest > Crypt (closed); the Inn is another map.
        self.world = self.make("World")
        self.land = self.make("Secret land", self.world, is_open=False)
        self.forest = self.make("Forest", self.land)
        self.crypt = self.make("Hidden crypt", self.forest, is_open=False)
        self.inn = self.make("Distant inn")
        Broadcast.objects.create(campaign=self.campaign, scene=self.world)

    def make(self, name, parent=None, is_open=True):
        return Scene.objects.create(campaign=self.campaign, name=name, parent=parent, width=100, height=100,
                                    settings={**services.DEFAULTS, "playerNavigation": is_open})

    def go(self, scene, member=None):
        return services.command(self.campaign.pk, (member or self.one).user_id, "navigate",
                                {"mapId": str(scene.pk) if scene else None}, uuid.uuid4())

    def as_gm(self, action, **data):
        return services.command(self.campaign.pk, self.gm.pk, action, data, uuid.uuid4())

    def option(self, scene, value):
        scene.refresh_from_db()
        self.as_gm("update", mapId=str(scene.pk), version=scene.version, settings={"playerNavigation": value})

    def state(self, member=None):
        return services.state(self.campaign.pk, (member or self.one).user_id)

    def test_the_trail_names_only_open_maps_of_the_same_larger_map(self):
        state = self.state()
        self.assertEqual(state["layers"], [
            {"id": str(self.forest.pk), "name": "Forest", "parentId": str(self.world.pk)},
            {"id": str(self.world.pk), "name": "World", "parentId": None}])
        sent = json.dumps(state)
        for secret in ("Secret land", "Hidden crypt", "Distant inn", str(self.land.pk), "playerNavigation"):
            self.assertNotIn(secret, sent)
        self.assertNotIn("layers", self.state(self.gm_member))

    def test_a_player_moves_alone_and_reads_one_scene_at_a_time(self):
        self.go(self.forest)
        self.assertEqual((destination(self.one), destination(self.two)), (self.forest, self.world))
        self.assertEqual(self.state()["activeMapId"], str(self.forest.pk))
        self.assertEqual(services.scene(self.forest.pk, self.one), self.forest)
        with self.assertRaises(services.MapError):
            services.scene(self.world.pk, self.one)
        with self.assertRaises(services.MapError):
            services.scene(self.forest.pk, self.two)
        shown = {row["name"]: row["sceneId"] for row in self.state(self.gm_member)["players"]}
        self.assertEqual(shown, {"One": str(self.forest.pk), "Two": str(self.world.pk)})
        self.go(self.world)
        self.assertEqual(destination(self.one), self.world)
        self.assertFalse(SceneNavigation.objects.filter(membership=self.one).exists())

    def test_closed_private_unrelated_and_denied_maps_are_refused_alike(self):
        self.forest.visibility = "gm"
        self.forest.save()
        for scene in (self.land, self.crypt, self.inn, self.forest):
            with self.assertRaises(services.MapError) as refused:
                self.go(scene)
            self.assertEqual((refused.exception.code, str(refused.exception)), ("not_found", "Scene not found or access denied."))
        self.assertEqual(destination(self.one), self.world)
        self.assertNotIn("layers", self.state())

    def test_a_player_cannot_leave_a_closed_map(self):
        self.as_gm("activate", mapId=str(self.crypt.pk))
        self.assertNotIn("layers", self.state())
        with self.assertRaises(services.MapError):
            self.go(self.forest)

    def test_closing_the_map_or_activating_a_scene_brings_players_back(self):
        self.go(self.forest)
        self.option(self.forest, False)
        self.assertEqual(destination(self.one), self.world)
        self.option(self.forest, True)
        self.as_gm("activate", mapId=str(self.world.pk))
        self.assertEqual(destination(self.one), self.world)
        self.go(self.forest)
        self.as_gm("activate", mapId=str(self.world.pk), playerIds=[str(self.one.user_id)])
        self.assertEqual(destination(self.one), self.world)
        self.go(self.forest)
        self.as_gm("layer", mapId=str(self.land.pk), parentId=None)
        self.assertEqual(destination(self.one), self.world)

    def test_players_gain_no_other_command_and_the_option_is_validated(self):
        for action, data in (("activate", {"mapId": str(self.forest.pk)}),
                             ("layer", {"mapId": str(self.forest.pk), "parentId": None})):
            with self.assertRaises(services.MapError):
                services.command(self.campaign.pk, self.one.user_id, action, data, uuid.uuid4())
        for wrong in ("yes", 1, None):
            with self.assertRaises(services.MapError):
                self.option(self.forest, wrong)

    def test_streamers_follow_the_broadcast(self):
        user = User.objects.create_user("trail-streamer@example.test", "test-password", name="Streamer")
        streamer = Membership.objects.create(campaign=self.campaign, user=user, role="streamer")
        SceneNavigation.objects.create(membership=streamer, scene=self.forest)
        self.assertEqual(destination(streamer), self.world)
