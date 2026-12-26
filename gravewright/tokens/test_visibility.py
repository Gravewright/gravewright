"""Server sight against the scenarios produced by the browser's own geometry."""
import json
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from gravewright.actors.models import Actor
from gravewright.maps import objects, sight
from gravewright.maps.models import SceneObject, SceneState
from gravewright.maps.services import member
from gravewright.table.tests import test_modules as fixtures

from . import visibility
from .models import Token


class BrowserParityTests(SimpleTestCase):
    def test_every_scenario_matches_the_browser(self):
        scenes = json.loads((Path(settings.BASE_DIR) / "tests/fixtures/token-sight.json").read_text())
        grazing = total = 0
        for scene in scenes:
            cell, width, height = scene["cell"], scene["width"], scene["height"]
            far = (width ** 2 + height ** 2) ** .5 * 2
            sources = [(o, o["range"] * cell if scene["lighting"]["darkness"] == 1 and o["range"] else far,
                        sight.Occluders.for_sight(scene["walls"])) for o in scene["observers"]]
            sources += [(source, reach, sight.Occluders.for_light(scene["walls"])) for source, reach in
                        visibility.shared_lights([("lights", row) for row in scene["lights"]]
                                                 + [("shaders", row) for row in scene["shaders"]], cell, width, height)]
            squares = [((x + size / 2) * cell, (y + size / 2) * cell, size * cell / 2) for x, y, size in scene["targets"]]
            found = [False] * len(squares)
            for source, reach, walls in sources:
                shown = sight.reveals(source, sight.polygon(source, reach, walls), squares)
                found = [a or bool(b) for a, b in zip(found, shown, strict=True)]
            for index, (visible, area) in enumerate(zip(found, scene["areas"], strict=True)):
                total += 1
                # Between nothing and a hair's breadth either answer looks the same on the board.
                if 0 < area < max(25, scene["targets"][index][2] * cell * sight.SLIVER):
                    grazing += 1
                    continue
                with self.subTest(scene=scene["name"], target=scene["targets"][index], area=area):
                    self.assertEqual(visible, area > 0)
        self.assertGreater(total, 1000)
        self.assertLess(grazing, total * .03)


class SeenTests(TestCase):
    base_setup = fixtures.TableModuleTests.setUp

    def setUp(self):
        self.base_setup()
        self.state = SceneState.objects.create(scene=self.scene, lighting={"mode": "dynamic", "darkness": 1, "lights_out": True})
        self.cell = visibility_cell(self.scene)
        self.token.grid_x = self.token.grid_y = 1
        self.token.vision_enabled, self.token.vision_range = True, 0
        self.token.save()
        self.who = member(self.campaign.pk, self.player.pk)

    def enemy(self, x, y=1, **fields):
        actor = Actor.objects.create(campaign=self.campaign, name="Enemy", data=fixtures.normalize({}))
        return Token.objects.create(scene=self.scene, actor=actor, grid_x=x, grid_y=y, **fields)

    def wall(self, column, **fields):
        x = column * self.cell
        return SceneObject.objects.create(scene=self.scene, kind="walls", data=objects.wall(
            {"x1": x, "y1": 0, "x2": x, "y2": 5000, **fields}, campaign_id=self.campaign.pk, scene_id=self.scene.pk))

    def seen(self, who=None):
        return visibility.seen(self.scene, who or self.who, list(self.scene.tokens.select_related("actor")))

    def light(self, **lighting):
        self.state.lighting = {**self.state.lighting, **lighting}
        self.state.save()

    def test_a_wall_hides_and_an_open_door_uncovers(self):
        enemy, door = self.enemy(4), self.wall(3, kind="door")
        self.assertEqual(self.seen(), {self.token.pk})
        door.data["door_state"] = "open"
        door.version += 1
        door.save()
        self.assertEqual(self.seen(), {self.token.pk, enemy.pk})

    def test_an_undiscovered_open_secret_door_still_hides(self):
        self.enemy(4)
        door = self.wall(3, kind="door", presentation="secret")
        door.data["door_state"] = "open"
        door.save()
        self.assertEqual(self.seen(), {self.token.pk})

    def test_range_only_counts_in_total_darkness(self):
        self.token.vision_range = 2
        self.token.save()
        far, hidden = self.enemy(5), self.enemy(9)
        self.wall(8)
        self.assertEqual(self.seen(), {self.token.pk})
        self.light(darkness=.5)
        self.assertEqual(self.seen(), {self.token.pk, far.pk})
        self.assertNotIn(hidden.pk, self.seen())

    def test_no_darkness_or_no_dynamic_light_restricts_nothing(self):
        self.enemy(4)
        self.wall(3)
        for change in ({"darkness": 0}, {"darkness": 1, "lights_out": False}, {"lights_out": True, "mode": "manual"}):
            self.light(**change)
            with self.subTest(**change):
                self.assertIsNone(self.seen())

    def test_the_game_master_is_never_restricted(self):
        self.assertIsNone(self.seen(member(self.campaign.pk, self.gm.pk)))

    def test_a_member_without_tokens_sees_only_shared_lights(self):
        enemy = self.enemy(4)
        self.token.actor.permissions = {}
        self.token.actor.save()
        self.assertEqual(self.seen(), set())
        SceneObject.objects.create(scene=self.scene, kind="lights", data=objects.light(
            {"x": 5 * self.cell, "y": 1.5 * self.cell, "bright_radius": 1, "dim_radius": 1, "provides_vision": True}))
        self.assertEqual(self.seen(), {enemy.pk})

    def test_controlled_tokens_arrive_even_blind_in_the_dark(self):
        self.token.vision_enabled = False
        self.token.save()
        self.enemy(4)
        self.assertEqual(self.seen(), {self.token.pk})

    def test_hidden_tokens_are_never_listed(self):
        enemy = self.enemy(3, hidden=True)
        self.assertNotIn(enemy.pk, self.seen())


def visibility_cell(scene):
    from .services import geometry
    return geometry(scene)[0]
