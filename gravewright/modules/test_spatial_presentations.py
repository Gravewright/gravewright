import base64
import json
from copy import deepcopy
from unittest.mock import patch

from gravewright.actors.models import Actor
from gravewright.maps import surfaces
from gravewright.maps.models import SceneLevel, SceneLevelSelection, SceneObject
from gravewright.maps.tests.test_spatial_visibility import rectangle
from . import presentations, spatial_presentations, test_presentations as support
from .test_live import LiveCase


class SpatialPresentationTests(LiveCase):
    send = support.PresentationTests.send
    okay = support.PresentationTests.okay
    rows = support.PresentationTests.rows

    def setUp(self):
        super().setUp()
        self.body = {"sceneId": str(self.scene.pk), "duration": 5000, "objects": [
            {"id": "beam", "kind": "rect", "options": {"width": 400, "height": 400, "fill": "#00FF00", "x": 100, "y": 100}}]}
        self.now = 1000000
        timer = patch.object(presentations, "milliseconds", side_effect=lambda: self.now)
        timer.start(); self.addCleanup(timer.stop)
        self.scene.elements.all().delete()
        self.upper = SceneLevel.objects.create(scene=self.scene, name="Upper", bottom=3, top=6, visibility="players")
        self.private = SceneLevel.objects.create(scene=self.scene, name="Secret", bottom=6, top=9)
        self.token.level = self.upper
        self.token.elevation = 3.2
        self.token.body_height = self.token.observer_height = 1.6
        self.token.save()
        SceneLevelSelection.objects.create(scene=self.scene, membership=self.who, level=self.upper)
        self.surface = SceneObject.objects.create(scene=self.scene, level=self.upper, kind="surfaces", data=surfaces.validate({
            "polygon": rectangle(0, 0, 1000, 1000), "bottom": 3, "top": 3.1, "openings": [rectangle(1, 1, 999, 999)]}))

    def spatial(self):
        return {**self.body, "spatial": {"planes": [{"levelId": None, "elevation": 0},
            {"levelId": str(self.private.pk), "elevation": 7}], "bounds": {"x": 100, "y": 100, "width": 400, "height": 400}}}

    def effect(self):
        return self.okay("play", definition=self.spatial(), options={"audience": "everyone"})

    def test_public_planes_are_projected_without_private_floor_identifiers(self):
        self.effect()
        row = self.rows(self.player)[0]
        self.assertTrue(row["projection"]["visible"])
        self.assertNotIn(str(self.private.pk), json.dumps(row))
        self.assertNotIn("spatial", row["definition"])
        self.assertEqual(row["definition"]["levelId"], str(self.upper.pk))
        mask = row["projection"]["mask"]
        self.assertLessEqual(mask["columns"] * mask["rows"], 1024)
        self.assertEqual(len(base64.b64decode(mask["bits"])), (mask["columns"] * mask["rows"] + 7) // 8)
        self.assertFalse(self.rows(self.other)[0]["projection"]["visible"])
        self.assertFalse(self.rows(self.watcher)[0]["projection"]["visible"])

    def test_closing_an_opening_revokes_objects_and_audio_then_reopening_restores_them(self):
        from django.core.files.base import ContentFile
        from gravewright.audio.models import Track
        from gravewright.audio.services import deliverable
        track = Track.objects.create(campaign=self.campaign, name="Silence", file=ContentFile(b"\0" * 16, name="s.wav"), content_type="audio/wav", kind="effect")
        body = self.spatial(); body["sounds"] = [{"trackId": str(track.pk)}]
        self.okay("play", definition=body, options={"audience": "everyone"})
        first = self.rows(self.player)[0]
        self.assertEqual(len(first["definition"]["sounds"]), 1)
        self.assertTrue(deliverable(track, self.who))
        self.surface.data["openings"] = []; self.surface.version += 1; self.surface.save()
        closed = self.rows(self.player)[0]
        self.assertFalse(closed["projection"]["visible"])
        self.assertEqual(closed["definition"]["objects"], [])
        self.assertEqual(closed["definition"]["sounds"], [])
        self.assertFalse(deliverable(track, self.who))
        self.surface.data["openings"] = [rectangle(1, 1, 999, 999)]; self.surface.version += 1; self.surface.save()
        self.assertEqual(self.rows(self.player)[0]["projection"], first["projection"])

    def test_unchanged_reads_reuse_mask_but_permissions_fog_and_geometry_revoke_it(self):
        self.effect()
        with patch.object(spatial_presentations, "_mask", wraps=spatial_presentations._mask) as calculate:
            self.rows(self.player); self.rows(self.player)
            self.assertEqual(calculate.call_count, 1)
            self.upper.lighting = {"mode": "manual"}; self.upper.fog = {"enabled": True, "baseline": "hide_all", "ops": []}; self.upper.save()
            self.assertFalse(self.rows(self.player)[0]["projection"]["visible"])
            self.assertEqual(calculate.call_count, 2)
            self.upper.fog = {}; self.upper.save()
            Actor.objects.filter(pk=self.token.actor_id).update(permissions={})
            self.assertFalse(self.rows(self.player)[0]["projection"]["visible"])
            self.assertEqual(calculate.call_count, 3)

    def test_private_or_deleted_only_plane_is_never_delivered(self):
        body = self.spatial(); body["spatial"]["planes"] = [{"levelId": str(self.private.pk), "elevation": 7}]
        self.okay("play", definition=body, options={"audience": "everyone"})
        self.assertEqual(self.rows(self.player), [])
        self.private.delete()
        self.assertFalse(self.rows(self.gm)[0]["projection"]["visible"])

    def test_spatial_shape_bounds_and_plane_heights_are_validated(self):
        original = self.spatial()
        cases = []
        for bounds in ({"x": -1, "y": 0, "width": 10, "height": 10}, {"x": 999, "y": 0, "width": 10, "height": 10}, {"x": 0, "y": 0, "width": 0, "height": 10}):
            case = deepcopy(original); case["spatial"]["bounds"] = bounds; cases.append(case)
        for planes in ([{"levelId": str(self.upper.pk), "elevation": 100}], [{"levelId": None, "elevation": 4}], [{"levelId": None, "elevation": 0}] * 2):
            case = deepcopy(original); case["spatial"]["planes"] = planes; cases.append(case)
        cases.append({**original, "levelId": None})
        for case in cases:
            with self.subTest(case=case): self.assertEqual(self.send("play", definition=case).status_code, 400)

    def test_same_plane_and_upward_projections_respect_wall_shadows(self):
        body = self.spatial(); body["spatial"]["planes"] = [{"levelId": str(self.upper.pk), "elevation": 4.8}]
        self.okay("play", definition=body, options={"audience": "everyone"})
        self.assertTrue(self.rows(self.player)[0]["projection"]["visible"])
        wall = self.wall(3, vertical={"bottom": 0, "top": 6})
        same_plane = self.rows(self.player)[0]["projection"]["mask"]
        self.assertIsNotNone(same_plane)
        self.assertNotEqual(set(base64.b64decode(same_plane["bits"])), {255})
        wall.delete()
        self.token.level = None; self.token.elevation = 0; self.token.save()
        SceneLevelSelection.objects.filter(membership=self.who).update(level=None)
        body = self.spatial(); body["spatial"]["planes"] = [{"levelId": str(self.upper.pk), "elevation": 4}]
        upward = self.okay("play", definition=body, options={"audience": "everyone"})
        self.assertTrue(next(row for row in self.rows(self.player) if row["id"] == upward["id"])["projection"]["visible"])
        self.wall(3, vertical={"bottom": 0, "top": 6})
        mask = next(row for row in self.rows(self.player) if row["id"] == upward["id"])["projection"]["mask"]
        self.assertIsNotNone(mask)
        self.assertNotEqual(set(base64.b64decode(mask["bits"])), {255})

    def test_temporary_projection_failure_is_not_cached(self):
        self.effect()
        with patch.object(spatial_presentations, "_mask", side_effect=RuntimeError("temporary")):
            self.assertFalse(self.rows(self.player)[0]["projection"]["visible"])
        self.assertTrue(self.rows(self.player)[0]["projection"]["visible"])
