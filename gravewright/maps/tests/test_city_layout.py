"""City streets connect doors and plazas while preserving usable yards and harbor."""

import math
from unittest.mock import patch

from django.test import SimpleTestCase

from gravewright.maps.builder_render import _floor_shape_mask
from gravewright.maps.dungeons import capacity, recipe, services, verify
from gravewright.maps.dungeons.generators import city
from gravewright.maps.dungeons.layout import components
from gravewright.maps.dungeons.rng import stream
from gravewright.maps.dungeons.themes import variants


PROJECT = "00000000-0000-0000-0000-000000000027"


def settings(columns=30, rows=30, rooms=9, variant="medieval", **changes):
    return recipe.clean_recipe({"type": "city", "variant": variant, "columns": columns, "rows": rows,
                                "rooms": rooms, "loops": 0, "cellSize": 16, "lighting": "none",
                                "seed": "city-audit-0", **changes})


def generate(value):
    return city.city(value, {name: stream(recipe.RANDOM_VERSION, value["seed"], name)
                             for name in ("rooms", "graph", "corridors", "lighting")})


def building_zone(zone):
    return 0 < zone < city.STREET_ZONE or zone >= city.BUILDING_ZONES


def public_cells(layout):
    return {key for extra in layout.extra_floors if extra.get("slot") in ("street", "plaza")
            for key in extra.get("cells", [])}


class CityLayoutTests(SimpleTestCase):
    def assert_public_access(self, layout):
        public = public_cells(layout)
        self.assertTrue(public, "The city needs a visible public route.")
        self.assertEqual(len(components(layout, lambda key: key in public)), 1,
                         "Street, plaza and dock surfaces must form one connected network.")
        self.assertFalse(any(building_zone(layout.zone[key]) for key in public),
                         "Road paint must not cover buildings.")
        for door in layout.doors:
            with self.subTest(door=door["edge"]):
                x1, y1, x2, y2 = door["edge"]
                adjacent = ((min(x1, x2), y1 - 1), (min(x1, x2), y1)) if y1 == y2 else (
                    (x1 - 1, min(y1, y2)), (x1, min(y1, y2)))
                outside = [layout.index(x, y) for x, y in adjacent if layout.inside(x, y)
                           and not building_zone(layout.zone[layout.index(x, y)])]
                self.assertTrue(outside, "Every door must have an exterior approach.")
                self.assertTrue(any(key in public for key in outside),
                                "A visible walkway must link each building door to the public network.")

    def assert_plaza_siting(self, layout, variant):
        plaza = {key for extra in layout.extra_floors if extra.get("slot") == "plaza"
                 for key in extra.get("cells", [])}
        shore = layout.rows - max(4, layout.rows // 6) if variant == "port" else layout.rows
        self.assertTrue(all(key // layout.columns < shore for key in plaza), "Plazas stay out of the harbor.")
        self.assertFalse(any(building_zone(layout.zone[key]) for key in plaza))
        for item in layout.props:
            if item["slot"] not in ("fountain", "stall", "bench"):
                continue
            with self.subTest(slot=item["slot"], center=(item["x"], item["y"])):
                angle = math.radians(item["rotation"])
                half = item["size"] / 2
                corners = [(item["x"] + x * math.cos(angle) - y * math.sin(angle),
                            item["y"] + x * math.sin(angle) + y * math.cos(angle))
                           for x, y in ((-half, -half), (half, -half), (half, half), (-half, half))]
                for y in range(math.floor(min(y for _, y in corners)), math.ceil(max(y for _, y in corners))):
                    for x in range(math.floor(min(x for x, _ in corners)), math.ceil(max(x for x, _ in corners))):
                        self.assertTrue(layout.inside(x, y), "Plaza furniture must fit inside the map.")
                        key = layout.index(x, y)
                        self.assertTrue(layout.floor[key], "Plaza furniture needs dry public ground.")
                        self.assertFalse(building_zone(layout.zone[key]),
                                         "Rotated plaza furniture must not overlap a building.")
            if item["slot"] == "fountain":
                self.assertIn(layout.index(int(item["x"]), int(item["y"])), plaza,
                              "Fountains require a real plaza even when reserved placement was used.")

    def test_city_variants_have_connected_public_approaches_and_valid_plazas(self):
        for variant in variants("city"):
            for columns, rows, rooms in ((30, 30, 9), (50, 40, 8)):
                for seed in ("city-audit-0", "city-audit-1"):
                    with self.subTest(variant=variant, size=(columns, rows), seed=seed):
                        value = settings(columns, rows, rooms, variant, seed=seed)
                        layout = generate(value)
                        self.assertEqual(len(layout.rooms), rooms)
                        self.assert_public_access(layout)
                        self.assert_plaza_siting(layout, variant)
                        if (columns, rows) == (50, 40):
                            streets = {key for extra in layout.extra_floors if extra.get("label") == "streets"
                                       for key in extra["cells"]}
                            self.assertLess(len(streets) / (columns * rows), .35,
                                            "Avenues must leave usable blocks instead of merging into a paved field.")

    def test_city_layout_and_artwork_are_deterministic(self):
        value = settings(50, 40, 8, "port")
        first, second = generate(value), generate(value)
        for name in ("floor", "zone", "rooms", "doors", "extra_floors", "props"):
            self.assertEqual(getattr(first, name), getattr(second, name), name)
        first_parts, first_report = services.build(value, PROJECT, [], services.LABELS)
        second_parts, second_report = services.build(value, PROJECT, [], services.LABELS)
        self.assertEqual(first_parts, second_parts)
        self.assertEqual(first_report, second_report)

    def test_large_cities_keep_roof_detail_within_the_builder_budget(self):
        for variant in ("medieval", "port"):
            with self.subTest(variant=variant):
                value = settings(200, 200, 32, variant)
                parts, report = services.build(value, PROJECT, [], services.LABELS)
                self.assertEqual(report["rooms"], 32)
                self.assertLessEqual(report["objects"], services.max_objects())
                self.assertLessEqual(services.paint_cost(parts, value["cellSize"]), services.paint_budget())

    def test_city_lights_illuminate_public_approaches_instead_of_roofs(self):
        for lighting in ("sparse", "lit"):
            with self.subTest(lighting=lighting):
                value = settings(lighting=lighting)
                layout = generate(value)
                self.assertTrue(layout.lights)
                public = public_cells(layout)
                for light in layout.lights:
                    self.assertIn(layout.index(int(light["x"]), int(light["y"])), public)
                    self.assertFalse(building_zone(layout.zone[layout.index(int(light["x"]), int(light["y"]))]))

    def test_harbor_water_banks_and_depth_preserve_the_piers(self):
        for columns, rows, count in ((12, 12, 2), (30, 30, 9), (50, 40, 8)):
            for percent in (None, 50):
                with self.subTest(size=(columns, rows), waterPercent=percent):
                    value = settings(columns, rows, count, "port", waterPercent=percent,
                                     waterBanks=True, waterDepth=True)
                    captures = []

                    def capture(clean, streams):
                        result = city.city(clean, streams)
                        captures.append(result)
                        return result

                    with patch.dict(services.GENERATORS, {"city": capture}):
                        parts, _ = services.build(value, PROJECT, [], services.LABELS)
                    layout = captures[-1]
                    docks = {key for extra in layout.extra_floors if extra.get("label") == "dock"
                             for key in extra["cells"]}
                    self.assertTrue(docks, "A port needs its emitted piers.")
                    self.assertTrue(all(layout.floor[key] for key in docks))
                    self.assertFalse(docks & layout.water_cells)
                    water_names = {services.LABELS[key] for key in ("water", "bank", "deepWater")}
                    surfaces = [row for row in parts["floors"] if row.get("name") in water_names]
                    dock_surfaces = [row for row in parts["floors"] if row.get("name") == services.LABELS["dock"]]
                    self.assertTrue(surfaces)
                    self.assertTrue(dock_surfaces)
                    painted_docks = set()
                    for row in surfaces + dock_surfaces:
                        with _floor_shape_mask(row, 4, 0, 0, (columns * 4, rows * 4)) as mask:
                            covered = {key for key in docks if mask.getpixel(
                                (key % columns * 4 + 2, key // columns * 4 + 2)) > 0}
                        if row in surfaces:
                            self.assertFalse(covered, "Water and shoreline shading must not paint over pier centers.")
                        else:
                            painted_docks.update(covered)
                    self.assertEqual(painted_docks, docks)

    def test_reserved_capacity_keeps_yards_and_reachable_buildings_including_narrow_ports(self):
        with patch.object(city, "LAYOUT_ATTEMPTS", 0):
            for columns, rows in ((12, 12), (12, 60), (60, 12), (30, 30), (60, 60)):
                for variant in variants("city"):
                    count = capacity.maximum("city", variant, columns, rows)
                    with self.subTest(variant=variant, size=(columns, rows), count=count):
                        value = settings(columns, rows, count, variant)
                        layout = generate(value)
                        self.assertEqual(len(layout.rooms), count)
                        self.assertIn(city.YARD_ZONE, layout.zone, "Fallback must preserve yards, not pave all unused ground.")
                        self.assert_public_access(layout)
                        self.assert_plaza_siting(layout, variant)
                        if (columns, rows) == (12, 12):
                            public = public_cells(layout)
                            shore = rows - max(4, rows // 6) if variant == "port" else rows
                            xs = {key % columns for key in public if key // columns < shore}
                            ys = {key // columns for key in public if key // columns < shore}
                            self.assertTrue(({0, columns - 1} <= xs) or ({0, shore - 1} <= ys),
                                            "Even compact towns need connected approaches on two opposite boundaries.")
                        captures = []

                        def capture(clean, streams):
                            result = city.city(clean, streams)
                            captures.append(result)
                            return result

                        with patch.dict(services.GENERATORS, {"city": capture}):
                            parts, report = services.build(value, PROJECT, [], services.LABELS)
                        self.assertEqual(report["rooms"], count)
                        self.assertFalse(verify.unreachable_rooms(captures[-1], parts["walls"]))
