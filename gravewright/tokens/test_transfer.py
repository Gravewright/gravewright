"""Transfers preserve identity, reject incompatible destinations and replay once."""
import uuid
from copy import deepcopy
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from gravewright.accounts.models import User
from gravewright.campaigns.models import Membership
from gravewright.combat.models import Encounter
from gravewright.journals.services import JournalError
from gravewright.maps import levels
from gravewright.maps.models import Receipt, Scene, SceneAssignment, SceneLevel, SceneLevelSelection, SceneObject
from gravewright.maps.services import MapError
from gravewright.modules.frontend import invoke
from gravewright.modules.models import CommittedEvent
from gravewright.modules.packages import ModuleFailure
from .test_visibility import SightScene
from .transfer import transfer


class TransferTests(SightScene, TestCase):
    def setUp(self):
        super().setUp()
        self.target = Scene.objects.create(campaign=self.campaign, name="Destination", width=2048, height=2048,
                                          settings=deepcopy(self.scene.settings))

    def payload(self, **extra):
        return {"mapId": str(self.scene.pk), "tokens": [{"id": str(self.token.pk), "expectedVersion": self.token.version}],
                "destinationSceneId": str(self.target.pk), "gridX": 2, "gridY": 2,
                "formation": "preserve", "followUsers": [str(self.player.pk)], **extra}

    def floor(self, scene=None, **fields):
        return SceneLevel.objects.create(scene=scene or self.scene, name="Upper", bottom=3, top=6,
                                         **{"visibility": "players", **fields})

    def select(self, floor, scene=None, user=None):
        return levels.command(self.campaign.pk, (user or self.gm).pk, "select", {
            "sceneId": str((scene or self.scene).pk), "levelId": str(floor.pk) if floor else None,
        }, uuid.uuid4())

    def travel(self, floor, **extra):
        return self.payload(destinationSceneId=str(self.scene.pk),
                            destinationLevelId=str(floor.pk) if floor else None, **extra)

    def test_identity_snapshot_conditions_and_private_destination_survive_retry(self):
        self.token.linked = False
        self.token.snapshot = {"custom": {"value": 23}}
        self.token.conditions = [{"condition_id": "fixture", "label": "Fixture", "visible_to": "everyone"}]
        self.token.save()
        before = deepcopy(self.token.snapshot), deepcopy(self.token.conditions), self.token.actor_id
        payload, rid = self.payload(), uuid.uuid4()
        result = invoke(self.campaign.pk, self.gm.pk, "tokens", "transfer", payload, rid, scene_id=self.scene.pk)
        self.token.refresh_from_db()
        self.assertEqual((self.token.snapshot, self.token.conditions, self.token.actor_id), before)
        self.assertEqual((self.token.scene_id, self.token.grid_x, self.token.grid_y), (self.target.pk, 2, 2))
        self.assertEqual(SceneAssignment.objects.get(membership=self.who).scene_id, self.target.pk)
        self.assertEqual(result, invoke(self.campaign.pk, self.gm.pk, "tokens", "transfer", payload, rid, scene_id=self.scene.pk))
        self.token.refresh_from_db()
        self.assertEqual(self.token.version, 2)
        with self.assertRaises(ModuleFailure):
            invoke(self.campaign.pk, self.gm.pk, "tokens", "transfer", {**payload, "gridX": 3}, rid, scene_id=self.scene.pk)

    def test_collision_or_stale_revision_rolls_back_every_token_and_navigation(self):
        other = self.enemy(3)
        occupant = self.enemy(4)
        occupant.scene = self.target; occupant.grid_x = 4; occupant.grid_y = 2; occupant.save()
        payload = self.payload(tokens=[{"id": str(token.pk), "expectedVersion": token.version} for token in (self.token, other)])
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.gm.pk, payload, uuid.uuid4())
        self.token.refresh_from_db(); other.refresh_from_db()
        self.assertEqual((self.token.scene_id, other.scene_id), (self.scene.pk, self.scene.pk))
        self.assertFalse(SceneAssignment.objects.exists())
        occupant.delete()
        payload["tokens"][1]["expectedVersion"] = 0
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.gm.pk, payload, uuid.uuid4())
        self.token.refresh_from_db()
        self.assertEqual(self.token.scene_id, self.scene.pk)

    def test_player_cannot_request_privileged_transfer_and_encounter_is_preserved(self):
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.player.pk, self.payload(), uuid.uuid4())
        encounter = Encounter.objects.create(scene=self.scene, active=True,
            combatants=[{"tokenId": str(self.token.pk), "initiative": 17}])
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.gm.pk, self.payload(), uuid.uuid4())
        encounter.refresh_from_db()
        self.assertEqual(encounter.combatants[0]["initiative"], 17)
        self.token.refresh_from_db()
        self.assertEqual(self.token.scene_id, self.scene.pk)

    def test_secret_destination_refuses_followers_and_context_cannot_be_retargeted(self):
        self.target.visibility = "gm"; self.target.save()
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.gm.pk, self.payload(), uuid.uuid4())
        with self.assertRaises(ModuleFailure):
            invoke(self.campaign.pk, self.gm.pk, "tokens", "transfer", self.payload(), uuid.uuid4(), scene_id=self.target.pk)
        self.assertFalse(SceneAssignment.objects.exists())

    def test_same_scene_floor_travel_preserves_combat_formation_and_only_selected_followers(self):
        floor = self.floor()
        other = self.enemy(3)
        observer = User.objects.create_user("stay@example.test", "password-12345")
        observer_membership = Membership.objects.create(campaign=self.campaign, user=observer, role="player")
        untouched = SceneLevelSelection.objects.create(scene=self.scene, membership=observer_membership)
        encounter = Encounter.objects.create(scene=self.scene, active=True, round=4, turn=1, version=7,
            combatants=[{"tokenId": str(self.token.pk), "initiative": 17},
                        {"tokenId": str(other.pk), "initiative": 12}], history=[{"round": 3}])
        combat_before = (encounter.combatants, encounter.history, encounter.round, encounter.turn, encounter.version)
        payload = self.travel(floor, tokens=[{"id": str(token.pk), "expectedVersion": token.version}
                                             for token in (self.token, other)])
        result = invoke(self.campaign.pk, self.gm.pk, "tokens", "transfer", payload, uuid.uuid4(), scene_id=self.scene.pk)
        self.token.refresh_from_db(); other.refresh_from_db(); encounter.refresh_from_db(); untouched.refresh_from_db()
        self.assertEqual((self.token.scene_id, self.token.level_id, self.token.elevation), (self.scene.pk, floor.pk, 3))
        self.assertEqual((self.token.grid_x, self.token.grid_y, other.grid_x, other.grid_y), (2, 2, 4, 2))
        self.assertEqual((encounter.combatants, encounter.history, encounter.round, encounter.turn, encounter.version), combat_before)
        self.assertEqual(result["sourceSceneId"], result["destinationSceneId"])
        self.assertIsNone(result["sourceLevelId"])
        self.assertEqual(result["destinationLevelId"], str(floor.pk))
        self.assertEqual(levels.state(self.campaign.pk, self.player.pk, self.scene.pk)["selected"], str(floor.pk))
        self.assertIsNone(levels.state(self.campaign.pk, self.gm.pk, self.scene.pk)["selected"])
        self.assertEqual((untouched.level_id, untouched.version), (None, 1))
        self.assertFalse(SceneAssignment.objects.filter(membership=observer_membership).exists())

    def test_floor_departure_arrival_and_retry_after_switching_view_run_once(self):
        floor = self.floor()
        self.campaign.module_events_until = timezone.now() + timedelta(hours=1)
        self.campaign.save(update_fields=["module_events_until"])
        region_data = {"geometry": {"shape": "rect", "x": 0, "y": 0, "width": 1000, "height": 1000},
                       "vertical": {"bottom": None, "top": None}, "enabled": True,
                       "region": {"name": "Presence", "state": "empty", "occupants": []}}
        departure_data = deepcopy(region_data)
        departure_data["region"].update(state="occupied", occupants=[str(self.token.pk)])
        departure = SceneObject.objects.create(scene=self.scene, kind="zones", data=departure_data)
        arrival = SceneObject.objects.create(scene=self.scene, level=floor, kind="zones", data=region_data)
        payload, rid = self.travel(floor), uuid.uuid4()
        first = transfer(self.campaign.pk, self.gm.pk, payload, rid)
        departure.refresh_from_db(); arrival.refresh_from_db()
        self.assertEqual(departure.data["region"]["occupants"], [])
        self.assertEqual(arrival.data["region"]["occupants"], [str(self.token.pk)])
        versions = departure.version, arrival.version
        self.assertEqual(list(CommittedEvent.objects.filter(operation_id=rid).order_by("id").values_list("type", flat=True)),
                         ["tokens.removed", "tokens.created"])
        self.select(floor)
        self.assertEqual(transfer(self.campaign.pk, self.gm.pk, payload, rid), first)
        departure.refresh_from_db(); arrival.refresh_from_db(); self.token.refresh_from_db()
        self.assertEqual((departure.version, arrival.version), versions)
        self.assertEqual(self.token.version, 2)
        self.assertEqual(CommittedEvent.objects.filter(operation_id=rid).count(), 2)
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.gm.pk, {**payload, "destinationLevelId": None}, rid)

    def test_explicit_base_resets_elevation_and_followers_floor(self):
        floor = self.floor()
        self.token.level = floor; self.token.elevation = 4.5; self.token.save()
        self.select(floor)
        self.select(floor, user=self.player)
        result = transfer(self.campaign.pk, self.gm.pk, self.travel(None), uuid.uuid4())
        self.token.refresh_from_db()
        self.assertEqual((self.token.scene_id, self.token.level_id, self.token.elevation), (self.scene.pk, None, 0))
        self.assertEqual(result["sourceLevelId"], str(floor.pk))
        self.assertIsNone(result["destinationLevelId"])
        self.assertIsNone(levels.state(self.campaign.pk, self.player.pk, self.scene.pk)["selected"])

    def test_cross_scene_omitted_destination_preserves_selected_floor_and_moves_followers(self):
        floor = self.floor(self.target)
        self.select(floor, scene=self.target)
        result = transfer(self.campaign.pk, self.gm.pk, self.payload(), uuid.uuid4())
        self.token.refresh_from_db()
        self.assertEqual((self.token.scene_id, self.token.level_id, self.token.elevation), (self.target.pk, floor.pk, 3))
        self.assertEqual(result["destinationLevelId"], str(floor.pk))
        self.assertEqual(levels.state(self.campaign.pk, self.player.pk, self.target.pk)["selected"], str(floor.pk))

    def test_explicit_cross_scene_base_ignores_gm_target_selection(self):
        floor = self.floor(self.target)
        self.select(floor, scene=self.target)
        self.token.elevation = 8; self.token.save()
        transfer(self.campaign.pk, self.gm.pk, self.payload(destinationLevelId=None), uuid.uuid4())
        self.token.refresh_from_db()
        self.assertEqual((self.token.scene_id, self.token.level_id, self.token.elevation), (self.target.pk, None, 0))
        self.assertEqual(levels.state(self.campaign.pk, self.gm.pk, self.target.pk)["selected"], str(floor.pk))
        self.assertIsNone(levels.state(self.campaign.pk, self.player.pk, self.target.pk)["selected"])

    def test_private_floor_and_unrelated_floor_reject_followers_without_changes(self):
        floor = self.floor(visibility="gm")
        unrelated = self.floor(self.target)
        for level_id in (str(floor.pk), str(unrelated.pk), str(uuid.uuid4()), "invalid", True):
            with self.subTest(level=level_id), self.assertRaises((MapError, JournalError)):
                transfer(self.campaign.pk, self.gm.pk, self.travel(floor) | {"destinationLevelId": level_id}, uuid.uuid4())
        self.token.refresh_from_db()
        self.assertEqual((self.token.level_id, self.token.version), (None, 1))
        self.assertFalse(SceneAssignment.objects.exists())
        self.assertFalse(SceneLevelSelection.objects.exists())
        transfer(self.campaign.pk, self.gm.pk, self.travel(floor, followUsers=[]), uuid.uuid4())
        self.token.refresh_from_db()
        self.assertEqual(self.token.level_id, floor.pk)

    def test_same_floor_is_not_a_transfer(self):
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.gm.pk, self.travel(None), uuid.uuid4())
        floor = self.floor()
        self.token.level = floor; self.token.save()
        self.select(floor)
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.gm.pk, self.travel(floor), uuid.uuid4())
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.gm.pk, self.payload(destinationSceneId=str(self.scene.pk)), uuid.uuid4())

    def test_floor_collision_rolls_back_tokens_follower_selection_and_receipt(self):
        floor = self.floor()
        selected = SceneLevelSelection.objects.create(scene=self.scene, membership=self.who)
        occupant = self.enemy(2, 2, level=floor)
        for extra in ({}, {"gridX": 10000}, {"tokens": [{"id": str(self.token.pk), "expectedVersion": 0}]}):
            with self.subTest(extra=extra), self.assertRaises(MapError):
                transfer(self.campaign.pk, self.gm.pk, self.travel(floor, **extra), uuid.uuid4())
        self.token.refresh_from_db(); selected.refresh_from_db()
        self.assertEqual((self.token.level_id, self.token.version, self.token.grid_x), (None, 1, 1))
        self.assertEqual((selected.level_id, selected.version), (None, 1))
        self.assertFalse(SceneAssignment.objects.exists())
        self.assertFalse(Receipt.objects.exists())
        occupant.delete()
        self.token.locked = True; self.token.save()
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.gm.pk, self.travel(floor), uuid.uuid4())

    def test_walls_block_only_the_destination_floor(self):
        floor = self.floor()
        wall = self.wall(2.5)
        wall.level = floor; wall.save()
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.gm.pk, self.travel(floor), uuid.uuid4())
        wall.level = None; wall.save()
        transfer(self.campaign.pk, self.gm.pk, self.travel(floor), uuid.uuid4())
        self.token.refresh_from_db()
        self.assertEqual(self.token.level_id, floor.pk)
