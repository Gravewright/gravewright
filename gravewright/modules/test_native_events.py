"""Confirmed native document facts and recipient-visible before/after comparisons."""
from copy import deepcopy
import json
import uuid
from unittest.mock import patch

from django.db import transaction
from django.test import TestCase, override_settings

from gravewright.actors import services as actors
from gravewright.campaigns.models import Campaign, Membership
from gravewright.items.models import Item
from gravewright.journals import services as journals
from gravewright.journals.models import Journal
from gravewright.journals.tests.test_journals import doc
from gravewright.maps import services as maps
from gravewright.table import domain, permission_services
from gravewright.tokens import services as tokens
from gravewright.tokens.test_visibility import SightScene
from .models import CommittedEvent
from . import test_execution as execution_fixtures


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class NativeEventTests(SightScene, TestCase):
    setUp = execution_fixtures.ExecutionTests.setUp
    request = execution_fixtures.ExecutionTests.request

    def watch(self, event_type, user=None, scene=False):
        question = {'types': [event_type], **({'sceneId': str(self.scene.pk)} if scene else {})}
        baseline = self.request('events', 'read', question, user=user)
        return question, baseline

    def replay(self, subscription, user=None):
        question, initial = subscription
        return self.request('events', 'read', {**question, 'cursor': initial['cursor']}, user=user)

    def assert_quiet(self, subscription, user=None):
        self.assertEqual(self.replay(subscription, user),
                         {'events': [], 'cursor': subscription[1]['cursor'], 'hasMore': False})

    def save_sheet(self, name, *, token=None, rid=None):
        self.actor.refresh_from_db()
        payload = {'actorId': str(self.actor.pk), 'version': self.actor.version,
                   'sheetVersion': self.actor.sheet_version, 'name': name, 'data': self.actor.data}
        if token:
            token.refresh_from_db()
            payload.update(tokenId=str(token.pk), sheetVersion=token.sheet_version, data=token.snapshot)
            payload['data']['token']['name'] = name
        return actors.command(self.campaign.pk, self.gm.pk, 'sheet.save', payload, rid or uuid.uuid4())

    def test_sheet_native_and_sdk_changes_share_receipts_and_current_access(self):
        watched = self.watch('sheets.changed', self.player)
        self.assertIn(str(self.actor.pk), [row['resource']['id'] for row in watched[1]['baseline']['documents']])
        rid = uuid.uuid4()
        payload = {'actorId': str(self.actor.pk), 'version': self.actor.version,
                   'sheetVersion': self.actor.sheet_version, 'name': 'First', 'data': self.actor.data}
        first = actors.command(self.campaign.pk, self.gm.pk, 'sheet.save', payload, rid)
        self.assertEqual(first, actors.command(self.campaign.pk, self.gm.pk, 'sheet.save', payload, rid))
        self.actor.refresh_from_db()
        payload.update(name='Second', version=self.actor.version, sheetVersion=self.actor.sheet_version)
        self.request('operations', 'commit', {'commands': [{'key': 'sheet', 'operation': 'actors.saveSheet', 'payload': payload}]})
        events = self.replay(watched, self.player)['events']
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]['operationId'], str(rid))
        self.assertEqual(events[0]['data'], {'change': 'updated', 'version': 2, 'sheetVersion': 2})
        self.assertNotIn('First', json.dumps(events))
        self.assertEqual(events, self.replay(watched, self.player)['events'])
        self.actor.permissions = {}; self.actor.save(update_fields=['permissions'])
        self.assert_quiet(watched, self.player)

    def test_unlinked_sheet_uses_token_identity_and_denies_visible_nonowners(self):
        self.token.linked = False; self.token.snapshot = deepcopy(self.actor.data); self.token.save()
        watched = self.watch('sheets.changed', self.player, scene=True)
        self.save_sheet('Independent', token=self.token)
        event, = self.replay(watched, self.player)['events']
        self.assertEqual(event['resource'], {'kind': 'token', 'id': str(self.token.pk), 'sceneId': str(self.scene.pk)})
        self.assertEqual(event['data']['sheetVersion'], 2)
        self.actor.permissions = {}; self.actor.save(update_fields=['permissions'])
        self.assert_quiet(watched, self.player)

    def test_item_create_update_delete_and_permission_editor_are_real_facts(self):
        watched = self.watch('items.changed', self.player)
        with patch('gravewright.items.services.types', return_value=[{'id': 'gear'}]):
            made = domain.command(self.campaign.pk, self.gm.pk, 'items', 'create',
                {'name': 'Secret item', 'type': 'gear', 'data': {'private': 'NOT_IN_EVENT'}}, uuid.uuid4())
        self.assert_quiet(watched, self.player)
        permission_services.command(self.campaign.pk, self.gm.pk, 'items', made['id'],
            {'version': 1, 'permissions': {str(self.player.pk): 'read'}}, uuid.uuid4())
        events = self.replay(watched, self.player)['events']
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['data'], {'change': 'updated', 'version': 2})
        domain.command(self.campaign.pk, self.gm.pk, 'items', 'update',
            {'id': made['id'], 'version': 2, 'data': {'private': 'CHANGED'}}, uuid.uuid4())
        domain.command(self.campaign.pk, self.gm.pk, 'items', 'delete',
            {'id': made['id'], 'version': 3}, uuid.uuid4())
        events = self.replay(watched, self.player)['events']
        self.assertEqual([event['data']['change'] for event in events], ['removed'])
        self.assertNotIn('NOT_IN_EVENT', json.dumps(list(CommittedEvent.objects.values('data'))))

    def test_private_journal_edits_do_not_announce_hidden_activity(self):
        journal = Journal.objects.create(campaign=self.campaign, creator=self.gm, title='Shared', visibility='shared')
        watched = self.watch('journals.changed', self.player)
        payload = {'journal_id': str(journal.pk), 'version': 1, 'title': journal.title, 'visibility': 'shared',
                   'data': {'content': doc('Public'), 'gm': {'notes': doc('FIRST_PRIVATE')}}}
        journals.command(self.campaign.pk, self.gm.pk, 'update', payload, uuid.uuid4())
        checkpoint = self.watch('journals.changed', self.player)
        payload['version'] = 2; payload['data']['gm']['notes'] = doc('SECOND_PRIVATE')
        journals.command(self.campaign.pk, self.gm.pk, 'update', payload, uuid.uuid4())
        self.assert_quiet(checkpoint, self.player)
        self.assertEqual(len(self.replay(watched, self.player)['events']), 1)
        payload['version'] = 3; payload['data']['content'] = doc('Public changed')
        journals.command(self.campaign.pk, self.gm.pk, 'update', payload, uuid.uuid4())
        event, = self.replay(checkpoint, self.player)['events']
        self.assertEqual(event['data'], {'change': 'updated', 'version': 4})
        self.assertNotIn('PRIVATE', json.dumps(list(CommittedEvent.objects.values('data'))))

    def test_scene_settings_omit_hidden_name_edits_and_capture_activation(self):
        watched = self.watch('scenes.changed', self.player, scene=True)
        maps.command(self.campaign.pk, self.gm.pk, 'update',
            {'mapId': str(self.scene.pk), 'version': 1, 'settings': {'name': 'SECRET_LAIR'}}, uuid.uuid4())
        self.assert_quiet(watched, self.player)
        maps.command(self.campaign.pk, self.gm.pk, 'update',
            {'mapId': str(self.scene.pk), 'version': 2, 'settings': {'gridSize': 60}}, uuid.uuid4())
        self.assertEqual(len(self.replay(watched, self.player)['events']), 1)
        from gravewright.maps.models import Scene
        other = Scene.objects.create(campaign=self.campaign, name='Next', width=500, height=500, visibility='gm')
        all_scenes = self.watch('scenes.changed', self.player)
        maps.command(self.campaign.pk, self.gm.pk, 'activate', {'mapId': str(other.pk)}, uuid.uuid4())
        event, = self.replay(all_scenes, self.player)['events']
        self.assertEqual(event['resource']['id'], str(other.pk))
        self.assertEqual(event['data']['change'], 'activated')

    def test_token_config_ignores_hidden_conditions_hidden_tokens_and_noops(self):
        watched = self.watch('tokens.changed', self.player, scene=True)
        enemy = self.enemy(2)
        self.light(darkness=0)
        tokens.command(self.campaign.pk, self.gm.pk, 'condition-add',
            {'mapId': str(self.scene.pk), 'tokenIds': [str(enemy.pk)], 'label': 'SECRET_STATUS',
             'kind': 'negative', 'visibility': 'gm'}, uuid.uuid4())
        self.assert_quiet(watched, self.player)
        enemy.refresh_from_db()
        tokens.command(self.campaign.pk, self.gm.pk, 'configure',
            {'mapId': str(self.scene.pk), 'tokenIds': [str(enemy.pk)], 'expectedVersion': enemy.version,
             'values': {'rotation': 45}}, uuid.uuid4())
        event, = self.replay(watched, self.player)['events']
        self.assertEqual(event['resource']['id'], str(enemy.pk))
        self.assertNotIn('SECRET_STATUS', json.dumps(event))
        checkpoint = self.watch('tokens.changed', self.player, scene=True)
        enemy.refresh_from_db()
        tokens.command(self.campaign.pk, self.gm.pk, 'configure',
            {'mapId': str(self.scene.pk), 'tokenIds': [str(enemy.pk)], 'expectedVersion': enemy.version,
             'values': {'rotation': 45}}, uuid.uuid4())
        self.assert_quiet(checkpoint, self.player)
        enemy.hidden = True; enemy.save()
        tokens.command(self.campaign.pk, self.gm.pk, 'vision',
            {'mapId': str(self.scene.pk), 'tokenIds': [str(enemy.pk)], 'enabled': True, 'range': 100}, uuid.uuid4())
        self.assert_quiet(checkpoint, self.player)

    def test_atomic_failure_and_native_failure_leave_no_facts(self):
        self.watch('sheets.changed')
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.save_sheet('Rolled back')
            raise RuntimeError('rollback')
        self.actor.refresh_from_db()
        self.assertEqual(self.actor.name, 'Hero')
        self.assertFalse(CommittedEvent.objects.exists())
        with self.assertRaises(maps.MapError):
            actors.command(self.campaign.pk, self.gm.pk, 'sheet.save', {'actorId': str(self.actor.pk)}, uuid.uuid4())
        self.assertFalse(CommittedEvent.objects.exists())

    def test_baselines_exclude_foreign_and_inaccessible_documents(self):
        foreign = Campaign.objects.create(owner=self.gm, name='Foreign')
        hidden = Item.objects.create(campaign=self.campaign, name='Private', type='gear')
        outside = Item.objects.create(campaign=foreign, name='Foreign', type='gear', permissions={'default': 'read'})
        public = Item.objects.create(campaign=self.campaign, name='Visible', type='gear', permissions={'default': 'read'})
        _, initial = self.watch('items.changed', self.player)
        self.assertEqual([row['resource']['id'] for row in initial['baseline']['documents']], [str(public.pk)])
        self.assertNotIn(str(hidden.pk), json.dumps(initial)); self.assertNotIn(str(outside.pk), json.dumps(initial))

    def test_deleted_tombstones_require_the_role_that_observed_the_document(self):
        item = Item.objects.create(campaign=self.campaign, name='Private', type='gear')
        watched = self.watch('items.changed', self.gm2)
        domain.command(self.campaign.pk, self.gm.pk, 'items', 'delete', {'id': str(item.pk), 'version': 1}, uuid.uuid4())
        row = CommittedEvent.objects.get(type='items.changed')
        from .events import projected
        reader = Membership.objects.select_related('campaign', 'user').get(campaign=self.campaign, user=self.gm2)
        self.assertIsNotNone(projected(reader, row))
        reader.role = 'player'; reader.save(update_fields=['role'])
        self.assertIsNone(projected(reader, row))

    def test_trade_sheet_adapter_keeps_the_parent_native_operation_identity(self):
        watched = self.watch('sheets.changed', self.player)
        rid = uuid.uuid4()
        def trade_command(who, action, payload):
            from gravewright.trade.services import _save_sheet
            changed = deepcopy(self.actor.data)
            changed['token']['name'] = 'Traded'
            _save_sheet(who, self.actor, changed)
            return {'done': True}
        with patch('gravewright.trade.services.command', side_effect=trade_command):
            domain.command(self.campaign.pk, self.gm.pk, 'trade', 'synthetic-trade', {}, rid)
        event, = self.replay(watched, self.player)['events']
        self.assertEqual(event['operationId'], str(rid))

    def test_baseline_bounds_private_scanning_without_disclosing_exhaustion(self):
        Item.objects.bulk_create([Item(campaign=self.campaign, name=f'Private {index}', type='gear') for index in range(8)])
        from . import document_events
        with patch.object(document_events, 'BASELINE_SCAN', 3), patch.object(document_events, 'view', wraps=document_events.view) as project:
            _, initial = self.watch('items.changed', self.player)
        self.assertEqual(project.call_count, 3)
        self.assertEqual(initial['baseline'], {'documents': [], 'documentsPartial': True})
        Item.objects.all().delete()
        _, empty = self.watch('items.changed', self.player)
        self.assertEqual(empty['baseline'], initial['baseline'])

    def test_projection_capacity_rejects_atomically_instead_of_truncating_audience(self):
        self.watch('sheets.changed')
        from .packages import ModuleFailure
        with patch('gravewright.modules.document_events.MAX_PROJECTIONS', 2):
            with self.assertRaises(ModuleFailure) as failure:
                self.save_sheet('Rejected')
        self.assertEqual(failure.exception.code, 'limit')
        self.actor.refresh_from_db()
        self.assertEqual(self.actor.name, 'Hero')
        self.assertFalse(CommittedEvent.objects.exists())

    def test_projection_budget_is_shared_by_nested_native_sheet_mutations(self):
        self.watch('sheets.changed')
        from .packages import ModuleFailure
        def trade_command(who, action, payload):
            from gravewright.trade.services import _save_sheet
            for name in ('First', 'Second'):
                self.actor.refresh_from_db()
                changed = deepcopy(self.actor.data)
                changed['token']['name'] = name
                _save_sheet(who, self.actor, changed)
            return {}
        with patch('gravewright.modules.document_events.MAX_PROJECTIONS', 8), patch(
                'gravewright.trade.services.command', side_effect=trade_command):
            with self.assertRaises(ModuleFailure) as failure:
                domain.command(self.campaign.pk, self.gm.pk, 'trade', 'synthetic-trade', {}, uuid.uuid4())
        self.assertEqual(failure.exception.code, 'limit')
        self.actor.refresh_from_db()
        self.assertEqual(self.actor.version, 1)
        self.assertFalse(CommittedEvent.objects.exists())
