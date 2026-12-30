import json
import math
import uuid

from django.test import SimpleTestCase, TestCase

from gravewright.maps import levels, objects, services, spatial_sight, spatial_visibility, surfaces
from gravewright.maps.models import SceneLevel, SceneObject
from gravewright.tokens import services as tokens, visibility
from gravewright.tokens.test_visibility import SightScene


def rectangle(left, top, right, bottom):
    return [[left, top], [right, top], [right, bottom], [left, bottom]]


class GeometryTests(SimpleTestCase):
    def barrier(self, **changes):
        return surfaces.validate({"polygon": rectangle(-10, -10, 10, 10), "bottom": 2, "top": 2.1,
                                  "openings": [rectangle(-1, -1, 1, 1)], **changes})

    def test_thin_slabs_openings_and_opaque_edges_are_exact(self):
        row = self.barrier()
        self.assertFalse(spatial_sight.surface_blocks((0, 0, 0), (0, 0, 4), row))
        self.assertTrue(spatial_sight.surface_blocks((1, 0, 0), (1, 0, 4), row))
        self.assertTrue(spatial_sight.surface_blocks((2, 0, 0), (2, 0, 4), row))
        self.assertTrue(spatial_sight.surface_blocks((0, 0, 0), (1.99, 0, 4), row), "the ray hits the side of the slab, despite passing its bottom hole")
        self.assertFalse(spatial_sight.surface_blocks((11, 0, 0), (11, 0, 4), row))
        self.assertTrue(spatial_sight.surface_blocks((2, 0, 2), (3, 0, 2), row))

    def test_wall_height_is_measured_at_ray_intersection(self):
        wall = objects.wall({"x1": 5, "x2": 5, "y1": -10, "y2": 10, "vertical": {"bottom": 0, "top": 1}})
        self.assertFalse(spatial_sight.wall_blocks((0, 0, 0), (10, 0, 4), wall))
        self.assertTrue(spatial_sight.wall_blocks((0, 0, 0), (10, 0, 2), wall))
        wall["door_state"] = "open"
        self.assertFalse(spatial_sight.wall_blocks((0, 0, 0), (10, 0, 0), wall))

    def test_collinear_wall_contact_cannot_skip_its_vertical_interval(self):
        wall = objects.wall({"x1": 0, "y1": 0, "x2": 10, "y2": 0, "vertical": {"bottom": 2, "top": 3}})
        self.assertTrue(spatial_sight.wall_blocks((0, 0, 0), (10, 0, 4), wall))
        self.assertTrue(spatial_sight.wall_blocks((5, 0, 0), (5, 0, 4), wall))
        self.assertFalse(spatial_sight.wall_blocks((0, 1, 0), (10, 1, 4), wall))

    def test_holes_must_be_strictly_inside_a_convex_simple_polygon(self):
        cases = [
            {"polygon": [[0, 0], [2, 2], [0, 2], [2, 0]]},
            {"polygon": [[0, 0], [5, 0], [3, 1], [5, 5], [0, 5]]},
            {"openings": [rectangle(-10, -1, 1, 1)]},
            {"openings": [rectangle(-2, -2, 1, 1), rectangle(0, 0, 2, 2)]},
            {"top": float("nan")}, {"bottom": 5}, {"channels": {"vision": "ignore"}},
        ]
        for change in cases:
            with self.subTest(change=change), self.assertRaises(services.MapError):
                self.barrier(**change)

    def test_negative_zero_thickness_planes_and_channels(self):
        row = self.barrier(bottom=-2, top=-2, openings=[], channels={"vision": "pass"})
        self.assertFalse(spatial_sight.surface_blocks((0, 0, -3), (0, 0, -1), row))
        self.assertTrue(spatial_sight.surface_blocks((0, 0, -3), (0, 0, -1), row, "movement"))


class SpatialVisibilityTests(SightScene, TestCase):
    def setUp(self):
        super().setUp()
        self.upper = SceneLevel.objects.create(scene=self.scene, name="Balcony", bottom=3, top=6, visibility="players")
        self.token.body_height = self.token.observer_height = 1
        self.token.save()
        self.target = self.enemy(2, level=self.upper, elevation=3.2, body_height=1)

    def surface(self, **changes):
        return SceneObject.objects.create(scene=self.scene, level=self.upper, kind="surfaces", data=surfaces.validate({
            "polygon": rectangle(0, 0, 1000, 1000), "bottom": 3, "top": 3.1,
            "openings": [rectangle(1, 1, 999, 999)], **changes}))

    def visible_rows(self):
        return tokens.state(self.campaign.pk, self.player.pk, self.scene.pk)["tokens"]

    def query(self, **changes):
        return spatial_visibility.query(self.campaign.pk, self.player.pk, {"sceneId": str(self.scene.pk),
            "observerId": str(self.token.pk), "targetId": str(self.target.pk), **changes})

    def test_opt_in_openings_deliver_only_visible_cross_floor_tokens(self):
        self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible_rows()])
        floor = self.surface()
        row = next(row for row in self.visible_rows() if row["id"] == str(self.target.pk))
        self.assertTrue(row["crossLevel"])
        self.assertFalse(row["canControl"])
        self.assertEqual(row["levelId"], str(self.upper.pk))
        floor.data["openings"] = []; floor.save()
        self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible_rows()])

    def test_query_uses_volume_samples_and_physical_scene_units(self):
        self.surface()
        self.scene.settings = {**self.scene.settings, "measureValue": 5, "measureUnit": "ft"}; self.scene.save()
        value = self.query()
        self.assertTrue(value["visible"])
        self.assertEqual(value["samples"], 15)
        self.assertEqual(value["visibleSamples"], 15)
        self.assertAlmostEqual(value["distance"], math.hypot(5, 2.7))
        self.assertEqual(value["unit"], "ft")
        self.assertNotIn("surfaces", value)

    def test_a_volume_crossing_a_boundary_cannot_bypass_it_using_its_administrative_floor(self):
        engine = spatial_visibility.Geometry(self.scene, self.who)
        self.assertFalse(engine.ray((100, 100, 1), (100, 100, 4), None, None))
        self.surface()
        engine = spatial_visibility.Geometry(self.scene, self.who)
        self.assertTrue(engine.ray((100, 100, 1), (100, 100, 4), None, None))

    def test_an_undiscovered_secret_door_keeps_the_existing_player_obstruction_policy(self):
        self.surface()
        self.wall(2, kind="door", presentation="secret", door_state="open", vertical={"bottom": 0, "top": 5})
        self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible_rows()])

    def test_private_floors_hidden_tokens_and_missing_ids_are_indistinguishable(self):
        self.surface()
        for change in ("private", "hidden", "missing"):
            self.upper.visibility = "gm" if change == "private" else "players"; self.upper.save()
            self.target.hidden = change == "hidden"; self.target.save()
            with self.subTest(change=change), self.assertRaises(services.MapError) as error:
                self.query(**({"targetId": str(uuid.uuid4())} if change == "missing" else {}))
            self.assertEqual(str(error.exception), "Token not found.")
            self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible_rows()]) if change != "missing" else None

    def test_uncovers_neither_an_uncontrolled_observer_nor_an_arbitrary_coordinate(self):
        self.surface()
        for change in ({"observerId": str(self.target.pk)}, {"target": {"x": 100, "y": 100, "z": 3}}):
            with self.subTest(change=change), self.assertRaises(services.MapError):
                self.query(**change)

    def test_target_fog_stays_private_and_does_not_change_exploration(self):
        self.surface()
        self.upper.lighting = {"mode": "manual"}
        self.upper.fog = {"enabled": True, "baseline": "hide_all", "ops": [], "version": 1}
        self.upper.save()
        self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible_rows()])
        self.upper.refresh_from_db()
        self.assertEqual(self.upper.cells, {})

    def test_cross_floor_observers_do_not_move_controls_or_grant_private_geometry(self):
        self.surface()
        with self.assertRaises(services.MapError):
            tokens.get(self.target.pk, self.who)
        scene = services.scene(self.scene.pk, self.who)
        self.assertEqual(objects.layer_state(scene, self.who)["surfaces"], [])
        self.assertTrue(visibility.receives(self.target, self.who))

    def test_walls_and_ceilings_on_the_ray_still_block_openings(self):
        self.surface()
        wall = self.wall(2, vertical={"bottom": 0, "top": 4})
        self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible_rows()])
        wall.delete()
        self.surface(kind="ceiling", bottom=2, top=2.2, openings=[])
        self.assertNotIn(str(self.target.pk), [row["id"] for row in self.visible_rows()])

    def test_surface_commands_require_gm_revision_and_idempotent_payload(self):
        levels.command(self.campaign.pk, self.gm.pk, "select", {"sceneId": str(self.scene.pk), "levelId": str(self.upper.pk)}, uuid.uuid4())
        payload = {"mapId": str(self.scene.pk), "area": "surfaces", "action": "create", "data": {
            "polygon": rectangle(0, 0, 1000, 1000), "bottom": 3, "top": 3.1}}
        with self.assertRaises(services.MapError):
            services.command(self.campaign.pk, self.player.pk, "objects", payload, uuid.uuid4())
        rid = uuid.uuid4()
        created = services.command(self.campaign.pk, self.gm.pk, "objects", payload, rid)
        self.assertEqual(services.command(self.campaign.pk, self.gm.pk, "objects", payload, rid), created)
        self.assertEqual(self.scene.elements.filter(kind="surfaces").count(), 1)
        with self.assertRaises(services.MapError):
            services.command(self.campaign.pk, self.gm.pk, "objects", {**payload, "data": {**payload["data"], "top": 3.2}}, rid)
        update = {**payload, "action": "update", "data": {"id": created["surface"]["id"], "openings": [rectangle(1, 1, 999, 999)]}}
        with self.assertRaises(services.MapError):
            services.command(self.campaign.pk, self.gm.pk, "objects", update, uuid.uuid4())
        update["data"]["expectedVersion"] = 1
        self.assertEqual(services.command(self.campaign.pk, self.gm.pk, "objects", update, uuid.uuid4())["surface"]["version"], 2)

    def test_archive_preserves_surfaces_and_token_volume_but_rejects_bad_geometry(self):
        from gravewright.administration.archives import export_campaign, import_campaign
        from gravewright.maps.models import Scene
        from django.core import serializers
        surface = self.surface()
        copied = import_campaign(export_campaign(self.campaign), self.gm, "Spatial copy")
        scene = Scene.objects.get(campaign=copied)
        self.assertEqual(scene.elements.get(kind="surfaces").data, surface.data)
        self.assertEqual(scene.tokens.get(actor__name=self.token.actor.name).observer_height, 1)
        records = serializers.serialize("python", [surface])
        records[0]["fields"]["data"]["openings"] = [rectangle(-1, -1, 1001, 1001)]
        with self.assertRaises(services.MapError):
            levels.validate_archive(records)

    def test_token_configuration_rejects_eye_outside_body_and_is_revision_checked(self):
        payload = {"mapId": str(self.scene.pk), "tokenIds": [str(self.token.pk)], "expectedVersion": self.token.version,
                   "values": {"bodyHeight": 2, "observerHeight": 3}}
        with self.assertRaises(services.MapError):
            tokens.command(self.campaign.pk, self.gm.pk, "configure", payload, uuid.uuid4())
        self.token.refresh_from_db()
        self.assertEqual(self.token.observer_height, 1)
        payload["values"] = {"bodyHeight": 2, "observerHeight": 1.8}
        tokens.command(self.campaign.pk, self.gm.pk, "configure", payload, uuid.uuid4())
        self.token.refresh_from_db()
        self.assertEqual((self.token.body_height, self.token.observer_height), (2, 1.8))

    def test_scene_pack_copy_includes_empty_floors_and_token_volume(self):
        from gravewright.administration.archives import export_campaign, import_campaign
        from gravewright.maps.models import Scene
        self.surface()
        SceneLevel.objects.create(scene=self.scene, name="Empty floor", bottom=6, top=9, visibility="gm")
        raw = export_campaign(self.campaign, resource=("gravewright_maps.scene", str(self.scene.pk)))
        copy = import_campaign(raw, self.gm, "Scene resource")
        scene = Scene.objects.get(campaign=copy)
        self.assertEqual(scene.floors.count(), 2)
        token = scene.tokens.get(actor__name=self.token.actor.name)
        self.assertEqual((token.body_height, token.observer_height), (1, 1))
        self.assertEqual(scene.elements.get(kind="surfaces").level.name, "Balcony")

    def test_snapshot_and_token_duplicate_preserve_volume_and_surface_geometry(self):
        from gravewright.administration.archives import export_campaign, import_campaign
        surface = self.surface()
        original = dict(surface.data)
        raw = export_campaign(self.campaign, snapshot=True)
        self.token.observer_height = 0; self.token.save()
        surface.data["openings"] = []; surface.save()
        import_campaign(raw, self.gm, target=self.campaign)
        self.token.refresh_from_db(); surface.refresh_from_db()
        self.assertEqual((self.token.body_height, self.token.observer_height), (1, 1))
        self.assertEqual(surface.data, original)
        result = tokens.command(self.campaign.pk, self.gm.pk, "duplicate", {"mapId": str(self.scene.pk),
            "tokenIds": [str(self.token.pk)]}, uuid.uuid4())
        copy = self.scene.tokens.get(pk=result["createdIds"][0])
        self.assertEqual((copy.body_height, copy.observer_height), (1, 1))

    def test_floor_cutout_contains_only_authorized_pixels_and_stale_url_is_denied(self):
        from io import BytesIO
        from django.core.files.base import ContentFile
        from PIL import Image
        from gravewright.maps import cross_level_raster
        from gravewright.maps.models import Tile
        surface = self.surface(openings=[rectangle(50, 50, 220, 220)])
        self.token.level = self.upper; self.token.elevation = 3.2; self.token.save()
        levels.command(self.campaign.pk, self.player.pk, "select", {"sceneId": str(self.scene.pk), "levelId": str(self.upper.pk)}, uuid.uuid4())
        image = BytesIO(); Image.new("RGB", (500, 500), "#ff0000").save(image, "PNG")
        self.scene.max_lod = 1; self.scene.save()
        tile = Tile(scene=self.scene, lod=1, x=0, y=0)
        tile.file.save("synthetic-floor.png", ContentFile(image.getvalue()))
        scene = services.scene(self.scene.pk, self.who)
        value = cross_level_raster.projection(scene, self.who)
        self.client.force_login(self.player)
        response = self.client.get(value["url"])
        self.assertEqual(response.status_code, 200)
        with Image.open(BytesIO(response.content)) as cutout:
            pixels = list(cutout.getdata())
            self.assertIn((255, 0, 0, 255), set(pixels))
            self.assertIn((0, 0, 0, 0), set(pixels))
            self.assertFalse(any(red or green or blue for red, green, blue, alpha in pixels if not alpha))
        surface.data["openings"] = []; surface.version += 1; surface.save()
        self.assertEqual(self.client.get(value["url"]).status_code, 404)
        scene = services.scene(self.scene.pk, self.who)
        value = cross_level_raster.projection(scene, self.who)
        response = self.client.get(value["url"])
        self.assertEqual(response.status_code, 200)
        with Image.open(BytesIO(response.content)) as cutout:
            self.assertEqual(cutout.getbbox(), None)

    def test_floor_cutout_masks_wall_shadows_and_never_reveals_a_hidden_strip(self):
        from gravewright.maps import cross_level_raster
        self.surface()
        self.token.level = self.upper; self.token.elevation = 3.2; self.token.save()
        levels.command(self.campaign.pk, self.player.pk, "select", {"sceneId": str(self.scene.pk), "levelId": str(self.upper.pk)}, uuid.uuid4())
        scene = services.scene(self.scene.pk, self.who)
        wall = self.wall(4, vertical={"bottom": 0, "top": 5})
        engine = spatial_visibility.Geometry(scene, self.who)
        cutout = cross_level_raster.mask(engine, [self.token])
        self.assertEqual(cutout.getpixel((round(600 / scene.width * cutout.width), round(105 / scene.height * cutout.height))), 0)
        self.assertGreater(sum(cutout.getdata()), 0)
        wall.data.update(kind="door", presentation="secret", door_state="open")
        wall.save()
        secret = cross_level_raster.mask(spatial_visibility.Geometry(scene, self.who), [self.token])
        self.assertEqual(secret.tobytes(), cutout.tobytes(), "an undiscovered open secret door has the same ray and edge-proof mask as a wall")

    def test_surface_query_is_read_only_and_streamer_cannot_borrow_an_observer(self):
        from gravewright.accounts.models import User
        from gravewright.campaigns.models import Membership
        self.surface()
        stream = User.objects.create_user(email="spatial-stream@example.test", password="test-long-password", name="Stream")
        Membership.objects.create(campaign=self.campaign, user=stream, role="streamer")
        self.client.force_login(self.player)
        question = {"domain": "visibility", "method": "query", "payload": {"sceneId": str(self.scene.pk),
                    "observerId": str(self.token.pk), "targetId": str(self.target.pk)}}
        path = f"/api/tables/{self.campaign.pk}/api"
        self.assertEqual(self.client.get(path, {"question": json.dumps(question)}).status_code, 200)
        self.client.force_login(stream)
        self.assertNotEqual(self.client.get(path, {"question": json.dumps(question)}).status_code, 200)
