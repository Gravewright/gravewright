"""Preferred image dimensions and collection-scoped procedural materials."""

from copy import deepcopy
import math
import uuid

from django.test import TestCase, override_settings

from gravewright.maps import builder_services, services
from gravewright.maps.dungeons.recipe import clean_recipe
from gravewright.maps.dungeons.services import materials
from gravewright.maps.models import MapAsset, MapBuilderProject
from . import test_dungeons as fixtures
from .test_dungeons import recipe, sized


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   ALLOWED_HOSTS=["testserver"], GRAVEWRIGHT_MAP_TILER="pillow", DYNAMIC_LIGHTING_ENABLED=True)
class BuilderAssetDefaultTests(TestCase):
    setUp = fixtures.DungeonPreviewTests.setUp
    asset = fixtures.DungeonPreviewTests.asset
    preview = fixtures.DungeonPreviewTests.preview
    document = fixtures.DungeonPreviewTests.document

    def art(self):
        first, second = self.asset("forest-tree.png", "#338833"), self.asset("desert-tree.png", "#aa9922")
        first.width, first.height = 32, 64
        first.save(update_fields=["width", "height"])
        return [{"assetId": str(first.pk), "role": "decoration", "family": "Trees", "collection": "Forest", "defaultSize": 2},
                {"assetId": str(second.pk), "role": "decoration", "family": "Trees", "collection": "Desert", "defaultSize": 3}]

    def test_asset_size_survives_project_save_without_resizing_existing_authored_objects(self):
        assets = self.art()
        document = self.document(**sized("forest"), assets=assets, theme={"tree": {"family": "Trees"}})["document"]
        existing = deepcopy(document["decorations"])
        document["assets"][0]["defaultSize"] = 7.5
        base = f"/api/containers/{self.campaign.pk}/map-builder/projects/{self.project_id}"
        response = self.client.post(base, {"request_id": str(uuid.uuid4()), "expected_version": 0,
            "folder_id": None, "document": document}, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        stored = MapBuilderProject.objects.get(pk=self.project_id).document
        self.assertEqual(stored["assets"][0]["defaultSize"], 7.5)
        self.assertEqual(stored["decorations"], existing)

    def test_asset_size_validation_rejects_non_numeric_nonfinite_and_out_of_range_values(self):
        asset = self.asset("floor.png", "#555555")
        document = self.document()["document"]
        document["assets"] = [{"assetId": str(asset.pk), "role": "floor"}]
        who = services.member(self.campaign.pk, self.gm.pk)
        for invalid in (None, True, False, "2", 0, .049, 100.01, math.inf, math.nan):
            with self.subTest(invalid=invalid), self.assertRaises(services.MapError):
                builder_services.clean_document({**document, "assets": [{**document["assets"][0], "defaultSize": invalid}]}, who)
        for valid in (.05, 2, 100):
            clean = builder_services.clean_document({**document, "assets": [{**document["assets"][0], "defaultSize": valid}]}, who)
            self.assertEqual(clean["assets"][0]["defaultSize"], valid)
        self.assertNotIn("defaultSize", builder_services.clean_document(document, who)["assets"][0])

    def test_collection_limits_family_members_but_preserves_the_rest_of_the_project_library(self):
        assets = self.art()
        result = self.document(**sized("forest"), assets=assets, collection=" Forest ", theme={"tree": {"family": "Trees"}})
        document = result["document"]
        self.assertEqual(document["procedural"]["recipe"]["collection"], "Forest")
        self.assertEqual(document["assets"], assets)
        self.assertTrue(document["decorations"])
        for row in document["decorations"]:
            self.assertEqual(row["assetId"], assets[0]["assetId"])
            self.assertEqual((row["width"], row["height"]), (1, 2))
        again = self.document(**sized("forest"), assets=assets, collection="Forest", theme={"tree": {"family": "Trees"}})
        self.assertEqual(again, result)

    def test_collection_rejects_cross_collection_images_and_does_not_guess_missing_slots(self):
        assets = self.art()
        response = self.preview(**sized("forest"), assets=assets, collection="Forest", theme={"tree": {"assetId": assets[1]["assetId"]}})
        self.assertEqual(response.status_code, 400)
        self.assertIn("selected collection", response.json()["error"])
        self.assertEqual(self.preview(**sized("forest"), assets=assets, collection="Missing").status_code, 400)
        bare = self.document(**sized("forest"), assets=assets, collection="Forest")
        self.assertEqual(bare["document"]["decorations"], [])
        for invalid in ([], {}, 42, "", "x" * 81, "bad\x00name"):
            with self.subTest(invalid=invalid), self.assertRaises(services.MapError):
                clean_recipe(recipe(collection=invalid))
        self.assertIsNone(clean_recipe(recipe())["collection"])
        self.assertEqual(clean_recipe(recipe(collection="Forest"), stored=True)["collection"], "Forest")

    def test_preferred_size_extremes_keep_valid_rotated_boxes_and_source_aspect_ratio(self):
        assets = self.art()[:1]
        for size in (.05, 100):
            with self.subTest(size=size):
                assets[0]["defaultSize"] = size
                result = self.document(type="forest", variant="temperate", columns=12, rows=12, rooms=1, loops=0,
                    assets=assets, theme={"tree": {"assetId": assets[0]["assetId"]}})
                objects = result["document"]["decorations"]
                self.assertTrue(objects)
                for row in objects:
                    self.assertGreaterEqual(min(row["width"], row["height"]), .05)
                    self.assertAlmostEqual(row["width"] / row["height"], .5, places=4)
                    cx, cy = row["x"] + row["width"] / 2, row["y"] + row["height"] / 2
                    angle = math.radians(row["rotation"])
                    hx = (abs(math.cos(angle)) * row["width"] + abs(math.sin(angle)) * row["height"]) / 2
                    hy = (abs(math.sin(angle)) * row["width"] + abs(math.cos(angle)) * row["height"]) / 2
                    self.assertGreaterEqual(min(cx - hx, cy - hy), 0)
                    self.assertLessEqual(max(cx + hx, cy + hy), 12)

    def test_legacy_material_picker_keeps_its_tuple_contract_and_omitted_collection_behavior(self):
        assets = self.art()
        dimensions = {assets[0]["assetId"]: (32, 64), assets[1]["assetId"]: (16, 16)}
        configured = clean_recipe(recipe(type="forest", theme={"tree": {"assetId": assets[0]["assetId"]}}))
        _, decor = materials(configured, assets, dimensions)
        self.assertEqual(decor("tree", "prop/1"), (assets[0]["assetId"], .5, 2))
        for asset in assets:
            asset.pop("defaultSize")
        _, decor = materials(configured, assets, dimensions)
        self.assertEqual(decor("tree", "prop/1"), (assets[0]["assetId"], .5))
        plain = self.document(**sized("forest"), assets=assets, theme={"tree": {"family": "Trees"}})
        explicit = self.document(**sized("forest"), assets=assets, collection=None, theme={"tree": {"family": "Trees"}})
        self.assertEqual(plain, explicit)

    def test_explicit_size_preserves_wide_image_ratios_and_omits_geometrically_impossible_props(self):
        assets = self.art()[:1]
        MapAsset.objects.filter(pk=assets[0]["assetId"]).update(width=640, height=16)
        result = self.document(**sized("forest"), assets=assets, theme={"tree": {"assetId": assets[0]["assetId"]}})
        self.assertTrue(result["document"]["decorations"])
        for row in result["document"]["decorations"]:
            self.assertEqual((row["width"], row["height"]), (2, .05))
        # Even a 100-cell preferred width cannot fit a 2000:1 object on this
        # smaller map while retaining its minimum .05-cell short side.
        MapAsset.objects.filter(pk=assets[0]["assetId"]).update(width=2000, height=1)
        assets[0]["defaultSize"] = 100
        result = self.document(**sized("forest"), assets=assets, theme={"rock": {"assetId": assets[0]["assetId"]}})
        self.assertEqual(result["document"]["decorations"], [])
        plain = self.document(**sized("forest"))["document"]
        self.assertEqual(result["document"]["walls"], plain["walls"])
