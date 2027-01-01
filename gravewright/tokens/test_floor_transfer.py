"""Travel between ordinary scene maps explicitly linked as one building."""
import uuid
from copy import deepcopy

from django.test import TestCase

from gravewright.combat import effects, services as combat
from gravewright.combat.models import Encounter
from gravewright.journals.services import member
from gravewright.maps.models import Receipt, Scene, SceneAssignment
from gravewright.maps.scene_floor_geometry import grid_point
from gravewright.maps.services import MapError
from .test_visibility import SightScene
from .transfer import transfer


class FloorTransferTests(SightScene, TestCase):
    def setUp(self):
        super().setUp()
        self.scene.settings = {**self.scene.settings, "gridSize": 100, "gridOffsetX": 20,
                               "gridOffsetY": 10, "imageScale": 1, "measureValue": 5, "measureUnit": "ft"}
        self.scene.save()
        self.target = Scene.objects.create(campaign=self.campaign, name="Upper floor", parent=self.scene,
            floor={"bottom": 3, "top": 6, "offsetX": 100, "offsetY": -100}, width=3000, height=3000,
            settings={**self.scene.settings, "gridSize": 50, "gridOffsetX": 5, "gridOffsetY": 10, "measureValue": 2})

    def payload(self, selected=None, **changes):
        return {"mapId": str(self.scene.pk),
                "tokens": [{"id": str(row.pk), "expectedVersion": row.version} for row in selected or [self.token]],
                "destinationSceneId": str(self.target.pk), "gridX": 3, "gridY": 4,
                "formation": "preserve", "followUsers": [str(self.player.pk)], **changes}

    def tracker(self, tokens=None, **changes):
        return Encounter.objects.create(scene=self.scene, active=True, round=3, turn=0, version=7,
            combatants=[{"tokenId": str(row.pk), "initiative": 17 - i * 5}
                        for i, row in enumerate(tokens or [self.token])], history=[{"round": 2, "turn": 0}], **changes)

    def test_grid_frame_accounts_for_scale_offsets_and_round_trips(self):
        x, y = grid_point(self.scene, self.target, 2, 3)
        self.assertAlmostEqual(x, 2.9)
        self.assertAlmostEqual(y, 10.05)
        back = grid_point(self.target, self.scene, x, y)
        self.assertAlmostEqual(back[0], 2)
        self.assertAlmostEqual(back[1], 3)
        self.scene.settings['imageScale'] = 3
        self.scene.save()
        scaled = grid_point(self.scene, self.target, 2, 3)
        self.assertAlmostEqual(scaled[0], x)
        self.assertAlmostEqual(scaled[1], y)
        roof = Scene.objects.create(campaign=self.campaign, name="Roof", parent=self.scene,
            floor={"bottom": 6, "top": 9, "offsetX": 200, "offsetY": 50}, width=3000, height=3000,
            settings={**self.target.settings, "measureValue": 4, "imageScale": 2})
        across = grid_point(self.target, roof, x, y)
        self.assertAlmostEqual(across[0], .15)
        self.assertAlmostEqual(across[1], 3.05)

    def test_formation_uses_physical_distances_and_destination_elevation(self):
        other = self.enemy(3, 2)
        payload, request = self.payload([self.token, other]), uuid.uuid4()
        result = transfer(self.campaign.pk, self.gm.pk, payload, request)
        self.token.refresh_from_db(); other.refresh_from_db()
        self.assertEqual((self.token.grid_x, self.token.grid_y, self.token.elevation), (3, 4, 3))
        self.assertEqual((other.grid_x, other.grid_y, other.elevation), (8, 6.5, 3))
        self.assertEqual((self.token.scene_id, other.scene_id), (self.target.pk, self.target.pk))
        self.assertEqual(SceneAssignment.objects.get(membership=self.who).scene_id, self.target.pk)
        self.assertEqual(transfer(self.campaign.pk, self.gm.pk, payload, request), result)
        self.token.refresh_from_db()
        self.assertEqual(self.token.version, 2)

    def test_units_are_not_guessed_and_failure_preserves_navigation(self):
        self.target.settings["measureUnit"] = "m"; self.target.save()
        with self.assertRaisesMessage(MapError, "The floors use different measurement units."):
            transfer(self.campaign.pk, self.gm.pk, self.payload(), uuid.uuid4())
        with self.assertRaisesMessage(MapError, "The floors use different measurement units."):
            grid_point(self.scene, self.target, 2, 3)
        self.token.refresh_from_db()
        self.assertEqual((self.token.scene_id, self.token.version), (self.scene.pk, 1))
        self.assertFalse(SceneAssignment.objects.exists())
        self.assertFalse(Receipt.objects.exists())

    def test_shared_tracker_keeps_identity_roster_turn_and_forward_clocks(self):
        other = self.enemy(3)
        row = self.tracker([self.token, other])
        before = deepcopy((row.combatants, row.history, row.round, row.turn, row.version))
        self.token.conditions = [{"condition_id": "fixture", "label": "Fixture", "visible_to": "everyone",
                                  "duration": {"type": "turns", "value": 1, "remaining": 1, "expires": "end"}}]
        self.token.save()
        transfer(self.campaign.pk, self.gm.pk, self.payload(), uuid.uuid4())
        row.refresh_from_db()
        self.assertEqual((row.combatants, row.history, row.round, row.turn, row.version), before)
        gm = member(self.campaign.pk, self.gm.pk)
        base, upper = (combat.state(gm, str(scene.pk)) for scene in (self.scene, self.target))
        self.assertEqual(base["encounterId"], upper["encounterId"])
        self.assertEqual({item["id"] for item in upper["combatants"]}, {str(self.token.pk), str(other.pk)})
        player = combat.state(member(self.campaign.pk, self.player.pk), str(self.target.pk))
        self.assertEqual([item["id"] for item in player["combatants"]], [str(self.token.pk)])
        self.assertTrue(player["combatants"][0]["is_current"])
        _, participants = effects._instances(row)
        self.assertEqual(set(participants), {str(self.token.pk), str(other.pk)})
        combat.public_command(self.campaign.pk, self.player.pk, "next", {"sceneId": str(self.target.pk), "version": 7}, uuid.uuid4())
        self.token.refresh_from_db(); row.refresh_from_db()
        self.assertEqual(self.token.conditions, [])
        self.assertEqual((row.scene_id, row.turn, row.round, row.version), (self.scene.pk, 1, 3, 8))
        self.assertEqual(Encounter.objects.count(), 1)
        with self.assertRaises(MapError):
            combat.public_command(self.campaign.pk, self.player.pk, "next",
                                  {"sceneId": str(self.target.pk), "version": 8}, uuid.uuid4())

    def test_initiative_from_a_floor_keeps_other_floor_rolls_private(self):
        from gravewright.combat.initiative_batch import execute
        from gravewright.chat.models import Message
        other = self.enemy(3)
        self.tracker([self.token, other])
        transfer(self.campaign.pk, self.gm.pk, self.payload(), uuid.uuid4())
        self.token.refresh_from_db(); other.refresh_from_db()
        entries = [{"tokenId": str(token.pk), "expression": "1d1", "visibility": "public",
                    "source": {"actorVersion": token.actor.version, "tokenVersion": token.version,
                               "sheetVersion": token.actor.sheet_version if token.linked else token.sheet_version}}
                   for token in (self.token, other)]
        outcome = execute(self.campaign.pk, self.gm.pk,
                          {"sceneId": str(self.target.pk), "version": 7, "entries": entries}, uuid.uuid4())
        results = {row["tokenId"]: row for row in outcome["batch"]["results"]}
        self.assertEqual(Message.objects.get(pk=results[str(self.token.pk)]["messageId"]).visibility, "public")
        self.assertEqual(Message.objects.get(pk=results[str(other.pk)]["messageId"]).visibility, "gm")
        self.assertEqual({row["id"] for row in outcome["combatants"]}, {str(self.token.pk), str(other.pk)})

    def test_conflicting_trackers_stay_editable_but_cannot_merge_on_transfer(self):
        original = self.tracker()
        resident = self.enemy(5); resident.scene = self.target; resident.save()
        conflict = Encounter.objects.create(scene=self.target, active=True, round=2,
            combatants=[{"tokenId": str(resident.pk), "initiative": 12}])
        with self.assertRaisesMessage(MapError, "This building has more than one encounter."):
            transfer(self.campaign.pk, self.gm.pk, self.payload(), uuid.uuid4())
        self.token.refresh_from_db(); original.refresh_from_db(); conflict.refresh_from_db()
        self.assertEqual(self.token.scene_id, self.scene.pk)
        self.assertFalse(SceneAssignment.objects.exists())
        self.assertFalse(Receipt.objects.exists())
        gm = member(self.campaign.pk, self.gm.pk)
        self.assertEqual(combat.state(gm, str(self.target.pk))["combatants"][0]["id"], str(resident.pk))
        combat.public_command(self.campaign.pk, self.gm.pk, "stop",
                              {"sceneId": str(self.target.pk), "version": conflict.version}, uuid.uuid4())
        transfer(self.campaign.pk, self.gm.pk, self.payload(), uuid.uuid4())
        self.token.refresh_from_db(); original.refresh_from_db()
        self.assertEqual(self.token.scene_id, self.target.pk)
        self.assertEqual((original.round, original.turn, original.version), (3, 0, 7))

    def test_ordinary_nested_maps_do_not_share_combat(self):
        self.target.floor = {}; self.target.save()
        self.tracker()
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.gm.pk, self.payload(), uuid.uuid4())
        gm = member(self.campaign.pk, self.gm.pk)
        self.assertEqual(combat.state(gm, str(self.target.pk))["combatants"], [])

    def test_participant_cannot_leave_its_shared_encounter_for_an_unrelated_scene(self):
        row = self.tracker()
        transfer(self.campaign.pk, self.gm.pk, self.payload(), uuid.uuid4())
        self.token.refresh_from_db()
        elsewhere = Scene.objects.create(campaign=self.campaign, name="Elsewhere", width=2000, height=2000,
                                          settings=deepcopy(self.target.settings))
        with self.assertRaises(MapError):
            transfer(self.campaign.pk, self.gm.pk,
                     self.payload(mapId=str(self.target.pk), destinationSceneId=str(elsewhere.pk)), uuid.uuid4())
        self.token.refresh_from_db(); row.refresh_from_db()
        self.assertEqual((self.token.scene_id, row.turn, row.version), (self.target.pk, 0, 7))

    def test_relationship_changes_cannot_strand_shared_combatants(self):
        from gravewright.combat.scene_context import validate_attach, validate_detach
        row = self.tracker()
        transfer(self.campaign.pk, self.gm.pk, self.payload(), uuid.uuid4())
        for scene in (self.scene, self.target):
            with self.subTest(scene=scene.pk), self.assertRaisesMessage(MapError, "Remove this map's combatants"):
                validate_detach(scene)
        other = Scene.objects.create(campaign=self.campaign, name="Independent", width=2000, height=2000)
        separate = Encounter.objects.create(scene=other, active=True, combatants=[{"actorId": str(self.token.actor_id)}])
        with self.assertRaisesMessage(MapError, "This building has more than one encounter."):
            validate_attach(other, self.scene)
        separate.combatants = []; separate.active = False; separate.save()
        validate_attach(other, self.scene)
        row.combatants = []; row.active = False; row.history = []; row.save()
        validate_detach(self.target)
        validate_detach(self.scene)

    def test_return_to_base_resets_elevation_without_losing_physical_formation(self):
        other = self.enemy(3)
        transfer(self.campaign.pk, self.gm.pk, self.payload([self.token, other]), uuid.uuid4())
        self.token.refresh_from_db(); other.refresh_from_db()
        transfer(self.campaign.pk, self.gm.pk,
                 self.payload([self.token, other], mapId=str(self.target.pk), destinationSceneId=str(self.scene.pk), gridX=1, gridY=1), uuid.uuid4())
        self.token.refresh_from_db(); other.refresh_from_db()
        self.assertEqual((self.token.grid_x, other.grid_x, self.token.elevation, other.elevation), (1, 3, 0, 0))
