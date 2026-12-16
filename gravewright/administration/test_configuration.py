"""Installation settings edited in the VTT, the open network and the Settings/Profile split."""
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from config.options import MB
from gravewright.accounts.models import User
from gravewright.administration import configuration
from gravewright.administration.configuration import ConfigurationError, describe, legacy, runtime, save
from gravewright.administration.models import AuditEvent
from gravewright.administration.network import allowed_domain, clean_domain
from gravewright.administration.preferences import read as preferences


class IsolatedConfiguration:
    """Each test gets its own configuration file and .env, never the installation's."""

    def setUp(self):
        super().setUp()
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path, self.env = directory / 'configuration.json', directory / '.env'
        self.enterContext(override_settings(GRAVEWRIGHT_CONFIGURATION_FILE=self.path, GRAVEWRIGHT_ENV_FILE=self.env))
        # Another process's save would be seen within half a second; tests see it at once.
        self.enterContext(patch.object(configuration, 'RECHECK_SECONDS', 0))

    def stored(self):
        return json.loads(self.path.read_text(encoding='utf-8'))


class ConfigurationServiceTests(IsolatedConfiguration, SimpleTestCase):
    def test_saved_values_apply_at_once_in_their_stored_form(self):
        from gravewright.maps.builder_services import LIMITS
        self.assertEqual(LIMITS['maxColumns'], 400)
        description, changed = save(0, {
            'BUILDER_MAX_CELLS': 300, 'BUILDER_MAX_OBJECTS': 8000, 'JOURNAL_IMAGE_MAX_BYTES': 2.5,
            'GRAVEWRIGHT_MAP_TILE_QUALITY': 0, 'CAMPAIGN_JOIN_CODE_ENABLED': False,
            'NETWORK_ALLOWED_DOMAINS': ['HTTPS://Mesa.Example:8443/path', '*.Tunnel.example', '  ', '[::1]:3000'],
        })
        self.assertEqual(changed, sorted(changed))
        self.assertEqual(runtime.BUILDER_MAX_CELLS, 300)
        self.assertEqual(runtime.JOURNAL_IMAGE_MAX_BYTES, round(2.5 * MB))
        self.assertIsNone(runtime.GRAVEWRIGHT_MAP_TILE_QUALITY)
        self.assertIs(runtime.CAMPAIGN_JOIN_CODE_ENABLED, False)
        self.assertEqual(runtime.NETWORK_ALLOWED_DOMAINS, ('*.tunnel.example', '::1', 'mesa.example'))
        # Settings that are not options still come from Django.
        self.assertEqual(runtime.GRAVEWRIGHT_PORT, __import__('django.conf').conf.settings.GRAVEWRIGHT_PORT)
        # Map Builder limits and their work bounds follow at once.
        self.assertEqual((LIMITS['maxColumns'], LIMITS['maxObjects']), (300, 8000))
        self.assertEqual(LIMITS['maxDocumentBytes'], 4_000_000)
        self.assertEqual(LIMITS['maxTerrainDocumentDabs'], 8192 * 4)
        saved = self.stored()
        self.assertEqual(saved['revision'], 1)
        self.assertEqual(saved['values']['NETWORK_ALLOWED_DOMAINS'], ['*.tunnel.example', '::1', 'mesa.example'])
        self.assertIsNone(saved['values']['GRAVEWRIGHT_MAP_TILE_QUALITY'])
        builder = {row['key']: row for row in description['groups']['builder']}
        self.assertEqual((builder['BUILDER_MAX_CELLS']['value'], builder['BUILDER_MAX_CELLS']['source']), (300, 'saved'))
        uploads = {row['key']: row for row in description['groups']['uploads']}
        self.assertEqual(uploads['JOURNAL_IMAGE_MAX_BYTES']['value'], 2.5)
        self.assertEqual(description['revision'], 1)

    def test_another_process_save_is_seen_and_invalid_stored_values_are_ignored(self):
        save(0, {'CAMPAIGN_SNAPSHOT_RETENTION': 5})
        self.path.write_text(json.dumps({'revision': 7, 'values': {
            'CAMPAIGN_SNAPSHOT_RETENTION': 9, 'BUILDER_MAX_CELLS': 99_999, 'UNKNOWN': 1,
            'JOURNAL_PDF_MAX_BYTES': 1.5}, 'legacy': {'APP_NAME': 'Mesa', 'DEFAULT_LOCALE': 3}}), encoding='utf-8')
        self.assertEqual(runtime.CAMPAIGN_SNAPSHOT_RETENTION, 9)
        self.assertEqual(runtime.BUILDER_MAX_CELLS, 400)
        self.assertEqual(runtime.JOURNAL_PDF_MAX_BYTES, 26_214_400)
        self.assertEqual(legacy('APP_NAME'), 'Mesa')
        self.assertIsNone(legacy('DEFAULT_LOCALE'))
        self.assertEqual(describe()['revision'], 7)
        self.path.write_text('{not json', encoding='utf-8')
        with self.assertRaises(ConfigurationError) as raised:
            runtime.CAMPAIGN_SNAPSHOT_RETENTION
        self.assertEqual((raised.exception.code, raised.exception.status), ('unreadable', 500))

    def test_invalid_changes_are_refused_without_writing(self):
        for changes, field in (
                ({'GRAVEWRIGHT_ACTION_LOG_ENABLED': 'true'}, 'GRAVEWRIGHT_ACTION_LOG_ENABLED'),
                ({'CAMPAIGN_JOIN_CODE_ENABLED': 'false'}, 'CAMPAIGN_JOIN_CODE_ENABLED'),
                ({'BUILDER_MAX_CELLS': 49}, 'BUILDER_MAX_CELLS'),
                ({'BUILDER_MAX_CELLS': 300.0}, 'BUILDER_MAX_CELLS'),
                ({'BUILDER_MAX_CELLS': True}, 'BUILDER_MAX_CELLS'),
                ({'JOURNAL_IMAGE_MAX_BYTES': 1025}, 'JOURNAL_IMAGE_MAX_BYTES'),
                ({'JOURNAL_IMAGE_MAX_BYTES': float('nan')}, 'JOURNAL_IMAGE_MAX_BYTES'),
                ({'GRAVEWRIGHT_MAP_TILER': 'imagemagick'}, 'GRAVEWRIGHT_MAP_TILER'),
                ({'GRAVEWRIGHT_MAP_TILE_QUALITY': 101}, 'GRAVEWRIGHT_MAP_TILE_QUALITY'),
                ({'NETWORK_ALLOWED_DOMAINS': ['bad domain']}, 'NETWORK_ALLOWED_DOMAINS'),
                ({'NETWORK_ALLOWED_DOMAINS': ['a.example'] * 65}, 'NETWORK_ALLOWED_DOMAINS'),
                ({'NETWORK_ALLOWED_DOMAINS': 'a.example'}, 'NETWORK_ALLOWED_DOMAINS'),
                ({'JOIN_CODE_DEFAULT_EXPIRES_HOURS': 100, 'JOIN_CODE_MAX_EXPIRES_HOURS': 10},
                 'JOIN_CODE_DEFAULT_EXPIRES_HOURS'),
                ({'BUILDER_MAX_PIXELS': 500_000_000, 'GRAVEWRIGHT_MAP_MAX_PIXELS': 100_000_000}, 'BUILDER_MAX_PIXELS'),
                ({'PROCEDURAL_MAX_OBJECTS': 9000, 'BUILDER_MAX_OBJECTS': 8000}, 'PROCEDURAL_MAX_OBJECTS')):
            with self.subTest(changes=changes), self.assertRaises(ConfigurationError) as raised:
                save(0, changes)
            self.assertEqual(raised.exception.field, field)
            self.assertEqual(raised.exception.status, 400)
        for revision, changes in (('0', {}), (0, {'DJANGO_SECRET_KEY': 'x'}), (0, [])):
            with self.subTest(changes=changes), self.assertRaises(ConfigurationError):
                save(revision, changes)
        self.assertFalse(self.path.exists())

    def test_stale_revision_is_refused_so_nothing_is_overwritten(self):
        save(0, {'CAMPAIGN_SNAPSHOT_RETENTION': 5})
        with self.assertRaises(ConfigurationError) as raised:
            save(0, {'CAMPAIGN_SNAPSHOT_RETENTION': 6})
        self.assertEqual((raised.exception.code, raised.exception.status), ('version_conflict', 409))
        self.assertEqual(self.stored()['values'], {'CAMPAIGN_SNAPSHOT_RETENTION': 5})
        save(1, {'CAMPAIGN_SNAPSHOT_RETENTION': 6})
        self.assertEqual(self.stored()['revision'], 2)

    def test_env_lines_apply_until_saved_and_are_then_listed_as_obsolete(self):
        self.env.write_text('GRAVEWRIGHT_HOST=0.0.0.0\nAPP_NAME="Mesa do Sábado"\nBUILDER_MAX_CELLS=300\n',
                            encoding='utf-8')
        description = describe()
        builder = {row['key']: row for row in description['groups']['builder']}
        self.assertEqual(builder['BUILDER_MAX_CELLS']['source'], 'env')
        self.assertEqual(builder['BUILDER_MAX_OBJECTS']['source'], 'default')
        self.assertEqual(description['obsoleteEnv'], ['APP_NAME', 'GRAVEWRIGHT_HOST'])
        self.assertEqual(legacy('APP_NAME'), 'Mesa do Sábado')
        description, _ = save(0, {'BUILDER_MAX_CELLS': 300})
        self.assertEqual(description['obsoleteEnv'], ['APP_NAME', 'BUILDER_MAX_CELLS', 'GRAVEWRIGHT_HOST'])
        self.assertEqual(description['network']['port'], __import__('django.conf').conf.settings.GRAVEWRIGHT_PORT)

    def test_unwritable_settings_file_reports_its_path(self):
        self.path.mkdir()
        with self.assertRaises(ConfigurationError) as raised:
            save(0, {'CAMPAIGN_SNAPSHOT_RETENTION': 5})
        self.assertEqual(raised.exception.status, 500)
        self.assertIn(str(self.path), raised.exception.message)


class AddressTests(IsolatedConfiguration, SimpleTestCase):
    def test_owner_addresses_are_normalized_or_refused(self):
        for value, expected in (('Mesa.Example', 'mesa.example'), ('https://mesa.example:8443/x', 'mesa.example'),
                                ('*.Tunnel.Example', '*.tunnel.example'), ('192.168.0.10:3000', '192.168.0.10'),
                                ('[2001:DB8::1]:443', '2001:db8::1'), ('2001:db8::1', '2001:db8::1')):
            with self.subTest(value=value):
                self.assertEqual(clean_domain(value), expected)
        for value in ('', 'bad domain', '-start.example', 'a..example', 'x' * 254, 'mesa_example.com', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                clean_domain(value)

    def test_any_address_unless_restricted_and_this_computer_always(self):
        for domain in ('mesa.example', '192.168.0.10', 'a.trycloudflare.com'):
            self.assertTrue(allowed_domain(domain))
        self.assertFalse(allowed_domain(''))
        save(0, {'NETWORK_ALLOWED_DOMAINS': ['mesa.example', '*.tunnel.example']})
        for domain, expected in (('mesa.example', True), ('MESA.EXAMPLE', True), ('a.tunnel.example', True),
                                 ('tunnel.example.evil', False), ('evil.example', False), ('localhost', True),
                                 ('127.0.0.1', True), ('::1', True), ('[::1]', True), ('192.168.0.10', False)):
            with self.subTest(domain=domain):
                self.assertEqual(allowed_domain(domain), expected)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SettingsScreenTests(IsolatedConfiguration, TestCase):
    def setUp(self):
        super().setUp()
        self.owner = User.objects.create_user(email='owner@settings.test', password='password-long', name='Owner',
                                              role='owner')
        self.player = User.objects.create_user(email='player@settings.test', password='password-long', name='Player')

    def post(self, body):
        return self.client.post('/api/admin/configuration', json.dumps(body), content_type='application/json')

    def test_only_the_owner_reads_and_changes_installation_settings(self):
        self.assertIn(self.client.get('/api/admin/configuration').status_code, (401, 403))
        self.client.force_login(self.player)
        self.assertEqual(self.client.get('/api/admin/configuration').status_code, 403)
        self.assertEqual(self.post({'revision': 0, 'changes': {'BUILDER_MAX_CELLS': 300}}).status_code, 403)
        self.assertFalse(self.path.exists())
        # Players keep their own Profile; Settings is not offered to them.
        self.assertContains(self.client.get('/inside?section=profile'), 'name="email" type="email"')
        self.assertNotContains(self.client.get('/inside?section=settings'), 'data-installation-settings')
        self.client.force_login(self.owner)
        response = self.client.get('/api/admin/configuration')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertEqual(set(response.json()['groups']),
                         {'tables', 'board', 'uploads', 'maps', 'builder', 'network', 'security', 'assistant',
                          'diagnostics'})
        page = self.client.get('/inside?section=settings')
        self.assertContains(page, 'data-installation-settings')
        self.assertContains(page, 'data-option="BUILDER_MAX_CELLS"')
        self.assertContains(page, 'name="GRAVEWRIGHT_ACTION_LOG_ENABLED" data-initial="false"')
        self.assertNotContains(page, 'name="email" type="email"')
        self.assertContains(self.client.get('/inside?section=profile'), 'name="email" type="email"')

    def test_owner_saves_with_validation_conflicts_and_an_audit_record(self):
        self.client.force_login(self.owner)
        response = self.post({'revision': 0, 'changes': {'BUILDER_MAX_CELLS': 2000}})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {'error': 'out_of_range', 'message': 'Use a whole number from {minimum} to {maximum}.',
                                           'field': 'BUILDER_MAX_CELLS', 'minimum': 50, 'maximum': 1000})
        self.assertEqual(self.post({'revision': 0, 'changes': {}, 'extra': 1}).status_code, 400)
        response = self.post({'revision': 0, 'changes': {'BUILDER_MAX_CELLS': 300}})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['revision'], 1)
        self.assertEqual(runtime.BUILDER_MAX_CELLS, 300)
        event = AuditEvent.objects.get(action='settings.configuration')
        self.assertEqual(event.detail, {'keys': ['BUILDER_MAX_CELLS']})
        response = self.post({'revision': 0, 'changes': {'BUILDER_MAX_CELLS': 350}})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['error'], 'version_conflict')
        self.assertEqual(runtime.BUILDER_MAX_CELLS, 300)

    def test_name_and_language_from_an_older_env_until_saved(self):
        self.env.write_text('APP_NAME=Mesa Antiga\nDEFAULT_LOCALE=en\n', encoding='utf-8')
        self.assertEqual(preferences()['app']['app_name'], 'Mesa Antiga')
        self.client.force_login(self.owner)
        response = self.client.post('/api/admin/settings/app', json.dumps({'app_name': 'Mesa Nova'}),
                                    content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(preferences()['app']['app_name'], 'Mesa Nova')

    def test_cookies_are_secure_only_on_https_responses(self):
        for secure in (False, True):
            with self.subTest(secure=secure):
                self.client.cookies.clear()
                response = self.client.get('/login', secure=secure)
                cookie = response.cookies.get('gravewright-csrf')
                self.assertIsNotNone(cookie)
                self.assertEqual(bool(cookie['secure']), secure)
