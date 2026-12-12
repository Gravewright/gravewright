"""Optional city roofs retain overhead footprints, materials and detail limits."""

from django.test import SimpleTestCase

from gravewright.maps.dungeons import city_roofs, geometry, services
from gravewright.maps.dungeons.layout import Layout
from gravewright.maps.dungeons.recipe import clean_recipe


PROJECT = "00000000-0000-0000-0000-000000000001"


class CityRoofTests(SimpleTestCase):
    def test_roof_planes_remain_inside_each_orientation_and_add_no_collision(self):
        for box, zone in (((2, 3, 8, 4), 1), ((2, 3, 4, 8), 2), ((2, 3, 3, 3), 3), ((2, 3, 3, 3), 4)):
            with self.subTest(box=box, zone=zone):
                layout = Layout(20, 20, "city")
                city_roofs.add(layout, box, zone, "#805b42")
                self.assertEqual(len(layout.extra_floors), 3)
                self.assertFalse(any(layout.floor))
                self.assertEqual(layout.extra_walls, [])
                self.assertEqual(layout.doors, [])
                x, y, width, height = box
                for extra in layout.extra_floors:
                    self.assertEqual(extra["slot"], "roof")
                    self.assertEqual(extra["order"], "over")
                    for polygon in extra["polygons"]:
                        self.assertGreater(geometry.area(polygon), .02)
                        self.assertTrue(all(x < px < x + width and y < py < y + height for px, py in polygon))
                slopes = [extra["polygons"][0] for extra in layout.extra_floors[:2]]
                self.assertEqual(geometry.intersect_outlines(slopes[:1], slopes[1:]), [])

    def test_detail_fallback_bounds_the_optional_roof_budget(self):
        for detail, count in ((1, 3), (.6, 3), (.35, 2), (.15, 1), (0, 0)):
            with self.subTest(detail=detail):
                layout = Layout(100, 100, "city")
                for index in range(140):
                    city_roofs.add(layout, (2 + index % 14 * 6, 2 + index // 14 * 6, 3, 4), index, "#805b42", detail)
                self.assertEqual(len(layout.extra_floors), 140 * count)
                self.assertEqual(len({extra["path"] for extra in layout.extra_floors}), 140 * count)

    def test_chosen_roof_texture_and_omitted_roofs_apply_to_every_detail(self):
        layout = Layout(30, 30, "city")
        city_roofs.add(layout, (4, 4, 6, 4), 1, "#805b42")
        for omitted in (False, True):
            with self.subTest(omitted=omitted):
                recipe = clean_recipe({"type": "city", "seed": "roof materials", "columns": 30, "rows": 30,
                                       "cellSize": 24, "rooms": 1, "omit": ["roof"] if omitted else []})
                emitter = geometry.Emitter(layout, recipe, PROJECT, services.LABELS, lambda slot, path: "roof-image")
                for index, extra in enumerate(layout.extra_floors):
                    geometry._extra_floor(emitter, layout, index, extra)
                self.assertEqual(len(emitter.floors), 0 if omitted else 3)
                for floor in emitter.floors:
                    self.assertEqual(floor["assetId"], "roof-image")
                    self.assertNotIn("paint", floor)
