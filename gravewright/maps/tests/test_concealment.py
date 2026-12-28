"""Nothing the dark paints black reaches a player; what shows, or lights what shows, does."""
import json
import uuid
from io import BytesIO
from unittest.mock import patch

import numpy
from django.core.files.base import ContentFile
from django.test import Client, SimpleTestCase, TestCase, override_settings
from PIL import Image

from gravewright.cards.models import Card, Deck
from gravewright.maps import concealment, library_services, objects
from gravewright.maps import services as maps
from gravewright.maps.models import Broadcast, MapAsset, SceneObject
from gravewright.maps.services import member
from gravewright.table import domain
from gravewright.tokens import visibility
from gravewright.tokens.test_visibility import SightScene


class AreaTests(SimpleTestCase):
    """A raster of 200 by 200 with the left half in sight, up to a wall at 100."""

    def setUp(self):
        self.area = concealment._raster(200, 200, [numpy.array([[0, 0], [100, 0], [100, 200], [0, 200]], dtype=float)])

    @staticmethod
    def box(left, top, right, bottom):
        return [(left, top), (right, top), (right, bottom), (left, bottom)]

    def test_what_only_touches_the_wall_from_behind_is_out_of_sight(self):
        self.assertFalse(self.area.meets(self.box(100, 50, 140, 90)))
        self.assertTrue(self.area.meets(self.box(90, 50, 140, 90)))
        self.assertFalse(self.area.meets(self.box(130, 50, 140, 90)))

    def test_a_tiny_object_counts_by_its_middle(self):
        self.assertTrue(self.area.meets(self.box(50, 50, 53, 53)))
        self.assertFalse(self.area.meets(self.box(100, 50, 103, 53)))

    def test_a_door_borders_the_sight_that_ends_at_it(self):
        self.assertTrue(self.area.beside(100, 50, 100, 90))
        self.assertFalse(self.area.beside(110, 50, 110, 90))
        # Perpendicular doors on each side, both ending at the same visible wall.
        self.assertTrue(self.area.beside(60, 50, 100, 50))
        self.assertFalse(self.area.beside(100, 50, 140, 50))

    def test_a_hairline_opening_uncovers_nothing(self):
        area = concealment._raster(200, 200, [numpy.array([[0, 100], [200, 100], [200, 100.2]], dtype=float)])
        self.assertTrue(area.revealed.any())
        self.assertFalse(area.meets(self.box(120, 80, 160, 120)))
        self.assertFalse(area.beside(150, 50, 150, 150))


class DarkScene(SightScene):
    """The player stands at column 1 and a wall at column 3 ends their sight."""

    def setUp(self):
        super().setUp()
        self.wall(3)
        self.master = member(self.campaign.pk, self.gm.pk)

    def layers(self, who=None):
        who = who or self.who
        return json.loads(json.dumps(objects.layer_state(maps.scene(str(self.scene.pk), who), who), default=str))

    def ids(self, kind, who=None):
        rows = self.layers(who)[kind]
        return {row["id"] for row in (rows["rows"] if kind == "drawings" else rows)}

    def put(self, _kind, **data):
        return SceneObject.objects.create(scene=self.scene, kind=_kind, data=data)

    def lamp(self, column, **fields):
        return self.put("lights", **objects.light({"x": column * self.cell, "y": 1.5 * self.cell,
                                                   "bright_radius": 1, "dim_radius": 2, **fields}))

    def picture(self, column, **fields):
        out = BytesIO()
        Image.new("RGB", (8, 8), "#cc2222").save(out, "PNG")
        asset = MapAsset(campaign=self.campaign, name="Mimic.png", width=8, height=8)
        asset.file.save("a.png", ContentFile(out.getvalue()))
        asset.save()
        size = self.cell / 2
        return asset, self.put("images", asset_id=str(asset.pk), src=f"/game/map-assets/{asset.pk}", rotation=0,
                               x=column * self.cell, y=1.5 * self.cell, scale=1, z_index=0, layer="map-image-layer",
                               **{"natural_width": size, "natural_height": size, **fields})


class ObjectTests(DarkScene, TestCase):
    def test_objects_behind_the_wall_are_not_sent(self):
        near, far = {}, {}
        for found, column in ((near, 2), (far, 5)):
            found["images"] = self.picture(column)[1]
            found["lights"] = self.lamp(column)
            found["particles"] = self.put("particles", x=column * self.cell, y=1.5 * self.cell, kind="ember", scale=1,
                                          enabled=True, color="#ff9040")
            found["shaders"] = self.put("shaders", x=column * self.cell, y=1.5 * self.cell, radius=1, enabled=True,
                                        color="#ff9040", source="")
            found["zones"] = self.put("zones", enabled=True, audience={"kind": "campaign"}, geometry={
                "shape": "circle", "x": column * self.cell, "y": 1.5 * self.cell, "radius": self.cell / 2})
        for kind in near:
            with self.subTest(kind=kind):
                self.assertEqual(self.ids(kind), {str(near[kind].pk)})
                self.assertEqual(self.ids(kind, self.master), {str(near[kind].pk), str(far[kind].pk)})

    def test_furniture_against_the_far_side_of_the_wall_is_not_sent(self):
        _, item = self.picture(3.25)
        self.assertNotIn(str(item.pk), self.ids("images"))

    def test_cards_out_of_sight_are_absent_from_the_board_and_from_the_card_panel(self):
        deck = Deck.objects.create(campaign=self.campaign, name="Tarot")
        for name, column in (("Moon", 2), ("Tower", 5)):
            Card.objects.create(deck=deck, name=name, zone="scene", scene=self.scene, revealed=True,
                                x=column * self.cell, y=1.5 * self.cell)
        self.assertEqual([row["name"] for row in self.layers()["cards"]], ["Moon"])
        panel = domain.state(self.campaign.pk, self.player.pk, "cards", str(self.scene.pk))
        self.assertEqual([row["name"] for row in panel["cards"]], ["Moon"])
        self.assertEqual(len(self.layers(self.master)["cards"]), 2)

    def test_the_glow_of_an_unseen_lamp_is_sent_only_while_it_reaches_what_is_seen(self):
        self.token.vision_range = 1
        self.token.save()
        SceneObject.objects.filter(kind="walls").delete()
        glow, far = self.lamp(4, dim_radius=2), self.lamp(9, dim_radius=2)
        self.assertEqual(self.ids("lights"), {str(glow.pk)})
        self.wall(3)
        self.assertEqual(self.ids("lights"), set())
        self.assertTrue(far.pk)

    def test_a_shared_light_uncovers_its_surroundings(self):
        _, item = self.picture(5)
        self.assertNotIn(str(item.pk), self.ids("images"))
        lamp = self.lamp(5, provides_vision=True)
        self.assertIn(str(item.pk), self.ids("images"))
        self.assertEqual(self.ids("lights"), {str(lamp.pk)})

    def test_a_scene_wide_shader_and_generated_floors_stay(self):
        rain = self.put("shaders", x=9 * self.cell, y=0, radius=0, enabled=True, color="#ffffff", source="")
        _, floor = self.picture(6, surfacePlane={"group": "g"})
        self.assertIn(str(rain.pk), self.ids("shaders"))
        self.assertIn(str(floor.pk), self.ids("images"))

    def test_the_dark_hides_nothing_while_it_is_not_total(self):
        _, item = self.picture(5)
        for change in ({"darkness": .5}, {"darkness": 1, "lights_out": False}, {"lights_out": True, "mode": "none"}):
            self.light(**change)
            with self.subTest(**change):
                self.assertIn(str(item.pk), self.ids("images"))
        self.light(mode="dynamic", darkness=1)
        self.assertNotIn(str(item.pk), self.ids("images"))
        with override_settings(TOKEN_SIGHT_ENABLED=False):
            self.assertIn(str(item.pk), self.ids("images"))

    def test_a_failed_calculation_sends_no_object(self):
        _, item = self.picture(2)
        door = self.wall(6, kind="door")
        for target in ("in_sight", "_image"):
            broken = (patch.object(visibility, "view", side_effect=RuntimeError) if target == "in_sight"
                      else patch.object(concealment, target, side_effect=RuntimeError))
            with self.subTest(target=target), broken, self.assertLogs("gravewright.tokens.visibility", "ERROR"):
                state = self.layers()
                self.assertEqual(state["images"], [])
                self.assertEqual({row["kind"] for row in state["walls"]}, {"wall"})
                self.assertIn(str(door.pk), {row["id"] for row in state["walls"]})
        self.assertIn(str(item.pk), self.ids("images"))
        self.assertEqual(visibility.status(self.scene), "active")


class DoorTests(DarkScene, TestCase):
    def row(self, door, who=None):
        return next((row for row in self.layers(who)["walls"] if row["id"] == str(door.pk)), None)

    def operate(self, door, user=None):
        return maps.command(self.campaign.pk, (user or self.player).pk, "objects", {
            "mapId": str(self.scene.pk), "area": "walls", "action": "door",
            "data": {"wall_id": str(door.pk), "door_state": "open"}}, uuid.uuid4())

    def test_an_unseen_door_equals_a_wall_whatever_its_state(self):
        door, plain = self.wall(6, kind="door", presentation="bars"), self.wall(7)
        known = None
        for state in ("closed", "locked", "open"):
            door.data["door_state"] = state
            door.version += 1
            door.save()
            row = self.row(door)
            self.assertEqual({key: value for key, value in row.items() if key not in ("id", "x1", "x2")},
                             {key: value for key, value in self.row(plain).items() if key not in ("id", "x1", "x2")})
            self.assertIn(known, (None, row))
            known = row
        self.assertEqual(self.row(door, self.master)["door_state"], "open")

    def test_a_door_in_sight_keeps_its_state_and_opens(self):
        SceneObject.objects.filter(kind="walls").delete()
        door = self.wall(2, kind="door")
        self.assertEqual(self.row(door)["kind"], "door")
        self.operate(door)
        self.assertEqual(self.row(door)["door_state"], "open")

    def test_an_unseen_door_answers_like_a_wall(self):
        door, plain = self.wall(6, kind="door"), self.wall(7)
        answers = []
        for obj in (door, plain):
            with self.assertRaises(maps.MapError) as caught:
                self.operate(obj)
            answers.append((caught.exception.code, str(caught.exception)))
        self.assertEqual(answers[0], answers[1])

    def test_light_in_sight_still_comes_through_an_unseen_open_door(self):
        # Sight is short; the lamp behind the door lights the floor beside the player.
        SceneObject.objects.filter(kind="walls").delete()
        self.token.vision_range = 1
        self.token.save()
        door = self.wall(4, kind="door", door_state="closed")
        lamp = self.lamp(5, dim_radius=4)
        self.assertEqual((self.ids("lights"), self.row(door)["kind"]), (set(), "wall"))
        door.data["door_state"] = "open"
        door.save()
        self.assertEqual((self.ids("lights"), self.row(door)), ({str(lamp.pk)}, None))


class FileTests(DarkScene, TestCase):
    def setUp(self):
        super().setUp()
        Broadcast.objects.update_or_create(campaign=self.campaign, defaults={"scene": self.scene})

    def test_the_file_of_an_unseen_image_is_unknown_to_the_player(self):
        client = Client()
        client.force_login(self.player)
        for column, status in ((2, 200), (5, 404)):
            asset, _ = self.picture(column)
            with self.subTest(column=column):
                self.assertEqual(client.get(f"/game/map-assets/{asset.pk}").status_code, status)
                known = json.dumps(library_services.state(self.campaign.pk, self.player.pk), default=str)
                self.assertEqual(str(asset.pk) in known, status == 200)
