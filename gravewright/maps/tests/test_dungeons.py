"""Procedural dungeons: determinism, limits, materials, provenance and playable output."""

from copy import deepcopy
from io import BytesIO
from pathlib import Path
import tempfile
import uuid

from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image

from gravewright.accounts.models import User
from gravewright.actors.models import Actor
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps import builder_services
from gravewright.maps.dungeons import recipe as recipes
from gravewright.maps.dungeons.recipe import DungeonError
from gravewright.maps.dungeons.rng import Stream, element_id, stream
from gravewright.maps.models import MapAsset, MapBuilderProject, Scene
from gravewright.maps.services import MapError
from gravewright.tokens.models import Token
from gravewright.tokens import services as tokens
from gravewright.tokens.services import blocked


def recipe(**overrides):
    return {"seed": "Synthetic seed", "type": "dungeon", "columns": 40, "rows": 30, "cellSize": 64,
            "rooms": 7, "loops": 2, "doors": True, "lighting": "lit", "theme": {}, **overrides}


# A map size that fits every type; world maps paint their sea and need more cells.
SIZES = {"world": {"columns": 60, "rows": 45, "cellSize": 32}, "city": {"columns": 50, "rows": 40},
         "forest": {"columns": 48, "rows": 36}}
# Types whose room bounding boxes have a walkable center, including shaped chambers.
RECT_ROOMS = ("dungeon", "hybrid", "temple", "catacombs", "labyrinth", "city", "puzzle")
OPEN_MAPS = ("forest", "city", "world")
# Maps whose walkable area reaches the map edge: open air, a castle's grounds or a labyrinth's gate.
UNENCLOSED = OPEN_MAPS + ("castle", "ruins", "labyrinth")


def sized(kind, **overrides):
    return {"type": kind, **SIZES.get(kind, {}), **overrides}


class RandomStreamTests(SimpleTestCase):
    def test_pcg32_matches_the_reference_sequence(self):
        # The published PCG32 demo output for seed 42 and sequence 54.
        values = Stream(42, 54)
        self.assertEqual([values.next32() for _ in range(6)],
                         [0xa15c02b7, 0x7b47f409, 0xba1d3330, 0x83d2f293, 0xbfa4784b, 0xcbed606e])

    def test_named_streams_and_identifiers_are_stable(self):
        self.assertEqual([stream(1, "seed", "rooms").below(100) for _ in range(1)], [57])
        first, second = stream(1, "seed", "rooms"), stream(1, "seed", "rooms")
        self.assertEqual([first.next32() for _ in range(20)], [second.next32() for _ in range(20)])
        self.assertNotEqual(stream(1, "seed", "rooms").next32(), stream(1, "seed", "graph").next32())
        self.assertEqual(element_id("00000000-0000-0000-0000-000000000001", "room/0"),
                         "0e707bf2-f1f2-50e7-acd4-b339bce07d14")
        values = stream(1, "bounds", "test")
        drawn = [values.between(3, 5) for _ in range(200)]
        self.assertEqual(set(drawn), {3, 4, 5})


class RecipeTests(SimpleTestCase):
    def test_normalizes_defaults_and_materials(self):
        value = recipes.clean_recipe({**recipe(type="cave"), "seed": "  Spaced  ",
                                      "theme": {"floor": {"family": " Stone "}}})
        self.assertEqual(value["seed"], "Spaced")
        self.assertFalse(value["doors"], "Caves have no door sockets.")
        self.assertEqual(value["theme"], {"floor": {"family": "Stone"}, **{slot: None for slot in (
            "wall", "water", "rock", "crystal", "mushroom", "bones", "web")}})
        self.assertEqual(value["variant"], "natural", "The first variant is the default.")

    def test_types_decide_doors_and_traps(self):
        self.assertEqual(len(recipes.TYPES), 12)
        for kind in recipes.TYPES:
            with self.subTest(kind=kind):
                value = recipes.clean_recipe(recipe(type=kind, doors=True, traps=True))
                self.assertEqual(value["doors"], kind not in ("cave", "labyrinth", "ruins", "forest", "world"))
                self.assertEqual(value["traps"], kind not in ("forest", "city", "world"))
        puzzle = recipes.clean_recipe(recipe(type="puzzle", doors=False))
        self.assertEqual((puzzle["doors"], puzzle["traps"]), (False, False), "Puzzle doors and traps are optional.")
        self.assertEqual(recipes.clean_recipe(recipe())["algorithm"], "prim")
        self.assertEqual(recipes.clean_recipe(recipe(type="labyrinth", algorithm="kruskal"))["algorithm"], "kruskal")

    def test_rejects_values_outside_the_bounds(self):
        for bad in ({"seed": ""}, {"seed": "x" * 65}, {"type": "maze"}, {"rooms": 0}, {"rooms": 33},
                    {"loops": 9}, {"columns": 11}, {"cellSize": 300}, {"lighting": "bright"},
                    {"doors": "yes"}, {"theme": {"roof": None}}, {"theme": {"floor": {"assetId": "nope"}}},
                    {"algorithm": "dfs"}, {"traps": 1}, {"unknown": 1}, {"variant": "volcanic"},
                    {"theme": {"tree": None}}, {"variant": 1}, {"omit": "web"}, {"omit": ["floor"]},
                    {"omit": ["tree"]}, {"omit": [1]}, {"waterPercent": -1}, {"waterPercent": 101},
                    {"waterPercent": True}, {"waterPercent": 2.5}, {"waterPercent": "20"}, {"entrance": "roof"},
                    {"type": []}, {"mechanisms": "yes"}, {"waterBanks": 1}, {"waterDepth": "yes"}, {"dryRoutes": None},
                    {"entranceStyle": "tunnel"}, {"waterCrossings": "jump"}, {"type": "world", "dryRoutes": True}):
            with self.subTest(bad=bad), self.assertRaises(MapError):
                recipes.clean_recipe({**recipe(), **bad})

    def test_impossible_density_and_pixels_fail_before_layout(self):
        with self.assertRaises(DungeonError) as caught:
            recipes.clean_recipe(recipe(columns=20, rows=20, rooms=8))
        self.assertEqual(caught.exception.params, {"rooms": 8, "columns": 20, "rows": 20})
        with self.assertRaises(MapError):
            recipes.clean_recipe(recipe(columns=200, rows=200, cellSize=256))
        with override_settings(GRAVEWRIGHT_MAP_MAX_PIXELS=100_000):
            with self.assertRaises(MapError):
                recipes.clean_recipe(recipe())
            # Stored provenance stays readable after installation limits change.
            self.assertEqual(recipes.clean_recipe(recipe(), stored=True)["columns"], 40)

    def test_version_one_provenance_stays_valid(self):
        # Recipes written before variants and per-type slots keep their materials and get the default variant.
        old = recipes.clean_recipe({**recipe(type="labyrinth"), "theme": {"floor": None, "wall": None, "door": None}},
                                   stored=True)
        self.assertEqual(old["variant"], "stone")
        self.assertIn("door", old["theme"])

    def test_every_type_offers_variants_and_object_slots(self):
        from gravewright.maps.dungeons.themes import VARIANTS
        self.assertEqual(set(VARIANTS), set(recipes.TYPES))
        for kind in recipes.TYPES:
            with self.subTest(kind=kind):
                self.assertGreaterEqual(len(VARIANTS[kind]), 3)
                self.assertTrue(set(recipes.TYPE_SLOTS[kind]) <= set(recipes.SLOT_ROLES))
                self.assertIn("decoration", {recipes.SLOT_ROLES[slot] for slot in recipes.TYPE_SLOTS[kind]})
        self.assertEqual({slot for slot in recipes.TYPE_SLOTS["forest"] if recipes.SLOT_ROLES[slot] == "decoration"},
                         {"tree", "bush", "rock", "slope", "log", "stump", "flower", "mushroom", "reed"})
        self.assertEqual(recipes.clean_recipe(recipe(omit=["web", "chest", "web"]))["omit"], ["chest", "web"])


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   ALLOWED_HOSTS=["testserver"], GRAVEWRIGHT_MAP_TILER="pillow")
class DungeonPreviewTests(TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix="dungeon-tests-")
        self.addCleanup(self.scratch.cleanup)
        self.options = override_settings(MEDIA_ROOT=str(Path(self.scratch.name) / "media"),
                                         FILE_UPLOAD_TEMP_DIR=self.scratch.name)
        self.options.enable()
        self.addCleanup(self.options.disable)
        self.gm = User.objects.create_user("dungeon-gm@example.test", "password-12345", name="GM", role="owner")
        self.player = User.objects.create_user("dungeon-player@example.test", "password-12345", name="Player")
        self.streamer = User.objects.create_user("dungeon-streamer@example.test", None, name="Streamer")
        self.outsider = User.objects.create_user("dungeon-outsider@example.test", "password-12345", name="Outsider")
        self.campaign = Campaign.objects.create(owner=self.gm, name="Dungeon campaign")
        self.other = Campaign.objects.create(owner=self.gm, name="Other campaign")
        Membership.objects.create(campaign=self.campaign, user=self.gm, role="gm")
        Membership.objects.create(campaign=self.campaign, user=self.player, role="player")
        Membership.objects.create(campaign=self.campaign, user=self.streamer, role="streamer")
        self.client.force_login(self.gm)
        self.project_id = str(uuid.uuid4())
        self.url = f"/api/containers/{self.campaign.pk}/map-builder/dungeons/preview"

    def asset(self, name, color, campaign=None):
        data = BytesIO()
        Image.new("RGB", (16, 16), color).save(data, "PNG")
        row = MapAsset(campaign=campaign or self.campaign, name=name, width=16, height=16)
        row.file.save(name, ContentFile(data.getvalue()), save=False)
        row.save()
        return row

    def preview(self, project_id=None, assets=(), **overrides):
        return self.client.post(self.url, {"projectId": project_id or self.project_id, "recipe": recipe(**overrides),
                                           "name": "Synthetic dungeon", "background": "#253038",
                                           "assets": list(assets)}, content_type="application/json")

    def document(self, **overrides):
        response = self.preview(**overrides)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    @staticmethod
    def geometry(document):
        return ([(row["x"], row["y"], row["width"], row["height"]) for row in document["floors"]],
                [(row["x1"], row["y1"], row["x2"], row["y2"]) for row in document["walls"]],
                [(row["x1"], row["y1"], row["x2"], row["y2"]) for row in document["doors"]])

    def test_only_campaign_gms_can_preview(self):
        self.assertEqual(self.preview().status_code, 200)
        for user, statuses in ((self.player, (403,)), (self.streamer, (403, 404)), (self.outsider, (404,))):
            self.client.force_login(user)
            with self.subTest(user=user.name):
                self.assertIn(self.preview().status_code, statuses)
        self.client.logout()
        self.assertEqual(self.preview().status_code, 403)
        self.client.force_login(self.gm)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(self.client.post(self.url, b"x" * 140_000, content_type="application/json").status_code, 400)

    def test_capacity_is_gm_only_bounded_and_read_only(self):
        url = self.url.rsplit("/", 1)[0] + "/capacity"
        payload = {"type": "dungeon", "variant": "prison", "columns": 15, "rows": 15, "rooms": 5}
        before = MapBuilderProject.objects.count()
        response = self.client.post(url, payload, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"rooms": {"min": 1, "max": 3}, "loops": {"min": 0, "max": 0}})
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(MapBuilderProject.objects.count(), before)
        for user, status in ((self.player, 403), (self.streamer, 404), (self.outsider, 404)):
            self.client.force_login(user)
            self.assertEqual(self.client.post(url, payload, content_type="application/json").status_code, status)
        self.client.logout()
        self.assertEqual(self.client.post(url, payload, content_type="application/json").status_code, 403)

    def test_capacity_validates_input_before_generation(self):
        url = self.url.rsplit("/", 1)[0] + "/capacity"
        self.assertEqual(self.client.get(url).status_code, 405)
        for payload in ([], {"type": "dungeon", "columns": True, "rows": 15}, {"columns": 15, "rows": 15, "rooms": 0}):
            response = self.client.post(url, payload, content_type="application/json")
            self.assertEqual(response.status_code, 400)
            self.assertIn("template", response.json())
        invalid_width = self.client.post(url, {"columns": 11, "rows": 15}, content_type="application/json").json()
        self.assertEqual(invalid_width["template"], "Choose a width between {low} and {high} cells.")
        self.assertEqual(invalid_width["params"]["low"], 12)
        self.assertEqual(self.client.post(url, "{", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(url, " " * 4097, content_type="application/json").status_code, 400)

    def test_same_recipe_and_project_give_the_same_document_and_another_project_new_ids(self):
        for kind in recipes.TYPES:
            with self.subTest(kind=kind):
                first, again = self.document(**sized(kind)), self.document(**sized(kind))
                self.assertEqual(first, again)
                copy = self.document(**sized(kind), project_id=str(uuid.uuid4()))
                self.assertEqual(self.geometry(first["document"]), self.geometry(copy["document"]))
                self.assertTrue({row["id"] for row in first["document"]["floors"]}.isdisjoint(
                    {row["id"] for row in copy["document"]["floors"]}))
                other_seed = self.document(**sized(kind), seed="Another seed")
                self.assertNotEqual(self.geometry(first["document"]), self.geometry(other_seed["document"]))

    def test_layouts_have_every_room_named_and_valid_provenance(self):
        for kind in recipes.TYPES:
            with self.subTest(kind=kind):
                result = self.document(**sized(kind), traps=True)
                document, report = result["document"], result["report"]
                procedural = document["procedural"]
                self.assertEqual(procedural["generator"], {"id": "gravewright.dungeon", "version": 5})
                rooms = procedural["rooms"]
                self.assertEqual(len(rooms), report["rooms"])
                if kind != "ruins":
                    self.assertEqual(len(rooms), 7)
                roles = [room["role"] for room in rooms]
                self.assertEqual((roles.count("entrance"), roles.count("goal")), (1, 1))
                self.assertEqual(len({room["name"] for room in rooms}), len(rooms), "Room names are unique.")
                ids = {row["id"] for name in ("floors", "walls", "doors", "lights", "regions") for row in document[name]}
                self.assertTrue(set(procedural["elements"]) <= ids)
                layers = [layer["name"] for layer in document["layers"]]
                self.assertEqual(layers[:2], ["Floors", "Walls and doors"])
                self.assertEqual("Lights" in layers, kind != "world")
                self.assertEqual("Mechanisms" in layers, kind not in OPEN_MAPS)
                self.assertEqual(bool(document["regions"]), kind not in OPEN_MAPS)
                if kind in ("dungeon", "hybrid", "catacombs", "puzzle"):
                    self.assertEqual(len(document["doors"]), report["connections"])
                if kind in ("cave", "forest", "world"):
                    self.assertEqual(document["doors"], [])
                self.assertTrue(all(row["assetId"] is None for name in ("floors", "walls", "doors")
                                    for row in document[name]), "Default materials use no images.")
                if kind == "world":
                    self.assertEqual(document["lights"], [])
                    self.assertTrue(all(row["behavior"] == {"movement": "pass", "vision": "pass", "light": "pass",
                                                            "sound": "pass"} for row in document["walls"]),
                                    "Province borders block nothing.")

    def test_generated_projects_save_generate_and_every_room_is_reachable(self):
        actor = Actor.objects.create(campaign=self.campaign, name="Explorer", data={}, permissions={"default": "read"})
        for kind in recipes.TYPES:
            with self.subTest(kind=kind):
                project_id = str(uuid.uuid4())
                document = self.document(**sized(kind, columns=SIZES.get(kind, {}).get("columns", 34),
                                                 rows=SIZES.get(kind, {}).get("rows", 28)),
                                         project_id=project_id, rooms=5, traps=True)["document"]
                base = f"/api/containers/{self.campaign.pk}/map-builder/projects/{project_id}"
                saved = self.client.post(base, {"request_id": str(uuid.uuid4()), "expected_version": 0,
                                                 "folder_id": None, "document": document}, content_type="application/json")
                self.assertEqual(saved.status_code, 200, saved.content)
                self.assertEqual(saved.json()["project"]["document"]["procedural"], document["procedural"])
                generated = self.client.post(base + "/generate", {"request_id": str(uuid.uuid4()), "expected_version": 1},
                                             content_type="application/json")
                self.assertEqual(generated.status_code, 200, generated.content)
                if kind == "world":
                    continue
                scene = Scene.objects.get(pk=generated.json()["scene"]["id"])
                token = Token.objects.create(scene=scene, actor=actor)
                walls = list(scene.elements.filter(kind="walls"))
                self.assertTrue(walls)
                for wall in walls:
                    if wall.data["kind"] == "door":
                        wall.data = {**wall.data, "door_state": "open"}
                # Lit maps associate a walkable light position with every room
                # (a city places it on the public doorstep).
                anchors = {document["procedural"]["elements"][light["id"]]["room"]: (int(light["x"]), int(light["y"]))
                           for light in document["lights"]}
                rooms = document["procedural"]["rooms"]
                self.assertEqual(len(anchors), len(rooms))
                entrance = next(room for room in rooms if room["role"] == "entrance")
                reached = self.walk(document, token, walls, anchors[entrance["id"]])
                if kind not in UNENCLOSED:
                    self.assertFalse([cell for cell in reached if cell[0] in (0, document["columns"] - 1)
                                      or cell[1] in (0, document["rows"] - 1)], "The outline must be closed.")
                for room in rooms:
                    self.assertIn(anchors[room["id"]], reached, room["name"])

    @staticmethod
    def walk(document, token, walls, start):
        """Cells reached from ``start`` through the generated native walls."""
        reached, frontier = {start}, [start]
        while frontier:
            cell = frontier.pop()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                other = (cell[0] + dx, cell[1] + dy)
                if (other not in reached and 0 <= other[0] < document["columns"]
                        and 0 <= other[1] < document["rows"] and not blocked(token, cell, other, walls)):
                    reached.add(other)
                    frontier.append(other)
        return reached

    @override_settings(DYNAMIC_LIGHTING_ENABLED=True)
    def test_puzzle_plates_open_their_locked_doors_in_the_generated_scene(self):
        project_id = str(uuid.uuid4())
        result = self.document(type="puzzle", project_id=project_id, rooms=9, loops=3, traps=True)
        document, report = result["document"], result["report"]
        locked = [door for door in document["doors"] if door["state"] == "locked"]
        self.assertTrue(locked)
        self.assertTrue(all(door["interactionEnabled"] is False for door in locked), "Only mechanisms open locks.")
        self.assertEqual(report["locks"], len(locked))
        self.assertTrue(report["walkthrough"])
        self.assertEqual(report["secrets"], sum(door.get("presentation") == "secret" for door in document["doors"]))
        plates = [region for region in document["regions"] if region["name"].startswith("Pressure plate")]
        traps = [region for region in document["regions"] if region["name"].startswith("Trap")]
        self.assertEqual(len(plates), len(report["walkthrough"]))
        self.assertTrue(traps)
        self.assertEqual(len(traps), report["traps"])
        for region in plates:
            nodes = region["blueprint"]["graphs"]["presence:enter"]["nodes"]
            target = next(node["targetId"] for node in nodes if node["type"] == "reference")
            self.assertIn(target, {door["id"] for door in locked})
        for region in traps:
            nodes = region["blueprint"]["graphs"]["presence:enter"]["nodes"]
            self.assertEqual([node["type"] for node in nodes], ["event", "cooldown", "showMessage", "requestRoll"])
        base = f"/api/containers/{self.campaign.pk}/map-builder/projects/{project_id}"
        saved = self.client.post(base, {"request_id": str(uuid.uuid4()), "expected_version": 0,
                                         "folder_id": None, "document": document}, content_type="application/json")
        self.assertEqual(saved.status_code, 200, saved.content)
        generated = self.client.post(base + "/generate", {"request_id": str(uuid.uuid4()), "expected_version": 1},
                                     content_type="application/json")
        self.assertEqual(generated.status_code, 200, generated.content)
        scene = Scene.objects.get(pk=generated.json()["scene"]["id"])
        plate = plates[0]
        native = next(row for row in scene.elements.filter(kind="zones", data__region__isnull=False)
                      if row.data["region"]["name"] == plate["name"])
        nodes = native.data["blueprint"]["graphs"]["presence:enter"]["nodes"]
        door = scene.elements.get(pk=next(node["targetId"] for node in nodes if node["type"] == "reference"))
        self.assertEqual(door.data["door_state"], "locked")
        actor = Actor.objects.create(campaign=self.campaign, name="Explorer", data={}, permissions={"default": "read"})
        tokens.command(self.campaign.pk, self.gm.pk, "place", {"mapId": str(scene.pk), "actorId": str(actor.pk),
                                                                "gridX": plate["x"], "gridY": plate["y"]}, uuid.uuid4())
        door.refresh_from_db()
        self.assertEqual(door.data["door_state"], "open")

    def test_impossible_fit_returns_a_translatable_diagnostic_and_no_document(self):
        # Both fail the capacity check before attempting any random placement.
        for overrides in ({"columns": 20, "rows": 20, "rooms": 8}, {"type": "cave", "columns": 30, "rows": 20, "rooms": 10}):
            with self.subTest(overrides=overrides):
                response = self.preview(**overrides)
                self.assertEqual(response.status_code, 400, response.content)
                body = response.json()
                self.assertNotIn("document", body)
                self.assertEqual(body["template"], "{rooms} rooms do not fit in a {columns} × {rows} map. "
                                                   "Use fewer rooms or a larger map.")
                self.assertEqual(body["params"]["rooms"], overrides["rooms"])

    def test_materials_use_the_default_an_image_or_a_family(self):
        floor, wall = self.asset("floor.png", "#806040"), self.asset("wall.png", "#888888")
        tiles = [self.asset(f"tile-{index}.png", color) for index, color in enumerate(("#a04040", "#40a040", "#4040a0"))]
        assets = [{"assetId": str(floor.pk), "role": "floor"}, {"assetId": str(wall.pk), "role": "wall"},
                  *({"assetId": str(tile.pk), "role": "floor", "family": "Tiles"} for tile in tiles)]
        single = self.document(assets=assets, theme={"floor": {"assetId": str(floor.pk)}, "wall": {"assetId": str(wall.pk)}})
        document = single["document"]
        self.assertEqual({row["assetId"] for row in document["floors"]}, {str(floor.pk)})
        self.assertEqual({row["assetId"] for row in document["walls"]}, {str(wall.pk)})
        self.assertEqual({row["assetId"] for row in document["doors"]}, {None})
        family = self.document(assets=assets, theme={"floor": {"family": "Tiles"}})["document"]
        self.assertTrue({row["assetId"] for row in family["floors"]} <= {str(tile.pk) for tile in tiles})
        self.assertGreater(len({row["assetId"] for row in family["floors"]}), 1)
        # A choice must be classified for its slot, and every image must belong to the campaign.
        self.assertEqual(self.preview(assets=assets, theme={"door": {"assetId": str(floor.pk)}}).status_code, 400)
        self.assertEqual(self.preview(assets=assets, theme={"wall": {"family": "Tiles"}}).status_code, 400)
        foreign = self.asset("foreign.png", "#000000", campaign=self.other)
        response = self.preview(assets=[{"assetId": str(foreign.pk), "role": "floor"}],
                                theme={"floor": {"assetId": str(foreign.pk)}})
        self.assertEqual(response.status_code, 400)

    def test_object_slots_place_decorations_from_images_and_families(self):
        def tall(name, color):
            data = BytesIO()
            Image.new("RGBA", (32, 64), color).save(data, "PNG")
            row = MapAsset(campaign=self.campaign, name=name, width=32, height=64)
            row.file.save(name, ContentFile(data.getvalue()), save=False)
            row.save()
            return row

        trees = [tall(f"tree-{index}.png", color) for index, color in enumerate(("#2a5", "#3b6", "#4c7"))]
        rock = self.asset("rock.png", "#777777")
        assets = [*({"assetId": str(tree.pk), "role": "decoration", "family": "Trees"} for tree in trees),
                  {"assetId": str(rock.pk), "role": "decoration"}]
        project_id = str(uuid.uuid4())
        result = self.document(**sized("forest"), project_id=project_id, assets=assets,
                               theme={"tree": {"family": "Trees"}, "rock": {"assetId": str(rock.pk)}})
        document = result["document"]
        decorations = document["decorations"]
        tree_ids = {str(tree.pk) for tree in trees}
        placed = [row for row in decorations if row["assetId"] in tree_ids]
        self.assertTrue(placed and any(row["assetId"] == str(rock.pk) for row in decorations))
        self.assertGreater(len({row["assetId"] for row in placed}), 1, "A family spreads its images over the trees.")
        self.assertTrue(all(abs(row["width"] / row["height"] - .5) < 1e-3 for row in placed), "Objects keep their aspect ratio.")
        self.assertIn("Objects", [layer["name"] for layer in document["layers"]])
        self.assertEqual(result["report"]["decorations"], len(decorations))
        # Rocks with art still stop movement through an outline that paints nothing.
        self.assertTrue(any(row.get("artwork") is False and row["behavior"]["movement"] == "block"
                            for row in document["walls"]))
        base = f"/api/containers/{self.campaign.pk}/map-builder/projects/{project_id}"
        saved = self.client.post(base, {"request_id": str(uuid.uuid4()), "expected_version": 0, "folder_id": None,
                                        "document": document}, content_type="application/json")
        self.assertEqual(saved.status_code, 200, saved.content)
        # Without art no object is drawn: the map keeps its basic layout.
        plain = self.document(**sized("forest"))["document"]
        self.assertEqual(plain["decorations"], [])
        self.assertFalse([row for row in plain["walls"] if row.get("artwork") is False
                          and row["behavior"]["movement"] == "block"], "Objects without art leave no collision.")
        # A slot draws only images of its own type, and only from this campaign.
        self.assertEqual(self.preview(**sized("forest"), assets=assets, theme={"tree": {"family": "Missing"}}).status_code, 400)
        floor = self.asset("floor-only.png", "#806040")
        self.assertEqual(self.preview(**sized("forest"), assets=[{"assetId": str(floor.pk), "role": "floor"}],
                                      theme={"tree": {"assetId": str(floor.pk)}}).status_code, 400)

    def test_unchecked_features_are_left_out_without_moving_anything_else(self):
        def without(document, *names):
            return sorted((row["x"], row["y"], row["width"], row["height"]) for row in document["floors"]
                          if row.get("name") not in names)

        full = self.document(**sized("forest"))["document"]
        bare = self.document(**sized("forest"), omit=["thicket", "water"])["document"]
        self.assertTrue(any(row.get("name") == "Thicket" for row in full["floors"]))
        self.assertFalse(any(row.get("name") in ("Thicket", "Water") for row in bare["floors"]))
        self.assertFalse(any(row.get("behavior", {}).get("vision") == "block" for row in bare["walls"]),
                         "Thicket edges leave with the thickets.")
        self.assertEqual(without(full, "Thicket", "Water", "Bank", "Deep water"), without(bare), "Leaving features out moves nothing else.")
        self.assertEqual(bare["procedural"]["recipe"]["omit"], ["thicket", "water"])
        # A port can omit water too.
        port = self.document(**sized("city"), variant="port", omit=["water"])["document"]
        self.assertFalse(any(row.get("name") == "Water" for row in port["floors"]))

    def test_new_options_round_trip_through_document_validation(self):
        for kind, options in (("world", {"waterPercent": 100}), ("dungeon", {"entrance": "west", "entranceStyle": "stairs"}),
                              ("puzzle", {"mechanisms": False, "traps": False}),
                              ("cave", {"omit": ["wall", "water"], "lighting": "none"})):
            with self.subTest(kind=kind):
                result = self.document(**sized(kind), **options, backgroundColor="#b1a293")
                stored = result["document"]["procedural"]["recipe"]
                self.assertEqual(result["document"]["background"], "#b1a293")
                self.assertEqual(recipes.clean_recipe(stored, stored=True)["backgroundColor"], "#b1a293")
                for key, value in options.items():
                    self.assertEqual(stored[key], value)
                if kind == "puzzle":
                    self.assertEqual(result["document"]["regions"], [])
                    self.assertEqual(result["report"]["locks"], 0)
                if kind == "world":
                    self.assertEqual(result["report"]["waterPercent"], 100)
                    self.assertEqual(result["document"]["procedural"]["rooms"], [])

    def test_every_variant_generates_its_own_look(self):
        from gravewright.maps.dungeons.themes import VARIANTS
        for kind in recipes.TYPES:
            for variant in VARIANTS[kind]:
                with self.subTest(kind=kind, variant=variant):
                    result = self.document(**sized(kind), variant=variant, rooms=6)
                    self.assertEqual(result["document"]["procedural"]["recipe"]["variant"], variant)
                    self.assertEqual(result["report"]["variant"], variant)
        volcanic = self.document(type="cave", variant="volcanic")["document"]
        natural = self.document(type="cave", variant="natural")["document"]
        self.assertTrue(any(row.get("name") == "Lava" for row in volcanic["floors"]), "Volcanic caves have lava pools.")
        self.assertTrue(any(light["animation"] == "fire" for light in volcanic["lights"]))
        self.assertNotEqual(volcanic["background"], natural["background"])
        self.assertNotEqual({row.get("paint", {}).get("color") for row in volcanic["floors"]},
                            {row.get("paint", {}).get("color") for row in natural["floors"]})
        port = self.document(**sized("city"), variant="port")["document"]
        self.assertTrue(any(row.get("name") == "Docks" for row in port["floors"]))

    def test_largest_maps_trim_detail_to_fit_the_object_limit(self):
        from gravewright.maps.dungeons.services import max_objects
        for kind in ("forest", "ruins", "cave", "labyrinth", "catacombs"):
            with self.subTest(kind=kind):
                report = self.document(type=kind, columns=200, rows=200, cellSize=16, rooms=24)["report"]
                self.assertLessEqual(report["objects"], max_objects())

    def test_provenance_is_validated_and_pruned_with_the_document(self):
        document = self.document()["document"]
        who = builder_services.authority(self.campaign.pk, self.gm.pk)
        deleted = document["walls"].pop(0)
        cleaned = builder_services.clean_document(deepcopy(document), who)
        self.assertNotIn(deleted["id"], cleaned["procedural"]["elements"])
        for change in (lambda doc: doc["procedural"].pop("rooms"),
                       lambda doc: doc["procedural"]["generator"].update(id="other"),
                       lambda doc: doc["procedural"].update(contentDigest="x"),
                       lambda doc: doc["procedural"]["rooms"][0].update(role="boss"),
                       lambda doc: doc["procedural"]["elements"].update({str(uuid.uuid4()): {"room": str(uuid.uuid4()), "socket": "floor"}})):
            broken = deepcopy(document)
            change(broken)
            with self.subTest(change=change), self.assertRaises(MapError):
                builder_services.clean_document(broken, who)
        legacy = {key: document[key] for key in ("name", "columns", "rows", "cellSize", "background")}
        with self.assertRaises(MapError):
            builder_services.clean_document({**legacy, "schemaVersion": 2, "floors": [], "walls": [], "doors": [],
                                             "assets": [], "procedural": document["procedural"]}, who)


class ProceduralOptionsTests(SimpleTestCase):
    def build(self, kind="dungeon", *, assets=(), dimensions=None, **overrides):
        from gravewright.maps.dungeons.services import build, LABELS
        value = recipes.clean_recipe(recipe(**sized(kind, **overrides)))
        return build(value, "00000000-0000-0000-0000-000000000001", assets, LABELS, dimensions)

    def test_only_base_surface_is_required_for_every_type(self):
        for kind in recipes.TYPES:
            with self.subTest(kind=kind):
                omitted = sorted(set(recipes.TYPE_SLOTS[kind]) - {recipes.BASE_SLOTS[kind]})
                parts, report = self.build(kind, omit=omitted, doors=False, traps=False, lighting="none", mechanisms=False)
                for key in ("walls", "doors", "lights", "decorations", "regions"):
                    self.assertEqual(parts[key], [], (kind, key))
                # Open maps may use their background as their base surface.
                self.assertTrue(parts["floors"] or kind in ("forest", "city", "ruins"))
                self.assertEqual(report["locks"], 0)

    def test_explicit_water_percentage_and_zero(self):
        from gravewright.maps.dungeons.geometry import area
        for percent in (0, 10, 40, 100):
            with self.subTest(percent=percent):
                parts, report = self.build("forest", waterPercent=percent)
                self.assertAlmostEqual(report["waterPercent"], percent, delta=.05)
                measured = 0
                for floor in parts["floors"]:
                    if floor.get("name") != "Water":
                        continue
                    shape = floor.get("shape", {})
                    ratio = (sum(abs(area(ring)) for ring in shape.get("contours", [])) -
                             sum(abs(area(ring)) for ring in shape.get("cuts", []))) if shape else 1
                    measured += floor["width"] * floor["height"] * ratio
                self.assertAlmostEqual(measured / (48 * 36) * 100, percent, delta=.1)

    def test_world_water_extremes_and_omitted_biomes_keep_base(self):
        for percent in (0, 25, 75, 100):
            with self.subTest(percent=percent):
                parts, report = self.build("world", waterPercent=percent)
                self.assertAlmostEqual(report["waterPercent"], percent, delta=.05)
                self.assertTrue(parts["floors"])
                if percent == 100:
                    self.assertEqual(parts["rooms"], [])

    def test_indoor_water_reports_capacity_and_no_lights_means_none(self):
        parts, report = self.build("cave", variant="volcanic", waterPercent=100, lighting="none")
        self.assertLess(report["waterPercent"], 100)
        capacity_warning = next(warning for warning in report["warnings"] if "Water is limited" in warning["template"])
        self.assertEqual(capacity_warning["params"]["percent"], report["waterPercent"])
        self.assertEqual(parts["lights"], [])
        dry, _ = self.build("cave", variant="volcanic", waterPercent=0, lighting="dark")
        self.assertFalse(any(row.get("name") == "Lava" for row in dry["floors"]))
        self.assertEqual(dry["lights"], [])

    def test_entrance_opens_an_actual_wall_and_keeps_rooms_and_doors(self):
        from gravewright.maps.dungeons.verify import crosses
        for kind in ("dungeon", "cave", "hybrid", "temple", "catacombs", "puzzle", "castle", "labyrinth"):
            for side in ("auto", "north", "south", "east", "west"):
                with self.subTest(kind=kind, side=side):
                    original, _ = self.build(kind)
                    parts, report = self.build(kind, entrance=side)
                    entry = report["entrance"]
                    self.assertIsNotNone(entry)
                    self.assertEqual(parts["rooms"], original["rooms"])
                    self.assertEqual(parts["doors"], original["doors"])
                    dx, dy = {"north": (0, 1), "south": (0, 1), "east": (1, 0), "west": (1, 0)}[entry["side"]]
                    start = (entry["x"] - dx * .6, entry["y"] - dy * .6)
                    end = (entry["x"] + dx * .6, entry["y"] + dy * .6)
                    self.assertFalse(any(crosses(start, end, (wall["x1"], wall["y1"]), (wall["x2"], wall["y2"])) for wall in parts["walls"]))
                    self.assertTrue(any(crosses(start, end, (wall["x1"], wall["y1"]), (wall["x2"], wall["y2"])) for wall in original["walls"]))

    def test_options_are_deterministic_and_omitted_water_has_no_effect(self):
        value = dict(waterPercent=30, seed="coverage stability")
        self.assertEqual(self.build("forest", **value), self.build("forest", **value))
        parts, report = self.build("forest", **value, omit=["water"])
        self.assertEqual(report["waterPercent"], 0)
        self.assertFalse(any(row.get("name") == "Water" for row in parts["floors"]))


    @staticmethod
    def covers(floor, point):
        x, y = (point[0] - floor["x"]) / floor["width"], (point[1] - floor["y"]) / floor["height"]
        if not 0 <= x <= 1 or not 0 <= y <= 1:
            return False
        shape = floor.get("shape")
        if not shape:
            return True
        def inside(ring):
            hits = 0
            for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
                if (ay > y) != (by > y) and x < ax + (bx - ax) * (y - ay) / (by - ay):
                    hits += 1
            return hits % 2 == 1
        return any(inside(ring) for ring in shape["contours"]) and not any(inside(ring) for ring in shape.get("cuts", []))

    def test_entrance_styles_reach_the_selected_edge_on_painted_walkable_paths(self):
        from gravewright.maps.dungeons.verify import crosses
        for kind in ("dungeon", "cave", "castle", "puzzle"):
            for style in ("path", "stairs", "bridge"):
                for side in ("north", "south", "east", "west"):
                    with self.subTest(kind=kind, style=style, side=side):
                        parts, report = self.build(kind, entrance=side, entranceStyle=style)
                        path = report["entrance"]["path"]
                        self.assertEqual(report["entrance"]["style"], style)
                        expected = {"north": (1, 0), "south": (1, 30), "east": (0, 40), "west": (0, 0)}[side]
                        self.assertEqual(path[-1][expected[0]], expected[1])
                        floors = [row for row in parts["floors"] if row.get("name") == "Entrance approach"]
                        self.assertTrue(floors)
                        for a, b in zip(path, path[1:]):
                            midpoint = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                            self.assertTrue(any(self.covers(row, midpoint) for row in floors), midpoint)
                            self.assertFalse(any(crosses(a, b, (row["x1"], row["y1"]), (row["x2"], row["y2"]))
                                                 for row in parts["walls"]), (a, b))
                        self.assertEqual(len(parts["elements"]), sum(len(parts[key]) for key in
                                         ("floors", "walls", "doors", "decorations", "lights", "regions")))

    def test_rounded_shores_preserve_measured_area_and_shading_is_optional(self):
        detailed, report = self.build("forest", waterPercent=35)
        plain, plain_report = self.build("forest", waterPercent=35, waterBanks=False, waterDepth=False)
        names = {floor.get("name") for floor in detailed["floors"]}
        self.assertTrue({"Bank", "Water", "Deep water"} <= names)
        self.assertFalse({"Bank", "Deep water"} & {floor.get("name") for floor in plain["floors"]})
        water = [floor for floor in detailed["floors"] if floor.get("name") == "Water"]
        self.assertEqual(water, [floor for floor in plain["floors"] if floor.get("name") == "Water"])
        self.assertEqual(report["waterPercent"], plain_report["waterPercent"])
        self.assertAlmostEqual(report["waterPercent"], 35, delta=.1)
        points = [(floor["x"] + x * floor["width"], floor["y"] + y * floor["height"])
                  for floor in water for ring in floor["shape"]["contours"] for x, y in ring]
        self.assertTrue(any(abs(x - round(x)) > .05 and abs(y - round(y)) > .05 for x, y in points))

    def test_dry_routes_remain_connected_in_the_rendered_terrain(self):
        from gravewright.maps.dungeons.verify import _blocker, _blocking
        parts, report = self.build("forest", waterPercent=100, dryRoutes=True)
        self.assertTrue(report["warnings"])
        self.assert_dry_connections(parts, report, _blocker, _blocking)
        asset = "00000000-0000-0000-0000-000000000002"
        parts, report = self.build("forest", waterPercent=40, dryRoutes=True,
                                  theme={"tree": {"assetId": asset}, "rock": {"assetId": asset}},
                                  assets=[{"assetId": asset, "role": "decoration"}], dimensions={asset: (64, 96)})
        self.assertTrue(parts["decorations"])
        self.assert_dry_connections(parts, report, _blocker, _blocking)

    def assert_dry_connections(self, parts, report, blocker, blocking):
        self.assertGreater(report["dryRouteCells"], 0)
        self.assertLess(report["waterPercent"], 100)
        water = [row for row in parts["floors"] if row.get("name") == "Water"]
        goals = {(int(row["x"]), int(row["y"])) for row in parts["lights"]}
        dry = {(x, y) for y in range(36) for x in range(48)
               if not any(self.covers(row, (x + .5, y + .5)) for row in water)}
        start = min(goals)
        reached, queue = {start}, [start]
        blocked = blocker(blocking(parts["walls"]))
        while queue:
            x, y = queue.pop()
            for other in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if other in dry and other not in reached and not blocked((x, y), other):
                    reached.add(other); queue.append(other)
        self.assertTrue(goals <= reached, goals - reached)

    def test_bridge_and_ford_crossings_connect_room_routes_without_removing_water(self):
        for style, prefix in (("bridge", "Bridge "), ("ford", "Shallow crossing ")):
            with self.subTest(style=style):
                parts, report = self.build("forest", waterPercent=100, waterCrossings=style)
                self.assertGreater(report["crossings"], 0)
                self.assertEqual(report["waterPercent"], 100)
                floors = [row for row in parts["floors"] if row.get("name", "").startswith(prefix)]
                for light in parts["lights"]:
                    self.assertTrue(any(self.covers(row, (light["x"], light["y"])) for row in floors))
        plain, report = self.build("forest", waterPercent=100, waterCrossings="none")
        self.assertEqual(report["crossings"], 0)
        self.assertFalse(any(row.get("name", "").startswith(("Bridge ", "Shallow crossing ")) for row in plain["floors"]))
