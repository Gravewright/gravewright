"""Transfers preserve identity, reject incompatible destinations and replay once."""
import uuid
from copy import deepcopy

from django.test import TestCase

from gravewright.combat.models import Encounter
from gravewright.maps.models import Scene, SceneAssignment
from gravewright.maps.services import MapError
from gravewright.modules.frontend import invoke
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
