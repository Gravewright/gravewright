"""Hexagonal geometry agrees with the browser, and scenes keep a valid grid type."""

import json
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from gravewright.maps import hexgrid, services


class HexGridTests(SimpleTestCase):
    def test_shared_cases(self):
        cases = json.loads((Path(settings.BASE_DIR) / "tests/fixtures/hex-grid.json").read_text(encoding="utf-8"))
        for kind, q, r, x, y in cases["centers"]:
            for actual, expected in zip(hexgrid.center(kind, q, r), (x, y), strict=True):
                self.assertAlmostEqual(actual, expected, 6)
        for kind, x, y, q, r in cases["points"]:
            self.assertEqual(hexgrid.at(kind, x, y), (q, r), (kind, x, y))
        for a, b, steps in cases["distances"]:
            self.assertEqual(hexgrid.distance(a, b), steps)

    def test_resting_places(self):
        cases = json.loads((Path(settings.BASE_DIR) / "tests/fixtures/hex-grid.json").read_text(encoding="utf-8"))
        for kind, size, x, y, width, height, left, top in cases["places"]:
            place = hexgrid.place(kind, size, x, y, width, height)
            for actual, expected in zip(place, (left, top), strict=True):
                self.assertAlmostEqual(actual, expected, 5, (kind, size, x, y))
            self.assertEqual(hexgrid.place(kind, size, *place, width, height), place)
            every = set(hexgrid.places(kind, size, 0, 0, width, height))
            self.assertIn(place, every)
            for other in every:
                self.assertEqual(hexgrid.place(kind, size, *other, width, height), other)
        for kind, size, left, top, count in cases["under"]:
            self.assertEqual(len(hexgrid.footprint(kind, size, left, top)), count, (kind, size))
        # A map narrower than the token keeps it at the origin instead of failing.
        self.assertEqual(hexgrid.place("hex-vertical", 3, 5, 5, 1, 1), (0, 0))

    def test_scene_grid_type(self):
        self.assertEqual(services.settings({})["gridType"], "square")
        chosen = services.settings({"gridType": "hex-vertical"})
        self.assertEqual(chosen["gridType"], "hex-vertical")
        # A command that does not mention the grid keeps it.
        self.assertEqual(services.settings({"gridSize": 90}, chosen)["gridType"], "hex-vertical")
        for value in ("hex", None, 1, ["square"], {}):
            with self.assertRaises(services.MapError):
                services.settings({"gridType": value})
