"""Automatic stairs preserve token identity, authority and one atomic movement."""

from copy import deepcopy
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED
import hashlib
import json
import uuid

from django.db import DatabaseError
from django.test import TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership
from gravewright.combat.models import Encounter
from gravewright.journals.services import member
from gravewright.maps import levels, objects, services, zones
from gravewright.maps.models import Receipt, Scene, SceneAssignment, SceneLevel, SceneObject
from gravewright.modules.frontend import invoke
from gravewright.table.models import DocumentAccess
from gravewright.tokens import services as tokens
from gravewright.tokens.models import Token
from gravewright.tokens.test_visibility import SightScene
from gravewright.tokens.transfer import transfer


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class FloorTransitionTests(SightScene, TestCase):
    def setUp(self):
        super().setUp()
        self.target = Scene.objects.create(campaign=self.campaign, parent=self.scene, name="Upper floor",
            floor={"bottom": 3, "top": 6, "offsetX": 0, "offsetY": 0}, width=1000, height=1000,
            settings={"gridSize": 35})

    def payload(self, **changes):
        self.scene.refresh_from_db(); self.target.refresh_from_db()
        return {"mapId": str(self.scene.pk), "name": "Stairs", "destinationSceneId": str(self.target.pk),
                "geometry": {"shape": "rect", "x": 3 * self.cell, "y": self.cell, "width": 2 * self.cell, "height": 2 * self.cell},
                "destinationGeometry": {"shape": "rect", "x": 70, "y": 70, "width": 70, "height": 70},
                "expectedSourceVersion": self.scene.version, "expectedDestinationVersion": self.target.version,
                "bidirectional": True, "followController": True, **changes}

    def stairs(self, *, user=None, request_id=None, **changes):
        result = services.command(self.campaign.pk, (user or self.gm).pk, "stairs-create", self.payload(**changes), request_id or uuid.uuid4())
        return SceneObject.objects.get(pk=result["source"]["id"]), SceneObject.objects.get(pk=result["destination"]["id"])

    def movement(self, *, scene=None, x=7, y=1, **changes):
        return {"mapId": str((scene or self.scene).pk), "id": str(self.token.pk), "gridX": x, "gridY": y,
                "expectedVersion": self.token.version, "path": [], **changes}

    def move(self, payload=None, *, user=None, request_id=None):
        return tokens.command(self.campaign.pk, (user or self.player).pk, "move",
                              payload or self.movement(), request_id or uuid.uuid4())

    def test_pair_creation_is_atomic_revision_checked_and_replays_once(self):
        payload, rid = self.payload(), uuid.uuid4()
        result = invoke(self.campaign.pk, self.gm.pk, "maps", "createStairs", payload, rid, scene_id=self.scene.pk)
        self.assertEqual(len(result["mapVersions"]), 2)
        self.assertEqual(result["source"]["region"]["transition"]["destinationRegionId"], result["destination"]["id"])
        self.assertEqual(result, invoke(self.campaign.pk, self.gm.pk, "maps", "createStairs", payload, rid, scene_id=self.scene.pk))
        self.assertEqual(SceneObject.objects.filter(kind="zones").count(), 2)
        with self.assertRaises(services.MapError):
            services.command(self.campaign.pk, self.gm.pk, "stairs-create", {**payload, "name": "Other"}, rid)
        with self.assertRaises(services.MapError):
            services.command(self.campaign.pk, self.gm.pk, "stairs-create", payload, uuid.uuid4())
        before = SceneObject.objects.count()
        with self.assertRaises(services.MapError):
            self.stairs(destinationGeometry={"shape": "rect", "x": 999, "y": 0, "width": 70, "height": 70})
        self.assertEqual(SceneObject.objects.count(), before)

    def test_player_entry_transfers_identity_and_only_the_controller_following_it(self):
        departure, arrival = self.stairs()
        other = User.objects.create_user("stairs-other@example.test", "test-password")
        other_member = Membership.objects.create(campaign=self.campaign, user=other, role="player")
        self.actor.permissions[str(other.pk)] = "owner"; self.actor.save()
        encounter = Encounter.objects.create(scene=self.scene, active=True, round=3, version=7,
                                             combatants=[{"tokenId": str(self.token.pk), "initiative": 14}])
        self.token.conditions = [{"condition_id": "kept", "label": "Concentration", "visible_to": "everyone"}]
        self.token.save()
        result = self.move()
        self.token.refresh_from_db(); encounter.refresh_from_db(); departure.refresh_from_db(); arrival.refresh_from_db()
        self.assertEqual((self.token.scene_id, self.token.grid_x, self.token.grid_y, self.token.elevation, self.token.version),
                         (self.target.pk, 2, 2, 3, 3))
        self.assertEqual(self.token.conditions[0]["condition_id"], "kept")
        self.assertEqual((encounter.scene_id, encounter.round, encounter.version), (self.scene.pk, 3, 7))
        self.assertEqual(SceneAssignment.objects.get(membership=self.who).scene_id, self.target.pk)
        self.assertFalse(SceneAssignment.objects.filter(membership=other_member).exists())
        self.assertEqual(result["mapId"], str(self.target.pk))
        self.assertTrue(result["floorTransition"]["followedController"])
        self.assertEqual(departure.data["region"]["occupants"], [])
        self.assertEqual(arrival.data["region"]["occupants"], [str(self.token.pk)])
        self.assertIn(str(self.token.pk), arrival.data["region"]["arrivalGates"])

    def test_player_retry_works_after_navigation_and_rejects_changed_payload(self):
        self.stairs()
        payload, rid = self.movement(), uuid.uuid4()
        first = self.move(payload, request_id=rid)
        second = self.move(payload, request_id=rid)
        self.assertEqual(first["floorTransition"], second["floorTransition"])
        self.token.refresh_from_db()
        self.assertEqual(self.token.version, 3)
        with self.assertRaises(services.MapError):
            self.move({**payload, "gridX": 6}, request_id=rid)
        with self.assertRaises(services.MapError):
            tokens.command(self.campaign.pk, self.player.pk, "remove", payload, rid)
        self.assertEqual(Receipt.objects.filter(request_id=rid).count(), 1)

    def test_bidirectional_arrival_waits_for_exit_before_the_return_trip(self):
        departure, arrival = self.stairs()
        self.move(); self.token.refresh_from_db()
        inside = self.move(self.movement(scene=self.target, x=2.2, y=2.2))
        self.assertNotIn("floorTransition", inside)
        self.token.refresh_from_db()
        self.move(self.movement(scene=self.target, x=5, y=2)); self.token.refresh_from_db(); arrival.refresh_from_db()
        self.assertNotIn(str(self.token.pk), arrival.data["region"].get("arrivalGates", []))
        back = self.move(self.movement(scene=self.target, x=2, y=2))
        self.token.refresh_from_db(); departure.refresh_from_db()
        self.assertEqual((self.token.scene_id, self.token.elevation), (self.scene.pk, 0))
        self.assertEqual(back["floorTransition"]["destinationSceneId"], str(self.scene.pk))
        self.assertIn(str(self.token.pk), departure.data["region"]["arrivalGates"])

    def test_first_crossing_wins_and_the_untraveled_suffix_has_no_events(self):
        roof = Scene.objects.create(campaign=self.campaign, parent=self.scene, name="Roof", width=1000, height=1000,
                                    floor={"bottom": 6, "top": 9, "offsetX": 0, "offsetY": 0})
        farther, _ = self.stairs(destinationSceneId=str(roof.pk), expectedDestinationVersion=roof.version,
                                geometry={"shape": "rect", "x": 6 * self.cell, "y": self.cell, "width": self.cell, "height": self.cell})
        earlier, _ = self.stairs()
        self.wall(6)
        result = self.move()
        self.token.refresh_from_db(); farther.refresh_from_db(); earlier.refresh_from_db()
        self.assertEqual(self.token.scene_id, self.target.pk)
        self.assertEqual(farther.data["region"]["occupants"], [])
        self.assertTrue(result["stopped"])

    def test_walls_and_movement_gates_before_the_stairs_still_block(self):
        from .test_movement_gates import gate
        self.stairs()
        wall = self.wall(2)
        with self.assertRaises(services.MapError):
            self.move()
        wall.delete()
        gm = member(self.campaign.pk, self.gm.pk)
        row = SceneObject.objects.create(scene=self.scene, kind="zones", data=zones.clean({
            "geometry": {"shape": "rect", "x": 2 * self.cell, "y": self.cell, "width": self.cell / 2, "height": self.cell},
            "region": {"name": "Stop"}, "blueprint": gate(),
        }, gm, scene_id=self.scene.pk))
        result = self.move()
        self.token.refresh_from_db(); row.refresh_from_db()
        self.assertNotIn("floorTransition", result)
        self.assertEqual(self.token.scene_id, self.scene.pk)
        self.assertLess(self.token.grid_x, 1.5)

    def test_full_landing_rolls_back_position_navigation_occupancy_and_receipt(self):
        departure, arrival = self.stairs()
        for x in (2, 3):
            for y in (2, 3):
                Token.objects.create(scene=self.target, actor=self.actor, grid_x=x, grid_y=y)
        rid = uuid.uuid4()
        with self.assertRaises(services.MapError):
            self.move(request_id=rid)
        self.token.refresh_from_db(); departure.refresh_from_db(); arrival.refresh_from_db()
        self.assertEqual((self.token.scene_id, self.token.grid_x, self.token.version), (self.scene.pk, 1, 1))
        self.assertEqual(departure.data["region"]["occupants"], [])
        self.assertEqual(arrival.data["region"]["occupants"], [])
        self.assertFalse(SceneAssignment.objects.exists())
        self.assertFalse(Receipt.objects.filter(request_id=rid).exists())

    def test_receipt_failure_after_travel_rolls_back_both_maps_and_navigation(self):
        departure, arrival = self.stairs()
        with patch.object(Receipt.objects, "create", side_effect=DatabaseError("Synthetic receipt failure")):
            with self.assertRaises(DatabaseError):
                self.move()
        self.token.refresh_from_db(); departure.refresh_from_db(); arrival.refresh_from_db()
        self.assertEqual((self.token.scene_id, self.token.grid_x, self.token.version), (self.scene.pk, 1, 1))
        self.assertEqual(departure.data["region"]["occupants"], [])
        self.assertEqual(arrival.data["region"]["occupants"], [])
        self.assertNotIn("arrivalGates", arrival.data["region"])
        self.assertFalse(SceneAssignment.objects.exists())

    def test_preview_stops_at_the_entry_without_changing_occupancy_or_navigation(self):
        departure, arrival = self.stairs()
        self.wall(6)
        preview = tokens.preview(self.campaign.pk, self.player.pk, self.scene.pk, [self.movement()], {})
        self.assertAlmostEqual(preview[0]["gridX"], 2.5)
        self.token.refresh_from_db(); departure.refresh_from_db(); arrival.refresh_from_db()
        self.assertEqual((self.token.grid_x, self.token.version), (1, 1))
        self.assertEqual(departure.data["region"]["occupants"], [])
        self.assertEqual(arrival.data["region"]["occupants"], [])
        self.assertFalse(SceneAssignment.objects.exists())

    def test_entering_from_an_exact_region_edge_still_triggers(self):
        self.token.grid_x = 2.5; self.token.save()
        self.stairs()
        entered = self.move(self.movement(x=3))
        self.assertIn("floorTransition", entered)
        self.token.refresh_from_db()
        self.assertEqual(self.token.scene_id, self.target.pk)

    def test_native_entry_teleport_precedes_stairs_and_arrival_graph_cannot_chain_travel(self):
        from .test_blueprint_world import chain, node
        gm = member(self.campaign.pk, self.gm.pk)
        departure, arrival = self.stairs()
        for scene, source, expected in ((self.scene, departure, self.scene), (self.target, arrival, self.target)):
            destination = SceneObject.objects.create(scene=scene, kind="zones", data=zones.clean({
                "geometry": {"shape": "rect", "x": 8 * self.cell, "y": 8 * self.cell,
                             "width": self.cell, "height": self.cell}, "region": {"name": "Local portal"}}, gm, scene_id=scene.pk))
            source.data = zones.clean({"blueprint": chain(node("local", "teleport", destinationId=str(destination.pk)),
                event="presence:enter", kind="region")}, gm, source.data, scene_id=scene.pk)
            source.save()
            result = self.move()
            self.token.refresh_from_db()
            self.assertEqual(self.token.scene_id, expected.pk)
            if scene == self.scene:
                self.assertNotIn("floorTransition", result)
                self.assertEqual((self.token.grid_x, self.token.grid_y), (8, 8))
                self.token.grid_x = self.token.grid_y = 1; self.token.save()
                departure.refresh_from_db(); departure.data.pop("blueprint"); departure.save()
            else:
                self.assertEqual((self.token.grid_x, self.token.grid_y), (2, 2))
                self.assertIn("floorTransition", result)

    def test_private_denied_deleted_and_detached_destinations_fail_closed(self):
        _, arrival = self.stairs()
        for change in ("private", "denied", "detached", "disabled", "missing"):
            with self.subTest(change=change):
                self.target.visibility = "gm" if change == "private" else "players"
                self.target.floor = {} if change == "detached" else {"bottom": 3, "top": 6}
                self.target.save()
                grants = {"default": "none"} if change == "denied" else {}
                DocumentAccess.objects.update_or_create(campaign=self.campaign, kind="scenes", resource_id=str(self.target.pk), defaults={"grants": grants})
                arrival.data["enabled"] = change != "disabled"; arrival.save()
                if change == "missing":
                    arrival.delete()
                with self.assertRaises(services.MapError):
                    self.move()
                self.token.refresh_from_db()
                self.assertEqual((self.token.scene_id, self.token.grid_x, self.token.version), (self.scene.pk, 1, 1))
                self.assertFalse(SceneAssignment.objects.exists())

    def test_disabled_filtered_and_paused_sources_do_not_trigger(self):
        departure, _ = self.stairs()
        for mode in ("disabled", "filtered", "paused"):
            departure.data["enabled"] = mode != "disabled"
            departure.data["region"]["filters"] = {"tokenIds": [str(uuid.uuid4())]} if mode == "filtered" else {}
            departure.save()
            self.scene.settings["automationPaused"] = mode == "paused"; self.scene.save()
            result = self.move()
            self.assertNotIn("floorTransition", result)
            self.token.refresh_from_db(); self.assertEqual(self.token.scene_id, self.scene.pk)
            self.token.grid_x = self.token.grid_y = 1; self.token.save()

    def test_no_follow_and_gm_movement_keep_players_on_the_original_scene(self):
        self.stairs(followController=False)
        result = self.move()
        self.assertFalse(result["floorTransition"]["followedController"])
        self.assertEqual(result["mapId"], str(self.scene.pk))
        self.assertFalse(SceneAssignment.objects.exists())
        self.token.refresh_from_db(); self.token.scene = self.scene; self.token.grid_x = self.token.grid_y = 1; self.token.save()
        self.move(user=self.gm)
        self.assertFalse(SceneAssignment.objects.exists())

    def test_players_cannot_create_stairs_or_call_the_manual_gm_transfer(self):
        with self.assertRaises(services.MapError):
            self.stairs(user=self.player)
        with self.assertRaises(services.MapError):
            transfer(self.campaign.pk, self.player.pk, {"mapId": str(self.scene.pk),
                "tokens": [{"id": str(self.token.pk), "expectedVersion": self.token.version}],
                "destinationSceneId": str(self.target.pk), "gridX": 2, "gridY": 2,
                "formation": "preserve", "followUsers": [str(self.player.pk)]}, uuid.uuid4())
        self.stairs()
        self.token.locked = True; self.token.save()
        with self.assertRaises(services.MapError):
            self.move()
        self.token.locked = False; self.token.save()
        with self.assertRaises(services.MapError):
            self.move(self.movement(expectedVersion=99))

    def test_region_projection_hides_stair_links_and_native_edit_can_remove_them(self):
        departure, _ = self.stairs()
        source = services.scene(self.scene.pk, self.who)
        self.assertEqual(objects.layer_state(source, self.who)["zones"], [])
        gm = member(self.campaign.pk, self.gm.pk)
        private = objects.layer_state(services.scene(self.scene.pk, gm), gm)["zones"]
        self.assertIn("transition", private[0]["region"])
        result = services.command(self.campaign.pk, self.gm.pk, "objects", {"mapId": str(self.scene.pk),
            "area": "zones", "action": "update", "data": {"zone_id": str(departure.pk), "expected_version": departure.version,
            "patch": {"region": {"transition": None}}}}, uuid.uuid4())
        self.assertNotIn("transition", result["region"])
        self.assertNotIn("floorTransition", self.move())

    def test_missing_destination_does_not_prevent_disabling_the_source(self):
        departure, arrival = self.stairs()
        arrival.delete()
        result = services.command(self.campaign.pk, self.gm.pk, "objects", {"mapId": str(self.scene.pk),
            "area": "zones", "action": "update", "data": {"zone_id": str(departure.pk), "expected_version": departure.version,
            "patch": {"enabled": False, "region": {"name": "Closed stairs",
                "transition": deepcopy(departure.data["region"]["transition"])}}}}, uuid.uuid4())
        self.assertFalse(result["enabled"])
        self.assertEqual(result["region"]["name"], "Closed stairs")
        self.assertIn("transition", result["region"])
        self.assertNotIn("floorTransition", self.move())

    def test_existing_link_still_rejects_numeric_follow_controller(self):
        departure, _ = self.stairs()
        for value in (1, 1.0):
            with self.subTest(value=value), self.assertRaises(services.MapError):
                services.command(self.campaign.pk, self.gm.pk, "objects", {
                    "mapId": str(self.scene.pk), "area": "zones", "action": "update",
                    "data": {"zone_id": str(departure.pk), "expected_version": departure.version,
                             "patch": {"region": {"transition": {
                                 **departure.data["region"]["transition"], "followController": value}}}}}, uuid.uuid4())
        departure.refresh_from_db()
        self.assertIs(departure.data["region"]["transition"]["followController"], True)

    def test_configuration_rejects_other_campaigns_unrelated_maps_and_legacy_floors(self):
        _, arrival = self.stairs()
        gm = member(self.campaign.pk, self.gm.pk)
        for destination in (self.scene, Scene.objects.create(campaign=self.campaign, name="Unrelated", width=1000, height=1000),
                            Scene.objects.create(campaign=Campaign.objects.create(owner=self.gm, name="Foreign"), name="Foreign", width=1000, height=1000)):
            with self.assertRaises(services.MapError):
                zones.clean({"geometry": {"shape": "rect", "x": 0, "y": 0, "width": 70, "height": 70},
                    "region": {"name": "Bad stairs", "transition": {"destinationSceneId": str(destination.pk),
                    "destinationRegionId": str(arrival.pk)}}}, gm, scene_id=self.scene.pk)
        legacy = SceneLevel.objects.create(scene=self.scene, name="Legacy", bottom=6, top=9)
        levels.command(self.campaign.pk, self.gm.pk, "select", {"sceneId": str(self.scene.pk), "levelId": str(legacy.pk)}, uuid.uuid4())
        with self.assertRaises(services.MapError):
            self.stairs()

    def test_archive_clone_remaps_both_landings_and_arrival_gates(self):
        from gravewright.administration.archives import export_campaign, import_campaign
        departure, arrival = self.stairs()
        self.move()
        restored = import_campaign(export_campaign(self.campaign), self.gm, "Copied stairs")
        base = Scene.objects.get(campaign=restored, name=self.scene.name)
        upper = Scene.objects.get(campaign=restored, name=self.target.name)
        a, b = (SceneObject.objects.get(scene=scene, kind="zones") for scene in (base, upper))
        moved = Token.objects.get(scene=upper)
        self.assertEqual(a.data["region"]["transition"]["destinationSceneId"], str(upper.pk))
        self.assertEqual(a.data["region"]["transition"]["destinationRegionId"], str(b.pk))
        self.assertEqual(b.data["region"]["transition"]["destinationRegionId"], str(a.pk))
        self.assertEqual(b.data["region"]["arrivalGates"], [str(moved.pk)])
        self.assertNotEqual(moved.pk, self.token.pk)

    def test_archive_validation_rejects_malformed_links_but_allows_missing_destinations(self):
        from gravewright.accounts.services import AuthError
        from gravewright.administration.archives import export_campaign, read_archive
        self.stairs()
        raw = export_campaign(self.campaign)
        with ZipFile(BytesIO(raw)) as archive:
            original = {name: archive.read(name) for name in archive.namelist()}

        def edited(update):
            blobs = dict(original)
            manifest, payload = json.loads(blobs["manifest.json"]), json.loads(blobs["campaign.json"])
            record = next(row for row in payload["records"] if row["model"] == "gravewright_maps.sceneobject")
            update(record["fields"]["data"]["region"])
            blobs["campaign.json"] = json.dumps(payload).encode()
            manifest["files"]["campaign.json"] = {"bytes": len(blobs["campaign.json"]),
                "sha256": hashlib.sha256(blobs["campaign.json"]).hexdigest()}
            blobs["manifest.json"] = json.dumps(manifest).encode()
            output = BytesIO()
            with ZipFile(output, "w", ZIP_DEFLATED) as archive:
                for name, content in blobs.items():
                    archive.writestr(name, content)
            return output.getvalue()

        for changes in ({"destinationSceneId": "bad"}, {"destinationRegionId": 4},
                        {"followController": 1}, {"grantAccess": True}):
            with self.subTest(changes=changes), self.assertRaises(AuthError):
                read_archive(edited(lambda region: region["transition"].update(changes)))
        with self.assertRaises(AuthError):
            read_archive(edited(lambda region: region.update(arrivalGates=["bad"])))
        read_archive(edited(lambda region: region["transition"].update(destinationSceneId=str(uuid.uuid4()),
                                                                     destinationRegionId=str(uuid.uuid4()))))


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   ALLOWED_HOSTS=["testserver"], GRAVEWRIGHT_MAP_TILER="pillow", DYNAMIC_LIGHTING_ENABLED=True)
class BuilderStairsTests(TestCase):
    from .test_builder_sync import BuilderSyncTests as _fixtures
    setUp = _fixtures.setUp
    asset, post, save, generate, files = (_fixtures.asset, _fixtures.post, _fixtures.save, _fixtures.generate, _fixtures.files)
    generated, command, sync, update_scene = _fixtures.generated, _fixtures.command, _fixtures.sync, _fixtures.update_scene

    def test_updating_generated_map_preserves_native_stair_binding_and_identity(self):
        from gravewright.maps.models import MapBuilderProject
        self.doc["regions"] = [{"id": str(uuid.uuid4()), "layerId": self.doc["layers"][0]["id"],
            "name": "Builder stairs", "x": 1, "y": 1, "width": 2, "height": 2, "enabled": True}]
        scene = self.generated()
        target = Scene.objects.create(campaign=self.campaign, parent=scene, name="Upstairs", width=1000, height=1000,
                                      floor={"bottom": 3, "top": 6})
        arrival = SceneObject.objects.create(scene=target, kind="zones", data=zones.clean({
            "geometry": {"shape": "rect", "x": 70, "y": 70, "width": 70, "height": 70},
            "region": {"name": "Arrival"}}, self.membership, scene_id=target.pk))
        source = scene.elements.get(kind="zones")
        binding = {"destinationSceneId": str(target.pk), "destinationRegionId": str(arrival.pk), "followController": True}
        self.command(scene, "zones", "update", {"id": str(source.pk), "expected_version": source.version,
                                               "patch": {"region": {"transition": binding}}})
        synced = self.sync()
        self.assertEqual(synced.status_code, 200, synced.content)
        project = MapBuilderProject.objects.get(pk=self.project_id)
        self.doc = deepcopy(project.document)
        self.doc["name"] = "Updated building"
        saved = self.save(expected_version=project.version)
        self.assertEqual(saved.status_code, 200, saved.content)
        self.update_scene(saved.json()["project"], scene)
        source.refresh_from_db()
        self.assertEqual(source.data["region"]["transition"], binding)
