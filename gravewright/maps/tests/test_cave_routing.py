"""Organic tunnels stay playable without changing constructed corridor routing."""

from unittest.mock import patch

from django.test import SimpleTestCase

from gravewright.maps.dungeons import capacity, recipe, services, verify
from gravewright.maps.dungeons.generators import caves
from gravewright.maps.dungeons.layout import Layout, Search
from gravewright.maps.dungeons.rng import stream
from gravewright.maps.dungeons.themes import variants


PROJECT = "00000000-0000-0000-0000-000000000017"


def settings(**changes):
    return recipe.clean_recipe({"type": "cave", "variant": "natural", "columns": 60, "rows": 45,
                                "rooms": 8, "loops": 2, "cellSize": 32, "lighting": "none",
                                "seed": "cave-routing-audit-0", **changes})


def generate(value):
    return caves.cave(value, {name: stream(recipe.RANDOM_VERSION, value["seed"], name)
                              for name in ("rooms", "graph", "corridors", "lighting")})


def directions(path):
    return [(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:])]


class CaveRoutingTests(SimpleTestCase):
    def test_constructed_corridors_keep_cardinal_steps_unless_diagonals_are_requested(self):
        layout = Layout(9, 9, "dungeon")
        allow = lambda x, y: True
        cost = lambda x, y: 1
        cardinal = Search().route(layout, (1, 1), (6, 6), allow, cost)
        diagonal = Search().route(layout, (1, 1), (6, 6), allow, cost, diagonal=True)
        self.assertEqual(len(cardinal), 11)
        self.assertTrue(all(abs(dx) + abs(dy) == 1 for dx, dy in directions(cardinal)))
        self.assertEqual(diagonal, [(index, index) for index in range(1, 7)])
        self.assertEqual(Search().route(layout, (1, 1), (6, 6), allow, cost), cardinal)

    def test_diagonal_tunnels_cannot_squeeze_through_a_blocked_corner(self):
        layout = Layout(7, 7, "cave")
        start, goal = (1, 1), (2, 2)
        # Two isolated walkable cells touching at a corner are not a passage.
        isolated = lambda x, y: (x, y) in (start, goal)
        self.assertIsNone(Search().route(layout, start, goal, isolated, lambda x, y: 1, diagonal=True))
        blocked = {(2, 1), (3, 2)}
        allow = lambda x, y: (x, y) not in blocked
        path = Search().route(layout, start, (5, 5), allow, lambda x, y: 1, diagonal=True)
        self.assertIsNotNone(path)
        self.assertTrue(any(dx and dy for dx, dy in directions(path)))
        self.assertTrue(all(cell not in blocked for cell in path))
        for a, b in zip(path, path[1:]):
            if a[0] != b[0] and a[1] != b[1]:
                self.assertNotIn((a[0], b[1]), blocked)
                self.assertNotIn((b[0], a[1]), blocked)

    def test_caves_have_curving_diagonal_routes_and_reproducible_connected_floors(self):
        for variant in variants("cave"):
            with self.subTest(variant=variant):
                value = settings(variant=variant)
                first, second = generate(value), generate(value)
                self.assertEqual(first.rooms, second.rooms)
                self.assertEqual(first.connections, second.connections)
                self.assertEqual(first.field.values, second.field.values)
                steps = [directions(connection["path"]) for connection in first.connections]
                self.assertTrue(any(dx and dy for path in steps for dx, dy in path))
                self.assertTrue(any(len(set(path)) >= 3 for path in steps), "Cave tunnels should bend between chambers.")
                reached = verify.reachable(first, [], first.rooms[0]["anchor"])
                self.assertTrue(all(room["anchor"] in reached for room in first.rooms))
                parts, report = services.build(value, PROJECT, [], services.LABELS)
                self.assertEqual(report["rooms"], 8)
                self.assertTrue(parts["floors"])
                self.assertTrue(parts["walls"])

    def test_reserved_caves_keep_offered_capacity_and_wall_reachability_on_narrow_maps(self):
        with patch.object(caves, "LAYOUT_ATTEMPTS", 0):
            for columns, rows in ((12, 12), (12, 60), (60, 12), (36, 26), (60, 45), (60, 60)):
                for variant in variants("cave"):
                    count = capacity.maximum("cave", variant, columns, rows)
                    with self.subTest(columns=columns, rows=rows, variant=variant, count=count):
                        value = settings(columns=columns, rows=rows, rooms=count, variant=variant, loops=0)
                        layouts = []

                        def capture(clean, streams):
                            layout = caves.cave(clean, streams)
                            layouts.append(layout)
                            return layout

                        with patch.dict(services.GENERATORS, {"cave": capture}):
                            parts, report = services.build(value, PROJECT, [], services.LABELS)
                        self.assertEqual(report["rooms"], count)
                        self.assertEqual(len(layouts[-1].rooms), count)
                        self.assertFalse(verify.unreachable_rooms(layouts[-1], parts["walls"]))
                        if count > 1:
                            self.assertGreater(len({room["radius"] for room in layouts[-1].rooms}), 1)
                            self.assertEqual(len({room["anchor"] for room in layouts[-1].rooms}), count)
