"""Terrain, regions and places on the cells of a scene."""

import json
import uuid

from django.test import TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.administration.archives import export_campaign, import_campaign
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps import hexcrawl, services
from gravewright.maps.models import Broadcast, HexMap, HexPlace, HexRegion, HexTerrain, Scene


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class HexcrawlTests(TestCase):
    def setUp(self):
        self.gm = User.objects.create_user("crawl-gm@example.test", "test-password", name="GM", role="owner")
        self.player = User.objects.create_user("crawl-player@example.test", "test-password", name="Player")
        self.campaign = Campaign.objects.create(owner=self.gm, name="Wilds")
        Membership.objects.create(campaign=self.campaign, user=self.gm, role="gm")
        Membership.objects.create(campaign=self.campaign, user=self.player, role="player")
        self.scene = self.make("World")
        self.other = self.make("Forest")
        Broadcast.objects.create(campaign=self.campaign, scene=self.scene)

    def make(self, name, kind="hex-vertical"):
        return Scene.objects.create(campaign=self.campaign, name=name, width=1000, height=1000,
                                    settings={**services.DEFAULTS, "gridType": kind, "gridSize": 100})

    def run_op(self, op, scene=None, user=None, **data):
        return services.command(self.campaign.pk, (user or self.gm).pk, "hexes",
                                {"mapId": str((scene or self.scene).pk), "op": op, **data}, uuid.uuid4())

    def terrain(self, name="Forest", **data):
        return self.run_op("terrain-save", name=name, color="#336633", cost=2, **data)["terrain"]

    def paint(self, terrain, cells, scene=None):
        return self.run_op("paint", scene, changes=[{"terrainId": terrain and terrain["id"], "cells": cells}])

    def region(self, cells, name="North"):
        return self.run_op("region-create", name=name, color="#883333", cells=cells)["region"]

    def seen(self, scene=None):
        self.client.force_login(self.gm)
        return self.client.get(f"/api/maps/{(scene or self.scene).pk}/hexes").json()

    def test_runs_survive_a_round_trip(self):
        cells = {(1, 2), (2, 2), (3, 2), (5, 2), (-1, 0)}
        self.assertEqual(hexcrawl.encode(cells), [[0, -1, -1], [2, 1, 3], [2, 5, 5]])
        self.assertEqual(hexcrawl.decode(hexcrawl.encode(cells)), cells)
        for wrong in (None, [[0, 1]], [[0, 2, 1]], [[0, True, 1]], [[0, 0, 60_000]], [[10**6, 0, 0]], [[0, .5, 1]]):
            with self.assertRaises(services.MapError):
                hexcrawl.decode(wrong)

    def test_painting_replaces_clears_and_ignores_what_is_off_the_map(self):
        forest, hills = self.terrain(), self.terrain("Hills")
        self.paint(forest, [[2, 1, 5]])
        self.paint(hills, [[2, 3, 3]])
        self.paint(None, [[2, 5, 5]])
        self.assertEqual(self.seen()["terrain"], {forest["id"]: [[2, 1, 2], [2, 4, 4]], hills["id"]: [[2, 3, 3]]})
        self.paint(forest, [[2, 500, 600]])
        self.assertEqual(self.seen()["terrain"][forest["id"]], [[2, 1, 2], [2, 4, 4]])
        with self.assertRaises(services.MapError):
            self.run_op("paint", changes=[{"terrainId": str(uuid.uuid4()), "cells": [[2, 1, 1]]}])

    def test_every_change_gives_the_map_a_new_version(self):
        forest = self.terrain()
        before = self.seen()["version"]
        self.assertEqual(self.paint(forest, [[2, 1, 1]])["version"], before + 1)
        self.assertEqual(self.seen()["version"], before + 1)

    def test_terrain_belongs_to_the_campaign(self):
        forest = self.terrain()
        self.paint(forest, [[2, 1, 1]])
        self.paint(forest, [[3, 1, 1]], self.other)
        version = self.seen(self.other)["version"]
        saved = self.run_op("terrain-save", terrainId=forest["id"], version=forest["version"], name="Taiga",
                            color="#224422", cost=None)["terrain"]
        self.assertGreater(self.seen(self.other)["version"], version)
        self.assertEqual((self.seen(self.other)["terrains"][0]["name"], saved["cost"]), ("Taiga", None))
        with self.assertRaises(services.MapError) as stale:
            self.run_op("terrain-delete", terrainId=forest["id"], version=forest["version"])
        self.assertEqual(stale.exception.code, "conflict")
        self.run_op("terrain-delete", terrainId=forest["id"], version=saved["version"])
        self.assertEqual((self.seen()["terrain"], self.seen(self.other)["terrain"]), ({}, {}))
        for cost in (0, -1, 101, "2", True, float("inf")):
            with self.assertRaises(services.MapError):
                self.run_op("terrain-save", name="Swamp", color="#112233", cost=cost)

    def test_a_hexagon_belongs_to_one_region(self):
        north = self.region([[2, 1, 4]])
        south = self.region([[2, 4, 5]], "South")
        shown = {row["name"]: row["cells"] for row in self.seen()["regions"]}
        self.assertEqual(shown, {"North": [[2, 1, 3]], "South": [[2, 4, 5]]})
        with self.assertRaisesMessage(services.MapError, "South"):
            self.run_op("region-cells", regionId=north["id"], add=[[2, 4, 5]])
        with self.assertRaises(services.MapError):
            self.run_op("region-cells", regionId=south["id"], remove=[[2, 4, 5]])
        self.run_op("region-cells", regionId=north["id"], add=[[3, 1, 1]], remove=[[2, 1, 1]])
        self.assertEqual({row["name"]: row["cells"] for row in self.seen()["regions"]}["North"], [[2, 2, 3], [3, 1, 1]])
        with self.assertRaises(services.MapError):
            self.region([[2, 900, 901]])

    def test_places_keep_notes_and_disappear_when_empty(self):
        place = self.run_op("place-save", q=1, r=2, version=0, name="Old bridge", notes="Trolls",
                            points=[{"name": "Cave", "sceneId": str(self.other.pk)}])["place"]
        self.assertEqual((place["name"], place["points"][0]["sceneId"]), ("Old bridge", str(self.other.pk)))
        with self.assertRaises(services.MapError) as stale:
            self.run_op("place-save", q=1, r=2, version=0, name="Other")
        self.assertEqual(stale.exception.code, "conflict")
        self.assertIsNone(self.run_op("place-save", q=1, r=2, version=place["version"], name=" ", notes="")["place"])
        self.assertFalse(HexPlace.objects.exists())
        for wrong in ({"q": 900, "r": 2}, {"q": "1", "r": 2}, {"q": 1, "r": 2, "points": [{"name": ""}]},
                      {"q": 1, "r": 2, "points": [{"name": "Cave", "sceneId": str(uuid.uuid4())}]}):
            with self.assertRaises(services.MapError):
                self.run_op("place-save", version=0, name="Camp", **wrong)

    def test_a_region_opens_a_map_that_becomes_its_layer(self):
        north = self.region([[2, 1, 4]])
        self.assertTrue(self.run_op("link", regionId=north["id"], sceneId=str(self.other.pk))["layers"])
        self.other.refresh_from_db()
        self.assertEqual(self.other.parent, self.scene)
        self.assertEqual(self.seen()["regions"][0]["layerId"], str(self.other.pk))
        # The map above cannot turn into a layer of the one below, but it can be opened from there.
        place = self.run_op("place-save", self.other, q=1, r=2, version=0, points=[{"name": "Way out"}])["place"]
        self.assertNotIn("layers", self.run_op("link", self.other, q=1, r=2, pointId=place["points"][0]["id"],
                                               sceneId=str(self.scene.pk)))
        self.scene.refresh_from_db()
        self.assertIsNone(self.scene.parent)
        with self.assertRaises(services.MapError):
            self.run_op("link", regionId=north["id"], sceneId=str(self.scene.pk))
        services.command(self.campaign.pk, self.gm.pk, "delete", {"mapId": str(self.other.pk)}, uuid.uuid4())
        self.assertIsNone(self.seen()["regions"][0]["layerId"])

    def test_players_receive_nothing(self):
        self.paint(self.terrain("Haunted"), [[2, 1, 1]])
        self.region([[2, 1, 2]], "Vampire lands")
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(f"/api/maps/{self.scene.pk}/state").status_code, 200)
        self.assertEqual(self.client.get(f"/api/maps/{self.scene.pk}/hexes").status_code, 404)
        shown = json.dumps(services.state(self.campaign.pk, self.player.pk)) + self.client.get(f"/api/maps/{self.scene.pk}/state").content.decode()
        self.assertNotIn("Vampire", shown)
        self.assertNotIn("Haunted", shown)
        with self.assertRaises(services.MapError):
            self.run_op("paint", user=self.player, changes=[{"terrainId": None, "cells": [[2, 1, 1]]}])

    def test_square_maps_have_no_hexagons_and_keep_what_was_written(self):
        self.paint(self.terrain(), [[2, 1, 1]])
        self.scene.settings["gridType"] = "square"
        self.scene.save()
        with self.assertRaises(services.MapError):
            self.paint(None, [[2, 1, 1]])
        self.assertTrue(HexMap.objects.get(scene=self.scene).terrain)
        self.assertEqual(self.seen()["terrain"], {})

    def test_square_maps_have_regions_and_points_that_open_maps(self):
        dungeon = self.make("Dungeon", "square")
        # 1000 pixels with cells of 100: columns and rows go from 0 to 9.
        crypt = self.run_op("region-create", dungeon, name="Crypt", color="#883333", cells=[[0, -5, 2], [12, 0, 3]])["region"]
        self.assertEqual(self.seen(dungeon)["regions"][0]["cells"], [[0, 0, 2]])
        self.assertTrue(self.run_op("link", dungeon, regionId=crypt["id"], sceneId=str(self.other.pk))["layers"])
        self.other.refresh_from_db()
        self.assertEqual(self.other.parent, dungeon)
        self.run_op("place-save", dungeon, q=9, r=9, version=0, points=[{"name": "Stairs", "sceneId": str(self.other.pk)}])
        for q, r in ((10, 9), (9, 10), (-1, 0)):
            with self.assertRaises(services.MapError):
                self.run_op("place-save", dungeon, q=q, r=r, version=0, name="Outside")
        copy = import_campaign(export_campaign(self.campaign), self.gm, "Copy")
        self.assertTrue(HexRegion.objects.get(scene__campaign=copy).square)
        self.assertTrue(HexPlace.objects.get(scene__campaign=copy).square)
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(f"/api/maps/{dungeon.pk}/hexes").status_code, 404)

    def test_each_kind_of_grid_keeps_its_own_contents(self):
        def turn(kind):
            self.scene.settings["gridType"] = kind
            self.scene.save()

        north = self.region([[2, 1, 4]])
        self.run_op("place-save", q=1, r=2, version=0, name="Bridge")
        turn("square")
        self.assertEqual((self.seen()["regions"], self.seen()["places"]), ([], []))
        with self.assertRaises(services.MapError):
            self.run_op("region-cells", regionId=north["id"], add=[[3, 1, 1]])
        self.region([[2, 1, 2]], "Hall")
        self.run_op("place-save", q=1, r=2, version=0, name="Throne")
        turn("hex-horizontal")
        shown = self.seen()
        self.assertEqual([(row["name"], row["cells"]) for row in shown["regions"]], [("North", [[2, 1, 4]])])
        self.assertEqual([row["name"] for row in shown["places"]], ["Bridge"])
        turn("square")
        shown = self.seen()
        self.assertEqual([row["name"] for row in shown["regions"] + shown["places"]], ["Hall", "Throne"])

    def test_campaign_copy_keeps_terrain_regions_places_and_layers(self):
        forest, north = self.terrain(), self.region([[2, 1, 4]])
        self.paint(forest, [[2, 1, 3]])
        self.run_op("link", regionId=north["id"], sceneId=str(self.other.pk))
        self.run_op("place-save", q=1, r=2, version=0, name="Bridge", points=[{"name": "Cave", "sceneId": str(self.other.pk)}])
        copy = import_campaign(export_campaign(self.campaign), self.gm, "Copy")
        world, below = (Scene.objects.get(campaign=copy, name=name) for name in ("World", "Forest"))
        terrain = HexTerrain.objects.get(campaign=copy)
        self.assertEqual(below.parent, world)
        self.assertEqual(HexMap.objects.get(scene=world).terrain, {str(terrain.pk): [[2, 1, 3]]})
        self.assertEqual(HexRegion.objects.get(scene=world).layer, below)
        self.assertEqual(HexPlace.objects.get(scene=world).points[0]["sceneId"], str(below.pk))
        self.assertNotEqual(str(terrain.pk), forest["id"])

    def test_archives_with_impossible_hexagons_are_refused(self):
        for name, fields in (("hexmap", {"terrain": {"x": [[0, 0, 60_000]]}}), ("hexmap", {"terrain": []}),
                             ("hexregion", {"name": "Bog", "color": "#112233", "notes": "", "cells": [[0, 0, 1]], "square": "yes"}),
                             ("hexterrain", {"name": "Bog", "color": "red", "cost": None}),
                             ("hexplace", {"name": "", "notes": "", "q": 0, "r": 0, "points": [{"id": "1", "name": "A", "sceneId": 4}]})):
            with self.assertRaises(services.MapError):
                hexcrawl.validate_record({"model": f"gravewright_maps.{name}", "fields": fields})
