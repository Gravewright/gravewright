"""Read dependencies and published results preserve authority across retries."""
from datetime import timedelta
from unittest.mock import patch
import uuid

from django.test import TestCase
from django.utils import timezone

from gravewright.campaigns.models import Campaign, Membership
from gravewright.items.models import Item
from gravewright.tokens.test_visibility import SightScene
from .models import CommittedEvent, ModuleRecord, ModuleValue, Operation, Package, Workflow
from .packages import ModuleFailure
from .test_execution import ExecutionTests, MODULE


class TransactionGuaranteeTests(SightScene, TestCase):
    setUp = ExecutionTests.setUp
    request = ExecutionTests.request
    batch = ExecutionTests.batch
    start = ExecutionTests.start
    claim = ExecutionTests.claim

    def item(self, **values):
        return Item.objects.create(campaign=self.campaign, name='Synthetic dependency', type='gear',
                                   system_id=self.campaign.system, data={}, **values)

    def guard(self, kind, row, **values):
        return {'resource': {'kind': kind, 'id': str(row.pk)}, 'expectedVersion': row.version, **values}

    def test_read_only_item_conflict_precedes_every_write(self):
        item = self.item()
        batch = {**self.batch(), 'preconditions': [self.guard('item', item)]}
        Item.objects.filter(pk=item.pk).update(version=item.version + 1)
        self.request('operations', 'commit', batch, error='conflict')
        self.assertFalse(ModuleRecord.objects.exists())
        self.assertFalse(Operation.objects.exists())

    def test_retry_preserves_receipt_even_after_dependency_changes(self):
        item = self.item()
        batch, rid = {**self.batch(), 'preconditions': [self.guard('item', item)]}, uuid.uuid4()
        result = self.request('operations', 'commit', batch, rid=rid)
        Item.objects.filter(pk=item.pk).update(version=item.version + 1)
        self.assertEqual(result, self.request('operations', 'commit', batch, rid=rid))
        self.assertEqual(ModuleRecord.objects.count(), 1)
        item.delete()
        self.request('operations', 'get', {'id': str(rid)}, error='not_found')

    def test_cross_campaign_dependency_never_exposes_a_revision(self):
        item = self.item()
        foreign = Campaign.objects.create(owner=self.gm, name='Other campaign')
        Item.objects.filter(pk=item.pk).update(campaign=foreign)
        self.request('operations', 'commit', {**self.batch(), 'preconditions': [self.guard('item', item)]}, error='not_found')

    def test_sheet_revision_and_strict_revision_types(self):
        guard = self.guard('actor', self.actor, expectedSheetVersion=self.actor.sheet_version + 1)
        self.request('operations', 'commit', {**self.batch(), 'preconditions': [guard]}, error='conflict')
        guard['expectedVersion'] = True
        self.request('operations', 'commit', {**self.batch(), 'preconditions': [guard]}, error='invalid_data')
        self.request('operations', 'commit', {**self.batch(), 'preconditions': [None]}, error='invalid_data')
        self.request('operations', 'commit', {**self.batch(), 'preconditions': [guard] * 65}, error='limit')

    def test_storage_dependency_guards_absence_and_opaque_revision(self):
        guard = {'resource': {'kind': 'storage', 'scope': 'table', 'key': 'difficulty'}, 'expectedRevision': None}
        batch = {**self.batch(), 'preconditions': [guard]}
        self.request('operations', 'commit', batch)
        ModuleValue.objects.create(campaign=self.campaign, module_id=MODULE, user_key='', key='difficulty',
                                   revision='current', value=3)
        self.request('operations', 'commit', batch, error='conflict')
        guard['expectedRevision'] = 'current'
        self.request('operations', 'commit', batch)
        self.assertEqual(ModuleRecord.objects.count(), 2)

    def test_linked_token_sheet_dependency_uses_the_actor_sheet_revision(self):
        self.assertTrue(self.token.linked)
        guard = self.guard('token', self.token, expectedSheetVersion=self.actor.sheet_version)
        self.actor.sheet_version += 1
        self.actor.save()
        self.request('operations', 'commit', {**self.batch(), 'preconditions': [guard]}, error='conflict')

    def test_record_dependency_and_late_failure_roll_back_together(self):
        record = self.request('operations', 'commit', self.batch())['results'][0]['value']
        guard = {'resource': {'kind': 'record', 'collection': 'notes', 'id': record['id']}, 'expectedVersion': record['version']}
        batch = {**self.batch('second'), 'preconditions': [guard]}
        batch['commands'].append({'key': 'invalid', 'operation': 'database.update', 'payload': {
            'collection': 'notes', 'id': str(uuid.uuid4()), 'ifVersion': 1, 'patch': {'text': 'never'}}})
        self.request('operations', 'commit', batch, error='not_found')
        self.assertEqual(list(ModuleRecord.objects.values_list('data', flat=True)), [{'text': 'first'}])

    def publication_definition(self):
        package = Package.objects.get(module_id=MODULE)
        package.manifest['workflows']['action']['steps']['result'] = {
            'kind': 'publish', 'schema': {'type': 'object', 'properties': {'total': {'type': 'integer'}},
                                        'required': ['total'], 'additionalProperties': False}}
        package.save()

    def test_publication_is_explicit_private_and_recovers_without_duplicates(self):
        self.publication_definition()
        row, question = self.start(), {'types': ['workflows.published']}
        baseline = self.request('events', 'read', question, user=self.player)
        lease = self.claim(row)
        self.request('workflows', 'step', {**lease, 'stepId': 'save', 'kind': 'checkpoint', 'data': {'secret': 'never publish'}})
        payload = {**lease, 'stepId': 'result', 'kind': 'publish',
                   'data': {'value': {'total': 7}, 'audience': {'users': [str(self.player.pk)]}}}
        first = self.request('workflows', 'step', payload)
        self.assertEqual(first, self.request('workflows', 'step', payload))
        self.assertEqual(CommittedEvent.objects.filter(type='workflows.published').count(), 1)
        received = self.request('workflows', 'get', {'id': row['id']}, user=self.player)
        self.assertEqual(received['publications'][0]['value'], {'total': 7})
        self.assertNotIn('checkpoint', received)
        self.assertNotIn('result', received)
        self.assertNotIn('input', received)
        self.assertEqual(received['steps'], [])
        page = self.request('events', 'read', {**question, 'cursor': baseline['cursor']}, user=self.player)
        self.assertEqual(page['events'][0]['data']['id'], first['value']['publicationId'])
        self.assertEqual(page['events'][0]['data']['value'], {'total': 7})
        reconnect = self.request('events', 'read', question, user=self.player)
        self.assertEqual(reconnect['baseline']['publications'][0]['data']['id'], first['value']['publicationId'])
        self.request('workflows', 'step', {**payload, 'data': {**payload['data'], 'value': {'total': 8}}}, error='conflict')

    def test_publication_rechecks_reference_access_on_read_and_replay(self):
        self.publication_definition()
        item = self.item(permissions={'default': 'read'})
        row = self.start()
        question = {'types': ['workflows.published']}
        baseline = self.request('events', 'read', question, user=self.player)
        lease = self.claim(row)
        self.request('workflows', 'step', {**lease, 'stepId': 'result', 'kind': 'publish', 'data': {
            'value': {'total': 7}, 'audience': {'users': [str(self.player.pk)]},
            'references': [{'kind': 'item', 'id': str(item.pk)}]}})
        self.assertEqual(len(self.request('workflows', 'get', {'id': row['id']}, user=self.player)['publications']), 1)
        item.permissions = {'default': 'none'}
        item.save()
        self.request('workflows', 'get', {'id': row['id']}, user=self.player, error='not_found')
        page = self.request('events', 'read', {**question, 'cursor': baseline['cursor']}, user=self.player)
        self.assertEqual(page['events'], [])
        self.assertEqual(page['cursor'], baseline['cursor'])

    def test_publication_schema_and_audience_validation_write_nothing(self):
        self.publication_definition()
        row = self.start()
        lease = self.claim(row)
        payload = {**lease, 'stepId': 'result', 'kind': 'publish',
                   'data': {'value': {'total': 'invalid'}, 'audience': {'owner': True}}}
        self.request('workflows', 'step', payload, error='invalid_data')
        payload['data'] = {'value': {'total': 7}, 'audience': {'gm': 1}}
        self.request('workflows', 'step', payload, error='invalid_data')
        payload['data']['audience'] = {'users': [str(uuid.uuid4())]}
        self.request('workflows', 'step', payload, error='not_found')
        self.assertFalse(CommittedEvent.objects.exists())

    def test_publication_journal_rolls_back_if_execution_storage_fails(self):
        self.publication_definition()
        row, lease = self.start(), None
        lease = self.claim(row)
        with patch('gravewright.modules.workflows.reserve', side_effect=ModuleFailure('limit')):
            self.request('workflows', 'step', {**lease, 'stepId': 'result', 'kind': 'publish', 'data': {
                'value': {'total': 7}, 'audience': {'gm': True}}}, error='limit')
        self.assertFalse(Workflow.objects.get(pk=row['id']).steps.exists())
        self.assertFalse(CommittedEvent.objects.exists())

    def test_handoff_retains_publication_identity(self):
        self.publication_definition()
        row = self.start()
        first = self.claim(row)
        data = {'stepId': 'result', 'kind': 'publish', 'data': {'value': {'total': 3}, 'audience': {'gm': True}}}
        receipt = self.request('workflows', 'step', {**first, **data})
        Workflow.objects.filter(pk=row['id']).update(lease_until=timezone.now() - timedelta(seconds=1))
        second = self.claim(row, self.gm2)
        self.assertEqual(receipt, self.request('workflows', 'step', {**second, **data}, user=self.gm2))
        self.assertEqual(CommittedEvent.objects.count(), 1)
