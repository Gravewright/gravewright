"""The tracker names and counts only what each member may already see on the map."""

import json

from django.test import TestCase, override_settings

from gravewright.actors.models import Actor
from gravewright.realtime.tests.recipients import Recipient
from gravewright.table.tests import test_modules as fixtures
from gravewright.tokens import services as tokens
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
