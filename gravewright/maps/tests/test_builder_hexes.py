"""Hexagonal Map Builder projects, from the saved source to the scene and back."""

from copy import deepcopy
from io import BytesIO
import json
import math
import random
import uuid

from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image, ImageDraw

from gravewright.actors.models import Actor
from gravewright.maps import builder_render, builder_services, hexgrid, services
from gravewright.maps.dungeons import recipe as recipes
from gravewright.maps.dungeons.geometry import area
from gravewright.maps.dungeons.hexes import HexMap
from gravewright.maps.dungeons.services import LABELS, build
from gravewright.maps.models import MapAsset, MapBuilderProject, Scene
from gravewright.tokens.models import Token
from . import test_builder_projects as fixtures


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   ALLOWED_HOSTS=["testserver"], GRAVEWRIGHT_MAP_TILER="pillow")
class HexProjectTests(TestCase):
    setUp = fixtures.BuilderProjectTests.setUp
    asset = fixtures.BuilderProjectTests.asset
    post = fixtures.BuilderProjectTests.post
    save = fixtures.BuilderProjectTests.save
    generate = fixtures.BuilderProjectTests.generate

    def setUpDocument(self, grid):
        layer = str(uuid.uuid4())
        self.doc = {**{key: value for key, value in self.doc.items() if key in ("name", "columns", "rows", "cellSize", "background")},
                    "schemaVersion": 3, "gridType": grid, "assets": [], "floors": [], "walls": [], "doors": [],
                    "decorations": [], "lights": [], "layers": [{"id": layer, "name": "Base", "visible": True, "locked": False}]}

    def generated(self, grid="hex-vertical"):
        self.setUpDocument(grid)
        self.assertEqual(self.save().status_code, 200)
        result = self.generate()
        self.assertEqual(result.status_code, 200, result.content)
        return Scene.objects.get(pk=result.json()["scene"]["id"])

    def update(self, version, scene):
        scene.refresh_from_db()
        return self.post(self.url + "/update", {"request_id": str(uuid.uuid4()), "expected_version": version,
                                                "expected_scene_version": scene.version})

    def test_the_generated_scene_has_the_grid_of_the_project(self):
        for grid in hexgrid.HEX_TYPES:
            with self.subTest(grid=grid):
                self.url = self.url.rsplit("/", 1)[0] + "/" + str(uuid.uuid4())
                scene = self.generated(grid)
                self.assertEqual(scene.settings["gridType"], grid)
                self.assertEqual(scene.settings["gridSize"], self.doc["cellSize"])
                self.assertEqual(MapBuilderProject.objects.get(scene=scene).document["gridType"], grid)

    def test_a_square_project_keeps_its_earlier_form(self):
        self.setUpDocument("square")
        self.assertEqual(self.save().status_code, 200)
        self.assertNotIn("gridType", MapBuilderProject.objects.get().document)
        for wrong in ("triangle", None, 3, ["square"]):
            self.doc["gridType"] = wrong
            self.assertEqual(self.save(expected_version=1).status_code, 400, wrong)

    def test_changing_the_project_grid_changes_the_scene_and_keeps_its_tokens(self):
        scene = self.generated()
        actor = Actor.objects.create(campaign=self.campaign, name="Hero")
        token = Token.objects.create(scene=scene, actor=actor, grid_x=2, grid_y=0)
        self.doc["gridType"] = "hex-horizontal"
        self.assertEqual(self.save(expected_version=1).status_code, 200)
        result = self.update(2, scene)
        self.assertEqual(result.status_code, 200, result.content)
        scene.refresh_from_db()
        self.assertEqual(scene.settings["gridType"], "hex-horizontal")
        token.refresh_from_db()
        self.assertEqual((token.grid_x, token.grid_y), (2, 0))

    def test_a_grid_chosen_in_the_scene_survives_an_update_that_does_not_change_it(self):
        scene = self.generated("square")
        scene.settings = services.settings({"gridType": "hex-vertical"}, scene.settings)
        scene.save()
        self.doc["cellSize"] += 2
        self.assertEqual(self.save(expected_version=1).status_code, 200)
        result = self.update(2, scene)
        self.assertEqual(result.status_code, 200, result.content)
        scene.refresh_from_db()
        self.assertEqual((scene.settings["gridType"], scene.settings["gridSize"]), ("hex-vertical", self.doc["cellSize"]))


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class HexTileArtTests(TestCase):
    """Images cut out as hexagons stand whole on every hexagon of the scene."""

    setUp = fixtures.BuilderProjectTests.setUp
    asset = fixtures.BuilderProjectTests.asset
    CELL = 40

    def picture(self, size, points=None):
        image = Image.new("RGBA", size, (0, 0, 0, 0) if points else (200, 40, 40, 255))
        if points:
            ImageDraw.Draw(image).polygon([(x * (size[0] - 1), y * (size[1] - 1)) for x, y in points], fill=(200, 40, 40, 255))
        # The mark shows where the middle of the picture lands.
        ImageDraw.Draw(image).rectangle([size[0] * .45, size[1] * .45, size[0] * .55, size[1] * .55], fill=(20, 200, 20, 255))
        stream = BytesIO()
        image.save(stream, "PNG")
        asset = MapAsset(campaign=self.campaign, name="Tile", width=size[0], height=size[1])
        asset.file.save("tile.png", ContentFile(stream.getvalue()), save=True)
        return str(asset.pk)

    def drawn(self, grid, asset, rotation=0, geometry=None):
        layer = str(uuid.uuid4())
        doc = {"schemaVersion": 3, "name": "Tiles", "columns": 10, "rows": 8, "cellSize": self.CELL, "background": "#000000",
               "assets": [{"assetId": asset, "role": "floor"}], "walls": [], "doors": [], "decorations": [], "lights": [],
               "layers": [{"id": layer, "name": "Base", "visible": True, "locked": False}],
               "floors": [{"id": str(uuid.uuid4()), "layerId": layer, "assetId": asset, "x": 0, "y": 0, "width": 10, "height": 8,
                           "rotation": rotation}], **({"gridType": grid} if grid != "square" else {})}
        if geometry:
            doc["sceneGeometry"] = geometry
        return Image.open(builder_render._render_document(doc, self.campaign.pk)).convert("RGB")

    def middles(self, grid, width, height):
        for q in range(-10, 14):
            for r in range(-10, 14):
                x, y = hexgrid.center(grid, q, r)
                if .6 < x < width - .6 and .6 < y < height - .6:
                    yield x, y

    FLAT = [(0, .5), (.25, 0), (.75, 0), (1, .5), (.75, 1), (.25, 1)]

    def test_every_hexagon_shows_the_whole_tile_without_gaps(self):
        for grid in hexgrid.HEX_TYPES:
            size, points = ((128, 114), self.FLAT) if grid == "hex-horizontal" else ((114, 128), [point[::-1] for point in self.FLAT])
            asset = self.picture(size, points)
            for rotation in (0, 180):
                with self.subTest(grid=grid, rotation=rotation), self.drawn(grid, asset, rotation) as image:
                    marks = list(self.middles(grid, 10, 8))
                    self.assertGreater(len(marks), 40)
                    for x, y in marks:
                        self.assertGreater(image.getpixel((round(x * self.CELL), round(y * self.CELL)))[1], 150)
                    inner = image.crop((self.CELL, self.CELL, 9 * self.CELL, 7 * self.CELL))
                    # Red, green and the edge between them all add up to more than this; the background is black.
                    darkest = min(sum(pixel) for pixel in inner.getdata())
                    self.assertGreater(darkest, 220, "no line of background between the tiles")

    def test_an_imported_grid_keeps_its_size_and_origin(self):
        geometry = {"width": 400, "height": 320, "gridSize": 50, "gridOffsetX": 13, "gridOffsetY": 7}
        asset = self.picture((128, 114), self.FLAT)
        with self.drawn("hex-horizontal", asset, geometry=geometry) as image:
            for x, y in self.middles("hex-horizontal", 7, 5):
                self.assertGreater(image.getpixel((round(13 + x * 50), round(7 + y * 50)))[1], 150)

    def test_a_texture_and_a_square_project_repeat_by_squares(self):
        texture, tile = self.picture((64, 64)), self.picture((128, 114), self.FLAT)
        for grid, asset in (("hex-vertical", texture), ("square", tile)):
            with self.subTest(grid=grid), self.drawn(grid, asset) as image:
                for x in range(10):
                    for y in range(8):
                        self.assertGreater(image.getpixel((x * self.CELL + 20, y * self.CELL + 20))[1], 150)


class HexWorldTests(SimpleTestCase):
    def build(self, grid="hex-vertical", **options):
        value = recipes.clean_recipe({"seed": "coast", "type": "world", "columns": 40, "rows": 30, "cellSize": 32,
                                      "gridType": grid, **options})
        return build(value, "00000000-0000-0000-0000-000000000001", options.get("assets", ()), LABELS)

    def rings(self, parts, name=None):
        for floor in parts["floors"]:
            if name is not None and floor.get("name") != name:
                continue
            for kind in ("contours", "cuts"):
                for ring in floor.get("shape", {}).get(kind, []):
                    yield [(floor["x"] + x * floor["width"], floor["y"] + y * floor["height"]) for x, y in ring]

    def test_only_world_maps_take_hexagons_and_square_recipes_do_not_change(self):
        base = {"seed": "a", "type": "world", "columns": 20, "rows": 20, "cellSize": 32}
        self.assertNotIn("gridType", recipes.clean_recipe(base))
        self.assertNotIn("gridType", recipes.clean_recipe({**base, "gridType": "square"}))
        self.assertEqual(recipes.clean_recipe({**base, "gridType": "hex-vertical"})["gridType"], "hex-vertical")
        for kind in set(recipes.TYPES) - {"world"}:
            with self.subTest(kind=kind), self.assertRaises(services.MapError):
                recipes.clean_recipe({**base, "type": kind, "rooms": 1, "gridType": "hex-vertical"})
        for wrong in ("triangle", None, 3, []):
            with self.assertRaises(services.MapError):
                recipes.clean_recipe({**base, "gridType": wrong})

    def test_the_same_seed_gives_the_same_map(self):
        self.assertEqual(self.build(), self.build())

    def test_every_hexagon_is_all_water_or_all_land(self):
        def inside(ring, x, y):
            crossings = 0
            for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
                crossings += (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax
            return crossings % 2 == 1

        for grid in hexgrid.HEX_TYPES:
            with self.subTest(grid=grid):
                water = []
                for floor in self.build(grid)[0]["floors"]:
                    if floor.get("name") == "Water":
                        x, y, width, height = (floor[key] for key in ("x", "y", "width", "height"))
                        water.append((x, y, x + width, y + height, *(
                            [[(x + u * width, y + v * height) for u, v in ring] for ring in floor["shape"][kind]] for kind in ("contours", "cuts"))))
                wet = dry = 0
                for cell in HexMap(grid, 40, 30).cells:
                    middle = hexgrid.center(grid, *cell)
                    points = [tuple(m + (c - m) * .9 for m, c in zip(middle, corner)) for corner in hexgrid.corners(grid, *cell)]
                    if not all(0 < x < 40 and 0 < y < 30 for x, y in points):
                        continue
                    found = {any(left <= x <= right and top <= y <= bottom and any(inside(ring, x, y) for ring in contours)
                                 and not any(inside(ring, x, y) for ring in cuts)
                                 for left, top, right, bottom, contours, cuts in water) for x, y in points}
                    self.assertEqual(len(found), 1, cell)
                    wet, dry = wet + (found == {True}), dry + (found == {False})
                self.assertGreater(min(wet, dry), 100)

    def test_water_covers_the_requested_share(self):
        for grid in hexgrid.HEX_TYPES:
            for percent in (0, 25, 75, 100):
                with self.subTest(grid=grid, percent=percent):
                    parts, report = self.build(grid, waterPercent=percent)
                    self.assertAlmostEqual(report["waterPercent"], percent, delta=.1)
                    painted = sum(floor["width"] * floor["height"] * (
                        sum(abs(area(ring)) for ring in floor["shape"]["contours"]) - sum(abs(area(ring)) for ring in floor["shape"]["cuts"]))
                        for floor in parts["floors"] if floor.get("name") == "Water")
                    # Blocks overlap by a few hundredths of a cell.
                    self.assertAlmostEqual(painted / 1200 * 100, percent, delta=2)

    def test_everything_stays_inside_the_map(self):
        for grid in hexgrid.HEX_TYPES:
            parts, _ = self.build(grid)
            for x, y in (point for ring in self.rings(parts) for point in ring):
                self.assertTrue(-1e-6 <= x <= 40 + 1e-6 and -1e-6 <= y <= 30 + 1e-6)
            for wall in parts["walls"]:
                self.assertTrue(all(0 <= wall[key] <= limit for key, limit in (("x1", 40), ("x2", 40), ("y1", 30), ("y2", 30))))
                self.assertGreaterEqual(math.dist((wall["x1"], wall["y1"]), (wall["x2"], wall["y2"])), .1)

    def test_symbols_stand_in_the_middle_of_a_land_hexagon(self):
        trees, towns = str(uuid.uuid4()), str(uuid.uuid4())
        assets = [{"assetId": trees, "role": "decoration"}, {"assetId": towns, "role": "decoration"}]
        value = recipes.clean_recipe({"seed": "coast", "type": "world", "columns": 40, "rows": 30, "cellSize": 32, "gridType": "hex-horizontal",
                                      "theme": {"tree": {"assetId": trees}, "settlement": {"assetId": towns}}})
        parts, _ = build(value, "00000000-0000-0000-0000-000000000001", assets, LABELS, {trees: (64, 64), towns: (64, 64)})
        self.assertGreater(len(parts["decorations"]), 5)
        middles = set()
        for item in parts["decorations"]:
            x, y = item["x"] + item["width"] / 2, item["y"] + item["height"] / 2
            cell = hexgrid.at("hex-horizontal", x, y)
            if 2 < x < 38 and 2 < y < 28:
                self.assertLess(math.dist((x, y), hexgrid.center("hex-horizontal", *cell)), .01)
            self.assertNotIn(cell, middles)
            middles.add(cell)

    def test_outlines_keep_holes_and_groups_apart(self):
        tiles, chooser = HexMap("hex-vertical", 20, 20), random.Random(4)
        for _ in range(20):
            cells = set(chooser.sample(tiles.cells, 200))
            loops = tiles.outlines(cells)
            self.assertAlmostEqual(sum(area(loop) for loop in loops), len(cells) * hexgrid.ROW, places=3)
        ring = {(5 + q, 5 + r) for q, r in ((1, 0), (0, 1), (-1, 1), (-1, 0), (0, -1), (1, -1))}
        self.assertEqual(sorted(len(loop) for loop in tiles.outlines(ring)), [6, 18])


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"], ALLOWED_HOSTS=["testserver"])
class HexPreviewTests(TestCase):
    setUp = fixtures.BuilderProjectTests.setUp
    asset = fixtures.BuilderProjectTests.asset
    post = fixtures.BuilderProjectTests.post

    def test_the_preview_is_a_valid_hexagonal_project(self):
        payload = {"projectId": str(uuid.uuid4()), "name": "World", "background": "#253038", "assets": [],
                   "recipe": {"seed": "coast", "type": "world", "columns": 30, "rows": 24, "cellSize": 32, "gridType": "hex-vertical"}}
        result = self.post(self.url.rsplit("/projects", 1)[0] + "/dungeons/preview", payload)
        self.assertEqual(result.status_code, 200, result.content)
        document = result.json()["document"]
        self.assertEqual(document["gridType"], "hex-vertical")
        self.assertEqual(document["procedural"]["recipe"]["gridType"], "hex-vertical")
        # The project saves and opens with the recipe that made it.
        self.assertEqual(json.loads(json.dumps(document)), document)
        again = builder_services.clean_document(deepcopy(document), builder_services.authority(self.campaign.pk, self.gm.pk))
        self.assertEqual(again["gridType"], "hex-vertical")
