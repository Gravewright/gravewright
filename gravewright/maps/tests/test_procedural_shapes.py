"""Playable shaped chambers and organic terrain with explicit water coverage."""

from django.test import SimpleTestCase

from gravewright.maps.dungeons import geometry, verify
from gravewright.maps.dungeons.generators.corridors import traditional
from gravewright.maps.dungeons.recipe import RANDOM_VERSION, clean_recipe
from gravewright.maps.dungeons.rng import stream
from gravewright.maps.dungeons.services import LABELS, build
from gravewright.maps.dungeons.layout import Layout
from gravewright.maps.dungeons.shore import continuous_field, field_outlines, natural_outlines


PROJECT = "00000000-0000-0000-0000-000000000001"


def recipe(**changes):
    return clean_recipe({"seed": "Synthetic seed", "type": "dungeon", "columns": 60, "rows": 45,
                         "cellSize": 32, "rooms": 8, "loops": 2, **changes})


def chambers(value):
    return traditional(value, {name: stream(RANDOM_VERSION, value["seed"], name)
                               for name in ("rooms", "graph", "corridors", "lighting")})


class ProceduralShapeTests(SimpleTestCase):
    def test_continuous_terrain_preserves_large_islands_and_lakes(self):
        layout = Layout(40, 30, "forest")
        cells = {y * 40 + x for y in range(30) for x in range(40)
                 if 16 < (x - 12) ** 2 + (y - 15) ** 2 < 100 or (x - 32) ** 2 + (y - 15) ** 2 < 16}
        loops = natural_outlines(layout, cells)
        self.assertEqual(sum(geometry.area(loop) > 0 for loop in loops), 2)
        self.assertEqual(sum(geometry.area(loop) < 0 for loop in loops), 1)
        self.assertTrue(all(0 <= x <= 40 and 0 <= y <= 30 for loop in loops for x, y in loop))

    def test_exact_sample_levels_do_not_break_closed_terrain_contours(self):
        layout = Layout(40, 30, "forest")
        values = [1.0 if 5 <= x < 30 and 5 <= y < 25 else -1.0 for y in range(30) for x in range(40)]
        field = continuous_field(layout, values)
        areas = []
        for level in (-.9, -.5, -.1, 0, .1, .5, .9):
            loops = field_outlines(layout, field, level)
            self.assertEqual(len(loops), 1, "A rectangular land mass remains one closed island at every level.")
            areas.append(sum(geometry.area(loop) for loop in loops))
        self.assertEqual(areas, sorted(areas, reverse=True))
        self.assertGreater(min(areas), 300)

    def test_chambers_have_real_nonrectangular_walkable_footprints(self):
        value = recipe()
        layout = chambers(value)
        self.assertEqual({room.get("shape", "rectangle") for room in layout.rooms},
                         {"rectangle", "circle", "oval", "octagon", "cross"})
        self.assertEqual(layout.rooms, chambers(value).rooms)
        for number, room in enumerate(layout.rooms, 1):
            with self.subTest(shape=room["shape"]):
                count = layout.room_of.count(number)
                if room["shape"] == "rectangle":
                    self.assertEqual(count, room["width"] * room["height"])
                else:
                    self.assertLess(count, room["width"] * room["height"])
                self.assertTrue(layout.is_floor(*verify.center_cell(room)))
                if room["shape"] == "circle":
                    self.assertEqual(room["width"], room["height"])
                if room["shape"] == "oval":
                    self.assertNotEqual(room["width"], room["height"])

    def test_shaped_floors_and_walls_share_the_curve_and_leave_doorways_open(self):
        for doors in (False, True):
            value = recipe(doors=doors)
            layout = chambers(value)
            parts = geometry.emit(layout, value, PROJECT, LABELS, (0, 0), lambda *_: None,
                                  stream(RANDOM_VERSION, value["seed"], "lighting"))
            self.assertEqual(verify.unreachable_rooms(layout, parts["walls"]), [])
            walls = [((wall["x1"], wall["y1"]), (wall["x2"], wall["y2"])) for wall in parts["walls"]]
            for connection in layout.connections:
                for socket in connection["sockets"]:
                    x, y = socket["outside"]
                    ax, ay, bx, by = socket["edge"]
                    outside = (x + .5, y + .5)
                    inside = (ax + bx - outside[0], ay + by - outside[1])
                    self.assertFalse(any(verify.crosses(outside, inside, a, b) for a, b in walls))
            for number, room in enumerate(layout.rooms, 1):
                if room["shape"] not in ("circle", "oval"):
                    continue
                outline = geometry._chamber_outlines(layout)[number][0]
                self.assertGreater(sum(a[0] != b[0] and a[1] != b[1]
                                       for a, b in zip(outline, outline[1:] + outline[:1])), 20)
                # Actual ellipse vertices follow the mathematical curve; only
                # short doorway approaches are allowed outside it.
                curve = [((x - room["cx"]) / (room["width"] / 2)) ** 2
                         + ((y - room["cy"]) / (room["height"] / 2)) ** 2 for x, y in outline]
                self.assertGreater(sum(abs(value - 1) < .001 for value in curve), 20)
                floors = [floor for floor in parts["floors"]
                          if parts["elements"][floor["id"]]["room"] == room["id"]]
                vertices = [(floor["x"] + x * floor["width"], floor["y"] + y * floor["height"])
                            for floor in floors for ring in floor["shape"]["contours"] for x, y in ring]
                for point in outline:
                    self.assertTrue(any(abs(point[0] - x) < .003 and abs(point[1] - y) < .003 for x, y in vertices))

    def test_shaped_dungeons_and_puzzles_stay_playable_across_seeds(self):
        for kind in ("dungeon", "puzzle"):
            for seed in ("Synthetic seed", "round rooms", "shapes", "round"):
                with self.subTest(kind=kind, seed=seed):
                    parts, report = build(recipe(type=kind, seed=seed), PROJECT, [], LABELS)
                    self.assertEqual(len(parts["rooms"]), 8)
                    self.assertEqual(report["rooms"], 8)
                    # build verifies room reachability and solves every puzzle.
                    self.assertTrue(parts["walls"])
                    if kind == "puzzle":
                        self.assertGreater(report["locks"], 0)

    def test_world_biomes_keep_curves_with_explicit_water_percentage(self):
        parts, report = build(recipe(type="world", waterPercent=35), PROJECT, [], LABELS)
        self.assertAlmostEqual(report["waterPercent"], 35, delta=.05)
        biome_names = {"Plains", "Woods", "Desert", "Swamp", "Hills", "Mountains", "Snow"}
        contours = [ring for floor in parts["floors"] if floor.get("name") in biome_names
                    for ring in floor.get("shape", {}).get("contours", [])]
        self.assertTrue(contours)
        segments = [(a, b) for ring in contours for a, b in zip(ring, ring[1:] + ring[:1])]
        self.assertGreater(sum(a[0] != b[0] and a[1] != b[1] for a, b in segments), len(segments) / 3)
