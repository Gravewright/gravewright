"""Curved chambers meet straight passages without dents, pinches or missing wall spans."""

import math
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from gravewright.maps import builder_services
from gravewright.maps.dungeons import geometry, options, recipe, services, verify
from gravewright.maps.dungeons.generators.corridors import traditional
from gravewright.maps.dungeons.layout import Layout, rect_room, sockets
from gravewright.maps.dungeons.rng import stream


PROJECT = "00000000-0000-0000-0000-000000000031"
DIRECTIONS = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}


def settings(**changes):
    return recipe.clean_recipe({"type": "dungeon", "columns": 40, "rows": 40, "rooms": 1,
                                "loops": 0, "cellSize": 24, "lighting": "none",
                                "seed": "curved chamber junctions", **changes})


def synthetic(shape, entrances, size=11):
    layout = Layout(40, 40, "dungeon")
    layout.floor_mode = "runs"
    room = rect_room(10, 10, size + 4 if shape == "oval" else size, size, shape=shape, role="entrance")
    layout.rooms = [room]
    layout.carve_room(room, 1)
    chosen = []
    for side, position in entrances:
        dx, dy = DIRECTIONS[side]
        target = {"cx": room["cx"] + dx * 30, "cy": room["cy"] + dy * 30}
        choices = sorted((socket for socket in sockets(layout, 1, target, []) if socket["side"] == side),
                         key=lambda socket: socket["position"])
        socket = choices[0] if position < 0 else choices[-1] if position > 0 else min(
            choices, key=lambda item: abs(item["position"] + .5 - (room["cy"] if dx else room["cx"])))
        chosen.append(socket)
        x, y = socket["outside"]
        cells = [(x + dx * step, y + dy * step) for step in range(4)]
        for cell in cells:
            layout.carve(*cell)
        left, top = min(px for px, _ in cells), min(py for _, py in cells)
        layout.runs.append((left, top, 4 if dx else 1, 1 if dx else 4))
        layout.connections.append({"a": 0, "b": 0, "loop": False, "sockets": [socket], "path": cells})
        layout.open_edges.add(socket["edge"])
        layout.doors.append({"edge": socket["edge"], "room": 1})
    return layout, chosen


def emit(layout, value):
    return geometry.emit(layout, value, PROJECT, services.LABELS, (0, 0), lambda *_: None,
                         stream(recipe.RANDOM_VERSION, value["seed"], "lighting"))


def floor_contains(parts, point):
    x, y = point
    for row in parts["floors"]:
        if not (row["x"] <= x <= row["x"] + row["width"] and row["y"] <= y <= row["y"] + row["height"]):
            continue
        if "shape" not in row:
            return True
        u, v = (x - row["x"]) / row["width"], (y - row["y"]) / row["height"]
        shape = row["shape"]
        if any(options._contains(loop, u, v) for loop in shape["contours"]) and not any(
                options._contains(loop, u, v) for loop in shape["cuts"]):
            return True
    return False


class CurvedChamberJunctionTests(SimpleTestCase):
    def assert_closed_boundary(self, parts):
        endpoints = Counter((round(row["x1"], 4), round(row["y1"], 4)) for row in parts["walls"])
        endpoints.update((round(row["x2"], 4), round(row["y2"], 4)) for row in parts["walls"])
        self.assertTrue(endpoints)
        self.assertEqual({count for count in endpoints.values()}, {2},
                         "Closed passage ends and the chamber must have no dangling wall endpoints.")
        self.assertTrue(all(math.hypot(row["x2"] - row["x1"], row["y2"] - row["y1"]) >= .1
                            for row in parts["walls"]), "Short approaches must merge, not become invalid walls.")

    def assert_approach_is_straight_and_open(self, layout, parts, socket):
        room = layout.rooms[0]
        dx, dy = DIRECTIONS[socket["side"]]
        ax, ay, bx, by = socket["edge"]
        for x, y in ((ax, ay), (bx, by)):
            offset = abs((y - room["cy"]) / (room["height"] / 2) if dx else
                         (x - room["cx"]) / (room["width"] / 2))
            reach = min(1, 1.4 - offset) if room["shape"] == "octagon" else math.sqrt(1 - offset ** 2)
            joint = (room["cx"] + dx * room["width"] / 2 * reach, y) if dx else (
                x, room["cy"] + dy * room["height"] / 2 * reach)
            outer = (x + dx * 2, y + dy * 2)
            self.assertTrue(any(
                abs(wall["y1"] - y) < .0002 and abs(wall["y2"] - y) < .0002
                and min(wall["x1"], wall["x2"]) <= min(joint[0], outer[0]) + .0002
                and max(wall["x1"], wall["x2"]) >= max(joint[0], outer[0]) - .0002 if dx else
                abs(wall["x1"] - x) < .0002 and abs(wall["x2"] - x) < .0002
                and min(wall["y1"], wall["y2"]) <= min(joint[1], outer[1]) + .0002
                and max(wall["y1"], wall["y2"]) >= max(joint[1], outer[1]) - .0002
                for wall in parts["walls"]), "Each passage edge must continue axially until it meets the curve.")
        for fraction in (.05, .5, .95):
            for distance in (-.5, 0, .25, .75, 1.5):
                point = (ax + (bx - ax) * fraction - dx * distance,
                         ay + (by - ay) * fraction - dy * distance)
                self.assertTrue(floor_contains(parts, point), "The approach must retain the entire passage width.")
        outer = ((ax + bx) / 2 + dx * .5, (ay + by) / 2 + dy * .5)
        inner = ((ax + bx) / 2 - dx * 1.5, (ay + by) / 2 - dy * 1.5)
        self.assertFalse(any(verify.crosses(outer, inner, (row["x1"], row["y1"]), (row["x2"], row["y2"]))
                             for row in parts["walls"]), "Doors may close the opening; permanent walls must not.")

    def assert_floor_matches_walls(self, parts):
        for wall in parts["walls"]:
            dx, dy = wall["x2"] - wall["x1"], wall["y2"] - wall["y1"]
            length = math.hypot(dx, dy)
            mx, my = (wall["x1"] + wall["x2"]) / 2, (wall["y1"] + wall["y2"]) / 2
            sides = [floor_contains(parts, (mx + sign * dy / length * .03, my - sign * dx / length * .03))
                     for sign in (-1, 1)]
            self.assertEqual(sum(sides), 1, "Every boundary wall must separate painted floor from outside.")

    def test_centered_and_offset_sockets_keep_full_width_on_every_side(self):
        for shape in ("circle", "oval", "octagon"):
            for side in DIRECTIONS:
                for position in (-1, 0, 1):
                    for doors in (False, True):
                        with self.subTest(shape=shape, side=side, position=position, doors=doors):
                            layout, chosen = synthetic(shape, [(side, position)])
                            parts = emit(layout, settings(doors=doors))
                            self.assertEqual(len(parts["doors"]), int(doors))
                            self.assert_closed_boundary(parts)
                            self.assert_approach_is_straight_and_open(layout, parts, chosen[0])
                            self.assert_floor_matches_walls(parts)

    def test_multiple_openings_keep_a_closed_boundary_and_validate_as_native_document(self):
        for shape, size in ((shape, size) for shape in ("circle", "oval", "octagon") for size in (11, 19)):
            entrances = ([(side, 0) for side in DIRECTIONS] if size == 11 else
                         [("N", 0), ("S", 0), ("W", -1), ("W", 1), ("E", -1), ("E", 1)])
            for doors in (False, True):
                with self.subTest(shape=shape, size=size, doors=doors):
                    layout, chosen = synthetic(shape, entrances, size=size)
                    value = settings(doors=doors)
                    parts = emit(layout, value)
                    again, _ = synthetic(shape, entrances, size=size)
                    self.assertEqual(parts, emit(again, value))
                    self.assert_closed_boundary(parts)
                    for socket in chosen:
                        self.assert_approach_is_straight_and_open(layout, parts, socket)
                    self.assert_floor_matches_walls(parts)
                    document = {"schemaVersion": 3, "name": "Curved junction regression", "columns": 40,
                                "rows": 40, "cellSize": 24, "background": "#223344", "assets": [],
                                **{kind: parts[kind] for kind in services.CONTENT_KINDS}}
                    # Geometry validation is real; this fixture has no campaign audio.
                    with patch("gravewright.audio.models.Track.objects.filter") as tracks:
                        tracks.return_value.values_list.return_value = []
                        cleaned = builder_services.clean_document(document, SimpleNamespace(campaign=PROJECT))
                    self.assertEqual(len(cleaned["walls"]), len(parts["walls"]))

    def test_small_odd_and_even_chambers_keep_every_short_junction_closed(self):
        entrances = [(side, 0) for side in DIRECTIONS]
        for shape in ("circle", "oval", "octagon"):
            for size in (5, 6, 8, 9):
                for doors in (False, True):
                    with self.subTest(shape=shape, size=size, doors=doors):
                        layout, chosen = synthetic(shape, entrances, size=size)
                        parts = emit(layout, settings(doors=doors))
                        self.assert_closed_boundary(parts)
                        for socket in chosen:
                            self.assert_approach_is_straight_and_open(layout, parts, socket)
                        self.assert_floor_matches_walls(parts)

    def test_seeded_dungeons_remain_deterministic_and_reachable_with_multiple_shapes(self):
        for seed in ("Synthetic seed", "round rooms", "shapes", "round"):
            with self.subTest(seed=seed):
                value = settings(columns=60, rows=45, rooms=8, loops=2, seed=seed)
                def generate():
                    return traditional(value, {name: stream(recipe.RANDOM_VERSION, seed, name)
                                               for name in ("rooms", "graph", "corridors", "lighting")})
                layout = generate()
                parts = emit(layout, value)
                self.assertEqual(parts, emit(generate(), value))
                self.assertFalse(verify.unreachable_rooms(layout, parts["walls"]))
                self.assertTrue(any(room["shape"] in ("circle", "oval", "octagon") for room in layout.rooms))
