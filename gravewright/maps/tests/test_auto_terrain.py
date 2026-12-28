"""Automatic terrain of the Map Builder: what the server answers, keeps and reads back."""
import json

from django.test import SimpleTestCase, TestCase, override_settings

from gravewright.maps import hexcrawl, terrain
from gravewright.maps.dungeons import recipe as recipes
from gravewright.maps.models import HexMap, HexTerrain, MapBuilderProject
from gravewright.maps.services import MapError
from . import test_dungeons as fixtures
from .test_builder_hexes import HexProjectTests as Project

SETTINGS = {"seed": "wilds", "variant": "continent", "waterPercent": None, "theme": {}}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AnswerTests(TestCase):
    setUp = fixtures.DungeonPreviewTests.setUp

    def ask(self, **changes):
        recipe = {"seed": "wilds", "variant": "continent", "columns": 24, "rows": 18, "cellSize": 16, **changes}
        return self.client.post(self.url.replace("/preview", "/terrain"), json.dumps({"recipe": recipe}), content_type="application/json")

    def test_every_cell_has_one_terrain_and_the_same_seed_the_same_map(self):
        for grid in ("square", "hex-vertical", "hex-horizontal"):
            with self.subTest(grid=grid):
                first = self.ask(gridType=grid)
                self.assertEqual(first.status_code, 200, first.content)
                body = first.json()
                self.assertEqual(set(body["colors"]), set(terrain.KINDS))
                self.assertLessEqual(set(body["terrain"]), set(terrain.KINDS))
                cells = [cell for runs in body["terrain"].values() for cell in hexcrawl.decode(runs)]
                self.assertEqual(len(cells), len(set(cells)))
                if grid == "square":
                    self.assertEqual(set(cells), {(x, y) for x in range(24) for y in range(18)})
                self.assertEqual(self.ask(gridType=grid).json(), body)
                self.assertNotEqual(self.ask(gridType=grid, seed="other").json()["terrain"], body["terrain"])
        self.assertFalse(MapBuilderProject.objects.exists())

    def test_its_colors_are_those_the_table_recognises(self):
        for variant in ("continent", "archipelago", "frozen", "arid"):
            colors = self.ask(variant=variant).json()["colors"]
            self.assertEqual({kind: terrain.palette()[color] for kind, color in colors.items()}, {kind: kind for kind in terrain.KINDS})

    def test_water_follows_the_request(self):
        cells = [cell for cell in hexcrawl.decode(self.ask(waterPercent=50).json()["terrain"]["water"])]
        self.assertAlmostEqual(len(cells) / (24 * 18), .5, delta=.02)
        self.assertNotIn("water", self.ask(waterPercent=0).json()["terrain"])

    def test_only_who_manages_the_maps_may_ask(self):
        for changes in ({"seed": ""}, {"columns": 5}, {"variant": "moon"}, {"gridType": "triangle"}, {"extra": 1}):
            with self.subTest(changes=changes):
                self.assertEqual(self.ask(**changes).status_code, 400)
        for user in (self.player, self.streamer, self.outsider):
            self.client.force_login(user)
            self.assertIn(self.ask().status_code, (403, 404))


class SettingsTests(SimpleTestCase):
    def test_settings_are_kept_and_checked(self):
        given = {**SETTINGS, "waterPercent": 30, "theme": {"woods": {"family": "Pines"}}}
        self.assertEqual(recipes.clean_terrain(given), given)
        for changes in ({"seed": ""}, {"variant": "moon"}, {"waterPercent": 101}, {"theme": {"tree": {"family": "Pines"}}},
                        {"theme": {"woods": {"assetId": "no"}}}, {"theme": []}, {"columns": 20}):
            with self.subTest(changes=changes), self.assertRaises(MapError):
                recipes.clean_terrain({**SETTINGS, **changes})
        with self.assertRaises(MapError):
            recipes.clean_terrain({"seed": "a"})


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   ALLOWED_HOSTS=["testserver"], GRAVEWRIGHT_MAP_TILER="pillow")
class SceneTests(TestCase):
    setUp, asset, post, save, generate = Project.setUp, Project.asset, Project.post, Project.save, Project.generate
    setUpDocument, generated = Project.setUpDocument, Project.generated

    def test_a_project_keeps_its_settings_and_the_scene_knows_the_kinds(self):
        self.setUpDocument("hex-vertical")
        layer = self.doc["layers"][0]["id"]
        self.doc["terrain"] = SETTINGS
        self.doc["floors"] = [{"id": "11111111-1111-4111-8111-111111111111", "layerId": layer, "assetId": None, "x": 0, "y": 0,
                               "width": self.doc["columns"], "height": self.doc["rows"], "rotation": 0,
                               "paint": {"color": "#3f6b3a", "opacity": 1}}]
        self.assertEqual(self.save().status_code, 200)
        self.assertEqual(MapBuilderProject.objects.get().document["terrain"], SETTINGS)
        result = self.generate()
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(MapBuilderProject.objects.get().generation["sourceDocument"]["terrain"], SETTINGS)
        from gravewright.maps.models import Scene
        terrain.refresh(Scene.objects.get(pk=result.json()["scene"]["id"]))
        row = HexTerrain.objects.get()
        self.assertEqual((row.kind, row.cost), ("woods", None))
        self.assertEqual(list(HexMap.objects.get().terrain), [str(row.pk)])
