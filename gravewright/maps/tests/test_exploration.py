"""Players receive nothing of unknown cells, terrain of sighted ones and the rest of explored ones."""
import json
import uuid
from io import BytesIO

from django.core.files.base import ContentFile
from django.test import Client, SimpleTestCase, TestCase
from PIL import Image

from gravewright.actors.models import Actor
from gravewright.administration.archives import export_campaign, import_campaign
from gravewright.combat.models import Encounter
from gravewright.combat.services import state as combat
from gravewright.compendiums.graph import select
from gravewright.maps import exploration, fog, hexcrawl, hexgrid, objects
from gravewright.maps import services as maps
from gravewright.maps.models import Exploration, SceneObject, SceneState, Tile
from gravewright.maps.services import member
from gravewright.table.tests import test_modules as fixtures
from gravewright.tokens import services as tokens
from gravewright.tokens import visibility
from gravewright.tokens.models import Token

GRIDS = ("square", "hex-vertical", "hex-horizontal")


class CellTests(SimpleTestCase):
    def test_a_token_is_in_the_cells_it_covers(self):
        self.assertEqual(exploration.footprint("square", 1, 3, 2), {(3, 2)})
        self.assertEqual(exploration.footprint("square", 2, 3, 2), {(3, 2), (4, 2), (3, 3), (4, 3)})
        self.assertEqual(exploration.footprint("square", .5, 3.5, 2), {(3, 2)})
        for kind in hexgrid.HEX_TYPES:
            x, y = hexgrid.center(kind, 2, 1)
            self.assertEqual(exploration.footprint(kind, 1, x - .5, y - .5), {(2, 1)})

    def test_a_walk_crosses_every_cell_between_its_places(self):
        self.assertEqual(exploration.crossed("square", 1, [(0, 0), (3, 0), (3, 2)]),
                         {(0, 0), (1, 0), (2, 0), (3, 0), (3, 1), (3, 2)})
        for kind in hexgrid.HEX_TYPES:
            ends = [tuple(value - .5 for value in hexgrid.center(kind, q, 0)) for q in (0, 3)]
            self.assertEqual(exploration.crossed(kind, 1, ends), {(q, 0) for q in range(4)})

    def test_an_endless_walk_records_only_its_ends(self):
        self.assertEqual(exploration.crossed("square", 1, [(0, 0), (9000, 0)]), {(0, 0), (9000, 0)})

    def test_the_cells_around(self):
        self.assertEqual(len(exploration.around("square", {(5, 5)}, 1)), 9)
        self.assertEqual(exploration.around("hex-vertical", {(5, 5)}, 1),
                         {(5, 5), (6, 5), (5, 6), (4, 6), (4, 5), (5, 4), (6, 4)})
        self.assertEqual(len(exploration.around("hex-vertical", {(5, 5)}, 2)), 19)
        self.assertEqual(exploration.around("square", {(5, 5)}, 0), {(5, 5)})


class RasterTests(SimpleTestCase):
    def test_cells_added_one_by_one_equal_the_whole_record(self):
        for kind in GRIDS:
            ground, kept = (kind, 50, 10, 5, 600, 500), exploration.Rasters()
            steps = [([[1, 1, 1]], [[1, 2, 3]]), ([[1, 1, 2]], [[1, 3, 3], [2, 0, 4]]), ([[1, 1, 2], [2, 0, 0]], [[1, 3, 3], [2, 1, 4]])]
            for runs in steps:
                grown = kept.get("scene", ground, runs)
            whole = exploration.Rasters().get("scene", ground, steps[-1])
            self.assertEqual(grown["core"].tobytes(), whole["core"].tobytes())
            hidden = kept.get("scene", ground, ([[1, 1, 1]], []))
            self.assertEqual(hidden["known"].tobytes(),
                             exploration.Rasters().get("scene", ground, ([[1, 1, 1]], []))["known"].tobytes())

    def test_the_picture_of_a_cell_is_the_cell(self):
        for kind in GRIDS:
            entry = exploration.Rasters().get("scene", (kind, 50, 0, 0, 600, 500), ([[2, 3, 3]], []))
            for x in range(3, 600, 7):
                for y in range(3, 500, 7):
                    at = (x // 50, y // 50) if kind == "square" else hexgrid.at(kind, x / 50, y / 50)
                    near = [(x + dx, y + dy) for dx in (-2, 2) for dy in (-2, 2)]
                    cells = {(a // 50, b // 50) if kind == "square" else hexgrid.at(kind, a / 50, b / 50) for a, b in near}
                    if cells == {at}:  # Away from the border, where one pixel may belong to either side.
                        self.assertEqual(entry["known"].getpixel((x, y)) == 2, at == (3, 2), (kind, x, y))


class ExplorationScene:
    base_setup = fixtures.TableModuleTests.setUp

    def setUp(self):
        self.base_setup()
        self.scene.settings = {**self.scene.settings, "gridType": self.kind, "gridSize": 10, "imageScale": 1}
        self.scene.width = self.scene.height = 200
        self.scene.save()
        self.who, self.master = (member(self.campaign.pk, user.pk) for user in (self.player, self.gm))
        self.move_to(self.token, 2, 2)
        self.op("exploration", enabled=True)

    def place(self, q, r):
        """The top left corner of a token of size one on a cell."""
        if self.kind == "square":
            return q, r
        x, y = hexgrid.center(self.kind, q, r)
        return x - .5, y - .5

    def middle(self, q, r):
        x, y = self.place(q, r)
        return (x + .5) * 10, (y + .5) * 10

    def move_to(self, token, q, r):
        x, y = self.place(q, r)
        Token.objects.filter(pk=token.pk).update(grid_x=x, grid_y=y)
        token.refresh_from_db()

    def op(self, op, user=None, **data):
        result = maps.command(self.campaign.pk, (user or self.gm).pk, "hexes",
                              {"mapId": str(self.scene.pk), "op": op, **data}, uuid.uuid4())
        self.scene.refresh_from_db()
        return result

    def walk(self, q, r, user=None):
        self.token.refresh_from_db()
        x, y = self.place(q, r)
        return tokens.command(self.campaign.pk, (user or self.player).pk, "move", {
            "mapId": str(self.scene.pk), "id": str(self.token.pk), "gridX": x, "gridY": y,
            "version": self.token.version}, uuid.uuid4())

    def known(self):
        held = Exploration.objects.get(scene=self.scene).cells.get("square" if self.kind == "square" else "hex", {})
        return tuple(hexcrawl.decode(held.get(key, [])) for key in ("explored", "sighted"))

    def state(self, who=None):
        return objects.layer_state(self.scene, who or self.who)

    def monster(self, q, r, name="Hidden ogre"):
        actor = Actor.objects.create(campaign=self.campaign, name=name, data=fixtures.normalize(
            {"token": {"size": 1, "display": {"name": True}}}))
        x, y = self.place(q, r)
        return Token.objects.create(scene=self.scene, actor=actor, grid_x=x, grid_y=y)

    def add(self, layer_kind, **data):
        return SceneObject.objects.create(scene=self.scene, kind=layer_kind, data=data)


class ExplorationRules(ExplorationScene):
    def test_turning_it_on_starts_where_the_party_stands(self):
        explored, sighted = self.known()
        self.assertEqual(explored, {(2, 2)})
        self.assertEqual(len(sighted), 8 if self.kind == "square" else 6)
        self.assertEqual(self.state()["exploration"], {
            "enabled": True, "explored": [[2, 2, 2]], "sighted": hexcrawl.encode(sighted), "regions": [], "places": []})
        self.assertEqual(self.state(self.master)["exploration"]["sight"], 1)

    def test_a_player_explores_by_walking(self):
        self.walk(5, 2)
        explored, sighted = self.known()
        self.assertEqual(explored, {(2, 2), (3, 2), (4, 2), (5, 2)})
        self.assertIn((6, 2), sighted)
        self.assertNotIn((7, 2), sighted)

    def test_the_sight_range_and_the_automatic_record_are_the_gms_choice(self):
        self.op("exploration", sight=3)
        self.walk(3, 2)
        self.assertIn((6, 2), self.known()[1])
        self.op("exploration", moving=False)
        before = self.known()
        self.walk(9, 2)
        self.assertEqual(self.known(), before)
        for data in ({"sight": 11}, {"sight": "1"}, {"moving": 1}, {"enabled": "yes"}):
            with self.assertRaises(maps.MapError):
                self.op("exploration", **data)

    def test_only_visible_characters_of_players_explore(self):
        ogre = self.monster(10, 2)
        before = self.known()
        tokens.command(self.campaign.pk, self.gm.pk, "move", {"mapId": str(self.scene.pk), "id": str(ogre.pk),
            "gridX": ogre.grid_x + 1, "gridY": ogre.grid_y, "version": ogre.version}, uuid.uuid4())
        self.assertEqual(self.known(), before)
        Token.objects.filter(pk=self.token.pk).update(hidden=True)
        self.walk(4, 2, self.gm)
        self.assertEqual(self.known(), before)
        tokens.command(self.campaign.pk, self.gm.pk, "hidden", {
            "mapId": str(self.scene.pk), "tokenIds": [str(self.token.pk)], "hidden": False,
            "versions": {str(self.token.pk): Token.objects.get(pk=self.token.pk).version}}, uuid.uuid4())
        self.assertIn((4, 2), self.known()[0])

    def test_tokens_reach_players_only_on_explored_cells(self):
        near, sighted = self.monster(8, 2), self.monster(3, 2, "Watched ogre")
        self.assertEqual({row["id"] for row in tokens.rows(self.scene, self.who)}, {str(self.token.pk)})
        self.assertEqual(visibility.marked(self.scene, self.master), {near.pk, sighted.pk})
        self.op("explore", state="explored", cells=[[2, 8, 8]])
        self.assertIn(str(near.pk), {row["id"] for row in tokens.rows(self.scene, self.who)})
        self.op("explore", state="unknown", cells=[[2, 2, 2]])
        self.assertNotIn(str(self.token.pk), {row["id"] for row in tokens.rows(self.scene, self.who)})
        self.assertEqual(len(tokens.rows(self.scene, self.master)), 3)

    def test_a_drag_is_followed_only_over_explored_cells(self):
        ogre = self.monster(2, 2)
        for cell, shown in (((2, 2), True), ((3, 2), False), ((9, 2), False)):
            x, y = self.place(*cell)
            position = {"id": str(ogre.pk), "gridX": x, "gridY": y, "version": ogre.version}
            self.assertEqual(bool(tokens.motion_for(self.campaign.pk, self.player.pk, self.scene.pk, [position])), shown)

    def test_the_turn_order_leaves_out_who_is_not_on_an_explored_cell(self):
        ogre = self.monster(3, 2)
        Encounter.objects.create(scene=self.scene, active=True, round=1, turn=0, combatants=[
            {"id": str(uuid.uuid4()), "tokenId": str(row.pk), "actorId": str(row.actor_id), "initiative": 10, "name": "x"}
            for row in (ogre, self.token)])
        self.assertNotIn("Hidden ogre", json.dumps(combat(self.who, str(self.scene.pk)), default=str))
        self.assertEqual(len(combat(self.who, str(self.scene.pk))["combatants"]), 1)
        self.op("explore", state="explored", cells=[[2, 3, 3]])
        self.assertEqual(len(combat(self.who, str(self.scene.pk))["combatants"]), 2)

    def test_objects_reach_players_only_from_explored_cells(self):
        for cell in ((2, 2), (3, 2), (8, 2)):
            x, y = self.middle(*cell)
            self.add("images", name="chest", src="/x.png", layer="image-layer", x=x, y=y, scale=1,
                     natural_width=10, natural_height=10, rotation=0)
            self.add("lights", x=x, y=y, intensity=1, dim_radius=1, bright_radius=1, color="#ffffff", enabled=True)
        state = self.state()
        self.assertEqual([(row["x"], row["y"]) for row in state["images"]], [self.middle(2, 2)])
        self.assertEqual([(row["x"], row["y"]) for row in state["lights"]], [self.middle(2, 2)])
        self.assertEqual(len(self.state(self.master)["images"]), 3)

    def test_a_wall_on_the_border_of_an_explored_cell_stays_whole(self):
        if self.kind == "square":
            ax, ay, bx, by = 3, 2, 3, 3
        else:
            points = hexgrid.corners(self.kind, 2, 2)
            (ax, ay), (bx, by) = points[1], points[2]
        wall = {"kind": "wall", "door_state": "closed", "x1": ax * 10, "y1": ay * 10, "x2": bx * 10, "y2": by * 10}
        self.add("walls", **wall)
        self.add("walls", **{key: value + 90 if key in ("x1", "x2") else value for key, value in wall.items()})
        rows = self.state()["walls"]
        self.assertEqual([(row["x1"], row["y1"], row["x2"], row["y2"]) for row in rows],
                         [tuple(wall[key] for key in ("x1", "y1", "x2", "y2"))])

    def test_the_picture_of_unknown_cells_never_leaves_the_server(self):
        out = BytesIO()
        Image.new("RGB", (200, 200), (200, 40, 40)).save(out, "WEBP", lossless=True)
        Tile.objects.filter(scene=self.scene).delete()
        tile = Tile(scene=self.scene, lod=0, x=0, y=0)
        tile.file.save("tile.webp", ContentFile(out.getvalue()))
        client = Client()
        client.force_login(self.player)
        response = client.get(f"/api/maps/{self.scene.pk}/tiles/0/0/0.webp")
        self.assertEqual(response.status_code, 200)
        image = Image.open(BytesIO(b"".join(response) if response.streaming else response.content)).convert("RGB")
        for cell, shown in (((2, 2), True), ((3, 2), True), ((6, 2), False), ((3, 9), False)):
            self.assertEqual(image.getpixel(tuple(map(int, self.middle(*cell)))) != (0, 0, 0), shown, cell)

    def test_the_gm_corrects_the_record_by_hand(self):
        self.op("explore", state="explored", cells=[[2, 6, 8]])
        self.op("explore", state="sighted", cells=[[2, 7, 7]])
        self.op("explore", state="unknown", cells=[[2, 6, 6]])
        explored, sighted = self.known()
        self.assertEqual((explored & {(6, 2), (7, 2), (8, 2)}, sighted & {(6, 2), (7, 2), (8, 2)}), ({(8, 2)}, {(7, 2)}))
        self.op("explore", state="explored", all=True)
        whole = exploration.everything(self.scene)
        self.assertEqual(self.known(), (whole, set()))
        self.assertEqual(hexcrawl.inside(self.scene, exploration.around(self.kind, whole, 1)), whole)
        self.op("explore", state="unknown", all=True)
        self.assertEqual(self.known(), (set(), set()))
        for data in ({"state": "secret", "cells": []}, {"state": "explored"}, {"state": "explored", "cells": [[0, 0, 300_000]]}):
            with self.assertRaises(maps.MapError):
                self.op("explore", **data)
        with self.assertRaises(maps.MapError):
            self.op("explore", self.player, state="explored", all=True)

    def test_names_reach_players_only_when_shown_and_explored(self):
        region = self.op("region-create", name="Old wood", color="#112233", cells=[[2, 2, 6]])["region"]
        self.op("place-save", q=2, r=2, version=0, name="Lone oak", notes="A dryad", shown=False,
                points=[{"name": "Well", "shown": True}, {"name": "Secret door"}])
        self.op("place-save", q=6, r=2, version=0, name="Far tower", shown=True)
        sent = json.dumps(self.state(), default=str)
        for secret in ("Old wood", "Lone oak", "dryad", "Secret door", "Far tower"):
            self.assertNotIn(secret, sent)
        self.assertEqual(self.state()["exploration"]["places"], [{"q": 2, "r": 2, "name": "", "points": ["Well"]}])
        self.op("region-update", regionId=region["id"], version=1, shown=True)
        self.assertEqual(self.state()["exploration"]["regions"], [{"name": "Old wood", "color": "#112233", "cells": [[2, 2, 2]]}])
        self.op("explore", state="explored", cells=[[2, 6, 6]])
        self.assertEqual([row["name"] for row in self.state()["exploration"]["places"]], ["", "Far tower"])

    def test_the_manual_fog_still_covers_explored_cells(self):
        x, y = (value / 10 for value in self.middle(2, 2))
        state = SceneState.objects.create(scene=self.scene, lighting={"mode": "manual"}, fog={
            "enabled": True, "baseline": "reveal_all", "version": 2, "ops": [
                {"mode": "hide", "shape": "square", "geom": {"center_x_cells": x, "center_y_cells": y, "size_cells": 1.4}},
                {"mode": "hide", "shape": "square", "geom": {"center_x_cells": 15, "center_y_cells": 15, "size_cells": 1}}]})
        self.assertEqual(tokens.rows(self.scene, self.who), [])
        self.assertEqual(self.state()["fog"]["ops"], state.fog["ops"][:1])

    def test_a_dark_scene_keeps_its_own_rule_on_explored_cells(self):
        SceneState.objects.create(scene=self.scene, lighting={"mode": "dynamic", "darkness": 1, "lights_out": True})
        Token.objects.filter(pk=self.token.pk).update(vision_enabled=True, vision_range=2)
        self.op("explore", state="explored", cells=[[2, 3, 10]])
        near, far, unknown = self.monster(3, 2), self.monster(10, 2), self.monster(2, 3)
        shown = {row["id"] for row in tokens.rows(self.scene, self.who)}
        self.assertEqual(shown, {str(self.token.pk), str(near.pk)})

    def test_turning_it_off_keeps_the_record(self):
        before = self.known()
        self.op("exploration", enabled=False)
        self.assertIsNone(fog.over(self.scene, self.who))
        self.assertEqual(self.state()["exploration"], {"enabled": False})
        self.op("exploration", enabled=True)
        self.assertEqual(self.known(), before)
        self.assertNotIn("exploration", maps.view(self.scene))

    def test_a_character_placed_by_the_gm_starts_exploring(self):
        actor = Actor.objects.create(campaign=self.campaign, name="Scout", data=fixtures.normalize({"token": {"size": 1}}),
                                     permissions={str(self.player.pk): "owner"})
        x, y = self.place(9, 3)
        tokens.command(self.campaign.pk, self.gm.pk, "place", {
            "mapId": str(self.scene.pk), "actorId": str(actor.pk), "gridX": x, "gridY": y}, uuid.uuid4())
        self.assertIn((9, 3), self.known()[0])

    def test_a_campaign_copy_keeps_the_record_and_an_imported_scene_starts_unknown(self):
        copy = import_campaign(export_campaign(self.campaign), self.gm, "Copy")
        copied = Exploration.objects.get(scene__campaign=copy)
        self.assertEqual(copied.cells, Exploration.objects.get(scene=self.scene).cells)
        self.assertIs(copied.scene.settings["exploration"], True)
        rows = [{"model": "gravewright_maps.scene", "pk": str(self.scene.pk), "fields": {}},
                {"model": "gravewright_maps.exploration", "pk": str(self.scene.pk), "fields": {}}]
        self.assertEqual(select(rows, ("gravewright_maps.scene", str(self.scene.pk))), rows[:1])

    def test_archives_with_an_impossible_record_are_refused(self):
        fields = {"moving": True, "sight": 1, "cells": {"hex": {"explored": [[0, 0, 4]]}}}
        exploration.validate(fields)
        for change in ({"moving": 1}, {"sight": 99}, {"cells": []}, {"cells": {"oval": {}}},
                       {"cells": {"hex": {"secret": []}}}, {"cells": {"hex": {"explored": [[0, 4, 0]]}}}):
            with self.assertRaises(maps.MapError):
                exploration.validate({**fields, **change})


class SquareExplorationTests(ExplorationRules, TestCase):
    kind = "square"


class VerticalExplorationTests(ExplorationRules, TestCase):
    kind = "hex-vertical"


class HorizontalExplorationTests(ExplorationRules, TestCase):
    kind = "hex-horizontal"
