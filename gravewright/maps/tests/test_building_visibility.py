"""No cross-map geometry or artwork leaves the server without an open sight ray."""
from io import BytesIO
import uuid
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from PIL import Image, ImageDraw

from gravewright.actors.models import Asset
from gravewright.maps import cross_level_raster, objects, services, spatial_visibility, surfaces
from gravewright.maps.models import Scene, SceneAssignment, SceneLevel, SceneObject, SceneState, Tile
from gravewright.tokens import services as tokens
from gravewright.tokens.test_visibility import SightScene
from .test_spatial_visibility import rectangle


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class BuildingVisibilityTests(SightScene, TestCase):
    def setUp(self):
        super().setUp()
        self.scene.settings = {**self.scene.settings, "gridSize": 100, "gridOffsetX": 0, "gridOffsetY": 0,
                               "imageScale": 1, "measureValue": 1, "measureUnit": "m"}
        self.scene.save()
        self.upper = self.floor("Upper", 3, 6)
        self.token.body_height = self.token.observer_height = 1
        self.token.save()
        self.target = self.enemy(1, elevation=3.2, body_height=1)
        self.target.scene = self.upper; self.target.save()

    def floor(self, name, bottom, top, **changes):
        return Scene.objects.create(campaign=self.campaign, name=name, parent=self.scene, width=1000, height=1000,
                                    floor={"bottom": bottom, "top": top, "offsetX": 0, "offsetY": 0},
                                    settings=dict(self.scene.settings), **changes)

    def surface(self, scene=None, **changes):
        scene = scene or self.upper
        elevation = scene.floor.get("bottom", 0)
        return SceneObject.objects.create(scene=scene, kind="surfaces", data=surfaces.validate({
            "polygon": rectangle(0, 0, 1000, 1000), "bottom": elevation, "top": elevation,
            "openings": [rectangle(10, 10, 990, 990)], **changes}))

    def visible(self, scene=None):
        return tokens.state(self.campaign.pk, self.player.pk, (scene or self.scene).pk)["tokens"]

    def query(self, target=None):
        return spatial_visibility.query(self.campaign.pk, self.player.pk, {"sceneId": str(self.scene.pk),
            "observerId": str(self.token.pk), "targetId": str((target or self.target).pk)})

    def test_explicit_opening_projects_read_only_tokens_and_closure_revokes_them(self):
        self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible()])
        opening = self.surface()
        row = next(row for row in self.visible() if row["id"] == str(self.target.pk))
        self.assertEqual((row["mapId"], row["originSceneId"], row["gridX"], row["cells"]),
                         (str(self.scene.pk), str(self.upper.pk), 1, 1))
        self.assertTrue(row["crossLevel"])
        self.assertFalse(row["canControl"])
        self.assertTrue(self.query()["visible"])
        with self.assertRaises(services.MapError):
            tokens.get(self.target.pk, self.who)
        opening.data["openings"] = []; opening.version += 1; opening.save()
        self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible()])
        with self.assertRaisesMessage(services.MapError, "Token not found."):
            self.query()

    def test_grids_offsets_and_native_base_pixels_share_one_frame(self):
        self.scene.settings["imageScale"] = 2; self.scene.save()
        self.upper.settings.update(gridSize=50, gridOffsetX=10, imageScale=1)
        self.upper.floor.update(offsetX=100)
        self.upper.save()
        self.target.grid_x = .8; self.target.grid_y = 1.5; self.target.save()
        self.surface()
        row = next(row for row in self.visible() if row["id"] == str(self.target.pk))
        self.assertAlmostEqual(row["gridX"], 2)
        self.assertAlmostEqual(row["gridY"], 1.5)
        self.assertAlmostEqual(row["cells"], 1)

    def test_basement_requires_the_base_opening_and_intervening_floors_stay_opaque(self):
        cellar = self.floor("Cellar", -3, 0)
        self.target.scene = cellar; self.target.elevation = -2.8; self.target.save()
        self.surface()
        self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible()])
        self.surface(self.scene)
        self.assertIn(str(self.target.pk), [row["id"] for row in self.visible()])
        roof = self.floor("Roof", 6, 9)
        self.target.scene = roof; self.target.elevation = 6.2; self.target.save()
        self.surface(roof)
        self.assertIn(str(self.target.pk), [row["id"] for row in self.visible()])
        self.upper.visibility = "gm"; self.upper.save()
        self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible()])

    def test_hidden_map_token_fog_permission_and_units_never_grant_sight(self):
        self.surface()
        state = SceneState.objects.create(scene=self.upper)
        for change in ("private", "hidden", "fog", "unit", "grant"):
            self.upper.visibility = "gm" if change == "private" else "players"
            self.upper.settings["measureUnit"] = "ft" if change == "unit" else "m"; self.upper.save()
            self.target.hidden = change == "hidden"; self.target.save()
            state.lighting = {"mode": "manual"}
            state.fog = {"enabled": change == "fog", "baseline": "hide_all", "ops": []}; state.save()
            from gravewright.table.ownership import resource_allows
            def allows(who, kind, row, **options):
                return False if change == "grant" and row.pk == self.upper.pk else resource_allows(who, kind, row, **options)
            with self.subTest(change=change), patch("gravewright.table.ownership.resource_allows", side_effect=allows):
                self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible()])
                with self.assertRaisesMessage(services.MapError, "Token not found."):
                    self.query()

    def test_walls_and_an_undiscovered_open_secret_door_block_the_shared_ray(self):
        self.surface()
        wall = SceneObject.objects.create(scene=self.upper, kind="walls", data=objects.wall({
            "x1": 150, "y1": 0, "x2": 150, "y2": 1000, "kind": "door", "presentation": "secret", "door_state": "open",
            "vertical": {"bottom": 0, "top": 6}}))
        self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible()])
        wall.delete()
        self.assertIn(str(self.target.pk), [row["id"] for row in self.visible()])

    def test_visible_portrait_is_readable_without_granting_its_map_or_sheet(self):
        opening = self.surface()
        raw = BytesIO(); Image.new("RGB", (2, 2), "red").save(raw, "PNG")
        asset = Asset(campaign=self.campaign, actor=self.target.actor, kind="token", name="Synthetic")
        asset.file.save("synthetic-visible.png", ContentFile(raw.getvalue()))
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(f"/game/actors/asset/{asset.pk}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/maps/{self.upper.pk}/manifest").status_code, 404)
        self.assertFalse(tokens.project(self.target, self.who)["canOpenSheet"])
        opening.data["openings"] = []; opening.version += 1; opening.save()
        self.assertEqual(self.client.get(f"/game/actors/asset/{asset.pk}").status_code, 404)

    def upstairs(self):
        self.target.delete()
        self.token.scene = self.upper; self.token.elevation = 3.2; self.token.save()
        SceneAssignment.objects.create(membership=self.who, scene=self.upper)
        return services.scene(self.upper.pk, self.who)

    def tile(self, scene, color):
        scene.max_lod = 1; scene.save()
        raw = BytesIO(); Image.new("RGB", (500, 500), color).save(raw, "PNG")
        tile = Tile(scene=scene, lod=1, x=0, y=0)
        tile.file.save("synthetic-building.png", ContentFile(raw.getvalue()))

    def test_raster_contains_only_authorized_pixels_and_closure_invalidates_the_url(self):
        opening = self.surface(openings=[rectangle(50, 50, 350, 350)])
        self.tile(self.scene, "red")
        scene = self.upstairs()
        self.client.force_login(self.player)
        projection = cross_level_raster.projection(scene, self.who)
        self.assertEqual((projection["width"], projection["height"]), (1000, 1000))
        self.assertIn("floor=None", projection["url"])
        response = self.client.get(projection["url"])
        self.assertEqual(response.status_code, 200)
        with Image.open(BytesIO(response.content)) as image:
            self.assertLessEqual(max(image.size), 512)
            pixels = set(image.getdata())
            self.assertIn((255, 0, 0, 255), pixels)
            self.assertIn((0, 0, 0, 0), pixels)
            self.assertFalse(any(red or green or blue for red, green, blue, alpha in pixels if not alpha))
        opening.data["openings"] = []; opening.version += 1; opening.save()
        self.assertEqual(self.client.get(projection["url"]).status_code, 404)
        updated = cross_level_raster.projection(services.scene(self.upper.pk, self.who), self.who)
        with Image.open(BytesIO(self.client.get(updated["url"]).content)) as image:
            self.assertIsNone(image.getbbox())

    def test_raster_revokes_after_private_map_fog_or_relationship_change(self):
        self.surface()
        self.tile(self.scene, "red")
        self.upstairs()
        self.client.force_login(self.player)
        for change in ("fog", "private", "detach"):
            self.scene.visibility = "players"; self.scene.save()
            self.state.lighting = {"mode": "manual"}; self.state.fog = {}; self.state.version += 1; self.state.save()
            projection = cross_level_raster.projection(services.scene(self.upper.pk, self.who), self.who)
            if change == "fog":
                self.state.fog = {"enabled": True, "baseline": "hide_all", "ops": []}; self.state.version += 1; self.state.save()
            elif change == "private":
                self.scene.visibility = "gm"; self.scene.version += 1; self.scene.save()
            else:
                self.upper.floor = {}; self.upper.version += 1; self.upper.save()
            with self.subTest(change=change):
                self.assertEqual(self.client.get(projection["url"]).status_code, 404)

    def test_raster_alignment_uses_source_pixels_offsets_and_each_maps_grid_scale(self):
        self.surface()
        self.scene.max_lod = 1; self.scene.save()
        pattern = Image.new("RGB", (500, 500), "red")
        ImageDraw.Draw(pattern).rectangle((250, 0, 499, 499), fill="blue")
        raw = BytesIO(); pattern.save(raw, "PNG")
        tile = Tile(scene=self.scene, lod=1, x=0, y=0)
        tile.file.save("synthetic-pattern.png", ContentFile(raw.getvalue()))
        self.upper.settings["gridSize"] = 50
        self.upper.floor["offsetX"] = 100; self.upper.save()
        scene = self.upstairs()
        with Image.open(BytesIO(cross_level_raster.render(scene, self.who))) as image:
            self.assertEqual(image.getpixel((round(100 * image.width / 1000), round(150 * image.height / 1000))), (255, 0, 0, 255))
            self.assertEqual(image.getpixel((round(300 * image.width / 1000), round(150 * image.height / 1000))), (0, 0, 255, 255))
            self.assertEqual(image.getpixel((round(700 * image.width / 1000), round(150 * image.height / 1000))), (0, 0, 0, 0))

    def test_three_floor_composition_paints_the_nearest_solid_floor_and_sees_through_its_hole(self):
        cellar = self.floor("Cellar", -3, 0)
        self.surface()
        self.surface(self.scene, openings=[rectangle(100, 100, 220, 220)])
        self.tile(self.scene, "red")
        self.tile(cellar, "blue")
        scene = self.upstairs()
        with Image.open(BytesIO(cross_level_raster.render(scene, self.who))) as image:
            pixels = set(image.getdata())
            self.assertIn((255, 0, 0, 255), pixels)
            self.assertIn((0, 0, 255, 255), pixels)
        cellar.visibility = "gm"; cellar.version += 1; cellar.save()
        with Image.open(BytesIO(cross_level_raster.render(services.scene(self.upper.pk, self.who), self.who))) as image:
            self.assertNotIn((0, 0, 255, 255), set(image.getdata()))

    def test_geometry_budget_fails_closed(self):
        self.surface()
        with patch("gravewright.maps.building_visibility.MAX_GEOMETRY", 0), self.assertLogs("gravewright.tokens.visibility", level="ERROR"):
            self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible()])

    def test_mixed_legacy_levels_keep_their_geometry_until_explicit_conversion(self):
        self.surface()
        legacy = SceneLevel.objects.create(scene=self.scene, name="Legacy", bottom=6, top=9, visibility="players")
        old_target = self.enemy(1, level=legacy, elevation=6.2, body_height=1)
        SceneObject.objects.create(scene=self.scene, level=legacy, kind="surfaces", data=surfaces.validate({
            "polygon": rectangle(0, 0, 1000, 1000), "bottom": 6, "top": 6,
            "openings": [rectangle(10, 10, 990, 990)]}))
        rows = self.visible()
        self.assertIn(str(old_target.pk), [row["id"] for row in rows])
        self.assertNotIn(str(self.target.pk), [row["id"] for row in rows])
