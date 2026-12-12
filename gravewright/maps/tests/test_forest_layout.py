"""Forests fill their grid and distribute selected scenery without losing clearings."""

import math
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw
from django.test import SimpleTestCase

from gravewright.maps.builder_render import _floor_shape_mask
from gravewright.maps.dungeons import capacity, recipe, services, verify
from gravewright.maps.dungeons.generators import outdoors
from gravewright.maps.dungeons.themes import theme, variants
from gravewright.maps.services import MapError


PROJECT = "00000000-0000-0000-0000-000000000028"
TREE = "00000000-0000-0000-0000-000000000029"
GROUND = "00000000-0000-0000-0000-000000000030"


def settings(columns=48, rows=36, rooms=6, **changes):
    return recipe.clean_recipe({"type": "forest", "variant": "temperate", "columns": columns,
                                "rows": rows, "rooms": rooms, "loops": 0, "cellSize": 16,
                                "lighting": "none", "seed": "forest-audit-0", **changes})


def build(value, *, trees=False, ground=False):
    assets, dimensions, selected = [], {}, {}
    if trees:
        assets.append({"assetId": TREE, "role": "decoration"})
        dimensions[TREE] = (128, 128)
        selected["tree"] = {"assetId": TREE}
    if ground:
        assets.append({"assetId": GROUND, "role": "floor"})
        selected["ground"] = {"assetId": GROUND}
    return services.build({**value, "theme": {**value["theme"], **selected}}, PROJECT,
                          assets, services.LABELS, dimensions)


class ForestLayoutTests(SimpleTestCase):
    def assert_ground_covers_grid(self, parts, columns, rows):
        ground = [row for row in parts["floors"] if row.get("name") == services.LABELS["forest"]]
        self.assertTrue(ground, "Forest ground must be a real editable terrain surface without requiring an image.")
        self.assertTrue(all(any(row["x"] <= x + .5 < row["x"] + row["width"]
                                and row["y"] <= y + .5 < row["y"] + row["height"]
                                and not row.get("shape") for row in ground)
                            for y in range(rows) for x in range(columns)),
                        "Ground covers every grid cell, including the map edges.")
        return ground

    def assert_crowns_leave_paths_and_clearings_open(self, parts, columns, rows):
        scale = 8
        protected = Image.new("L", (columns * scale, rows * scale))
        try:
            for row in parts["floors"]:
                if row.get("name") not in (services.LABELS["path"], services.LABELS["clearing"]):
                    continue
                with _floor_shape_mask(row, scale, 0, 0, protected.size) as mask:
                    combined = ImageChops.lighter(protected, mask)
                protected.close()
                protected = combined
            self.assertIsNotNone(protected.getbbox())
            for row in parts["decorations"]:
                angle = math.radians(row["rotation"])
                cx, cy = row["x"] + row["width"] / 2, row["y"] + row["height"] / 2
                half_x, half_y = row["width"] / 2, row["height"] / 2
                corners = [((cx + x * math.cos(angle) - y * math.sin(angle)) * scale,
                            (cy + x * math.sin(angle) + y * math.cos(angle)) * scale)
                           for x, y in ((-half_x, -half_y), (half_x, -half_y),
                                        (half_x, half_y), (-half_x, half_y))]
                with Image.new("L", protected.size) as crown:
                    ImageDraw.Draw(crown).polygon(corners, fill=255)
                    with ImageChops.multiply(protected, crown) as overlap:
                        self.assertIsNone(overlap.getbbox(),
                                          "Tree crowns must leave visible paths and clearings open.")
        finally:
            protected.close()

    def assert_art_inside_grid(self, parts, columns, rows):
        for row in parts["decorations"]:
            cx, cy = row["x"] + row["width"] / 2, row["y"] + row["height"] / 2
            angle = math.radians(row["rotation"])
            dx = (abs(math.cos(angle)) * row["width"] + abs(math.sin(angle)) * row["height"]) / 2
            dy = (abs(math.sin(angle)) * row["width"] + abs(math.cos(angle)) * row["height"]) / 2
            self.assertGreaterEqual(cx - dx, 0)
            self.assertGreaterEqual(cy - dy, 0)
            self.assertLessEqual(cx + dx, columns)
            self.assertLessEqual(cy + dy, rows)

    def test_ground_covers_every_variant_without_requiring_art(self):
        for variant in variants("forest"):
            for columns, rows, rooms in ((12, 12, 1), (48, 36, 6)):
                with self.subTest(variant=variant, size=(columns, rows)):
                    value = settings(columns, rows, rooms, variant=variant)
                    parts, report = build(value)
                    ground = self.assert_ground_covers_grid(parts, columns, rows)
                    self.assertEqual({row["paint"]["color"] for row in ground}, {theme(value)["ground"]})
                    self.assertEqual(parts["decorations"], [], "An unselected object image must not be invented.")
                    self.assertEqual(report["rooms"], rooms)

    def test_custom_background_and_ground_material_remain_authoritative(self):
        value = settings(backgroundColor="#243655")
        painted, _ = build(value)
        ground = self.assert_ground_covers_grid(painted, 48, 36)
        self.assertEqual({row["paint"]["color"] for row in ground}, {"#243655"})
        textured, _ = build(value, ground=True)
        ground = self.assert_ground_covers_grid(textured, 48, 36)
        self.assertEqual({row["assetId"] for row in ground}, {GROUND})
        self.assertTrue(all("paint" not in row for row in ground))
        with self.assertRaises(MapError):
            settings(omit=["ground"])

    def test_selected_trees_reach_all_map_quadrants_and_stay_in_bounds(self):
        for variant in variants("forest"):
            for columns, rows, rooms in ((48, 36, 6), (96, 72, 12)):
                for seed in ("forest-audit-0", "forest-audit-1"):
                    with self.subTest(variant=variant, size=(columns, rows), seed=seed):
                        parts, _ = build(settings(columns, rows, rooms, variant=variant, seed=seed), trees=True)
                        quadrants = {(int((row["x"] + row["width"] / 2) >= columns / 2),
                                      int((row["y"] + row["height"] / 2) >= rows / 2))
                                     for row in parts["decorations"] if row["assetId"] == TREE}
                        self.assertEqual(quadrants, {(0, 0), (1, 0), (0, 1), (1, 1)},
                                         "Selected trees must be spread across the available forest.")
                        self.assert_art_inside_grid(parts, columns, rows)
                        if (columns, rows, seed) == (48, 36, "forest-audit-0"):
                            self.assert_crowns_leave_paths_and_clearings_open(parts, columns, rows)

    def test_seed_and_omitted_objects_preserve_reproducibility(self):
        value = settings()
        first = build(value, trees=True)
        self.assertEqual(first, build(value, trees=True))
        changed, _ = build(settings(seed="forest-audit-other"), trees=True)
        self.assertNotEqual(first[0]["decorations"], changed["decorations"])
        omitted, _ = build(settings(omit=["tree"]), trees=True)
        self.assertEqual(omitted["decorations"], [])
        self.assertEqual(first[0]["floors"], omitted["floors"], "Omitting trees must not move the terrain.")
        flooded, _ = build(settings(waterPercent=100), trees=True)
        self.assertEqual(flooded["decorations"], [], "Flooded ground must not receive trees.")
        self.assert_ground_covers_grid(flooded, 48, 36)

    def test_reserved_minimum_and_narrow_maps_keep_capacity_and_ground(self):
        with patch.object(outdoors, "LAYOUT_ATTEMPTS", 0):
            for columns, rows in ((12, 12), (12, 60), (60, 12)):
                for variant in variants("forest"):
                    count = capacity.maximum("forest", variant, columns, rows)
                    with self.subTest(variant=variant, size=(columns, rows), rooms=count):
                        captures = []

                        def capture(value, streams):
                            layout = outdoors.forest(value, streams)
                            captures.append(layout)
                            return layout

                        with patch.dict(services.GENERATORS, {"forest": capture}):
                            parts, report = build(settings(columns, rows, count, variant=variant), trees=True)
                        self.assertEqual(report["rooms"], count)
                        self.assert_ground_covers_grid(parts, columns, rows)
                        self.assert_art_inside_grid(parts, columns, rows)
                        self.assertFalse(verify.unreachable_rooms(captures[-1], parts["walls"]))

    def test_detail_reduction_respects_the_object_budget_without_losing_ground(self):
        with patch.object(services, "max_objects", return_value=800):
            parts, report = build(settings(96, 72, 12, variant="jungle"), trees=True)
        self.assertLessEqual(services._count(parts), 800)
        self.assertEqual(report["rooms"], 12)
        self.assert_ground_covers_grid(parts, 96, 72)
        self.assert_art_inside_grid(parts, 96, 72)
        with patch.object(services, "max_objects", return_value=1):
            with self.assertRaisesMessage(MapError, "Use a smaller map or fewer rooms."):
                build(settings(), trees=True)
