"""Regressions found by reviewing the rendered procedural maps."""

from unittest.mock import patch

from django.test import SimpleTestCase

from gravewright.maps.dungeons.generators import structures
from gravewright.maps.dungeons.recipe import RANDOM_VERSION, clean_recipe
from gravewright.maps.dungeons.rng import stream
from gravewright.maps.dungeons.services import LABELS, build

PROJECT = "00000000-0000-0000-0000-000000000041"


def recipe(kind, **changes):
    return clean_recipe({"type": kind, "seed": "compact-review", "columns": 60, "rows": 45,
                         "rooms": 1, "cellSize": 16, "lighting": "none", **changes})


class ProceduralPolishTests(SimpleTestCase):
    def test_small_keeps_and_chapels_use_the_center_and_have_usable_rooms(self):
        for kind, count in (("castle", 1), ("castle", 2), ("castle", 4), ("temple", 1), ("temple", 3)):
            with self.subTest(kind=kind, count=count):
                parts, report = build(recipe(kind, rooms=count), PROJECT, [], LABELS)
                self.assertEqual(report["rooms"], count)
                rooms = parts["rooms"]
                left, right = min(room["x"] for room in rooms), max(room["x"] + room["width"] for room in rooms)
                top, bottom = min(room["y"] for room in rooms), max(room["y"] + room["height"] for room in rooms)
                self.assertAlmostEqual((left + right) / 2, 30, delta=.5)
                self.assertAlmostEqual((top + bottom) / 2, 22.5, delta=.5)
                self.assertTrue(all(min(room["width"], room["height"]) >= 8 for room in rooms))
                self.assertGreater(left, 1)
                self.assertGreater(top, 1)
                self.assertEqual(report["warnings"], [])

    def test_regular_castles_and_temples_still_use_their_full_grammar(self):
        for kind in ("castle", "temple"):
            for seed in ("polish-first", "polish-second", "polish-blocking-props"):
                with self.subTest(kind=kind, seed=seed), patch.object(structures, "compact", side_effect=AssertionError):
                    value = recipe(kind, rooms=8, seed=seed)
                    streams = {name: stream(RANDOM_VERSION, seed, name)
                               for name in ("rooms", "graph", "corridors", "lighting")}
                    layout = getattr(structures, kind)(value, streams)
                    self.assertEqual(len(layout.rooms), 8)
                    self.assertIn("courtyard" if kind == "castle" else "nave", {room["label"] for room in layout.rooms})
