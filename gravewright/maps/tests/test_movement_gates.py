"""Movement gates constrain the accepted path before native writes and fog."""
import uuid
from copy import deepcopy
from unittest.mock import patch

from django.test import TestCase

from gravewright.tokens import services as tokens
from gravewright.tokens.test_visibility import SightScene
from gravewright.maps import zones, services
from gravewright.maps.blueprints import default_blueprint, clean_blueprint
from gravewright.maps.models import SceneObject
from .test_levers import node, execution


def gate():
    value = default_blueprint("region")
    value["graphs"]["movement:beforeEnter"] = {
        "nodes": [node("event", "event", event="movement:beforeEnter"), node("stop", "stopMovement")],
        "edges": [execution("event", "stop")]}
    return value


class MovementGateTests(SightScene, TestCase):
    def region(self, x, *, blueprint=None, **extra):
        who = services.member(self.campaign.pk, self.gm.pk)
        data = zones.clean({"geometry": {"shape": "rect", "x": x * self.cell, "y": self.cell,
                            "width": self.cell, "height": self.cell},
                            "region": {"name": "Gate"}, "blueprint": blueprint or gate(), **extra},
                           who, scene_id=self.scene.pk)
        return SceneObject.objects.create(scene=self.scene, kind="zones", data=data)

    def move(self, *, user=None, path=None, rid=None, x=7):
        return tokens.command(self.campaign.pk, (user or self.player).pk, "move",
            {"mapId": str(self.scene.pk), "id": str(self.token.pk), "gridX": x, "gridY": 1,
             "expectedVersion": self.token.version, "path": path or []}, rid or uuid.uuid4())

    def test_stops_at_first_intersection_without_exploring_or_triggering_the_suffix(self):
        later = self.region(5)
        first = self.region(3)
        self.wall(6)
        self.light(restrict_gm_movement=True)
        rid = uuid.uuid4()
        with patch("gravewright.maps.exploration.enabled", return_value=True), \
             patch("gravewright.maps.exploration.follow") as fog, \
             patch("gravewright.maps.blueprint_runtime.operate") as operate:
            result = self.move(rid=rid, path=[[2, 1], [4, 1]], user=self.gm)
            self.assertTrue(result["stopped"])
            self.token.refresh_from_db()
            self.assertAlmostEqual(self.token.grid_x, 2.5, places=6)
            self.assertLess(self.token.grid_x, 2.5)
            self.assertFalse(operate.called)
            points = fog.call_args.args[1][0][1]
            self.assertEqual(points[:2], [(1, 1), (2, 1)])
            self.assertLess(max(point[0] for point in points), 2.5)
        first.refresh_from_db(); later.refresh_from_db()
        self.assertEqual(first.data["region"]["occupants"], [])
        self.assertEqual(later.data["region"]["occupants"], [])
        version = self.token.version
        self.assertTrue(self.move(rid=rid, user=self.gm)["stopped"])
        self.token.refresh_from_db()
        self.assertEqual(self.token.version, version)

    def test_gates_respect_height_filters_disabled_state_and_pause(self):
        row = self.region(3, vertical={"bottom": 2, "top": 4})
        self.assertNotIn("stopped", self.move())
        self.token.refresh_from_db(); self.token.grid_x = 1; self.token.save()
        row.data["vertical"] = {"bottom": None, "top": None}
        row.data["region"]["filters"] = {"tokenIds": [str(uuid.uuid4())]}
        row.save()
        self.assertNotIn("stopped", self.move())
        self.token.refresh_from_db(); self.token.grid_x = 1; self.token.save()
        row.data["region"].pop("filters"); row.data["enabled"] = False; row.save()
        self.assertNotIn("stopped", self.move())
        self.token.refresh_from_db(); self.token.grid_x = 1; self.token.save()
        row.data["enabled"] = True; row.save()
        self.scene.settings["automationPaused"] = True; self.scene.save()
        self.assertNotIn("stopped", self.move())

    def test_preview_clamps_and_a_wall_before_the_gate_still_blocks(self):
        self.region(3)
        preview = tokens.preview(self.campaign.pk, self.player.pk, str(self.scene.pk), [
            {"id": str(self.token.pk), "gridX": 7, "gridY": 1, "expectedVersion": self.token.version}], {})
        self.assertLess(preview[0]["gridX"], 2.5)
        self.wall(2)
        with self.assertRaises(services.MapError):
            self.move()
        self.token.refresh_from_db()
        self.assertEqual(self.token.grid_x, 1)

    def test_landing_on_the_boundary_cannot_bypass_the_gate_on_the_next_move(self):
        self.region(3)
        self.assertTrue(self.move(x=2.5)["stopped"])
        self.token.refresh_from_db()
        self.assertLess(self.token.grid_x, 2.5)
        self.assertTrue(self.move(x=4)["stopped"])
        self.token.refresh_from_db()
        self.assertLess(self.token.grid_x, 2.5)

    def test_preflight_rejects_side_effects_and_stop_is_not_a_post_commit_action(self):
        valid = gate()
        self.assertEqual(clean_blueprint(valid), valid)
        bad = deepcopy(valid)
        bad["graphs"]["movement:beforeEnter"]["nodes"][1] = node("stop", "setRegion", enabled=False)
        with self.assertRaises(services.MapError):
            clean_blueprint(bad)
        bad = deepcopy(valid)
        graph = bad["graphs"].pop("movement:beforeEnter")
        graph["nodes"][0]["event"] = "presence:enter"
        bad["graphs"]["presence:enter"] = graph
        with self.assertRaises(services.MapError):
            clean_blueprint(bad)
