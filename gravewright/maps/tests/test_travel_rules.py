"""What a system package adds to travel: costs by kind of terrain, its interface and its notes."""
import uuid

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from gravewright.maps import services as maps
from gravewright.maps import terrain, travel
from gravewright.maps.models import HexMap, HexTerrain, MapBuilderProject, TravelClock, TravelEntry
from gravewright.maps.tests.test_travel import TravelScene
from gravewright.modules import frontend
from gravewright.modules.models import ModuleSet, Package
from gravewright.modules.packages import ModuleFailure, host

RULES = {"pace": 6, "turns": 3, "costs": {"woods": 2, "mountains": 3.5, "water": 0}}


def manifest(rules):
    return {"id": "test.wilds", "name": "Wilds", "version": "1.0.0", "description": "Test system", "author": "Test",
            "license": "MIT", "entry": "main.js", "sdk": {"requires": ">=1.0.0 <2.0.0", "tested": "1.4.0"},
            "system": {"actorTypes": [{"id": "hero", "label": "Hero"}], "travel": rules}}


class PaletteTests(SimpleTestCase):
    def test_generated_worlds_are_painted_with_known_kinds(self):
        colors = terrain.palette()
        self.assertEqual(set(colors.values()), set(terrain.KINDS))
        self.assertEqual((colors["#3f6b3a"], colors["#2b4c6f"]), ("woods", "water"))

    def test_images_chosen_for_a_world_have_its_kinds(self):
        doc = {"assets": [{"assetId": "a", "family": "Pines"}, {"assetId": "b", "family": "Pines"}, {"assetId": "c"}],
               "procedural": {"recipe": {"theme": {"woods": {"family": "Pines"}, "snow": {"assetId": "c"}, "peak": {"assetId": "d"},
                                                   "hills": None}}}}
        self.assertEqual(terrain.materials(doc), {"a": "woods", "b": "woods", "c": "snow"})
        self.assertEqual(terrain.materials({"terrain": {"theme": {"water": {"assetId": "c"}}}}), {"c": "water"})


class ManifestTests(SimpleTestCase):
    def test_travel_is_validated(self):
        contracts = host().contracts
        for rules in (RULES, {}, {"costs": {}}):
            contracts.validate("schemas/manifest.json", manifest(rules))
        for rules in ({"pace": 0}, {"turns": 1.5}, {"turns": 25}, {"costs": {"lava": 2}}, {"costs": {"woods": -1}},
                      {"costs": {"woods": .01}}, {"formula": "2d6"}):
            with self.subTest(rules=rules), self.assertRaises((ValidationError, ModuleFailure)):
                contracts.validate("schemas/manifest.json", manifest(rules))


class SystemRules(TravelScene):
    def setUp(self):
        super().setUp()
        self.woods = HexTerrain.objects.create(campaign=self.campaign, name="#3f6b3a", color="#3f6b3a", kind="woods")
        self.lake = HexTerrain.objects.create(campaign=self.campaign, name="Lake", color="#2b4c6f", kind="water")
        HexMap.objects.update_or_create(scene=self.scene, defaults={"terrain": {
            str(self.woods.pk): [[2, 2, 9]], str(self.lake.pk): [[4, 2, 9]]}})

    def install(self, rules=RULES):
        Package.objects.create(module_id="test.wilds", version="1.0.0", digest="0" * 64, manifest=manifest(rules), record={})
        ModuleSet.objects.update_or_create(campaign=self.campaign, defaults={"modules": {"test.wilds": "1.0.0"}})
        self.campaign.system = "test.wilds"
        self.campaign.save()

    def costs(self):
        return {row["cost"]: row["cells"] for row in self.seen(self.master)["costs"]}

    def test_the_system_gives_the_costs_the_gm_did_not(self):
        self.assertEqual(self.costs(), {})
        self.install()
        self.assertEqual(self.costs(), {0: [[4, 2, 9]], 2: [[2, 2, 9]]})
        rows = {row["kind"]: row for row in self.seen(self.master)["terrains"]}
        self.assertEqual((rows["woods"]["cost"], rows["woods"]["usual"], rows["water"]["usual"]), (None, 2, 0))
        self.run_travel("terrain", terrainId=str(self.lake.pk), cost=5)
        self.run_travel("terrain", terrainId=str(self.woods.pk), cost=1)
        self.assertEqual(self.costs(), {5: [[4, 2, 9]]})
        self.run_travel("terrain", terrainId=str(self.woods.pk), cost=None)
        self.run_travel("terrain", terrainId=str(self.lake.pk), kind="mountains", cost=None)
        self.assertEqual(self.costs(), {2: [[2, 2, 9]], 3.5: [[4, 2, 9]]})
        for bad in ("lava", None, 3):
            self.refused("terrain", terrainId=str(self.lake.pk), kind=bad)

    def test_pace_and_turns_start_from_the_system_and_stay_with_the_gm(self):
        self.install()
        TravelClock.objects.filter(campaign=self.campaign).delete()
        travel.Travel.objects.filter(scene=self.scene).delete()
        self.run_travel("configure", enabled=True)
        seen = self.seen(self.master)
        self.assertEqual((seen["pace"], seen["turns"]), (6, 3))
        self.run_travel("configure", pace=9)
        self.run_travel("clock", turns=2)
        self.run_travel("configure", enabled=False)
        self.run_travel("configure", enabled=True)
        seen = self.seen(self.master)
        self.assertEqual((seen["pace"], seen["turns"]), (9, 2))

    def test_the_project_tells_the_kind_of_its_terrain_once(self):
        doc = {"cellSize": 70, "layers": [{"id": "a"}], "floors": [
            {"assetId": None, "layerId": "a", "x": 0, "y": 0, "width": 30, "height": 30, "paint": {"color": "#7b746c", "opacity": 1}}]}
        MapBuilderProject.objects.create(campaign=self.campaign, scene=self.scene, name="World", generation={"sourceDocument": doc})
        terrain.refresh(self.scene)
        row = HexTerrain.objects.get(color="#7b746c")
        self.assertEqual((row.kind, row.cost), ("mountains", None))
        self.run_travel("terrain", terrainId=str(row.pk), kind="hills")
        terrain.refresh(self.scene)
        row.refresh_from_db()
        self.assertEqual(row.kind, "hills")

    def walk(self):
        at = self.seen(self.master)["cell"]
        HexMap.objects.filter(scene=self.scene).update(terrain={str(self.woods.pk): [[at[1], at[0] - 9, at[0] + 9]]})
        self.run_travel("go", until="end", cells=[list(at), [at[0] + 1, at[1]]])
        return self.seen(self.master)["log"][0]

    def test_the_log_counts_the_terrain_and_a_note_is_written_once(self):
        entry = self.walk()
        self.assertEqual((entry["terrains"], entry["notes"]), ({"woods": 1}, []))
        note = {"entryId": entry["id"], "key": "test.wilds:rations", "text": "Rations: -2", "shown": True}
        self.run_travel("note", **note)
        self.assertEqual(self.refused("note", **note).code, "conflict")
        self.run_travel("note", entryId=entry["id"], key="test.wilds:lost", text="Secret drift")
        self.assertEqual([row["text"] for row in self.seen(self.master)["log"][0]["notes"]], ["Rations: -2", "Secret drift"])
        self.assertEqual([row["text"] for row in self.seen()["log"][0]["notes"]], ["Rations: -2"])
        for bad in ({"key": ""}, {"key": "a", "text": "x" * 501}, {"key": "a", "text": "\x00"}, {"key": "a", "shown": 1}):
            self.refused("note", **{"entryId": entry["id"], **bad})
        self.assertEqual(self.refused("note", self.player, **{**note, "key": "b"}).code, "forbidden")
        for index in range(travel.MAX_NOTES - 2):
            self.run_travel("note", entryId=entry["id"], key=f"k{index}")
        self.refused("note", entryId=entry["id"], key="one too many")

    def test_the_ground_of_a_covered_way_is_not_told(self):
        entry = self.walk()
        self.op("exploration", enabled=True)
        self.op("explore", state="unknown", all=True)
        shown = self.seen()["log"][0]
        self.assertEqual((shown["cells"], shown["terrains"]), ([], {}))
        self.assertEqual(self.seen(self.master)["log"][0]["terrains"], entry["terrains"])

    def test_the_browser_api_reads_and_acts(self):
        def call(method, user, payload=None):
            return frontend.invoke(self.campaign.pk, user.pk, "maps", method, payload or {}, str(uuid.uuid4()), str(self.scene.pk))
        self.assertEqual(call("travel", self.gm)["tokenId"], str(self.seen(self.master)["tokenId"]))
        self.assertNotIn("terrains", call("travel", self.player))
        call("updateTravel", self.gm, {"op": "configure", "pace": 8})
        self.assertEqual(call("travel", self.player)["pace"], 8)
        with self.assertRaises(ModuleFailure) as error:
            call("updateTravel", self.player, {"op": "configure", "pace": 1})
        self.assertEqual(error.exception.code, "permission_denied")

    def test_archives_refuse_invented_kinds_and_notes(self):
        self.walk()
        entry = TravelEntry.objects.get()
        good = {"start": 0, "days": 0, "cost": 0, "square": True, "cells": [], "encounters": []}
        record = {"model": "gravewright_maps.travelentry"}
        travel.validate({**record, "fields": {**good, "terrains": entry.terrains, "notes": [{"key": "a", "text": "", "shown": False}]}})
        travel.validate({**record, "fields": good})
        for bad in ({"terrains": {"lava": 1}}, {"terrains": {"woods": True}}, {"terrains": []}, {"notes": [{"key": "a"}]}, {"notes": {}}):
            with self.subTest(bad=bad), self.assertRaises(maps.MapError):
                travel.validate({**record, "fields": {**good, **bad}})


class SquareSystemRules(SystemRules, TestCase):
    kind = "square"


class HexagonSystemRules(SystemRules, TestCase):
    kind = "hex-vertical"
