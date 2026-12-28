"""The party travels: routes are drawn by players, decided by the GM, and cost what the map says."""
import json
import uuid

from django.test import Client, SimpleTestCase, TestCase

from gravewright.administration.archives import export_campaign, import_campaign
from gravewright.maps import services as maps
from gravewright.maps import terrain, travel
from gravewright.maps.models import HexMap, HexRegion, HexTerrain, MapBuilderProject, SceneState, Travel, TravelClock, TravelEntry
from gravewright.maps.tests.test_exploration import ExplorationScene
from gravewright.tokens.models import Token


class TopFloorTests(SimpleTestCase):
    POINTS = [(.5, .5), (1.5, .5), (2.5, .5), (3.5, .5)]

    def tops(self, floors, layers=("a",)):
        import numpy
        doc = {"layers": [{"id": layer} for layer in layers], "floors": floors}
        return terrain.tops(doc, numpy.array(self.POINTS)).tolist()

    def floor(self, x, width, layer="a", **data):
        return {"x": x, "y": 0, "width": width, "height": 1, "layerId": layer, "assetId": None, **data}

    def test_the_last_floor_of_the_highest_layer_is_on_top(self):
        self.assertEqual(self.tops([self.floor(0, 2), self.floor(1, 2)]), [0, 1, 1, -1])
        self.assertEqual(self.tops([self.floor(0, 2, "b"), self.floor(1, 2)], ("a", "b")), [0, 0, 1, -1])

    def test_shapes_holes_and_faint_paint(self):
        half = {"contours": [[[0, 0], [.5, 0], [.5, 1], [0, 1]]], "cuts": [[[0, 0], [.25, 0], [.25, 1], [0, 1]]]}
        self.assertEqual(self.tops([self.floor(0, 4, shape=half)]), [-1, 0, -1, -1])
        self.assertEqual(self.tops([self.floor(0, 4), self.floor(0, 4, paint={"color": "#112233", "opacity": .2})]), [0] * 4)

    def test_erasing_uncovers_only_its_own_layer(self):
        erase = {"operation": "erase", "points": [[.5, .5, 1]], "radius": [.5, .9], "hardness": 1}
        floors = [self.floor(0, 4), self.floor(0, 4, "b"), self.floor(1, 2, "b", brush=erase)]
        self.assertEqual(self.tops(floors, ("a", "b")), [1, 0, 0, 1])


class TravelScene(ExplorationScene):
    def setUp(self):
        super().setUp()
        self.op("exploration", enabled=False)
        self.run_travel("configure", enabled=True, pace=2)

    def run_travel(self, op, user=None, scene=None, **data):
        result = maps.command(self.campaign.pk, (user or self.gm).pk, "travel",
                              {"mapId": str((scene or self.scene).pk), "op": op, **data}, uuid.uuid4())
        self.scene.refresh_from_db()
        return result

    def refused(self, op, user=None, **data):
        with self.assertRaises(maps.MapError) as error:
            self.run_travel(op, user, **data)
        return error.exception

    def seen(self, who=None):
        return travel.view(self.scene, who or self.who)

    def line(self, length, first=2):
        return [[q, 2] for q in range(first, first + length + 1)]

    def cost(self, cost, cells, name="Marsh"):
        region = self.op("region-create", name=name, color="#112233", cells=cells)["region"]
        self.op("region-update", regionId=region["id"], version=region["version"], cost=cost)
        return region


class TravelRules(TravelScene):
    def test_turning_it_on_chooses_the_players_character(self):
        self.assertEqual(Travel.objects.get(scene=self.scene).token, self.token.pk)
        self.assertEqual(tuple(self.seen()["cell"]), (2, 2))
        self.assertEqual(self.state()["travel"]["propose"], True)
        self.assertNotIn("travel", maps.view(self.scene))

    def test_a_player_draws_and_the_gm_walks_it_by_turns(self):
        self.run_travel("propose", self.player, cells=self.line(5))
        self.token.refresh_from_db()
        self.assertEqual((self.token.grid_x, self.token.grid_y), self.place(2, 2))
        self.assertTrue(self.seen()["route"]["mine"])
        self.assertEqual(self.seen(self.master)["route"]["by"], self.player.name)
        self.refused("go", self.player, until="end")
        self.assertEqual(self.run_travel("go", until="turn"), {"steps": 2, "encounters": []})
        self.assertEqual(tuple(self.seen()["cell"]), (4, 2))
        self.assertEqual(self.seen()["route"]["cells"], self.line(3, 4))
        self.assertEqual((self.seen()["day"], self.seen()["turn"]), (2, 1))
        self.assertEqual(self.run_travel("go", until="end")["steps"], 3)
        self.assertIsNone(self.seen()["route"])
        log = self.seen()["log"]
        self.assertEqual([(row["day"], row["steps"], row["cost"], row["days"]) for row in log], [(2, 3, 3, 1.5), (1, 2, 2, 1)])
        self.assertNotIn("map", log[0])
        self.assertEqual(self.seen(self.master)["log"][0]["map"], self.scene.name)
        # Half of a turn is left, so the next one stops at the next cell.
        self.assertEqual(self.run_travel("go", cells=self.line(4, 7), until="turn")["steps"], 1)

    def test_the_token_really_moves(self):
        self.run_travel("go", cells=self.line(3), until="end")
        self.token.refresh_from_db()
        for value, wanted in zip((self.token.grid_x, self.token.grid_y), self.place(5, 2), strict=True):
            self.assertAlmostEqual(value, wanted, 5)

    def test_regions_make_the_way_longer_or_close_it(self):
        self.cost(3, [[2, 3, 3]])
        self.run_travel("go", cells=self.line(2), until="end")
        self.assertEqual(self.seen()["log"][0]["cost"], 4)
        self.cost(0, [[2, 5, 5]], "Lake")
        self.assertIn("cannot be crossed", str(self.refused("go", cells=self.line(3, 4), until="end")))
        self.refused("propose", self.player, cells=self.line(3, 4))
        for wrong in (-1, .01, 101, "2", True, float("nan")):
            with self.assertRaises(maps.MapError):
                self.cost(wrong, [[3, 1, 1]], "Bog")

    def test_routes_that_are_not_routes(self):
        for cells in ([], [[2, 2]], [[3, 2], [4, 2]], [[2, 2], [4, 2]], [[2, 2], [2, 2]], "x", [[2, 2], [3]], [[2, 2], [3.0, 2]],
                      [[2, 2], [True, 2]], self.line(501)):
            self.refused("propose", self.player, cells=cells)

    def test_streamers_cannot_propose(self):
        self.who.role = "streamer"
        with self.assertRaises(maps.MapError) as error:
            travel.apply(self.scene, self.who, {"op": "propose", "cells": self.line(1)})
        self.assertEqual((error.exception.code, self.state()["travel"]["propose"]), ("forbidden", False))

    def test_players_only_propose_and_withdraw_their_own(self):
        self.run_travel("propose", self.player, cells=self.line(2))
        for op, data in (("configure", {"pace": 9}), ("clock", {"day": 9}), ("rest", {"until": "day"}), ("go", {"until": "end"}),
                         ("terrain", {"terrainId": str(uuid.uuid4()), "cost": 1}), ("forget", {"entryId": str(uuid.uuid4())})):
            self.assertEqual(self.refused(op, self.player, **data).code, "forbidden", op)
        self.run_travel("cancel", self.player)
        self.assertIsNone(self.seen()["route"])
        self.run_travel("propose", cells=self.line(2))
        self.assertIsNone(self.seen()["route"])
        self.assertIsNotNone(self.seen(self.master)["route"])
        self.refused("cancel", self.player)

    def test_moving_the_party_by_hand_voids_the_route(self):
        self.run_travel("propose", self.player, cells=self.line(2))
        self.walk(6, 6)
        self.assertIsNone(self.seen(self.master)["route"])
        self.assertEqual(self.refused("go", until="end").code, "conflict")

    def test_time_is_one_for_all_maps(self):
        self.run_travel("clock", turns=4, day=3, turn=2)
        self.assertEqual((self.seen()["day"], self.seen()["turn"]), (3, 2))
        self.run_travel("rest", until="turn")
        self.assertEqual((self.seen()["day"], self.seen()["turn"]), (3, 3))
        other = type(self.scene).objects.create(campaign=self.campaign, name="Forest", width=200, height=200, settings=self.scene.settings)
        self.assertEqual(travel.view(other, self.master)["day"], 3)
        self.run_travel("rest", until="day", scene=other)
        self.assertEqual((self.seen()["day"], self.seen()["turn"]), (4, 1))
        self.run_travel("clock", turns=3)
        self.assertEqual((self.seen()["day"], self.seen()["turn"]), (4, 1))
        entry = self.seen(self.master)["log"][0]
        self.assertEqual((entry["steps"], entry["map"]), (0, "Forest"))
        self.run_travel("forget", entryId=entry["id"])
        self.assertEqual((self.seen()["day"], len(self.seen()["log"])), (4, 1))
        for wrong in ({"turns": 0}, {"turns": 99}, {"day": 0}, {"day": 1.5}, {"turn": 4}):
            self.refused("clock", **wrong)

    def test_the_log_is_bounded(self):
        TravelEntry.objects.bulk_create(TravelEntry(campaign=self.campaign) for _ in range(travel.MAX_ENTRIES))
        self.run_travel("rest", until="day")
        self.assertEqual(TravelEntry.objects.filter(campaign=self.campaign).count(), travel.MAX_ENTRIES)
        self.assertEqual(len(self.seen()["log"]), travel.LOG)

    def test_a_replayed_request_walks_once(self):
        request = uuid.uuid4()
        payload = {"mapId": str(self.scene.pk), "op": "go", "cells": self.line(2), "until": "end"}
        results = [maps.command(self.campaign.pk, self.gm.pk, "travel", payload, request) for _ in range(2)]
        self.assertEqual(results[0], results[1])
        self.assertEqual(TravelEntry.objects.count(), 1)

    def test_travel_that_is_off_says_nothing(self):
        self.run_travel("configure", enabled=False)
        self.assertEqual((self.state()["travel"], self.seen()), ({"enabled": False}, {"enabled": False}))
        self.refused("propose", self.player, cells=self.line(1))

    # What players learn

    def test_players_read_costs_of_known_cells_only(self):
        self.op("exploration", enabled=True)
        wood = HexTerrain.objects.create(campaign=self.campaign, name="Cursed wood", color="#112233", cost=4)
        HexMap.objects.filter(scene=self.scene).update(terrain={str(wood.pk): [[2, 2, 9]]})
        self.cost(7, [[2, 3, 6]], "Ogre lands")
        seen = self.seen()
        costs = {tuple(cell): row["cost"] for row in seen["costs"] for cell in self.cells(row["cells"])}
        # Explored: everything. Sighted: what the picture shows. Unknown: nothing.
        self.assertEqual(costs, {(2, 2): 4, (3, 2): 4})
        self.assertEqual(self.cells(seen["known"]), set.union(*self.known()))
        text = json.dumps(seen) + json.dumps(self.state(), default=str)
        for secret in ("Cursed", "Ogre", str(wood.pk)):
            self.assertNotIn(secret, text)
        self.assertEqual(self.seen(self.master)["terrains"][0]["name"], "Cursed wood")

    def test_an_unknown_obstacle_is_told_to_the_gm_alone(self):
        self.op("exploration", enabled=True)
        self.cost(0, [[2, 5, 5]], "Chasm")
        self.run_travel("propose", self.player, cells=self.line(4))
        self.assertIn("cannot be crossed", str(self.refused("go", until="end")))
        self.assertNotIn(0, [row["cost"] for row in self.seen()["costs"]])

    def test_the_walk_explores_and_the_log_names_what_players_may_read(self):
        self.op("exploration", enabled=True)
        self.op("place-save", q=4, r=2, version=0, name="Old well", shown=True)
        self.op("place-save", q=5, r=2, version=0, name="Secret door")
        self.run_travel("go", cells=self.line(2), until="end")
        self.assertLessEqual({(2, 2), (3, 2), (4, 2)}, self.known()[0])
        self.assertEqual(self.seen()["log"][0]["place"], "Old well")
        self.run_travel("go", cells=self.line(1, 4), until="end")
        self.assertEqual(self.seen()["log"][0]["place"], "")
        self.assertEqual(self.seen(self.master)["log"][0]["place"], "Secret door")
        self.op("explore", state="unknown", all=True)
        self.assertEqual([row["cells"] for row in self.seen()["log"]], [[], []])
        self.assertIsNone(self.seen()["cell"])
        self.refused("propose", self.player, cells=self.line(1, 5))

    def test_a_token_of_the_gm_explores_while_it_is_the_party(self):
        cart = self.monster(9, 9, "Caravan")
        self.op("exploration", enabled=True)
        self.assertNotIn((9, 9), self.known()[0])
        self.run_travel("configure", tokenId=str(cart.pk))
        self.run_travel("go", cells=[[9, 9], [9, 8]], until="end")
        self.assertLessEqual({(9, 9), (9, 8)}, self.known()[0])

    def test_the_manual_fog_covers_costs(self):
        self.cost(5, [[2, 3, 6]])
        SceneState.objects.update_or_create(scene=self.scene, defaults={
            "lighting": {"mode": "manual"}, "fog": {"enabled": True, "baseline": "hide_all", "ops": [], "version": 1}})
        self.scene.refresh_from_db()
        self.assertEqual((self.seen()["costs"], self.seen()["cell"]), ([], None))
        self.assertTrue(self.seen(self.master)["costs"])

    def test_the_endpoint_answers_each_member(self):
        client = Client()
        self.assertIn(client.get(f"/api/maps/{self.scene.pk}/travel").status_code, (302, 401, 403, 404))
        client.force_login(self.player)
        answer = client.get(f"/api/maps/{self.scene.pk}/travel").json()
        self.assertNotIn("terrains", answer)
        self.assertNotIn("tokens", answer)

    # Terrain

    def test_terrain_comes_from_the_project_and_follows_the_grid(self):
        cell = 10
        doc = {"cellSize": cell, "layers": [{"id": "a"}], "floors": [
            {"id": "1", "assetId": None, "layerId": "a", "x": 0, "y": 0, "width": 20, "height": 20, "paint": {"color": "#00ff00", "opacity": 1}},
            {"id": "2", "assetId": None, "layerId": "a", "x": 0, "y": 0, "width": 5, "height": 20, "paint": {"color": "#0000ff", "opacity": 1}}]}
        MapBuilderProject.objects.create(campaign=self.campaign, scene=self.scene, name="World", generation={"sourceDocument": doc})
        self.run_travel("configure", enabled=True)
        rows = {row["color"]: row for row in self.seen(self.master)["terrains"]}
        self.assertEqual(set(rows), {"#00ff00", "#0000ff"})
        self.run_travel("terrain", terrainId=rows["#0000ff"]["id"], cost=0)
        blocked = {tuple(at) for row in self.seen()["costs"] if row["cost"] == 0 for at in self.cells(row["cells"])}
        self.assertTrue(blocked)
        for at in blocked:
            self.assertLess(self.middle(*at)[0], 50)
        self.assertEqual(len(blocked), rows["#0000ff"]["cells"])
        maps.command(self.campaign.pk, self.gm.pk, "update", {
            "mapId": str(self.scene.pk), "version": self.scene.version, "settings": {"gridSize": 20}}, uuid.uuid4())
        self.scene.refresh_from_db()
        self.assertLess(sum(row["cells"] for row in self.seen(self.master)["terrains"]), sum(row["cells"] for row in rows.values()))
        self.assertEqual(HexTerrain.objects.filter(campaign=self.campaign).count(), 2)

    # Copies

    def test_a_campaign_copy_keeps_the_journey(self):
        self.cost(3, [[2, 4, 4]])
        self.run_travel("go", cells=self.line(1), until="end")
        self.run_travel("propose", cells=self.line(2, 3))
        archive = export_campaign(self.campaign)
        copy = import_campaign(archive, self.gm, "Copy")
        row = Travel.objects.get(scene__campaign=copy)
        self.assertEqual(row.token, Token.objects.get(scene=row.scene, actor__name=self.token.actor.name).pk)
        self.assertEqual(TravelClock.objects.get(campaign=copy).elapsed, .5)
        self.assertEqual(TravelEntry.objects.get(campaign=copy).scene, row.scene)
        self.assertEqual(HexRegion.objects.get(scene=row.scene).cost, 3)
        self.assertTrue(travel.view(row.scene, maps.member(copy.pk, self.gm.pk))["route"])

    def cells(self, runs):
        return {(q, r) for r, first, last in runs for q in range(first, last + 1)}


class SquareTravel(TravelRules, TestCase):
    kind = "square"


class VerticalTravel(TravelRules, TestCase):
    kind = "hex-vertical"


class HorizontalTravel(TravelRules, TestCase):
    kind = "hex-horizontal"


class ArchiveTests(SimpleTestCase):
    def test_impossible_records_are_refused(self):
        good = {"travel": {"pace": 4, "token": None, "route": {}, "table": None, "chance": 20, "checks": "cell", "stops": True}, "travelclock": {"elapsed": 1.5, "turns": 2},
                "travelentry": {"start": 0, "days": 1, "cost": 2, "square": False, "cells": [[0, 0], [1, 0]],
                                "encounters": [{"cell": [1, 0], "table": "Roads", "name": "Bandits", "result": ""}]}}
        for name, fields in good.items():
            travel.validate({"model": f"gravewright_maps.{name}", "fields": fields})
        for name, wrong in (("travel", {"pace": 0}), ("travel", {"token": "x"}), ("travel", {"route": {"cells": []}}), ("travel", {"route": [1]}),
                            ("travelclock", {"elapsed": -1}), ("travelclock", {"turns": 0}), ("travelentry", {"cells": [[0, 0]]}),
                            ("travelentry", {"cells": [[0, "1"], [0, 1]]}), ("travelentry", {"days": float("inf")}), ("travel", {"checks": "x"}), ("travel", {"chance": 101}),
                            ("travel", {"table": "x"}), ("travelentry", {"encounters": [{"name": "Bandits"}]}), ("travelentry", {"encounters": {}})):
            with self.assertRaises(Exception, msg=wrong):
                travel.validate({"model": f"gravewright_maps.{name}", "fields": {**good[name], **wrong}})
