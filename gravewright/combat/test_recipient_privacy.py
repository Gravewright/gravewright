"""The tracker names and counts only what each member may already see on the map."""

import json

from django.test import TestCase, override_settings

from gravewright.actors.models import Actor
from gravewright.realtime.tests.recipients import Recipient
from gravewright.table.tests import test_modules as fixtures
from gravewright.tokens import services as tokens
from gravewright.tokens.death_markers import DEFAULTS
from gravewright.tokens.models import Token
from gravewright.maps.services import member

from .models import Encounter


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CombatPrivacyTests(TestCase):
    setUp = fixtures.TableModuleTests.setUp
    state = fixtures.TableModuleTests.state

    def enemy(self, name='Masked villain', *, shown=False, permissions=None, linked=True, **values):
        data = {'token': {'size': 1, 'display': {'name': shown}}}
        actor = Actor.objects.create(campaign=self.campaign, name=name, data=data,
                                     permissions=permissions or {})
        return Token.objects.create(scene=self.scene, actor=actor, linked=linked, **values)

    def encounter(self, *participants, **values):
        return Encounter.objects.create(scene=self.scene, active=True, round=1, combatants=[
            {('tokenId' if isinstance(row, Token) else 'actorId'): str(row.pk),
             'initiative': 10, 'defeated': False, 'hidden': False} for row in participants], **values)

    def test_masked_names_are_empty_in_rows_and_turn_headers(self):
        enemy = self.enemy()
        encounter = self.encounter(enemy, self.token)
        state = self.state('combat', self.player)
        self.assertEqual([row['name'] for row in state['combatants']], ['', 'Hero'])
        self.assertEqual((state['current_name'], state['next_name']), ('', 'Hero'))
        encounter.turn = 1
        encounter.save(update_fields=['turn'])
        state = self.state('combat', self.player)
        self.assertEqual((state['current_name'], state['next_name']), ('Hero', ''))
        self.assertNotIn('Masked villain', json.dumps(state))

    def test_players_read_the_same_name_as_the_token_label(self):
        snapshot = {'token': {'size': 1, 'name': 'Alias', 'display': {'name': True}}}
        rows = [self.enemy('Shown', shown=True), self.enemy('Hidden label'),
                self.enemy('Owned', permissions={str(self.player.pk): 'owner'}),
                self.enemy('Copy', linked=False, snapshot=snapshot)]
        self.encounter(*rows)
        labels = {row['id']: row['name'] for row in tokens.rows(self.scene, member(self.campaign.pk, self.player.pk))}
        tracked = {row['id']: row['name'] for row in self.state('combat', self.player)['combatants']}
        self.assertEqual(tracked, {str(row.pk): labels[str(row.pk)] for row in rows})
        self.assertEqual(list(tracked.values()), ['Shown', '', 'Owned', 'Alias'])

    def test_masked_tokens_do_not_tell_which_actor_they_are(self):
        twins = self.enemy()
        second = Token.objects.create(scene=self.scene, actor=twins.actor, linked=False,
                                      snapshot={'token': {'size': 1, 'display': {'name': False}}})
        readable = self.enemy('Known', permissions={str(self.player.pk): 'read'})
        named = self.enemy('Named', shown=True)
        rows = [twins, second, readable, named, self.token]
        encounter = self.encounter(*rows)
        encounter.combatants[0]['actorId'] = str(twins.actor_id)
        encounter.save(update_fields=['combatants'])
        expected = {str(row.pk): None if row in rows[:2] else str(row.actor_id) for row in rows}
        placed = tokens.rows(self.scene, member(self.campaign.pk, self.player.pk))
        tracked = self.state('combat', self.player)['combatants']
        self.assertEqual({row['id']: row['actorId'] for row in placed}, expected)
        self.assertEqual({row['id']: row['actor_id'] for row in tracked}, expected)
        self.assertNotIn(str(twins.actor_id), json.dumps([placed, tracked]))
        # The GM always knows.
        for listed, field in ((tokens.rows(self.scene, member(self.campaign.pk, self.gm.pk)), 'actorId'),
                              (self.state('combat')['combatants'], 'actor_id')):
            self.assertEqual({row['id']: row[field] for row in listed}, {str(row.pk): str(row.actor_id) for row in rows})

    def test_only_who_controls_a_token_learns_how_far_it_sees(self):
        enemy = self.enemy(shown=True, vision_enabled=True, vision_range=7)
        placed = {row['id']: row for row in tokens.rows(self.scene, member(self.campaign.pk, self.player.pk))}
        self.assertFalse({'visionRange', 'visionEnabled'} & set(placed[str(enemy.pk)]))
        self.assertIn('visionRange', placed[str(self.token.pk)])
        seen = {row['id']: row for row in tokens.rows(self.scene, member(self.campaign.pk, self.gm.pk))}
        self.assertEqual(seen[str(enemy.pk)]['visionRange'], 7)

    def test_actor_only_participants_follow_the_same_rule(self):
        data = {'token': {'display': {'name': False}}}
        readable = Actor.objects.create(campaign=self.campaign, name='Masked actor', data=data,
                                        permissions={str(self.player.pk): 'read'})
        owned = Actor.objects.create(campaign=self.campaign, name='Owned actor', data=data,
                                     permissions={str(self.player.pk): 'owner'})
        self.encounter(readable, owned)
        self.assertEqual([row['name'] for row in self.state('combat', self.player)['combatants']], ['', 'Owned actor'])
        self.assertEqual([row['name'] for row in self.state('combat')['combatants']], ['Masked actor', 'Owned actor'])

    def test_stored_fields_reach_players_only_from_the_allowed_list(self):
        encounter = self.encounter(self.token)
        encounter.combatants[0]['privateNote'] = 'ambush'
        encounter.save(update_fields=['combatants'])
        self.assertNotIn('ambush', json.dumps(self.state('combat', self.player)))
        self.assertEqual(self.state('combat')['combatants'][0]['privateNote'], 'ambush')

    def test_gm_keeps_real_names(self):
        self.encounter(self.enemy(), self.token)
        state = self.state('combat')
        self.assertEqual([row['name'] for row in state['combatants']], ['Masked villain', 'Hero'])
        self.assertEqual((state['current_name'], state['next_name']), ('Masked villain', 'Hero'))

    def test_masked_name_stays_private_in_updates_reconnection_and_http(self):
        enemy = self.enemy()
        self.encounter(enemy, self.token)
        player = Recipient(self.campaign, self.player, self.scene)
        player.resource('combat')
        player.layers()
        # Showing the label delivers it; masking it again withdraws it.
        for shown, expected in ((True, 'Masked villain'), (False, '')):
            enemy.actor.data['token']['display']['name'] = shown
            enemy.actor.save(update_fields=['data'])
            player.frames.clear()
            for state in (player.resource('combat'), player.layers()['combat'], player.http('combat')):
                self.assertEqual(state['combatants'][0]['name'], expected)
                self.assertEqual(state['current_name'], expected)
        self.assertNotIn('Masked villain', player.traffic())
        player.connect()
        player.frames.clear()
        player.resource('combat')
        player.layers()
        self.assertEqual(len(player.frames), 2)
        self.assertNotIn('Masked villain', player.traffic())

    def test_players_count_only_conditions_they_can_see(self):
        condition = {'condition_id': 'c' * 32, 'label': 'Poisoned', 'description': '', 'kind': 'negative'}
        public, private = {**condition, 'visible_to': 'everyone'}, {**condition, 'visible_to': 'gm'}
        self.token.conditions = [public, private]
        self.token.save(update_fields=['conditions'])
        enemy = self.enemy(conditions=[private])
        actor = Actor.objects.create(campaign=self.campaign, name='Reader', permissions={str(self.player.pk): 'read'},
                                     data={'conditions': ['Prone', public, private]})
        self.encounter(self.token, enemy, actor)
        counts = lambda state: [row['conditions_count'] for row in state['combatants']]
        self.assertEqual(counts(self.state('combat')), [2, 1, 3])
        player = Recipient(self.campaign, self.player, self.scene)
        for state in (player.resource('combat'), player.layers()['combat'], player.http('combat')):
            self.assertEqual(counts(state), [1, 0, 2])
        # A private condition added later must not even cause a frame for players.
        enemy.conditions = [private, private]
        enemy.save(update_fields=['conditions'])
        player.frames.clear()
        player.resource('combat')
        player.layers()
        self.assertEqual(player.frames, [])
        enemy.conditions = [private, public]
        enemy.save(update_fields=['conditions'])
        self.assertEqual(counts(player.resource('combat')), [1, 1, 2])
        player.connect()
        self.assertEqual(counts(player.resource('combat')), [1, 1, 2])

    def order(self, *names):
        """Create an encounter; an upper-case name is a participant hidden from players."""
        rows = [self.enemy(name, shown=True, hidden=name.isupper()) for name in names]
        self.named = dict(zip((str(row.pk) for row in rows), names))
        return self.encounter(*rows)

    def shown(self, encounter, **values):
        for key, value in values.items():
            setattr(encounter, key, value)
        encounter.save()
        state = self.state('combat', self.player)
        rows = state['combatants']
        current = [index for index, row in enumerate(rows) if row['is_current']]
        self.assertEqual(current, [state['turn']])
        self.assertEqual([row['current'] for row in rows], [row['is_current'] for row in rows])
        self.assertEqual([row['position'] for row in rows], list(range(1, len(rows) + 1)))
        self.assertEqual([row['has_acted'] for row in rows], [index < state['turn'] for index in range(len(rows))])
        self.assertEqual([row['can_move_up'] for row in rows], [index > 0 for index in range(len(rows))])
        self.assertEqual([row['can_move_down'] for row in rows], [index < len(rows) - 1 for index in range(len(rows))])
        self.assertEqual((state['current_name'], state['next_name']),
                         (rows[state['turn']]['name'], next((row['name'] for row in rows if row['is_next']), '')))
        return state['round'], state['current_name'], state['next_name']

    def test_hidden_turns_keep_the_last_visible_participant_current(self):
        encounter = self.order('a', 'X', 'Y', 'b', 'Z')
        self.assertEqual([self.shown(encounter, round=2, turn=turn) for turn in range(5)], [
            (2, 'a', 'b'), (2, 'a', 'b'), (2, 'a', 'b'), (2, 'b', 'a'), (2, 'b', 'a')])

    def test_hidden_opening_turn_does_not_advance_the_visible_round(self):
        encounter = self.order('X', 'a', 'b')
        self.assertEqual([self.shown(encounter, round=number, turn=turn) for number in (1, 2) for turn in range(3)], [
            (1, 'a', 'b'), (1, 'a', 'b'), (1, 'b', 'a'), (1, 'b', 'a'), (2, 'a', 'b'), (2, 'b', 'a')])

    def test_defeated_participants_do_not_become_the_last_visible_turn(self):
        encounter = self.order('a', 'b', 'X', 'c')
        # A token's defeat is its death marker, not a flag in the encounter.
        Token.objects.filter(pk=encounter.combatants[1]['tokenId']).update(death_marker=dict(DEFAULTS))
        self.assertEqual(self.shown(encounter, round=1, turn=2), (1, 'a', 'c'))
        # The GM may still hand the turn to a defeated participant.
        self.assertEqual(self.shown(encounter, turn=1), (1, 'b', 'c'))

    def test_only_visible_participants_or_none(self):
        encounter = self.order('a', 'X')
        self.assertEqual(self.shown(encounter, turn=1), (1, 'a', ''))
        encounter = self.encounter_of_hidden_only(encounter)
        state = self.state('combat', self.player)
        self.assertEqual((state['combatants'], state['turn'], state['current_name'], state['next_name']), ([], 0, '', ''))

    def encounter_of_hidden_only(self, encounter):
        encounter.combatants = encounter.combatants[1:]
        encounter.turn = 0
        encounter.save()
        return encounter

    def test_player_sees_the_same_table_as_without_hidden_participants(self):
        """Compare each reachable state with an encounter that never had the hidden ones."""
        encounter = self.order('X', 'a', 'Y', 'b', 'c', 'Z')
        volatile = {'version', 'encounterId'}
        visible = [row for row in encounter.combatants if not self.named[row['tokenId']].isupper()]
        full, expected = list(encounter.combatants), []
        encounter.combatants = visible
        for number in (1, 2):
            for turn in range(3):
                encounter.round, encounter.turn = number, turn
                encounter.save()
                expected.append({key: value for key, value in self.state('combat', self.player).items() if key not in volatile})
        encounter.combatants = full
        seen = []
        for number in (1, 2):
            for turn in range(6):
                encounter.round, encounter.turn = number, turn
                encounter.save()
                state = {key: value for key, value in self.state('combat', self.player).items() if key not in volatile}
                if not seen or seen[-1] != state:
                    seen.append(state)
        self.assertEqual(seen, expected)

    def test_hidden_turn_stays_private_in_updates_reconnection_and_http(self):
        encounter = self.order('a', 'X', 'b')
        player = Recipient(self.campaign, self.player, self.scene)
        before = player.resource('combat')
        encounter.turn = 1
        encounter.version += 1
        encounter.save()
        hidden = encounter.combatants[1]['tokenId']
        for state in (player.resource('combat'), player.layers()['combat'], player.http('combat')):
            self.assertEqual({**state, 'version': 0}, {**before, 'version': 0})
        player.connect()
        self.assertEqual({**player.resource('combat'), 'version': 0}, {**before, 'version': 0})
        self.assertNotIn(hidden, player.traffic())

    def test_gm_keeps_the_real_turn_and_round(self):
        encounter = self.order('X', 'a')
        encounter.round = 2
        encounter.save()
        state = self.state('combat')
        self.assertEqual((state['round'], state['turn'], state['current_name'], state['next_name']), (2, 0, 'X', 'a'))
        self.assertEqual([row['can_move_down'] for row in state['combatants']], [True, False])
