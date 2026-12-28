"""Token rules on hexagonal scenes: placement, copies, door reach and teleport destinations."""

import math
import uuid
from copy import deepcopy

from django.test import TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.actors.models import Actor
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps import blueprint_world, hexgrid, objects, services
from gravewright.maps.models import Broadcast, Scene, SceneObject, SceneState
from gravewright.tokens import services as tokens
from gravewright.tokens.models import Token

CELL, LEFT, TOP = 100, 40, 60


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class HexTokenTests(TestCase):
    def setUp(self):
        self.gm = User.objects.create_user("hex-gm@example.test", "test-password", name="GM", role="owner")
        self.player = User.objects.create_user("hex-player@example.test", "test-password", name="Player")
        self.campaign = Campaign.objects.create(owner=self.gm, name="Hexes")
        Membership.objects.create(campaign=self.campaign, user=self.gm, role="gm")
        Membership.objects.create(campaign=self.campaign, user=self.player, role="player")
        self.scene = Scene.objects.create(campaign=self.campaign, name="Wilds", width=1440, height=1260, settings={
            **deepcopy(services.DEFAULTS), "gridType": "hex-vertical", "gridSize": CELL, "gridOffsetX": LEFT, "gridOffsetY": TOP})
        Broadcast.objects.create(campaign=self.campaign, scene=self.scene)
        SceneState.objects.create(scene=self.scene)

    def orientation(self, kind):
        self.scene.settings["gridType"] = kind
        self.scene.save()

    def actor(self, size=1):
        return Actor.objects.create(campaign=self.campaign, name="Hero", permissions={str(self.player.pk): "owner"},
                                    data={"token": {"size": size}})

    def command(self, action, **data):
        return tokens.command(self.campaign.pk, self.gm.pk, action, {"mapId": str(self.scene.pk), **data}, uuid.uuid4())

    def token(self, size, q, r):
        """A token centered on a hexagon, or on its bottom or right corner when its size is even."""
        kind = self.scene.settings["gridType"]
        x, y = hexgrid.corners(kind, q, r)[3] if size % 2 == 0 else hexgrid.center(kind, q, r)
        return Token.objects.create(scene=self.scene, actor=self.actor(size), grid_x=x - size / 2, grid_y=y - size / 2)

    def test_drop_centers_the_token_by_the_size_on_its_sheet(self):
        for kind in hexgrid.HEX_TYPES:
            self.orientation(kind)
            for size in (1, 2, 3):
                x, y = hexgrid.center(kind, 3, 3)
                created = self.command("place", actorId=str(self.actor(size).pk), gridX=x + .1, gridY=y + .15, snap=True)
                token = Token.objects.get(pk=created["createdIds"][0])
                self.assertEqual((token.grid_x, token.grid_y),
                                 hexgrid.place(kind, size, token.grid_x, token.grid_y, *tokens.room(self.scene)))
                self.assertLess(math.hypot(token.grid_x + size / 2 - x, token.grid_y + size / 2 - y), .6)
        with self.assertRaises(services.MapError):
            self.command("place", actorId=str(self.actor().pk), gridX=1, gridY=1, snap="yes")

    def test_square_scene_ignores_the_hexagonal_drop(self):
        self.orientation("square")
        created = self.command("place", actorId=str(self.actor().pk), gridX=3.3, gridY=2.2, snap=True)
        token = Token.objects.get(pk=created["createdIds"][0])
        self.assertEqual((token.grid_x, token.grid_y), (3.3, 2.2))

    def test_copies_take_a_neighboring_place(self):
        for kind in hexgrid.HEX_TYPES:
            self.orientation(kind)
            width, height = tokens.room(self.scene)
            for size in (1, 2):
                far = hexgrid.place(kind, size, 99, 99, width, height)
                for place in (hexgrid.place(kind, size, 4, 4, width, height), far):
                    original = Token.objects.create(scene=self.scene, actor=self.actor(size), grid_x=place[0], grid_y=place[1])
                    copy = Token.objects.get(pk=self.command("duplicate", tokenIds=[str(original.pk)])["createdIds"][0])
                    self.assertAlmostEqual(math.hypot(copy.grid_x - place[0], copy.grid_y - place[1]), 1, 5)
                    settled = hexgrid.place(kind, size, copy.grid_x, copy.grid_y, width, height)
                    self.assertAlmostEqual(settled[0], copy.grid_x, 5)
                    self.assertAlmostEqual(settled[1], copy.grid_y, 5)

    def door(self, hexagon, side):
        """A door on one side of a hexagon."""
        points = hexgrid.corners(self.scene.settings["gridType"], *hexagon)
        (ax, ay), (bx, by) = points[side], points[(side + 1) % 6]
        return SceneObject.objects.create(scene=self.scene, kind="walls", data=objects.wall({
            "kind": "door", "x1": LEFT + ax * CELL, "y1": TOP + ay * CELL, "x2": LEFT + bx * CELL, "y2": TOP + by * CELL}))

    def reaches(self, door):
        try:
            services.command(self.campaign.pk, self.player.pk, "objects", {
                "mapId": str(self.scene.pk), "area": "walls", "action": "door",
                "data": {"wall_id": str(door.pk), "door_state": "open"}}, uuid.uuid4())
        except services.MapError as error:
            self.assertEqual(error.code, "door_out_of_reach")
            return False
        return True

    def test_doors_open_from_the_hexagon_and_its_neighbors(self):
        for kind in hexgrid.HEX_TYPES:
            self.orientation(kind)
            Token.objects.all().delete()
            self.token(1, 4, 4)
            for steps, expected in ((0, True), (1, True), (3, False)):
                for side in range(6):
                    door = self.door((4 + steps, 4), side)
                    self.assertIs(self.reaches(door), expected, (kind, steps, side))
                    door.delete()

    def test_a_large_token_reaches_from_each_hexagon_under_it(self):
        self.token(2, 4, 4)
        under = hexgrid.footprint("hex-vertical", 2, *Token.objects.values_list("grid_x", "grid_y").get())
        self.assertEqual(under, {(4, 4), (4, 5), (3, 5)})
        for q, r in under:
            for side in range(6):
                self.assertTrue(self.reaches(self.door((q + 1, r), side)))

    def destination(self, x, y, width, height):
        return SceneObject(scene=self.scene, kind="zones", data={"geometry": {
            "shape": "rect", "x": LEFT + x * CELL, "y": TOP + y * CELL, "width": width * CELL, "height": height * CELL}})

    def test_teleport_fills_every_hexagon_before_it_is_full(self):
        for kind in hexgrid.HEX_TYPES:
            self.orientation(kind)
            Token.objects.all().delete()
            traveler, region = self.token(1, 0, 0), self.destination(3, 3, 4.1, 4.2)
            expected = {place for place in hexgrid.places(kind, 1, 3, 3, 7.1, 7.2)}
            self.assertGreater(len(expected), 5)
            found = set()
            for _ in expected:
                place = blueprint_world._placement(self.scene, traveler, region)
                self.assertNotIn(place, found)
                found.add(place)
                Token.objects.create(scene=self.scene, actor=traveler.actor, grid_x=place[0], grid_y=place[1])
            self.assertEqual(found, expected)
            with self.assertRaises(services.MapError):
                blueprint_world._placement(self.scene, traveler, region)

    def test_teleport_accepts_walls_on_outer_edges_only(self):
        for kind in hexgrid.HEX_TYPES:
            self.orientation(kind)
            for size in (1, 2):
                Token.objects.all().delete()
                SceneObject.objects.all().delete()
                traveler = self.token(size, 4, 4)
                x, y = traveler.grid_x, traveler.grid_y
                # Only this place fits in the region.
                region = self.destination(x - .1, y - .1, size + .2, size + .2)
                under = hexgrid.footprint(kind, size, x, y)
                for hexagon in under:
                    for side in range(6):
                        door = self.door(hexagon, side)
                        middle = [sum(point[axis] for point in (hexgrid.corners(kind, *hexagon)[side],
                                  hexgrid.corners(kind, *hexagon)[(side + 1) % 6])) / 2 for axis in (0, 1)]
                        shared = sum(math.dist(middle, hexgrid.center(kind, *other)) < .51 for other in under) == 2
                        if shared:
                            with self.assertRaises(services.MapError):
                                blueprint_world._placement(self.scene, traveler, region)
                        else:
                            place = blueprint_world._placement(self.scene, traveler, region)
                            self.assertAlmostEqual(math.dist(place, (x, y)), 0, 5)
                        door.delete()
                cx, cy = LEFT + (x + size / 2) * CELL, TOP + (y + size / 2) * CELL
                SceneObject.objects.create(scene=self.scene, kind="walls", data=objects.wall({
                    "kind": "wall", "x1": cx - 300, "y1": cy + 5, "x2": cx + 300, "y2": cy + 5}))
                with self.assertRaises(services.MapError):
                    blueprint_world._placement(self.scene, traveler, region)
