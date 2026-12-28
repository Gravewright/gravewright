"""Maps inside maps: the tree, its folder, and what players learn of it."""

import tempfile
import uuid

from django.test import TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps import layers, services
from gravewright.maps.models import Broadcast, Folder, HexRegion, MapBuilderProject, Scene


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class LayerTests(TestCase):
    def setUp(self):
        self.gm = User.objects.create_user("layer-gm@example.test", "test-password", name="GM", role="owner")
        self.player = User.objects.create_user("layer-player@example.test", "test-password", name="Player")
        self.campaign = Campaign.objects.create(owner=self.gm, name="Layers")
        Membership.objects.create(campaign=self.campaign, user=self.gm, role="gm")
        Membership.objects.create(campaign=self.campaign, user=self.player, role="player")
        self.world, self.land, self.forest, self.dungeon = (self.scene(name) for name in ("World", "Land", "Forest", "Dungeon"))

    def scene(self, name, **data):
        return Scene.objects.create(campaign=self.campaign, name=name, width=1000, height=1000,
                                    settings=dict(services.DEFAULTS), **data)

    def command(self, action, user=None, **data):
        return services.command(self.campaign.pk, (user or self.gm).pk, action, data, uuid.uuid4())

    def inside(self, row, parent):
        return self.command("layer", mapId=str(row.pk), parentId=str(parent.pk) if parent else None)

    def chain(self):
        for row, parent in ((self.land, self.world), (self.forest, self.land), (self.dungeon, self.forest)):
            self.inside(row, parent)

    def parent(self, row):
        row.refresh_from_db()
        return row.parent

    def test_four_layers_form_one_tree(self):
        self.chain()
        listed = {row["name"]: row["parentId"] for row in services.state(self.campaign.pk, self.gm.pk)["maps"]}
        self.assertEqual(listed, {"World": None, "Land": str(self.world.pk), "Forest": str(self.land.pk),
                                  "Dungeon": str(self.forest.pk)})
        self.inside(self.forest, None)
        self.assertIsNone(self.parent(self.forest))
        self.assertEqual(self.parent(self.dungeon), self.forest)

    def test_a_map_never_contains_itself(self):
        self.chain()
        for parent in (self.world, self.dungeon):
            with self.assertRaises(services.MapError):
                self.inside(self.world, parent)
        self.assertIsNone(self.parent(self.world))

    def test_depth_counts_the_layers_that_come_along(self):
        self.chain()
        above = self.scene("Top")
        for number in range(layers.MAX_DEPTH - 4):
            last = self.scene(f"Level {number}")
            self.inside(last, above)
            above = last
        with self.assertRaisesMessage(services.MapError, "at most 8 layers"):
            self.inside(self.world, above)
        self.inside(self.land, above)

    def test_a_tree_shares_one_folder(self):
        folder, other = (Folder.objects.create(campaign=self.campaign, label=name) for name in ("Maps", "Old"))
        self.command("move", mapId=str(self.world.pk), groupId=str(folder.pk))
        self.chain()
        self.assertEqual(set(Scene.objects.values_list("folder_id", flat=True)), {folder.pk})
        self.command("move", mapId=str(self.land.pk), groupId=str(other.pk))
        self.assertIsNone(self.parent(self.land))
        self.dungeon.refresh_from_db()
        self.assertEqual((self.land.folder, self.dungeon.folder, self.dungeon.parent), (other, other, self.forest))
        self.world.refresh_from_db()
        self.assertEqual(self.world.folder, folder)

    def test_saving_a_layer_in_the_same_folder_keeps_it_in_its_map(self):
        self.chain()
        self.land.refresh_from_db()
        self.command("update", mapId=str(self.land.pk), version=self.land.version,
                     settings={"name": "Coast", "groupId": None})
        self.assertEqual((self.parent(self.land), self.land.name), (self.world, "Coast"))

    def test_deleting_a_map_moves_its_layers_up(self):
        self.chain()
        self.command("delete", mapId=str(self.land.pk))
        self.assertEqual(self.parent(self.forest), self.world)
        self.command("delete", mapId=str(self.world.pk))
        self.assertIsNone(self.parent(self.forest))

    def test_players_do_not_learn_of_the_tree(self):
        self.chain()
        Broadcast.objects.create(campaign=self.campaign, scene=self.forest)
        shown = services.state(self.campaign.pk, self.player.pk)["maps"]
        self.assertTrue(shown)
        for row in shown:
            self.assertNotIn("parentId", row)
        self.assertNotIn(str(self.land.pk), repr(shown))
        with self.assertRaises(services.MapError):
            self.command("layer", self.player, mapId=str(self.forest.pk), parentId=None)

    def project(self, layer, request_id=None):
        """Save and generate a small Map Builder project that belongs inside another map."""
        base = f"/api/containers/{self.campaign.pk}/map-builder/projects/{uuid.uuid4()}"
        self.client.force_login(self.gm)
        document = {"schemaVersion": 2, "name": "Crypt", "columns": 4, "rows": 4, "cellSize": 64, "background": "#112233",
                    "assets": [], "floors": [], "walls": [], "doors": []}
        saved = self.client.post(base, {"request_id": str(uuid.uuid4()), "expected_version": 0, "folder_id": None,
                                        "document": document, "layer": layer}, content_type="application/json")
        if saved.status_code != 200:
            return saved
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media, GRAVEWRIGHT_MAP_TILER="pillow"):
            made = self.client.post(base + "/generate", {"request_id": str(uuid.uuid4()), "expected_version": 1},
                                    content_type="application/json")
        self.assertEqual(made.status_code, 200, made.content)
        return Scene.objects.get(pk=made.json()["scene"]["id"])

    def test_a_map_builder_scene_takes_its_place_inside_the_larger_map(self):
        self.assertEqual(self.project({"parentId": str(self.land.pk)}).parent, self.land)
        self.assertEqual(MapBuilderProject.objects.get().layer, {})

    def test_a_map_builder_scene_is_opened_by_its_region(self):
        self.world.settings["gridType"] = "hex-vertical"
        self.world.save()
        region = self.command("hexes", mapId=str(self.world.pk), op="region-create", name="North", color="#883333",
                              cells=[[1, 1, 2]])["region"]["id"]
        crypt = self.project({"parentId": str(self.world.pk), "regionId": region})
        self.assertEqual((crypt.parent, HexRegion.objects.get().layer), (self.world, crypt))
        # A region that is gone by then leaves a plain layer.
        self.assertEqual(self.project({"parentId": str(self.world.pk), "regionId": str(uuid.uuid4())}).parent, self.world)

    def test_a_project_cannot_point_outside_the_campaign(self):
        for layer in ({"parentId": str(uuid.uuid4())}, {}, [], {"parentId": str(self.land.pk), "extra": 1},
                      {"parentId": str(self.land.pk), "pointId": str(uuid.uuid4())}):
            self.assertIn(self.project(layer).status_code, (400, 404), layer)
        self.assertFalse(MapBuilderProject.objects.exists())

    def test_maps_of_another_campaign_are_refused(self):
        away = Scene.objects.create(campaign=Campaign.objects.create(owner=self.gm, name="Other"), name="Away",
                                    width=100, height=100, settings=dict(services.DEFAULTS))
        with self.assertRaises(services.MapError):
            self.inside(self.land, away)
