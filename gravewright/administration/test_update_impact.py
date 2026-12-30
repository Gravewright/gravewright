"""What an update breaks is read from published lists and the installed packages."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign
from gravewright.modules.models import ModuleSet, Package

from . import release_changes, update_impact
from .models import HostSettings
from .updates import CoreUpdateService

REPOSITORY = 'example/gravewright-django'


def changes(release, **values):
    return {'format': 1, 'version': release, 'sdk': '1.3.0', 'changes': [], **values}


def change(identifier, severity='changes', area='game', **text):
    return {'id': identifier, 'area': area, 'severity': severity, 'text': {'en': identifier, **text}}


class ReleaseChangesTests(SimpleTestCase):
    def parse(self, **values):
        return release_changes.parse(json.dumps(changes('0.4.7', **values)).encode(), '0.4.7')

    def test_valid_list_keeps_markup_as_plain_text(self):
        markup = '<img src=x onerror=alert(1)>'
        row = self.parse(changes=[{**change('markup'), 'text': {'en': markup}}])
        self.assertEqual(row['changes'][0]['text']['en'], markup)

    def test_malformed_lists_are_refused(self):
        invalid = [
            {'format': 2}, {'format': True}, {'version': '0.4.8'}, {'sdk': '1.3'}, {'sdk': None}, {'changes': {}},
            {'changes': [change('a'), change('a')]}, {'changes': [change('Upper')]},
            {'changes': [change('a', severity='maybe')]}, {'changes': [change('a', area='other')]},
            {'changes': [{'id': 'a', 'area': 'game', 'severity': 'changes', 'text': {'pt-BR': 'Só português'}}]},
            {'changes': [change('a', fr='')]}, {'changes': [change('a', fr='x' * 401)]},
            {'api': {'removed': ['i18n']}}, {'api': {'removed': ['i18n.register()']}}, {'api': []},
            {'texts': 'Save'}, {'texts': [1]}, {'texts': ['x'] * (release_changes.MAX_TEXTS + 1)},
        ]
        for values in invalid:
            with self.subTest(values=str(values)[:80]), self.assertRaises(ValueError):
                self.parse(**values)
        for raw in (b'', b'[]', b'{', b'\xff', b'[' * 200_000, b' ' * (release_changes.MAX_BYTES + 1)):
            with self.subTest(raw=raw[:8]), self.assertRaises(ValueError):
                release_changes.parse(raw, '0.4.7')

    def test_skipped_versions_are_joined_without_repeating(self):
        first = release_changes.parse(json.dumps(changes('0.4.6', changes=[
            change('shared', 'breaks'), change('first')], api={'removed': ['a.one'], 'changed': ['a.two']},
            texts=['Save', 'Open'])).encode(), '0.4.6')
        second = release_changes.parse(json.dumps(changes('0.4.7', changes=[
            {**change('shared'), 'text': {'en': 'Newer wording'}}, change('second')],
            api={'removed': ['a.one', 'a.two']}, texts=['Save', 'Close'])).encode(), '0.4.7')
        merged = release_changes.merge([first, second])
        self.assertEqual([row['id'] for row in merged['changes']], ['shared', 'first', 'second'])
        self.assertEqual((merged['changes'][0]['severity'], merged['changes'][0]['text']['en']), ('breaks', 'Newer wording'))
        self.assertEqual(merged['removed'], {'a.one': '0.4.6', 'a.two': '0.4.7'})
        self.assertEqual(merged['changed'], {})
        self.assertEqual(merged['texts'], ['Close', 'Open', 'Save'])

    def test_a_break_in_the_module_api_needs_a_new_major_sdk(self):
        def check(sdk, methods, *, contract_sdk=None, **values):
            contract = {'version': contract_sdk or sdk, 'reads': {'i18n': methods}}
            release = {'sdk': sdk, 'changes': [], 'api': {'removed': [], 'changed': []}, **values}
            release_changes.check_sdk(release, contract, {'sdk': '1.3.0', 'api': ['i18n.t', 'i18n.register']})
        removed = {'api': {'removed': ['i18n.register'], 'changed': []}}
        check('1.3.0', ['t', 'register'])
        check('1.4.0', ['t', 'register', 'locale'])
        check('2.0.0', ['t'], **removed)
        refused = [
            (('1.4.0', ['t']), removed),                       # break without a major number
            (('2.0.0', ['t']), {}),                            # removal nobody listed
            (('2.0.0', ['t', 'register']), removed),           # listed but still there
            (('1.3.0', ['t', 'register', 'locale']), {}),      # addition without a number
            (('1.2.0', ['t', 'register']), {}),                # number going back
            (('1.3.0', ['t', 'register']), {'contract_sdk': '1.4.0'}),
            (('1.4.0', ['t', 'register']), {'changes': [change('a', 'breaks', 'modules')]}),
        ]
        for args, values in refused:
            with self.subTest(args=args, values=values), self.assertRaises(ValueError):
                check(*args, **values)

    def test_removed_preferences_surface_uses_its_registry_in_the_wire_list(self):
        baseline = {'sdk': '1.4.0', 'api': ['preferences', 'ui.register']}
        contract = {'version': '1.0.0', 'replaces': '1.4.0'}
        release = self.parse(sdk='1.0.0', api={'removed': ['ui.register']})
        release_changes.check_sdk(release, contract, baseline)
        release['api']['removed'] = []
        with self.assertRaisesRegex(ValueError, 'ui.register'):
            release_changes.check_sdk(release, contract, baseline)

    def test_pdf_commands_are_checked_against_the_released_api(self):
        contract = {'version': '1.1.0', 'modules': {'pdf': ['open', 'read', 'show']}}
        self.assertEqual(release_changes.api_names(contract), {'pdf.open', 'pdf.read', 'pdf.show'})
        baseline = {'sdk': '1.1.0', 'api': ['pdf.open', 'pdf.read', 'pdf.show', 'pdf.old']}
        release = self.parse(sdk='1.1.0')
        with self.assertRaisesRegex(ValueError, 'pdf.old'):
            release_changes.check_sdk(release, contract, baseline)


@override_settings(GRAVEWRIGHT_RELEASES_REPOSITORY=REPOSITORY)
class PendingChangesTests(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = Path(directory.name) / 'updates.json'
        self.files, self.releases = {}, []

    def publish(self, version, document=None, *, digest=None):
        root = f'https://github.com/{REPOSITORY}/releases/download/v{version}/'
        assets = [{'name': f'Gravewright-{version}-django.zip', 'browser_download_url': f'{root}Gravewright-{version}-django.zip',
                   'digest': 'sha256:' + 'a' * 64, 'size': 10}]
        if document is not None:
            raw = document if isinstance(document, bytes) else json.dumps(document).encode()
            name = release_changes.asset_name(version)
            self.files[root + name] = raw
            assets.append({'name': name, 'browser_download_url': root + name, 'size': len(raw),
                           'digest': 'sha256:' + (digest or hashlib.sha256(raw).hexdigest())})
        self.releases.insert(0, {'tag_name': 'v' + version, 'html_url': f'https://github.com/{REPOSITORY}/releases/tag/v{version}',
                                 'draft': False, 'prerelease': False, 'assets': assets})

    def fetch(self, url, limit):
        if url in self.files:
            if self.files[url] is None:
                raise OSError('offline')
            return self.files[url]
        self.assertIn('api.github.com', url)
        return json.dumps(self.releases).encode()

    def service(self):
        return CoreUpdateService(fetcher=self.fetch, cache_path=self.cache, current_version='0.4.5')

    def pending(self):
        result = self.service().check()
        self.assertEqual(result['status'], 'available', result)
        self.assertNotIn('pendingChanges', result)
        return self.service().pending_changes()

    def test_every_release_on_the_way_is_read(self):
        self.publish('0.4.5', changes('0.4.5', changes=[change('installed')]))
        self.publish('0.4.6', changes('0.4.6', changes=[change('first')]))
        self.publish('0.4.7', changes('0.4.7', sdk='2.0.0', changes=[change('second')], api={'removed': ['i18n.register']}))
        pending = self.pending()
        self.assertEqual([row['id'] for row in pending['changes']], ['first', 'second'])
        self.assertEqual((pending['sdk'], pending['missing']), ('2.0.0', []))
        self.assertEqual(pending['removed'], {'i18n.register': '0.4.7'})

    def test_an_unreachable_github_differs_from_an_error_it_answers(self):
        from urllib.error import HTTPError, URLError
        for error, offline in ((URLError('no route'), True), (TimeoutError(), True),
                               (HTTPError('https://api.github.com', 403, 'limit', None, None), False)):
            def fail(*_):
                raise error
            result = CoreUpdateService(fetcher=fail, cache_path=self.cache, current_version='0.4.5').check()
            self.assertEqual((result['status'], result['offline']), ('failed', offline))

    def test_a_container_reads_the_same_lists(self):
        self.publish('0.4.6', changes('0.4.6', changes=[change('first')]))
        with patch('gravewright.administration.updates._install_format', return_value='container'):
            self.assertEqual([row['id'] for row in self.pending()['changes']], ['first'])

    def test_absent_invalid_tampered_and_unreachable_lists_are_named(self):
        self.publish('0.4.6')
        self.publish('0.4.7', b'{')
        self.publish('0.4.8', changes('0.4.8'), digest='b' * 64)
        self.publish('0.4.9', changes('0.4.9'))
        self.files[next(url for url in self.files if '0.4.9' in url)] = None
        pending = self.pending()
        self.assertEqual({row['version']: row['reason'] for row in pending['missing']}, {
            '0.4.6': 'unpublished', '0.4.7': 'invalid', '0.4.8': 'invalid', '0.4.9': 'offline'})
        self.assertIsNone(pending['sdk'])

    def test_a_check_stored_by_an_older_host_does_not_claim_that_nothing_changes(self):
        self.publish('0.4.6', changes('0.4.6'))
        self.pending()
        stored = json.loads(self.cache.read_text())
        del stored['pendingChanges']
        self.cache.write_text(json.dumps(stored))
        self.assertEqual(self.service().pending_changes(),
                         {'missing': [{'version': '0.4.6', 'reason': 'unpublished'}]})


class UpdateImpactTests(TestCase):
    def setUp(self):
        cache.clear()
        update_impact.cited.cache_clear()
        self.owner = User.objects.create_user(email='owner@example.test', password='password123', name='Owner', role='owner')
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        settings = override_settings(GRAVEWRIGHT_MODULES_ROOT=str(self.root))
        settings.enable()
        self.addCleanup(settings.disable)

    def install(self, module_id, version='1.0.0', *, sdk='>=1.0.0 <2.0.0', code='', tables=(), catalogs=None):
        digest = 'a' * 64
        folder = self.root / 'packages' / module_id / version / digest
        folder.mkdir(parents=True)
        (folder / 'main.js').write_text(code, encoding='utf-8')
        for name in tables:
            campaign, _ = Campaign.objects.get_or_create(owner=self.owner, name=name)
            row, _ = ModuleSet.objects.get_or_create(campaign=campaign)
            row.modules = {**row.modules, module_id: version}
            row.save()
        return Package.objects.create(module_id=module_id, version=version, digest=digest, record={},
                                      manifest={'name': module_id.title(), 'sdk': {'requires': sdk, 'tested': '1.0.0'}},
                                      locale_catalogs=catalogs or {})

    def pending(self, sdk='1.3.0', **values):
        return {'changes': [], 'removed': {}, 'changed': {}, 'texts': [], 'missing': [], 'sdk': sdk, **values}

    def test_incompatible_sdk_names_every_table_and_the_compatible_release(self):
        self.install('dice', tables=('Zeta', 'Alfa'))
        self.install('open', sdk='>=1.0.0')
        records = [{'id': 'dice', 'version': version, 'sdk': sdk} for version, sdk in
                   (('1.1.0', '>=1.0.0 <2.0.0'), ('2.0.0', '>=2.0.0 <3.0.0'))]
        result = update_impact.analyse(self.pending('2.0.0'), records)
        self.assertEqual(result['stops'], [{'kind': 'package', 'id': 'dice', 'name': 'Dice', 'version': '1.0.0',
                                            'tables': ['Alfa', 'Zeta'], 'newer': '2.0.0'}])
        self.assertEqual(result['may'] + result['changes'], [])
        self.assertNotIn('newer', update_impact.analyse(self.pending('2.0.0'))['stops'][0])
        self.assertIsNone(update_impact.analyse(self.pending('2.0.0'), [])['stops'][0]['newer'])

    def test_removed_and_changed_apis_are_found_in_the_code(self):
        self.install('uses', code='const x = api.i18n?.register(1);', tables=('Mesa',))
        self.install('changed', code='api.maps . layers()')
        self.install('other', code='api.i18n.registered(); api.maps.layersOf()')
        result = update_impact.analyse(self.pending(removed={'i18n.register': '0.4.7'}, changed={'maps.layers': '0.4.6'}), [])
        self.assertEqual([(row['name'], row['apis']) for row in result['may']],
                         [('Uses', [{'name': 'i18n.register', 'version': '0.4.7'}])])
        self.assertEqual([(row['name'], row['state']) for row in result['changes']], [('Changed', 'changed')])
        self.assertEqual(result['stops'], [])

    def test_language_package_counts_the_texts_it_lacks(self):
        self.install('words', catalogs={'pt-BR': {'messages': {'Save': 'Salvar'}}, 'es': {'messages': {'Save': 'Guardar', 'Open': 'Abrir'}}})
        result = update_impact.analyse(self.pending(texts=['Save', 'Open', 'Close']), [])
        self.assertEqual([(row['kind'], row['count']) for row in result['changes']], [('texts', 2)])

    def test_nothing_affected(self):
        self.install('dice')
        self.assertEqual(update_impact.analyse(self.pending(), []), {'stops': [], 'may': [], 'changes': [], 'missing': []})

    def test_stopped_modules_are_shown_until_the_owner_closes_the_list(self):
        self.install('broken', sdk='>=0.1.0 <1.0.0', tables=('Mesa',))
        self.install('dice')
        url = '/api/admin/updates/'
        self.client.force_login(self.owner)
        for _ in range(2):
            rows = self.client.post(url + 'stopped').json()['modules']
            self.assertEqual([(row['name'], row['version'], row['tables']) for row in rows], [('Broken', '1.0.0', ['Mesa'])])
        self.client.post(url + 'stopped-seen')
        self.assertEqual(self.client.post(url + 'stopped').json(), {'modules': []})
        self.assertEqual(HostSettings.objects.get(pk=1).stopped_seen, ['broken@1.0.0'])
        player = User.objects.create_user(email='player@example.test', password='password123', name='Player')
        self.client.force_login(player)
        for action in ('impact', 'stopped', 'stopped-seen'):
            self.assertEqual(self.client.post(url + action).status_code, 403)

    def test_a_break_keeps_the_previous_version_whatever_the_page_asked(self):
        import os
        from scripts.update_supervisor import read
        from .automatic_updates import request_update
        self.install('dice')
        with tempfile.TemporaryDirectory() as state, self.settings(BASE_DIR=Path(state)), \
                patch.dict(os.environ, {'GRAVEWRIGHT_MANAGED_STATE': state}), \
                patch('gravewright.administration.automatic_updates.CoreUpdateService') as service:
            service.return_value.check.return_value = {'status': 'available', 'availableVersion': '0.4.7', 'artifact': {}}
            service.return_value.pending_changes.return_value = self.pending('2.0.0')
            request_update('0.4.7', keep_old=False)
            self.assertIs(read(Path(state) / 'job.json')['keep_old'], True)

    def test_the_launcher_receives_the_analysis_and_loses_it_when_it_no_longer_applies(self):
        from .automatic_updates import publish
        with tempfile.TemporaryDirectory() as root, self.settings(BASE_DIR=Path(root)):
            publish({'availableVersion': '0.4.7'})
            self.assertFalse((Path(root) / 'data').exists())
            (Path(root) / 'data/launcher').mkdir(parents=True)
            publish({'availableVersion': '0.4.7'})
            target = Path(root) / 'data/launcher/update.json'
            self.assertEqual(json.loads(target.read_text()), {'availableVersion': '0.4.7'})
            publish({'status': 'current'})
            self.assertEqual(json.loads(target.read_text()), {'status': 'current'})

    def test_the_command_writes_for_the_launcher_what_the_page_shows(self):
        from django.core.management import call_command
        self.install('dice', tables=('Mesa',))
        release = {'status': 'available', 'currentVersion': '0.4.6', 'availableVersion': '0.4.7'}
        with tempfile.TemporaryDirectory() as root, self.settings(BASE_DIR=Path(root)), \
                patch('gravewright.administration.management.commands.check_updates.CoreUpdateService') as checked, \
                patch('gravewright.administration.automatic_updates.CoreUpdateService') as service, \
                patch('gravewright.administration.update_impact.marketplace_records', return_value=[]):
            (Path(root) / 'data/launcher').mkdir(parents=True)
            target = Path(root) / 'data/launcher/update.json'
            checked.return_value.check.return_value = release
            service.return_value.status.return_value = release
            service.return_value.pending_changes.return_value = self.pending('2.0.0')
            call_command('check_updates', verbosity=0, stdout=io.StringIO())
            self.assertEqual(json.loads(target.read_text()), {
                **release, **update_impact.analyse(self.pending('2.0.0'), [])})
            service.return_value.pending_changes.return_value = {}
            for status in ({'status': 'failed', 'offline': True}, {'status': 'failed', 'offline': False}, {'status': 'current'}):
                service.return_value.status.return_value = {'currentVersion': '0.4.6', **status}
                call_command('check_updates', verbosity=0, stdout=io.StringIO())
                self.assertEqual(json.loads(target.read_text()), {'currentVersion': '0.4.6', **status})
