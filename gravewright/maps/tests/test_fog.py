"""Nothing under the GM's manual fog reaches a player; the GM still receives all of it."""
import json
import uuid
from io import BytesIO
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.test import Client, SimpleTestCase, TestCase
from PIL import Image

from gravewright.actors.models import Actor
from gravewright.cards.models import Card, Deck
from gravewright.chat.services import history
from gravewright.combat.models import Encounter
from gravewright.maps import fog, library_services, objects
from gravewright.maps import services as maps
from gravewright.maps.models import MapAsset, SceneObject, SceneState, Tile
from gravewright.maps.services import member
from gravewright.table import domain
from gravewright.table.tests import test_modules as fixtures
from gravewright.tokens import services as tokens
from gravewright.tokens import visibility
from gravewright.tokens.models import Token


def square(x, y, size, mode="reveal"):
    return {"mode": mode, "shape": "square",
            "geom": {"center_x_cells": x, "center_y_cells": y, "size_cells": size}}


def circle(x, y, radius, mode="reveal"):
    return {"mode": mode, "shape": "circle",
            "geom": {"center_x_cells": x, "center_y_cells": y, "radius_cells": radius}}


class RasterTests(SimpleTestCase):
    """The scene is ten by ten cells of 100 pixels."""

    def raster(self, ops, baseline="hide", cache=None, key="scene"):
        return (cache or fog.FogCache()).get(key, (100, 1000, 1000), baseline, ops)

    def test_later_strokes_win(self):
        shown = self.raster([square(5, 5, 4), square(5, 5, 2, "hide")])
        self.assertEqual([shown.point(x, 500) for x in (100, 350, 500, 650, 900)], [False, True, False, True, False])

    def test_a_square_covers_only_its_own_cells(self):
        shown = self.raster([square(1.5, 1.5, 1)])
        self.assertTrue(shown.box(100, 100, 200, 200))
        for x, y in ((0, 100), (200, 100), (100, 0), (100, 200)):
            self.assertFalse(shown.box(x, y, x + 100, y + 100), (x, y))

    def test_a_self_crossing_polygon_is_filled_as_on_the_board(self):
        star = [[5, 0], [8, 10], [0, 4], [10, 4], [2, 10]]
        shown = self.raster([{"mode": "reveal", "shape": "polygon", "geom": {"points_cells": star}}])
        self.assertTrue(shown.point(500, 500))
        self.assertFalse(shown.point(10, 10))

    def test_strokes_added_one_by_one_equal_the_whole_list(self):
        ops = [circle(3, 3, 2), square(4, 4, 2, "hide"), circle(5, 5, 1), square(8, 2, 3)]
        cache = fog.FogCache()
        for count in range(1, len(ops) + 1):
            grown = self.raster(ops[:count], cache=cache)
        whole = self.raster(ops)
        self.assertTrue((grown.revealed == whole.revealed).all())
        shorter = self.raster(ops[:2], cache=cache)
        self.assertTrue((shorter.revealed == self.raster(ops[:2]).revealed).all())

    def test_players_receive_only_strokes_that_shape_what_they_see(self):
        secret, kept, bite = square(8, 8, 2, "hide"), square(3, 3, 4), square(4, 4, 1, "hide")
        erased = square(8, 2, 2)
        ops = [secret, erased, square(8, 2, 3, "hide"), kept, bite]
        shown = self.raster(ops)
        self.assertEqual(shown.ops, [kept, bite])
        self.assertTrue((self.raster(shown.ops).revealed == shown.revealed).all())

    def test_a_segment_is_cut_into_its_uncovered_stretches(self):
        shown = self.raster([square(2, 5, 2), square(7, 5, 2)])
        spans = shown.spans(0, 500, 1000, 500)
        self.assertEqual(len(spans), 2)
        for span, expected in zip(spans, ((.1, .3), (.6, .8)), strict=True):
            for value, wanted in zip(span, expected, strict=True):
                self.assertAlmostEqual(value, wanted, delta=.005)


class FogScene:
    """Everything is covered except the four cells around the player's token at (1, 1)."""
    base_setup = fixtures.TableModuleTests.setUp

    def setUp(self):
        self.base_setup()
        self.state = SceneState.objects.create(
            scene=self.scene, lighting={"mode": "manual", "darkness": 0, "lights_out": False})
        self.paint(square(1.5, 1.5, 3))
        self.cell = tokens.geometry(self.scene)[0]
        Token.objects.filter(pk=self.token.pk).update(grid_x=1, grid_y=1)
        self.token.refresh_from_db()
        self.who, self.master = (member(self.campaign.pk, user.pk) for user in (self.player, self.gm))
        self.far = 8 * self.cell

    def paint(self, *ops, **fields):
        self.state.fog = {"enabled": True, "baseline": "hide_all", "version": 2, "ops": list(ops), **fields}
        self.state.save()

    def piece(self, name, x, y=1, **fields):
        actor = Actor.objects.create(campaign=self.campaign, name=name, data=fixtures.normalize(
            {"token": {"size": 1, "display": {"name": True}}}))
        return Token.objects.create(scene=self.scene, actor=actor, grid_x=x, grid_y=y, **fields)

    def place(self, token, x):
        Token.objects.filter(pk=token.pk).update(grid_x=x)

    def thing(self, _kind, **data):
        return SceneObject.objects.create(scene=self.scene, kind=_kind, data=data)

    def wall(self, x1, x2, **fields):
        return self.thing("walls", **objects.wall({"x1": x1, "y1": self.cell, "x2": x2, "y2": self.cell, **fields},
                                                  campaign_id=self.campaign.pk, scene_id=self.scene.pk))

    def layers(self, who=None):
        who = who or self.who
        return objects.layer_state(maps.scene(str(self.scene.pk), who), who)

    def get(self, path, user=None):
        client = Client()
        client.force_login(user or self.player)
        response = client.get(path)
        return response.status_code, (b"".join(response) if response.streaming else response.content)


class TokenTests(FogScene, TestCase):
    def sent(self, who=None):
        return {row["id"] for row in tokens.rows(self.scene, who or self.who)}

    def test_covered_tokens_are_not_sent_even_to_their_owner(self):
        foe = self.piece("Foe", 8)
        self.assertEqual(self.sent(), {str(self.token.pk)})
        self.place(self.token, 8)
        self.assertEqual(self.sent(), set())
        self.assertEqual(self.sent(self.master), {str(self.token.pk), str(foe.pk)})
        with self.assertRaises(maps.MapError):
            tokens.get(str(self.token.pk), self.who)

    def test_a_token_partly_uncovered_is_sent(self):
        foe = self.piece("Foe", 2)
        self.assertIn(str(foe.pk), self.sent())
        self.place(foe, 3)
        self.assertNotIn(str(foe.pk), self.sent())

    def test_a_drag_is_followed_only_between_uncovered_places(self):
        foe = self.piece("Foe", 2)
        moved = [{"id": str(foe.pk), "gridX": x, "gridY": 1} for x in (0, 8)]
        self.assertEqual(visibility.followed(self.scene, self.who, moved), moved[:1])
        self.assertEqual(visibility.followed(self.scene, self.master, moved), moved)

    def test_the_fog_only_counts_while_the_board_paints_it(self):
        foe = self.piece("Foe", 8)
        both = {str(self.token.pk), str(foe.pk)}
        self.paint(enabled=False)
        self.assertEqual(self.sent(), both)
        self.paint()
        self.assertEqual(self.sent(), set())
        self.state.lighting = {**self.state.lighting, "mode": "dynamic"}
        self.state.save()
        self.assertEqual(self.sent(), both)

    def test_a_failure_sends_no_token(self):
        with patch.object(fog, "current", side_effect=ValueError("synthetic")), \
                self.assertLogs("gravewright.tokens.visibility", "ERROR"):
            self.assertEqual(visibility.allowed(self.scene, self.who), set())
            self.assertEqual(visibility.marked(self.scene, self.master), frozenset())


class TurnOrderTests(FogScene, TestCase):
    def setUp(self):
        super().setUp()
        self.foe, self.last = self.piece("Foe", 8), self.piece("Last", 2)
        self.encounter = Encounter.objects.create(scene=self.scene, active=True, round=1, combatants=[
            {"tokenId": str(token.pk), "initiative": 20 - index, "hidden": False}
            for index, token in enumerate((self.token, self.foe, self.last))])

    def tracker(self, user):
        return domain.state(self.campaign.pk, user.pk, "combat", str(self.scene.pk))

    def names(self, user):
        return [row["name"] for row in self.tracker(user)["combatants"]]

    def test_a_participant_leaves_with_the_fog_and_returns_to_its_place(self):
        self.assertEqual(self.names(self.player), ["Hero", "Last"])
        sent = json.dumps(self.tracker(self.player), default=str)
        for secret in (self.foe.pk, self.foe.actor_id, "Foe", "under_fog"):
            self.assertNotIn(str(secret), sent)
        self.assertEqual([row["position"] for row in self.tracker(self.player)["combatants"]], [1, 2])
        self.place(self.foe, 1)
        self.assertEqual(self.names(self.player), ["Hero", "Foe", "Last"])
        self.place(self.foe, 8)
        self.assertEqual(self.names(self.player), ["Hero", "Last"])

    def test_the_turn_of_a_covered_participant_does_not_name_it(self):
        Encounter.objects.filter(pk=self.encounter.pk).update(turn=1)
        state = self.tracker(self.player)
        self.assertNotIn(str(self.foe.pk), json.dumps(state, default=str))
        self.assertEqual([row["name"] for row in state["combatants"] if row["is_current"]], ["Hero"])

    def test_a_public_initiative_roll_does_not_announce_a_covered_participant(self):
        def entry(token):
            token.refresh_from_db()
            return {"tokenId": str(token.pk), "expression": "1d1+3", "visibility": "public",
                    "source": {"actorVersion": token.actor.version, "tokenVersion": token.version, "sheetVersion":
                               token.actor.sheet_version if token.linked else token.sheet_version}}
        self.encounter.refresh_from_db()
        domain.command(self.campaign.pk, self.gm.pk, "combat", "roll-initiative-batch", {
            "sceneId": str(self.scene.pk), "version": self.encounter.version, "label": "Initiative",
            "entries": [entry(self.foe), entry(self.last)]}, uuid.uuid4())
        seen = json.dumps(history(self.campaign.pk, self.player.pk, str(self.scene.pk)), default=str)
        self.assertIn("Last", seen)
        self.assertNotIn("Foe", seen)

    def test_the_players_own_character_leaves_too(self):
        self.place(self.token, 8)
        self.assertEqual(self.names(self.player), ["Last"])

    def test_the_gm_sees_everyone_and_who_is_covered(self):
        rows = self.tracker(self.gm)["combatants"]
        self.assertEqual([(row["name"], row["under_fog"]) for row in rows],
                         [("Hero", False), ("Foe", True), ("Last", False)])


class ObjectTests(FogScene, TestCase):
    def test_covered_objects_are_not_sent(self):
        deck = Deck.objects.create(campaign=self.campaign, name="Deck")
        place = {"x": self.far, "y": self.far}
        self.thing("lights", **objects.light({**place, "enabled": True}))
        near = self.thing("lights", **objects.light({"x": self.cell, "y": self.cell, "enabled": True}))
        Card.objects.create(deck=deck, name="Card", zone="scene", scene=self.scene, revealed=True, **place)
        self.wall(self.far, self.far + self.cell, kind="door")
        state = self.layers()
        self.assertEqual([row["id"] for row in state["lights"]], [str(near.pk)])
        self.assertEqual((state["cards"], state["walls"]), ([], []))
        whole = self.layers(self.master)
        self.assertEqual([len(whole[kind]) for kind in ("lights", "cards", "walls")], [2, 1, 1])

    def test_a_wall_ends_where_the_fog_begins(self):
        wall = self.wall(0, self.far)
        [row] = self.layers()["walls"]
        self.assertEqual(row["id"], str(wall.pk))
        self.assertAlmostEqual(row["x2"], 3 * self.cell, delta=2)
        self.assertEqual(self.layers(self.master)["walls"][0]["x2"], self.far)

    def test_a_covered_door_answers_like_a_wall(self):
        messages = []
        for kind, x in (("door", self.far), ("wall", self.far)):
            row = self.wall(x, x + self.cell, kind=kind)
            with self.assertRaises(maps.MapError) as caught:
                domain.command(self.campaign.pk, self.player.pk, "layers", "door",
                               {"mapId": str(self.scene.pk), "id": str(row.pk), "state": "open", "version": 1}, uuid.uuid4())
            messages.append(str(caught.exception))
        self.assertEqual(messages[0], messages[1])


class PixelTests(FogScene, TestCase):
    def picture(self, x, y, width, height, **data):
        out = BytesIO()
        Image.new("RGBA", (width, height), "red").save(out, "PNG")
        asset = MapAsset(campaign=self.campaign, name="Art.png", width=width, height=height)
        asset.file.save("art.png", ContentFile(out.getvalue()))
        asset.save()
        path = f"/game/map-assets/{asset.pk}"
        self.thing("images", asset_id=str(asset.pk), src=path, x=x, y=y, rotation=0, scale=1, z_index=0,
                   layer="map-image-layer", natural_width=width, natural_height=height, **data)
        return asset, path

    def test_a_covered_image_is_unknown_to_the_player(self):
        asset, path = self.picture(self.far, self.far, 40, 40)
        self.assertEqual(self.layers()["images"], [])
        self.assertEqual(self.get(path)[0], 404)
        self.assertNotIn(str(asset.pk), json.dumps(library_services.state(self.campaign.pk, self.player.pk), default=str))
        self.assertEqual(self.get(path, self.gm)[0], 200)

    def test_an_image_crossing_the_edge_loses_its_covered_pixels(self):
        edge = 3 * self.cell
        _, path = self.picture(edge, self.cell, 80, 40)
        [row] = self.layers()["images"]
        self.assertTrue(row["src"].startswith(path + "?fog="))
        status, raw = self.get(row["src"])
        self.assertEqual(status, 200)
        with Image.open(BytesIO(raw)) as image:
            self.assertEqual(image.size, (80, 40))
            self.assertEqual(image.convert("RGBA").getpixel((10, 20)), (255, 0, 0, 255))
            self.assertEqual(image.convert("RGBA").getpixel((70, 20)), (0, 0, 0, 0))
        self.assertEqual(self.layers(self.master)["images"][0]["src"], path)

    def test_a_tile_arrives_black_under_the_fog(self):
        out = BytesIO()
        Image.new("RGB", (512, 512), "white").save(out, "WEBP")
        for x in (0, 1):
            row = Tile(scene=self.scene, lod=0, x=x, y=0, byte_size=1)
            row.file.save("tile.webp", ContentFile(out.getvalue()))
            row.save()
        path = f"/api/maps/{self.scene.pk}/tiles/0/%d/0.webp"

        def pixels(x, user):
            status, raw = self.get(path % x, user)
            self.assertEqual(status, 200)
            with Image.open(BytesIO(raw)) as image:
                return image.convert("RGB")
        near = pixels(0, self.player)
        self.assertEqual(near.getpixel((self.cell, self.cell)), (255, 255, 255))
        self.assertEqual(near.getpixel((4 * self.cell, self.cell)), (0, 0, 0))
        self.assertEqual(pixels(1, self.player).getextrema(), ((0, 0),) * 3)
        self.assertEqual(pixels(1, self.gm).getextrema(), ((255, 255),) * 3)
