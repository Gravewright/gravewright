"""The tracker lists who each player has seen, and says little about who is out of sight."""
import json
import uuid

from django.test import TestCase

from gravewright.accounts.models import User
from gravewright.actors.models import Actor
from gravewright.campaigns.models import Membership
from gravewright.realtime.tests.recipients import Recipient
from gravewright.table import domain
from gravewright.table.tests import test_modules as fixtures
from gravewright.tokens import visibility
from gravewright.tokens.death_markers import DEFAULTS
from gravewright.tokens.models import Token
from gravewright.tokens.test_visibility import SightScene
from gravewright.maps.services import member

from .models import Encounter, Sighting

# Everything a player learns about a listed participant that is out of sight.
NEUTRAL = {"defeated": False, "hidden": False, "conditions_count": 0, "bars": [], "bar": None,
           "death_marker": None, "canControl": False, "actor_id": None}


class CombatSightTests(SightScene, TestCase):
    def setUp(self):
        super().setUp()
        self.wall(3)
        self.friend = User.objects.create_user("sight-friend", password="synthetic")
        Membership.objects.create(campaign=self.campaign, user=self.friend, role="player")
        self.ally = self.piece("Ally", 6, permissions={str(self.friend.pk): "owner"})
        self.foe = self.piece("Foe", 5)
        self.encounter = Encounter.objects.create(scene=self.scene, active=True, round=1, combatants=[
            {"tokenId": str(token.pk), "initiative": 20 - index, "hidden": False}
            for index, token in enumerate((self.token, self.foe, self.ally))])

    def piece(self, name, x, *, shown=True, permissions=None):
        actor = Actor.objects.create(campaign=self.campaign, name=name, permissions=permissions or {},
                                     data=fixtures.normalize({"token": {"size": 1, "display": {"name": shown}}}))
        return Token.objects.create(scene=self.scene, actor=actor, grid_x=x, grid_y=1)

    def place(self, token, x):
        token.grid_x = x
        token.save()

    def tracker(self, user=None):
        return domain.state(self.campaign.pk, (user or self.player).pk, "combat", str(self.scene.pk))

    def names(self, user=None):
        return [row["name"] for row in self.tracker(user)["combatants"]]

    def command(self, action, **data):
        version = Encounter.objects.get(pk=self.scene.pk).version
        return domain.command(self.campaign.pk, self.gm.pk, "combat", action,
                              {"sceneId": str(self.scene.pk), "version": version, **data}, uuid.uuid4())

    def test_an_ally_out_of_sight_is_listed_with_name_portrait_and_initiative_only(self):
        self.ally.death_marker = dict(DEFAULTS)
        self.ally.conditions = [{"label": "Prone", "visible_to": "everyone"}]
        self.ally.save()
        row = next(row for row in self.tracker()["combatants"] if row["id"] == str(self.ally.pk))
        self.assertEqual((row["name"], row["initiative"]), ("Ally", 18))
        self.assertEqual({key: row[key] for key in NEUTRAL}, NEUTRAL)
        self.assertEqual(set(row), set(NEUTRAL) | {
            "tokenId", "id", "token_id", "name", "initiative", "portrait_url", "position", "current", "is_current",
            "is_next", "has_acted", "can_move_up", "can_move_down"})

    def test_an_enemy_enters_when_seen_and_stays_without_details(self):
        self.assertEqual(self.names(), ["Hero", "Ally"])
        self.assertNotIn(str(self.foe.pk), json.dumps(self.tracker(), default=str))
        self.place(self.foe, 2)
        self.assertEqual(self.names(), ["Hero", "Foe", "Ally"])
        self.place(self.foe, 5)
        Token.objects.filter(pk=self.foe.pk).update(death_marker=dict(DEFAULTS))
        row = self.tracker()["combatants"][1]
        self.assertEqual((row["name"], row["initiative"]), ("Foe", 19))
        self.assertEqual({key: row[key] for key in NEUTRAL}, NEUTRAL)

    def test_a_seen_enemy_hidden_by_the_game_master_leaves_the_tracker(self):
        self.place(self.foe, 2)
        self.names()
        for place in (2, 5):
            self.place(self.foe, place)
            with self.subTest(column=place, hidden="token"):
                Token.objects.filter(pk=self.foe.pk).update(hidden=True)
                self.assertEqual(self.names(), ["Hero", "Ally"])
                Token.objects.filter(pk=self.foe.pk).update(hidden=False)
            with self.subTest(column=place, hidden="participant"):
                self.command("toggle", tokenId=str(self.foe.pk), hidden=True)
                self.assertEqual(self.names(), ["Hero", "Ally"])
                self.command("toggle", tokenId=str(self.foe.pk), hidden=False)

    def test_a_hidden_player_character_is_not_listed(self):
        Token.objects.filter(pk=self.ally.pk).update(hidden=True)
        self.assertEqual(self.names(), ["Hero"])

    def test_each_player_keeps_their_own_list(self):
        self.ally.vision_enabled = True
        self.ally.save()
        # The friend stands on the enemy's side of the wall.
        self.assertEqual(self.names(self.friend), ["Hero", "Foe", "Ally"])
        self.assertEqual(self.names(), ["Hero", "Ally"])
        self.assertEqual(self.names(self.gm), ["Hero", "Foe", "Ally"])

    def test_reconnecting_mid_combat_restores_the_same_list(self):
        player = Recipient(self.campaign, self.player, self.scene)
        player.resource("combat")
        self.assertNotIn(str(self.foe.pk), player.traffic())
        self.place(self.foe, 2)
        player.resource("combat")
        self.place(self.foe, 5)
        before = player.resource("combat")
        player.connect()
        player.states.clear()
        for state in (player.resource("combat"), player.layers()["combat"], player.http("combat")):
            self.assertEqual(state, before)
        self.assertEqual([row["name"] for row in before["combatants"]], ["Hero", "Foe", "Ally"])

    def test_the_turn_of_an_enemy_never_seen_stays_private(self):
        before = self.tracker()
        self.command("next")
        during = self.tracker()
        self.assertEqual({**during, "version": 0}, {**before, "version": 0})
        self.assertEqual((during["current_name"], during["next_name"]), ("Hero", "Ally"))
        self.assertEqual(self.tracker(self.gm)["current_name"], "Foe")

    def test_a_masked_name_stays_masked_out_of_sight(self):
        masked = self.piece("Secret villain", 2, shown=False)
        self.encounter.combatants.append({"tokenId": str(masked.pk), "initiative": 1, "hidden": False})
        self.encounter.save()
        self.assertEqual(self.names()[-1], "")
        self.place(masked, 5)
        self.assertEqual(self.names(), ["Hero", "Ally", ""])

    def test_memory_ends_with_the_combat_or_the_participant(self):
        self.place(self.foe, 2)
        self.names()
        self.place(self.foe, 5)
        self.command("remove", tokenId=str(self.foe.pk))
        self.command("add", tokenId=str(self.foe.pk))
        self.assertNotIn("Foe", self.names())
        self.place(self.foe, 2)
        self.names()
        self.command("stop")
        self.assertFalse(Sighting.objects.exists())

    def test_enemies_seen_in_the_light_are_remembered_when_it_goes_out(self):
        self.state.lighting = {**self.state.lighting, "darkness": 0}
        self.state.save()
        self.assertIn("Foe", self.names())
        self.state.lighting = {**self.state.lighting, "darkness": 1}
        self.state.save()
        self.assertIn("Foe", self.names())

    def test_scenes_without_dynamic_light_list_everyone_and_remember_nothing(self):
        self.state.lighting = {"mode": "none"}
        self.state.save()
        self.assertEqual(self.names(), ["Hero", "Foe", "Ally"])
        self.assertFalse(Sighting.objects.exists())

    def test_the_portrait_follows_the_tracker(self):
        who = member(self.campaign.pk, self.player.pk)
        shown = lambda token: visibility.depicted(token.actor, self.scene.pk, who)
        self.assertEqual((shown(self.ally), shown(self.foe)), (True, False))
        self.place(self.foe, 2)
        self.names()
        self.place(self.foe, 5)
        self.assertTrue(shown(self.foe))
        Token.objects.filter(pk=self.foe.pk).update(hidden=True)
        self.assertFalse(shown(self.foe))
