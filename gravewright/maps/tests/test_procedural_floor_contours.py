"""Liquid floor layers stay inside continuous cave walls and their holes."""

from PIL import Image, ImageChops
from django.test import SimpleTestCase

from gravewright.maps.builder_render import _floor_shape_mask
from gravewright.maps.dungeons import geometry, options, services
from gravewright.maps.dungeons.layout import Layout
from gravewright.maps.dungeons.recipe import RANDOM_VERSION, clean_recipe
from gravewright.maps.dungeons.rng import stream
from gravewright.maps.dungeons.themes import theme


PROJECT = "00000000-0000-0000-0000-000000000001"


def rectangle(x, y, width, height):
    return [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]


class ProceduralFloorContourTests(SimpleTestCase):
    def test_intersection_preserves_holes_and_disconnected_components(self):
        boundary = [rectangle(0, 0, 10, 10), list(reversed(rectangle(3, 3, 4, 4))), rectangle(15, 0, 3, 3)]
        clipped = geometry.intersect_outlines([rectangle(-1, -1, 20, 12)], boundary)
        self.assertAlmostEqual(sum(map(geometry.area, clipped)), 93)
        self.assertEqual(sum(geometry.area(loop) < 0 for loop in clipped), 1)
        self.assertEqual(sum(geometry.area(loop) > 0 for loop in clipped), 2)
        # Intersect through the hole: it opens onto the cut boundary, producing
        # two separate rectangles instead of filling or bridging the rock.
        clipped = geometry.intersect_outlines([rectangle(4, -1, 2, 12)], boundary)
        self.assertAlmostEqual(sum(map(geometry.area, clipped)), 12)
        self.assertEqual(len(clipped), 2)

    def test_coincident_edges_identical_shapes_and_contact_do_not_add_area(self):
        shape = [rectangle(0, 0, 4, 4)]
        self.assertAlmostEqual(sum(map(geometry.area, geometry.intersect_outlines(shape, shape))), 16)
        for other in (rectangle(4, 0, 4, 4), rectangle(4, 4, 4, 4), rectangle(5, 5, 2, 2)):
            self.assertEqual(geometry.intersect_outlines(shape, [other]), [])
        # Partially shared edges must retain their split endpoints.
        self.assertAlmostEqual(sum(map(geometry.area, geometry.intersect_outlines(shape, [rectangle(2, 0, 4, 4)]))), 8)

    def test_diagonal_intersection_and_nested_holes_retain_exact_area(self):
        diamond = [[(0, 5), (5, 0), (10, 5), (5, 10)]]
        result = geometry.intersect_outlines([rectangle(0, 0, 5, 10)], diamond)
        self.assertAlmostEqual(sum(map(geometry.area, result)), 25)
        subject = [rectangle(-1, -1, 12, 12), list(reversed(rectangle(2, 2, 6, 6)))]
        boundary = [rectangle(0, 0, 10, 10), list(reversed(rectangle(3, 3, 4, 4)))]
        result = geometry.intersect_outlines(subject, boundary)
        self.assertAlmostEqual(sum(map(geometry.area, result)), 64)

    def test_clipped_short_segments_can_be_intersected_again(self):
        # A shortened edge's rounded endpoints no longer have precisely the
        # same slope as its long original; the shared boundary stays closed.
        boundary = [[(-.167, 1.0591), (.0009, -.0024), (.9983, .1614), (1, 2), (0, 2)]]
        subject = [[(0, .00328999), (.00052039, 0), (.01551392, 0), (.9983, .1614), (1, 2), (0, 2)]]
        clipped = geometry.intersect_outlines(subject, boundary)
        self.assertAlmostEqual(sum(map(geometry.area, clipped)), sum(map(geometry.area, subject)), places=6)

    def test_translucent_floor_blocks_do_not_paint_the_same_strip_twice(self):
        layout = Layout(130, 20, "cave")
        recipe = clean_recipe({"type": "cave", "columns": 130, "rows": 20, "cellSize": 32,
                               "rooms": 1, "seed": "transparent seam"})
        emitter = geometry.Emitter(layout, recipe, PROJECT, services.LABELS, lambda *_: None)
        geometry._extra_floor(emitter, layout, 0, {"polygons": [rectangle(1, 1, 128, 18)],
                                                 "paint": "#112233", "opacity": .45})
        self.assertGreater(len(emitter.floors), 1)
        painted = sum(floor["width"] * floor["height"] * (
            sum(geometry.area(ring) for ring in floor["shape"]["contours"])
            - sum(abs(geometry.area(ring)) for ring in floor["shape"]["cuts"])) for floor in emitter.floors)
        self.assertAlmostEqual(painted, 128 * 18, places=4)

    def test_cave_water_banks_and_depth_never_paint_beyond_the_floor(self):
        for percent in (5, 30, 100):
            with self.subTest(waterPercent=percent):
                recipe = clean_recipe({"type": "cave", "variant": "volcanic", "seed": "cave-review",
                                       "columns": 30, "rows": 30, "cellSize": 24, "rooms": 9, "loops": 2,
                                       "waterPercent": percent, "waterBanks": True, "waterDepth": True})
                streams = {name: stream(RANDOM_VERSION, recipe["seed"], name)
                           for name in ("rooms", "graph", "corridors", "lighting")}
                layout = services.GENERATORS["cave"](recipe, streams)
                measured = options.coverage(layout, recipe, theme(recipe), stream(RANDOM_VERSION, recipe["seed"], "water"))
                parts = geometry.emit(layout, recipe, PROJECT, services.LABELS, (3, .04),
                                      lambda *_: None, streams["lighting"])
                size = (360, 360)
                base, overlays = Image.new("L", size), Image.new("L", size)
                try:
                    for floor in parts["floors"]:
                        with _floor_shape_mask(floor, 12, 0, 0, size) as mask:
                            socket = parts["elements"][floor["id"]]["socket"]
                            previous = base if socket == "corridor" else overlays
                            combined = ImageChops.lighter(previous, mask)
                            previous.close()
                            if socket == "corridor":
                                base = combined
                            else:
                                overlays = combined
                    with ImageChops.subtract(overlays, base) as spill:
                        self.assertLess(sum(value * count for value, count in enumerate(spill.histogram())) / 255, 1)
                    self.assertGreater(layout.emitted_water_area, 0)
                    self.assertAlmostEqual(measured, 100 * layout.emitted_water_area / 900, delta=.02)
                    if percent == 100:
                        with ImageChops.difference(base, overlays) as difference:
                            self.assertLess(sum(value * count for value, count in enumerate(difference.histogram())) / 255, 1)
                finally:
                    base.close()
                    overlays.close()
