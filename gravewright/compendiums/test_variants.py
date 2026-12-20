"""Table variants filter catalog metadata, reads and imports without deleting data."""
from copy import deepcopy
import json
import re
import io
import zipfile
from unittest.mock import patch

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from gravewright.campaigns.variants import resolve, validate_manifest
from gravewright.modules.models import ModuleSet, ModuleValue
from gravewright.modules.packages import Contracts, ModuleFailure, host
from gravewright.table.domain import MapError
from .models import Pack, Entry
from . import test_installed_packages as fixtures
SYSTEM = fixtures.SYSTEM


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
                   CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}})
class VariantTests(TestCase):
    setUp = fixtures.InstalledCompendiumTests.setUp
    collection = fixtures.InstalledCompendiumTests.collection
    entry_id = fixtures.InstalledCompendiumTests.entry_id
    state = fixtures.InstalledCompendiumTests.state
    command = fixtures.InstalledCompendiumTests.command
    pack = fixtures.InstalledCompendiumTests.pack

    def install(self, *args, **kwargs):
        self.manifest['system']['variants'] = {
            'storageKey': 'rules', 'selectionPath': 'edition', 'documentPath': 'rulesEdition',
            'default': '2014', 'values': ['2014', '2024'],
            'collections': {'compendiums/2014.json': '2014', 'compendiums/2024.json': '2024'},
        }
        return fixtures.InstalledCompendiumTests.install(self, *args, **kwargs)

    def select(self, value, expected='current', action='set'):
        row = ModuleValue.objects.filter(campaign=self.campaign, module_id=SYSTEM, user_key='', key='rules').first()
        return host().storage(self.campaign.pk, SYSTEM, '', ModuleSet.objects.get(campaign=self.campaign).revision,
                              action, 'rules', {'edition': value}, (row.revision if row else None) if expected == 'current' else expected)

    def test_catalog_switch_filters_both_directions_and_keeps_stable_ids(self):
        first = self.pack()
        self.assertEqual({p['variant'] for p in self.state()['packs']}, {'2014'})
        self.select('2024')
        self.assertEqual({p['variant'] for p in self.state()['packs']}, {'2024'})
        for action in ('read', 'import'):
            with self.assertRaises(MapError):
                self.command(action, {'packId': first['id'], 'id': first['entries'][0]['id']})
        self.select('2014')
        self.assertEqual(self.pack()['id'], first['id'])
        self.assertEqual(self.command('read', {'packId': first['id'], 'id': first['entries'][0]['id']})['data']['rulesEdition'], '2014')

    def test_excluded_collection_files_are_not_opened_for_state(self):
        manager = host()
        with patch('gravewright.modules.packages.host', return_value=manager), patch.object(manager, 'verify_installed', wraps=manager.verify_installed) as verify:
            self.state()
        self.assertEqual([call.args[1] for call in verify.call_args_list], ['compendiums/2014.json'])

    def test_custom_catalog_filters_sql_metadata_and_rejects_mixed_batch(self):
        pack = Pack.objects.create(campaign=self.campaign, name='Custom', shared=True)
        rows = [Entry.objects.create(pack=pack, name=str(tag), kind='item', data={'type': 'weapon', 'data': {'rulesEdition': tag, 'description': 'body'}})
                for tag in ('2014', '2024', None, '')]
        with CaptureQueriesContext(connection) as queries:
            visible = next(p for p in self.state()['packs'] if p['id'] == str(pack.pk))
        self.assertEqual({e['id'] for e in visible['entries']}, {str(rows[i].pk) for i in (0, 2, 3)})
        entry_queries = [q['sql'] for q in queries if 'FROM "gravewright_compendiums_entry"' in q['sql']]
        self.assertTrue(entry_queries)
        self.assertFalse(any(re.search(r'(?:SELECT |, )"gravewright_compendiums_entry"\."data"(?:, | FROM)', q) for q in entry_queries))
        for action, extra in [('read', {'ids': [str(rows[0].pk), str(rows[1].pk)]}), ('read', {'id': str(rows[1].pk)}), ('import', {'id': str(rows[1].pk)})]:
            with self.assertRaises(MapError):
                self.command(action, {'packId': str(pack.pk), **extra})
        self.select('2024')
        self.assertEqual(len(next(p for p in self.state()['packs'] if p['id'] == str(pack.pk))['entries']), 3)
        self.assertEqual(Entry.objects.filter(pack=pack).count(), 4)

    def test_hidden_only_custom_pack_disappears_but_empty_pack_remains(self):
        hidden = Pack.objects.create(campaign=self.campaign, name='Hidden')
        Entry.objects.create(pack=hidden, name='Hidden', kind='item', data={'data': {'rulesEdition': '2024'}})
        empty = Pack.objects.create(campaign=self.campaign, name='Empty')
        ids = {p['id'] for p in self.state()['packs']}
        self.assertNotIn(str(hidden.pk), ids)
        self.assertIn(str(empty.pk), ids)

    def test_selection_validates_and_notifies_after_commit_and_preserves_cas(self):
        with patch('gravewright.realtime.dispatch.send') as send, self.captureOnCommitCallbacks(execute=True):
            result = self.select('2024')
            send.assert_not_called()
        self.assertEqual(send.call_count, 1)
        self.assertIn('resources:compendiums', send.call_args.args[1]['refresh'])
        for value in ('unknown', None, 2024, {}, []):
            with self.assertRaises(ModuleFailure):
                self.select(value)
        with self.assertRaises(ModuleFailure) as stale:
            self.select('2014', expected=None)
        self.assertEqual(stale.exception.code, 'conflict')
        self.assertEqual(resolve(self.campaign).selected, '2024')
        self.select(None, action='delete')
        self.assertEqual(resolve(self.campaign).selected, '2014')

    def test_failed_transaction_keeps_selection_and_discards_refresh(self):
        from django.db import transaction
        with patch('gravewright.realtime.dispatch.send') as send, self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(RuntimeError), transaction.atomic():
                self.select('2024')
                raise RuntimeError('Fixture rollback')
        send.assert_not_called()
        self.assertEqual(resolve(self.campaign).selected, '2014')

    def test_legacy_collections_filter_entries_and_hidden_identifiers(self):
        root = self.directory / 'legacy-content' / 'legacy'
        root.mkdir(parents=True)
        collection = {'name': 'Legacy', 'campaigns': [str(self.campaign.pk)], 'packs': [
            {'id': 'mixed', 'label': 'Mixed', 'type': 'item_pack', 'entries': [
                {'id': tag, 'name': tag, 'type': 'weapon', 'data': {'rulesEdition': tag}} for tag in ('2014', '2024')]}]}
        (root / 'index.json').write_text(json.dumps(collection))
        pack = next(p for p in self.state()['packs'] if p['name'].startswith('Legacy'))
        self.assertEqual([e['id'] for e in pack['entries']], ['2014'])
        with self.assertRaises(MapError):
            self.command('read', {'packId': pack['id'], 'ids': ['2014', '2024']})

    def test_addon_catalog_variant_filters_untagged_entries_and_tags_read_and_import(self):
        manifest = {'id': 'example.variant-addon', 'name': 'Addon', 'version': '1.0.0',
                    'description': 'Synthetic fixture', 'author': 'Tests', 'license': 'MIT',
                    'sdk': {'requires': '>=1.0.0 <2.0.0', 'tested': '1.0.0'},
                    'content': {'compendiums': ['catalog.json'], 'requiresSystem': {'id': SYSTEM}, 'variant': '2024'}}
        collection = {'name': 'Addon', 'packs': [{'id': 'items', 'label': 'Items', 'type': 'item_pack',
                      'entries': [{'id': 'gear', 'name': 'Gear', 'type': 'weapon', 'systemId': SYSTEM, 'data': {}}]}]}
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w') as archive:
            archive.writestr('manifest.json', json.dumps(manifest))
            archive.writestr('catalog.json', json.dumps(collection))
        host().install_local(output.getvalue(), expected_type='module')
        selected = ModuleSet.objects.get(campaign=self.campaign)
        host().configure(self.campaign.pk, {**selected.modules, manifest['id']: manifest['version']}, {}, selected.revision)
        self.assertFalse(any(p['name'].startswith('Addon') for p in self.state()['packs']))
        self.select('2024')
        pack = next(p for p in self.state()['packs'] if p['name'].startswith('Addon'))
        self.assertEqual(pack['variant'], '2024')
        self.assertEqual(pack['entries'][0]['variant'], '2024')
        payload = {'packId': pack['id'], 'id': 'gear'}
        self.assertEqual(self.command('read', payload)['data']['rulesEdition'], '2024')
        created = self.command('import', payload)
        from gravewright.items.models import Item
        self.assertEqual(Item.objects.get(pk=created['id']).data['rulesEdition'], '2024')
        self.select('2014')
        with self.assertRaises(MapError):
            self.command('read', payload)

    def test_invalid_variant_contracts_rejected(self):
        for changes in ({'default': 'unknown'}, {'documentPath': 'constructor.value'},
                        {'documentPath': 'rules__contains'}, {'storageKey': 'bad\x00key'},
                        {'selectionPath': 'edition.__proto__'}, {'collections': {'missing.json': '2014'}},
                        {'collections': {'compendiums/2014.json': 'unknown'}}):
            manifest = deepcopy(self.manifest)
            manifest['system']['variants'].update(changes)
            with self.assertRaises((ValueError, ModuleFailure)):
                Contracts().validate('schemas/manifest.json', manifest)
                validate_manifest(manifest)
