"""Encounters come from the place's roll table while the party travels, and only the GM learns of them."""
import json
import uuid
from unittest.mock import patch

from django.test import TestCase

from gravewright.administration.archives import export_campaign, import_campaign
from gravewright.chat.models import Message
from gravewright.journals import services as journals
from gravewright.journals.models import Journal
from gravewright.maps import encounters, objects, travel
from gravewright.maps import services as maps
from gravewright.maps.models import HexMap, HexRegion, HexTerrain, TravelEntry
from gravewright.maps.tests.test_travel import TravelScene


class EncounterRules(TravelScene):
    def table(self, title, *names, **data):
        return Journal.objects.create(campaign=self.campaign, creator=self.gm, title=title, type="roll_table", data={
            "entries": [{"id": str(uuid.uuid4()), "name": name, "result": f"{name} attack", "weight": 1} for name in names],
            "withReplacement": True, "resultVisibility": "public", **data})

    def wood(self, cells, **data):
        row = HexTerrain.objects.create(campaign=self.campaign, name="Wood", color="#113311")
        HexMap.objects.update_or_create(scene=self.scene, defaults={"terrain": {str(row.pk): cells}})
        self.run_travel("terrain", terrainId=str(row.pk), **data)
        return row

    def region(self, cells, name="Marsh", **data):
        row = self.op("region-create", name=name, color="#112233", cells=cells)["region"]
        return self.op("region-update", regionId=row["id"], version=row["version"], **data)["region"]

    def names(self, result):
        return [met["name"] for met in result["encounters"]]

    def test_an_encounter_stops_the_party_and_the_route_waits(self):
        table = self.table("Roads", "Bandits")
        self.run_travel("configure", table=str(table.pk), chance=100)
        self.run_travel("propose", self.player, cells=self.line(5))
        result = self.run_travel("go", until="end")
        self.assertEqual(result, {"steps": 1, "encounters": [{"table": "Roads", "name": "Bandits", "result": "Bandits attack"}]})
        self.assertEqual(self.seen()["route"]["cells"], self.line(4, 3))
        self.assertEqual(self.seen(self.master)["log"][0]["encounters"], result["encounters"])

    def test_only_the_gm_learns_of_it(self):
        table = self.table("Roads", "Bandits")  # Its own rolls are public.
        self.run_travel("configure", table=str(table.pk), chance=100)
        self.run_travel("go", cells=self.line(3), until="end")
        message = Message.objects.get(campaign=self.campaign)
        self.assertEqual((message.visibility, message.roll["secret"]), ("gm", True))
        self.assertEqual([row.user_id for row in message.recipients.all()], [self.gm.pk])
        text = json.dumps([self.seen(), objects.layer_state(self.scene, self.who)], default=str)
        for secret in ("Bandits", "Roads", str(table.pk), "encounters", "chance"):
            self.assertNotIn(secret, text)

    def test_a_replay_does_not_tell_a_former_gm(self):
        table = self.table("Roads", "Bandits")
        self.run_travel("configure", table=str(table.pk), chance=100)
        request, payload = uuid.uuid4(), {"mapId": str(self.scene.pk), "op": "go", "cells": self.line(1), "until": "end"}
        first = maps.command(self.campaign.pk, self.gm.pk, "travel", payload, request)
        self.assertEqual(maps.command(self.campaign.pk, self.gm.pk, "travel", payload, request), first)
        self.assertEqual(Message.objects.count(), 1)
        self.master.role = "player"
        self.master.save()
        with self.assertRaises(maps.MapError):
            maps.command(self.campaign.pk, self.gm.pk, "travel", payload, request)

    def test_the_region_decides_before_the_terrain_and_the_map(self):
        roads, trees, swamp = (self.table(name, name + " beast") for name in ("Roads", "Trees", "Swamp"))
        self.run_travel("configure", table=str(roads.pk), chance=100, stops=False)
        self.wood([[2, 4, 6]], table=str(trees.pk))
        self.region([[2, 5, 5]], table=str(swamp.pk))
        self.region([[2, 6, 6]], "Safe valley", chance=0)
        result = self.run_travel("go", cells=self.line(5), until="end")
        self.assertEqual(self.names(result), ["Roads beast", "Trees beast", "Swamp beast", "Roads beast"])
        self.assertEqual([met["cell"] for met in TravelEntry.objects.get().encounters], [[3, 2], [4, 2], [5, 2], [7, 2]])

    def test_the_chance_is_a_percentage(self):
        self.run_travel("configure", table=str(self.table("Roads", "Bandits").pk), chance=30, stops=False)
        with patch("gravewright.maps.encounters.secrets", **{"randbelow.side_effect": [30, 29, 99, 0]}):
            result = self.run_travel("go", cells=self.line(4), until="end")
        self.assertEqual([met["cell"] for met in TravelEntry.objects.get().encounters], [[4, 2], [6, 2]])
        self.assertEqual(len(result["encounters"]), 2)
        self.run_travel("configure", chance=0)
        self.assertEqual(self.run_travel("go", cells=self.line(1, 6), until="end")["encounters"], [])

    def test_checks_by_turn_follow_the_time(self):
        self.run_travel("configure", table=str(self.table("Roads", "Bandits").pk), chance=100, checks="turn", stops=False)
        result = self.run_travel("go", cells=self.line(5), until="end")  # Two cells a turn.
        self.assertEqual([met["cell"] for met in TravelEntry.objects.get().encounters], [[4, 2], [6, 2]])
        self.region([[2, 8, 8]], cost=5)
        self.run_travel("go", cells=self.line(1, 7), until="end")  # From half a turn to three: three ends.
        self.assertEqual(len(self.seen(self.master)["log"][0]["encounters"]), 3)
        self.assertEqual(len(result["encounters"]), 2)

    def test_resting_is_checked_by_turn_and_interrupted(self):
        self.run_travel("configure", table=str(self.table("Roads", "Bandits").pk), chance=50, checks="turn")
        self.run_travel("clock", turns=4)
        with patch("gravewright.maps.encounters.secrets", **{"randbelow.side_effect": [80, 10]}):
            result = self.run_travel("rest", until="day")
        self.assertEqual((self.names(result), self.seen()["day"], self.seen()["turn"]), (["Bandits"], 1, 3))
        self.run_travel("configure", checks="cell")
        self.assertEqual(self.run_travel("rest", until="day"), {"encounters": []})
        self.assertEqual((self.seen()["day"], self.seen()["turn"]), (2, 1))

    def test_what_was_met_leaves_a_table_without_replacement(self):
        table = self.table("Roads", "Bandits", withReplacement=False)
        self.run_travel("configure", table=str(table.pk), chance=100)
        self.assertEqual(self.run_travel("go", cells=self.line(3), until="end")["steps"], 1)
        self.assertEqual(self.run_travel("go", cells=self.line(3, 3), until="end"), {"steps": 3, "encounters": []})
        self.assertEqual(self.refused_journal("encounter"), "empty")

    def refused_journal(self, op):
        with self.assertRaises(journals.JournalError) as error:
            self.run_travel(op)
        return error.exception.code

    def test_a_public_table_does_not_show_players_what_was_drawn(self):
        table = self.table("Roads", "Bandits", "Merchant", withReplacement=False)
        table.visibility = "public"
        table.save()
        journals.command(self.campaign.pk, self.gm.pk, "access", {
            "journal_id": str(table.pk), "target_user_id": str(self.player.pk), "access_level": "owner"}, uuid.uuid4())
        self.run_travel("configure", table=str(table.pk), chance=100)
        self.run_travel("encounter")

        def shown(user):
            row = next(row for row in journals.state(self.campaign.pk, user.pk)["journals"] if row["id"] == str(table.pk))
            return row
        self.assertEqual(sum(entry["drawn"] for entry in shown(self.gm)["roll_table"]["entries"]), 1)
        theirs = shown(self.player)
        self.assertEqual((sum(entry["drawn"] for entry in theirs["roll_table"]["entries"]), theirs["roll_table"]["totalWeight"]), (0, 2))
        self.assertNotIn("drawnSecretly", json.dumps(theirs))
        journals.command(self.campaign.pk, self.player.pk, "update", {
            "journal_id": str(table.pk), "version": theirs["version"], "title": "Roads", "data": theirs["roll_table"]}, uuid.uuid4())
        self.assertEqual(sum(entry["drawn"] for entry in shown(self.gm)["roll_table"]["entries"]), 1)
        journals.command(self.campaign.pk, self.gm.pk, "reset", {"journal_id": str(table.pk)}, uuid.uuid4())
        self.assertNotIn("drawnSecretly", json.dumps(shown(self.gm)))

    def test_rolling_by_hand_ignores_the_chance(self):
        self.assertIn("no encounter table", str(self.refused("encounter")))
        self.run_travel("configure", table=str(self.table("Roads", "Bandits").pk), chance=0)
        self.assertEqual(self.names(self.run_travel("encounter")), ["Bandits"])
        self.assertEqual(TravelEntry.objects.count(), 0)
        self.assertEqual(self.refused("encounter", self.player).code, "forbidden")

    def test_a_walk_has_a_limit_of_encounters(self):
        self.run_travel("configure", table=str(self.table("Roads", "Bandits").pk), chance=100, stops=False)
        self.assertEqual(self.run_travel("go", cells=self.line(12), until="end")["steps"], encounters.MAX_FOUND)

    def test_settings_are_validated(self):
        diary = Journal.objects.create(campaign=self.campaign, creator=self.gm, title="Diary", type="diary", data={})
        for wrong in ({"table": str(diary.pk)}, {"table": str(uuid.uuid4())}, {"chance": 101}, {"chance": -1}, {"chance": None},
                      {"chance": 1.5}, {"chance": True}, {"checks": "week"}, {"stops": 1}):
            self.refused("configure", **wrong)
        with self.assertRaises(maps.MapError):
            self.region([[2, 5, 5]], chance=101)

    def test_a_deleted_table_leaves_no_encounters(self):
        table = self.table("Roads", "Bandits")
        self.run_travel("configure", table=str(table.pk), chance=100)
        self.assertEqual(self.seen(self.master)["tables"], [{"id": str(table.pk), "title": "Roads"}])
        table.delete()
        self.assertIsNone(self.seen(self.master)["table"])
        self.assertEqual(self.run_travel("go", cells=self.line(2), until="end"), {"steps": 2, "encounters": []})

    def test_a_campaign_copy_keeps_tables_and_what_was_met(self):
        table = self.table("Roads", "Bandits")
        self.run_travel("configure", table=str(table.pk), chance=100)
        self.wood([[2, 9, 9]], table=str(table.pk), chance=5)
        self.region([[2, 8, 8]], table=str(table.pk), chance=7)
        self.run_travel("go", cells=self.line(1), until="end")
        copy = import_campaign(export_campaign(self.campaign), self.gm, "Copy")
        new = Journal.objects.get(campaign=copy, title="Roads").pk
        region, wood = HexRegion.objects.get(scene__campaign=copy), HexTerrain.objects.get(campaign=copy)
        self.assertNotEqual(new, table.pk)
        self.assertEqual((region.table, region.chance, wood.table, wood.chance), (new, 7, new, 5))
        self.assertEqual(TravelEntry.objects.get(campaign=copy).encounters[0]["name"], "Bandits")
        shown = travel.view(region.scene, maps.member(copy.pk, self.gm.pk))
        self.assertEqual((shown["table"], shown["chance"]), (str(new), 100))


class SquareEncounters(EncounterRules, TestCase):
    kind = "square"


class HexagonEncounters(EncounterRules, TestCase):
    kind = "hex-vertical"
