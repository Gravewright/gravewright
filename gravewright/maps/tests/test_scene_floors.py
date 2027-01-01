"""A floor is an independently persisted map with an explicit building placement."""

from copy import deepcopy
from pathlib import Path
import tempfile
import uuid

from django.test import TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.actors.models import Actor
from gravewright.campaigns.models import Campaign, Membership
from gravewright.modules.frontend import invoke
from gravewright.tokens.models import Token

from gravewright.maps import builder_services, layers, scene_floors, services
from gravewright.maps.models import Broadcast, MapBuilderProject, Receipt, Scene, SceneObject, SceneState, Tile


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"], GRAVEWRIGHT_MAP_TILER="pillow")
class SceneFloorTests(TestCase):
    def setUp(self):
        self.gm = User.objects.create_user("floor-gm@example.test", "test-password", name="GM", role="owner")
        self.player = User.objects.create_user("floor-player@example.test", "test-password", name="Player")
        self.campaign = Campaign.objects.create(owner=self.gm, name="Building")
        self.who = Membership.objects.create(campaign=self.campaign, user=self.gm, role="gm")
        Membership.objects.create(campaign=self.campaign, user=self.player, role="player")
        self.base = self.scene("Base")
        self.upper = self.scene("Upper", width=300, height=700)

    def scene(self, name, **values):
        return Scene.objects.create(campaign=self.campaign, name=name,
                                    **{"width": 1000, "height": 1000, "settings": dict(services.DEFAULTS), **values})

    def payload(self, scene=None, parent=None, floor=None):
        scene, parent = scene or self.upper, parent or self.base
        scene.refresh_from_db(); parent.refresh_from_db()
        return {"mapId": str(scene.pk), "parentId": str(parent.pk), "expectedVersion": scene.version,
                "expectedParentVersion": parent.version,
                "floor": {"bottom": 3, "top": 6, "offsetX": 140, "offsetY": -35} if floor is None else floor}

    def command(self, payload=None, *, user=None, action="floor", request_id=None):
        return services.command(self.campaign.pk, (user or self.gm).pk, action,
                                self.payload() if payload is None else payload, request_id or uuid.uuid4())

    def test_linking_preserves_every_scene_content_and_grid(self):
        self.upper.settings.update(gridSize=37, measureUnit="m", measureValue=2)
        self.upper.save()
        actor = Actor.objects.create(campaign=self.campaign, name="Traveler")
        token = Token.objects.create(scene=self.upper, actor=actor, elevation=9, grid_x=2, grid_y=4)
        wall = SceneObject.objects.create(scene=self.upper, kind="walls", data={"x1": 10, "y1": 20})
        environment = SceneState.objects.create(scene=self.upper, lighting={"darkness": .8}, fog={"opaque": True})
        tile = Tile.objects.create(scene=self.upper, lod=0, x=0, y=0, file="maps/existing.webp")
        content = deepcopy(self.upper.settings), self.upper.block_id, token.version, wall.version, environment.version, tile.file.name
        result = self.command()
        self.upper.refresh_from_db(); self.base.refresh_from_db(); token.refresh_from_db(); wall.refresh_from_db(); environment.refresh_from_db()
        self.assertEqual((self.upper.parent_id, self.upper.version, self.base.version), (self.base.pk, 2, 2))
        self.assertEqual((self.upper.width, self.upper.height), (300, 700))
        self.assertEqual((self.upper.settings, self.upper.block_id, token.version, wall.version, environment.version,
                          Tile.objects.get(pk=tile.pk).file.name), content)
        self.assertEqual((token.scene_id, token.elevation, token.grid_x, wall.scene_id), (self.upper.pk, 9, 2, self.upper.pk))
        self.assertEqual(result["map"]["floor"], self.upper.floor)

    def test_revision_and_receipt_replay_cover_both_scene_and_base(self):
        payload, rid = self.payload(), uuid.uuid4()
        first = self.command(payload, request_id=rid)
        self.assertEqual(self.command(payload, request_id=rid), first)
        self.upper.refresh_from_db(); self.base.refresh_from_db()
        self.assertEqual((self.upper.version, self.base.version), (2, 2))
        for stale in (payload, {**payload, "expectedVersion": 2}, {**payload, "expectedParentVersion": 2}):
            with self.assertRaises(services.MapError):
                self.command(stale)
        with self.assertRaises(services.MapError):
            self.command({**payload, "floor": {"bottom": 9, "top": 12}}, request_id=rid)
        with self.assertRaises(services.MapError):
            self.command({"mapId": str(self.upper.pk)}, action="delete", request_id=rid)
        self.assertEqual(Receipt.objects.filter(request_id=rid).count(), 1)

    def test_existing_submap_can_become_and_stop_being_a_floor(self):
        layers.place(self.upper, self.base)
        self.command()
        payload = self.payload(); payload["floor"] = None
        self.command(payload)
        self.upper.refresh_from_db()
        self.assertEqual((self.upper.parent_id, self.upper.floor), (self.base.pk, {}))
        self.assertEqual(scene_floors.building_id(self.upper), self.upper.pk)

    def test_family_excludes_ordinary_submaps_and_other_campaigns(self):
        self.command()
        cellar = self.scene("Cellar", parent=self.base, floor={"bottom": -3, "top": 0})
        plain = self.scene("Other region", parent=self.base)
        foreign_campaign = Campaign.objects.create(owner=self.gm, name="Elsewhere")
        Scene.objects.create(campaign=foreign_campaign, parent=self.base, floor={"bottom": 8, "top": 10},
                             name="Invalid foreign relation", width=50, height=50)
        self.upper.refresh_from_db()
        self.assertEqual(set(scene_floors.siblings(self.upper).values_list("pk", flat=True)), {self.base.pk, self.upper.pk, cellar.pk})
        self.assertEqual(set(scene_floors.siblings(plain).values_list("pk", flat=True)), {plain.pk})
        self.assertEqual(scene_floors.placement(self.base)["bottom"], 0)

    def test_overlapping_invalid_and_nested_placements_are_atomic(self):
        self.command()
        another = self.scene("Another")
        for floor in ({"bottom": 2, "top": 4}, {"bottom": 6, "top": 6}, {"bottom": True, "top": 8},
                      {"bottom": 6, "top": float("inf")}, {"bottom": 6, "top": 8, "offsetX": "0"},
                      {"bottom": 6, "top": 8, "unknown": 1}, {}):
            with self.subTest(floor=floor), self.assertRaises(services.MapError):
                self.command(self.payload(another, floor=floor))
        for row, parent in ((self.base, self.upper), (another, self.upper), (self.base, another)):
            with self.assertRaises(services.MapError):
                self.command(self.payload(row, parent, {"bottom": 9, "top": 12}))
        another.refresh_from_db()
        self.assertEqual((another.floor, another.parent_id, another.version), ({}, None, 1))
        self.command(self.payload(another, floor={"bottom": 6, "top": 9}))

    def test_player_cannot_link_or_see_floor_metadata(self):
        with self.assertRaises(services.MapError):
            self.command(user=self.player)
        self.command()
        Broadcast.objects.create(campaign=self.campaign, scene=self.upper)
        public = services.state(self.campaign.pk, self.player.pk)["maps"][0]
        self.assertNotIn("floor", public)
        self.assertNotIn("parentId", public)
        private = next(row for row in services.state(self.campaign.pk, self.gm.pk)["maps"] if row["id"] == str(self.upper.pk))
        self.assertEqual(private["floor"]["bottom"], 3)
        other = Scene.objects.create(campaign=Campaign.objects.create(owner=self.gm, name="Foreign"),
                                     name="Foreign", width=100, height=100)
        with self.assertRaises(services.MapError):
            self.command(self.payload(parent=other))

    def test_sdk_binds_floor_command_to_its_source_scene(self):
        result = invoke(self.campaign.pk, self.gm.pk, "maps", "setFloor", self.payload(), uuid.uuid4(), scene_id=self.upper.pk)
        self.assertEqual(result["map"]["parentId"], str(self.base.pk))

    def test_layer_move_and_base_removal_clear_only_the_relationship(self):
        self.command()
        layers.move(self.upper, None)
        self.upper.refresh_from_db()
        self.assertEqual((self.upper.floor, self.upper.parent_id), ({}, None))
        self.command()
        outside = self.scene("World")
        layers.place(self.base, outside)
        layers.remove(self.base)
        self.upper.refresh_from_db()
        self.assertEqual((self.upper.floor, self.upper.parent_id), ({}, outside.pk))

    def test_generic_reparent_preserves_floor_and_rechecks_overlap(self):
        self.command()
        other = self.scene("Another building")
        self.scene("Occupied", parent=other, floor={"bottom": 2, "top": 5})
        self.upper.refresh_from_db()
        with self.assertRaises(services.MapError):
            layers.place(self.upper, other)
        self.upper.refresh_from_db()
        self.assertEqual(self.upper.parent_id, self.base.pk)
        layers.place(self.upper, None)
        self.upper.refresh_from_db()
        self.assertEqual((self.upper.parent_id, self.upper.floor), (None, {}))

    def test_floor_creation_destinations_are_strict(self):
        target = {"parentId": str(self.base.pk), "expectedParentVersion": self.base.version,
                  "floor": {"bottom": 3, "top": 6}}
        self.assertEqual(layers.destination(target, self.who)["floor"]["offsetX"], 0)
        for invalid in ({**target, "parentId": str(uuid.uuid4())}, {**target, "floor": None},
                        {**target, "regionId": str(uuid.uuid4())}, {**target, "expectedParentVersion": 99}):
            with self.assertRaises(services.MapError):
                layers.attach(self.upper, invalid, self.who)
        self.upper.refresh_from_db()
        self.assertIsNone(self.upper.parent_id)
        layers.attach(self.upper, target, self.who)
        with self.assertRaises(services.MapError):
            layers.attach(self.scene("Collision"), target, self.who)

    def test_builder_new_floor_inherits_units_and_failed_attach_removes_generated_files(self):
        self.base.settings.update(measureValue=5, measureUnit="ft")
        self.base.save()
        document = {"schemaVersion": 2, "name": "Builder floor", "columns": 4, "rows": 4, "cellSize": 64,
                    "background": "#112233", "assets": [], "floors": [], "walls": [], "doors": []}
        project = MapBuilderProject.objects.create(campaign=self.campaign, name="Floor", document=document,
            layer={"parentId": str(self.base.pk), "floor": {"bottom": 3, "top": 6}, "expectedParentVersion": 1})
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            result = builder_services.generate(self.campaign.pk, self.gm.pk, project.pk,
                                               {"request_id": str(uuid.uuid4()), "expected_version": 1})
            made = Scene.objects.get(pk=result["scene"]["id"])
            self.assertEqual((made.settings["measureValue"], made.settings["measureUnit"], made.settings["gridSize"]), (5, "ft", 64))
            self.assertEqual(result["scene"]["floor"]["bottom"], 3)
            before_files = set(Path(media).rglob("*.webp"))
            failed = MapBuilderProject.objects.create(campaign=self.campaign, name="Stale", document=document,
                layer={"parentId": str(self.base.pk), "floor": {"bottom": 6, "top": 9}, "expectedParentVersion": 1})
            with self.assertRaises(services.MapError):
                builder_services.generate(self.campaign.pk, self.gm.pk, failed.pk,
                                          {"request_id": str(uuid.uuid4()), "expected_version": 1})
            failed.refresh_from_db()
            self.assertIsNone(failed.scene_id)
            self.assertEqual(set(Path(media).rglob("*.webp")), before_files)
            self.assertEqual(Scene.objects.filter(parent=self.base).count(), 1)

    def test_campaign_clone_and_snapshot_keep_floor_relations(self):
        from gravewright.administration.archives import export_campaign, import_campaign
        self.command()
        restored = import_campaign(export_campaign(self.campaign), self.gm, "Copied building")
        copied = Scene.objects.get(campaign=restored, name="Upper")
        self.assertEqual(copied.parent.name, "Base")
        self.assertEqual(copied.parent.campaign_id, restored.pk)
        self.assertEqual(copied.floor, self.payload()["floor"])
        self.assertNotEqual(copied.pk, self.upper.pk)
        snapshot = export_campaign(self.campaign, snapshot=True)
        Scene.objects.filter(pk=self.upper.pk).update(parent=None, floor={})
        import_campaign(snapshot, self.gm, target=self.campaign)
        self.upper.refresh_from_db()
        self.assertEqual((self.upper.parent_id, self.upper.floor), (self.base.pk, copied.floor))

    def test_archive_rejects_orphans_cycles_and_overlaps(self):
        def record(pk, parent=None, floor=None):
            return {"model": "gravewright_maps.scene", "pk": pk,
                    "fields": {"campaign": "campaign", "parent": parent, "floor": floor or {}}}
        bounds = {"bottom": 3, "top": 6}
        valid = [record("base"), record("upper", "base", bounds)]
        scene_floors.validate_archive(valid)
        invalid = [valid[1:], [record("base", "upper"), record("upper", "base", bounds)],
                   [*valid, record("other", "base", bounds)],
                   [*valid, record("nested", "upper", {"bottom": 6, "top": 9})]]
        for records in invalid:
            with self.assertRaises(services.MapError):
                scene_floors.validate_archive(records)

    def test_floor_commands_refresh_all_dependent_projections(self):
        from gravewright.realtime.dispatch import refreshes
        for action in ("floor", "convert-levels"):
            self.assertTrue({"maps", "maps.layers", "tokens", "resources:cards", "resources:combat", "resources:audio", "live"}
                            <= set(refreshes(self.campaign.pk, "maps", action, {})))

    def test_new_tokens_start_at_the_floor_elevation(self):
        from gravewright.tokens import services as tokens
        self.command()
        actor = Actor.objects.create(campaign=self.campaign, name="New arrival")
        result = tokens.command(self.campaign.pk, self.gm.pk, "place", {
            "mapId": str(self.upper.pk), "actorId": str(actor.pk), "gridX": 1, "gridY": 1,
        }, uuid.uuid4())
        placed = Token.objects.get(pk=result["createdIds"][0])
        self.assertEqual((placed.scene_id, placed.elevation, placed.level_id), (self.upper.pk, 3, None))

    def test_relationship_edits_do_not_strand_shared_combatants(self):
        from gravewright.combat.models import Encounter
        self.command()
        actor = Actor.objects.create(campaign=self.campaign, name="Participant")
        token = Token.objects.create(scene=self.upper, actor=actor)
        encounter = Encounter.objects.create(scene=self.base, active=True, combatants=[{"tokenId": str(token.pk)}])
        # Spatial metadata can be edited without splitting the initiative order.
        self.command(self.payload(floor={"bottom": 6, "top": 9}))
        payload = self.payload(); payload["floor"] = None
        with self.assertRaises(services.MapError):
            self.command(payload)
        for action in (lambda: layers.move(self.upper, None), lambda: layers.place(self.upper, None),
                       lambda: layers.remove(self.base)):
            with self.assertRaises(services.MapError):
                action()
        self.upper.refresh_from_db(); encounter.refresh_from_db()
        self.assertEqual(self.upper.parent_id, self.base.pk)
        self.assertEqual(encounter.combatants, [{"tokenId": str(token.pk)}])
        encounter.combatants = []; encounter.save()
        self.command(payload)

    def test_linking_does_not_merge_independent_initiative_orders(self):
        from gravewright.combat.models import Encounter
        Encounter.objects.create(scene=self.base, active=True, round=2)
        Encounter.objects.create(scene=self.upper, active=True, round=4)
        with self.assertRaises(services.MapError):
            self.command()
        self.upper.refresh_from_db(); self.base.refresh_from_db()
        self.assertEqual((self.upper.parent_id, self.upper.floor, self.upper.version, self.base.version), (None, {}, 1, 1))
