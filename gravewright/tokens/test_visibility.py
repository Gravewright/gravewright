"""Server sight against the scenarios produced by the browser's own geometry."""
import json
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.db import transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings

from gravewright.accounts.models import User
from gravewright.actors.models import Actor
from gravewright.campaigns import streamer
from gravewright.campaigns.models import Membership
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


class SightScene:
    """A total-darkness scene with one player token at column 1."""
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


class SeenTests(SightScene, TestCase):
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

    def test_a_member_without_tokens_gets_player_characters_only_in_partial_darkness(self):
        """A streamer follows the same rule as a player who controls nothing here."""
        self.enemy(2)
        other = User.objects.create_user("tokenless@example.test", "password-12345", name="Tokenless")
        Membership.objects.create(campaign=self.campaign, user=other, role="player")
        streamer.issue(self.gm, self.campaign.pk)
        guest = Membership.objects.get(campaign=self.campaign, role="streamer").user
        for user in (other, guest):
            who = member(self.campaign.pk, user.pk)
            with self.subTest(role=who.role):
                self.light(darkness=.5)
                self.assertEqual(self.seen(who), {self.token.pk})
                self.token.hidden = True
                self.token.save()
                self.assertEqual(self.seen(who), set())
                self.token.hidden = False
                self.token.save()
                self.light(darkness=1)
                self.assertEqual(self.seen(who), set())

    def test_partial_darkness_does_not_uncover_allies_for_a_player_with_a_token(self):
        ally = self.enemy(5)
        ally.actor.permissions = {str(self.gm.pk): "none", "default": "none", str(self.ally().pk): "owner"}
        ally.actor.save()
        self.wall(3)
        self.light(darkness=.5)
        self.assertEqual(self.seen(), {self.token.pk})

    def ally(self):
        user = User.objects.create_user("ally@example.test", "password-12345", name="Ally")
        Membership.objects.create(campaign=self.campaign, user=user, role="player")
        return user

    def test_the_owner_can_switch_the_rule_off_and_the_gm_is_told(self):
        self.enemy(4)
        self.wall(3)
        self.assertEqual(visibility.status(self.scene), "active")
        with override_settings(TOKEN_SIGHT_ENABLED=False):
            self.assertIsNone(self.seen())
            self.assertEqual(visibility.status(self.scene), "off")
            self.light(darkness=0)
            self.assertEqual(visibility.status(self.scene), "active")

    def test_a_failed_calculation_sends_only_own_tokens_and_warns_the_gm_once(self):
        enemy = self.enemy(2)
        with patch("gravewright.realtime.dispatch.send") as send, self.assertLogs(visibility.logger, "ERROR"):
            with patch.object(sight, "polygon", side_effect=ValueError("broken")), self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(visibility.allowed(self.scene, self.who), {self.token.pk})
                self.assertEqual(visibility.allowed(self.scene, self.who), {self.token.pk})
            self.assertEqual(visibility.status(self.scene), "failed")
            self.assertEqual(send.call_count, 1)
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(visibility.allowed(self.scene, self.who), {self.token.pk, enemy.pk})
        self.assertEqual(visibility.status(self.scene), "active")
        self.assertEqual(send.call_count, 2)

    def test_controlled_tokens_arrive_even_blind_in_the_dark(self):
        self.token.vision_enabled = False
        self.token.save()
        self.enemy(4)
        self.assertEqual(self.seen(), {self.token.pk})

    def test_hidden_tokens_are_never_listed(self):
        enemy = self.enemy(3, hidden=True)
        self.assertNotIn(enemy.pk, self.seen())


class CacheTests(SightScene, TransactionTestCase):
    """Outside a transaction answers are cached; a change must never reuse them."""

    def setUp(self):
        super().setUp()
        visibility.cache.clear()
        self.addCleanup(visibility.cache.clear)

    def change(self, row, **data):
        row.data.update(data)
        row.version += 1
        row.save()

    def test_wall_door_light_and_range_changes_never_reuse_an_old_answer(self):
        enemy, me = self.enemy(5), {self.token.pk}
        both = {self.token.pk, enemy.pk}
        self.assertEqual(self.seen(), both)
        wall = self.wall(3)
        self.assertEqual(self.seen(), me)
        self.change(wall, vision_behavior="pass", blocks_sight=0)
        self.assertEqual(self.seen(), both)
        self.change(wall, vision_behavior="block", blocks_sight=1)
        self.assertEqual(self.seen(), me)
        wall.delete()
        self.assertEqual(self.seen(), both)
        door = self.wall(3, kind="door")
        self.assertEqual(self.seen(), me)
        self.change(door, door_state="open")
        self.assertEqual(self.seen(), both)
        self.change(door, door_state="closed")
        self.assertEqual(self.seen(), me)
        lamp = SceneObject.objects.create(scene=self.scene, kind="lights", data=objects.light(
            {"x": 6 * self.cell, "y": 1.5 * self.cell, "bright_radius": 1, "dim_radius": 2, "provides_vision": True, "enabled": False}))
        self.assertEqual(self.seen(), me)
        self.change(lamp, enabled=True)
        self.assertEqual(self.seen(), both)
        self.change(lamp, x=12 * self.cell)
        self.assertEqual(self.seen(), me)
        self.change(door, door_state="open")
        self.assertEqual(self.seen(), both)
        Token.objects.filter(pk=self.token.pk).update(vision_range=2)
        self.assertEqual(self.seen(), me)
        Token.objects.filter(pk=self.token.pk).update(vision_range=9)
        self.assertEqual(self.seen(), both)
        Token.objects.filter(pk=enemy.pk).update(grid_x=14)
        self.assertEqual(self.seen(), me)

    def test_revisions_read_in_a_transaction_that_rolls_back_are_not_kept(self):
        enemy, door = self.enemy(5), self.wall(3, kind="door")
        try:
            with transaction.atomic():
                self.change(door, door_state="open")
                self.assertIn(enemy.pk, self.seen())
                raise ValueError
        except ValueError:
            door.refresh_from_db()
        self.change(door, name="Same revision number, still closed")
        self.assertNotIn(enemy.pk, self.seen())

    def test_an_unchanged_scene_reuses_walls_and_polygons(self):
        self.enemy(5)
        self.wall(3)
        self.seen()
        with patch.object(sight, "polygon") as polygon, patch.object(sight.Occluders, "for_sight") as walls:
            self.seen()
        polygon.assert_not_called()
        walls.assert_not_called()

    def test_memory_stays_within_budget_and_the_least_used_scene_leaves(self):
        cache = visibility.SightCache()
        source = {"x": 0, "y": 0}
        def use(scene, key=1):
            empty = sight.Occluders([])
            entry = cache.walls(scene, key, lambda: (key, {"sight": empty, "light": empty}))
            cache.polygon(scene, entry, "sight", source, 100)
        use("a")
        cache.BUDGET = int(cache.bytes * 2.5)
        use("b")
        use("a")
        use("c")
        self.assertEqual(list(cache.scenes), ["a", "c"])
        for index in range(50):
            source = {"x": index, "y": 1}
            use("a")
            self.assertLessEqual(cache.bytes, cache.BUDGET)
        self.assertEqual(cache.bytes, sum(entry["bytes"] for entry in cache.scenes.values()))
        use("a", key=2)
        self.assertEqual(cache.scenes["a"]["key"], 2)
        self.assertEqual(cache.bytes, sum(entry["bytes"] for entry in cache.scenes.values()))


def visibility_cell(scene):
    from .services import geometry
    return geometry(scene)[0]
