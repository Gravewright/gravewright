"""The offered quantities fit, including deterministic placement fallbacks."""

from contextlib import ExitStack
from unittest.mock import patch

from django.test import SimpleTestCase

from gravewright.maps.dungeons import capacity, recipe, services
from gravewright.maps.dungeons.generators import caves, city, corridors, labyrinth, outdoors, ruins, structures
from gravewright.maps.dungeons.themes import variants
from gravewright.maps.services import MapError

PROJECT = "00000000-0000-0000-0000-000000000007"


def settings(kind="dungeon", size=(15, 15), rooms=1, **changes):
    return {"type": kind, "columns": size[0], "rows": size[1], "rooms": rooms,
            "seed": "Reserved room capacity", "cellSize": 32, "lighting": "none", **changes}


class ProceduralCapacityTests(SimpleTestCase):
    def test_prison_limit_matches_validation_and_saved_recipes_survive(self):
        raw = settings(variant="prison", rooms=5)
        self.assertEqual(capacity.describe({key: raw[key] for key in ("type", "variant", "columns", "rows", "rooms")}),
                         {"rooms": {"min": 1, "max": 3}, "loops": {"min": 0, "max": 0}})
        with self.assertRaisesMessage(MapError, "5 rooms do not fit"):
            recipe.clean_recipe(raw)
        self.assertEqual(recipe.clean_recipe(raw, stored=True)["rooms"], 5)
        for count in (1, 2, 3):
            _, report = services.build(recipe.clean_recipe({**raw, "rooms": count}), PROJECT, [], services.LABELS)
            self.assertEqual(report["rooms"], count)

    def test_request_validation_and_type_specific_limits(self):
        base = {"type": "dungeon", "columns": 30, "rows": 30, "rooms": 6}
        self.assertEqual(capacity.describe(base)["loops"]["max"], 6)
        self.assertEqual(capacity.describe({**base, "type": "labyrinth", "rooms": 1})["loops"]["max"], 8)
        for invalid in ({"columns": True}, {"rows": 11}, {"rooms": 0}, {"rooms": False}, {"rooms": 33},
                        {"variant": "unknown"}, {"type": []}, {"extra": 1}):
            with self.subTest(invalid=invalid), self.assertRaises(MapError):
                capacity.describe({**base, **invalid})
        self.assertIsNone(capacity.describe({**base, "type": "world"})["rooms"])
        for kind in ("world", "castle", "temple", "city", "ruins"):
            self.assertEqual(capacity.describe({**base, "type": kind})["loops"]["max"], 0)
        self.assertEqual(capacity.maximum("city", "port", 12, 12), 2)
        self.assertLess(capacity.maximum("cave", "natural", 15, 15), capacity.maximum("dungeon", "classic", 15, 15))

    def test_one_room_works_for_every_variant(self):
        for kind in recipe.TYPES:
            if kind == "world":
                continue
            for variant in variants(kind):
                with self.subTest(kind=kind, variant=variant):
                    _, report = services.build(recipe.clean_recipe(settings(kind, size=(12, 12), variant=variant)),
                                               PROJECT, [], services.LABELS)
                    self.assertEqual(report["rooms"], 1)
                    self.assertEqual(report["roomList"][0]["role"], "entrance")

    def test_constructive_fallbacks_fit_every_offered_quantity(self):
        # Bypass all rejection sampling. This proves capacity is backed by a
        # real placement rather than the luck of the seeds used in the test.
        with ExitStack() as stack:
            for module in (caves, city, corridors, labyrinth, outdoors, ruins, structures):
                stack.enter_context(patch.object(module, "LAYOUT_ATTEMPTS", 0))
            for kind in recipe.TYPES:
                if kind == "world":
                    continue
                for size in ((12, 12), (15, 15), (30, 24)):
                    for count in range(1, capacity.maximum(kind, variants(kind)[0], *size) + 1):
                        with self.subTest(kind=kind, size=size, count=count):
                            clean = recipe.clean_recipe(settings(kind, size=size, rooms=count, loops=2))
                            parts, report = services.build(clean, PROJECT, [], services.LABELS)
                            self.assertEqual(report["rooms"], count)
                            self.assertTrue(parts["floors"])

    def test_small_forest_without_hills_and_reserved_cave_outline(self):
        for raw in (settings("forest", size=(12, 12), seed="one-room-audit"),
                    settings("cave", size=(28, 24), variant="ice", rooms=4, seed="Capacity smoke")):
            with self.subTest(raw=raw):
                _, report = services.build(recipe.clean_recipe(raw), PROJECT, [], services.LABELS)
                self.assertEqual(report["rooms"], raw["rooms"])

    def test_reserved_extreme_aspects_and_nondefault_variants(self):
        with ExitStack() as stack:
            for module in (caves, city, corridors, labyrinth, outdoors, ruins, structures):
                stack.enter_context(patch.object(module, "LAYOUT_ATTEMPTS", 0))
            for kind in recipe.TYPES:
                if kind == "world":
                    continue
                for size in ((12, 60), (60, 12), (60, 60)):
                    variant = {"city": "port", "cave": "ice", "dungeon": "prison", "forest": "jungle",
                               "castle": "winter", "temple": "jungle", "hybrid": "flooded",
                               "catacombs": "royal", "labyrinth": "hedge", "ruins": "swamp",
                               "puzzle": "arcane"}[kind]
                    count = capacity.maximum(kind, variant, *size)
                    with self.subTest(kind=kind, size=size, count=count, variant=variant):
                        raw = settings(kind, size=size, rooms=count, variant=variant)
                        _, report = services.build(recipe.clean_recipe(raw), PROJECT, [], services.LABELS)
                        self.assertEqual(report["rooms"], count)

    def test_narrow_large_maze_keeps_enough_cells_across(self):
        for size in ((12, 384), (384, 12)):
            with self.subTest(size=size):
                count = capacity.maximum("labyrinth", "stone", *size)
                _, report = services.build(recipe.clean_recipe(settings("labyrinth", size=size, rooms=count)),
                                           PROJECT, [], services.LABELS)
                self.assertEqual(report["rooms"], count)

    def test_regular_seed_output_keeps_its_layout(self):
        # Room limits do not consume RNG or change recipes that already fit.
        raw = settings(size=(40, 30), rooms=7, seed="Existing seed")
        clean = recipe.clean_recipe(raw)
        before = services.build(clean, PROJECT, [], services.LABELS)
        capacity.describe({key: raw[key] for key in ("type", "columns", "rows", "rooms")})
        self.assertEqual(before, services.build(clean, PROJECT, [], services.LABELS))
