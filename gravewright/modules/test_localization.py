import base64
import hashlib
import io
import json
import os
import zipfile
from unittest.mock import patch

from django.test import TestCase, override_settings
from gravewright.accounts.models import User, UserPreference
from gravewright.web.localization import LocalizationExtension, tr
from jinja2 import Environment
from . import test_marketplace
from .models import Package
from .packages import host, canonical, ModuleFailure


class LocalizationTests(TestCase):
    def setUp(self):
        test_marketplace.MarketplaceTests.setUp(self)
        self.enterContext(override_settings(DEFAULT_LOCALE='en', GRAVEWRIGHT_MODULES_ROOT=self.directory / 'modules'))
        self.enterContext(patch.dict(os.environ))

    def test_runner_installs_signed_translator_and_reuses_it_offline(self):
        from scripts import gravewright_runner as runner
        self.enterContext(patch.object(runner, 'LANGUAGE', runner.RunnerLanguage()))
        runner.LANGUAGE.configure('pt-BR')

        record, raw = self.release()
        project = self.directory / 'project'
        project.mkdir()
        (project / '.env').write_text('# Installer settings\n', encoding='utf-8')
        state = self.directory / 'runner-state'
        with patch.object(runner, 'ROOT', project), patch.object(
            runner, '_download_default_keys', return_value=self.keyfile.read_bytes()
        ) as keys, patch('gravewright.modules.views.download', side_effect=[json.dumps([record]).encode(), raw]) as download:
            runner.ensure_translation(state)
            package = Package.objects.get(module_id='gravewright.translator')
            self.assertTrue(package.global_enabled)
            self.assertIn('pt-BR', package.locale_catalogs)
            self.assertEqual(download.call_count, 2)
            saved = (project / '.env').read_bytes()
            runner.ensure_translation(state)
            self.assertEqual(download.call_count, 2)
            self.assertEqual(keys.call_count, 1)
            self.assertEqual(Package.objects.count(), 1)
            self.assertEqual((project / '.env').read_bytes(), saved)

    def test_runner_rejects_unsigned_translator_before_installing(self):
        from scripts import gravewright_runner as runner
        self.enterContext(patch.object(runner, 'LANGUAGE', runner.RunnerLanguage()))
        runner.LANGUAGE.configure('pt-BR')

        record, raw = self.release()
        record['sha256'] = '0' * 64
        with patch.object(runner, '_download_default_keys', return_value=self.keyfile.read_bytes()), patch(
            'gravewright.modules.views.download', return_value=json.dumps([record]).encode()
        ) as download:
            with patch('sys.stdout', new_callable=io.StringIO) as output, self.assertLogs(runner.LOGGER, 'WARNING'):
                runner.ensure_translation(self.directory / 'runner-state')
            self.assertEqual(download.call_count, 1)
            self.assertFalse(Package.objects.exists())
            self.assertIn('O Translator não foi instalado. Continuando em inglês.', output.getvalue())

    def test_runner_does_not_install_translator_for_english(self):
        from scripts import gravewright_runner as runner
        self.enterContext(patch.object(runner, 'LANGUAGE', runner.RunnerLanguage()))

        with patch.object(runner, '_download_default_keys') as download:
            runner.ensure_translation(self.directory)
            download.assert_not_called()
        self.assertFalse(Package.objects.exists())

    def test_numbered_placeholders_must_be_preserved(self):
        from .localization import validate_catalog
        validate_catalog({'Card {0} of {1}': 'Carta {0} de {1}'})
        with self.assertRaises(ModuleFailure):
            validate_catalog({'Card {0} of {1}': 'Carta {0}'})

    def release(self, catalogs=None, **changes):
        catalogs = catalogs if catalogs is not None else {
            'pt-BR': {'Settings': 'Configurações', 'Campaigns': 'Campanhas', 'Save language': 'Salvar idioma', 'Profile': 'Perfil'},
            'es': {'Settings': 'Configuración', 'Campaigns': 'Campañas', 'Save language': 'Guardar idioma'},
        }
        manifest = dict(id='gravewright.translator', name='Translator', version='0.1.0',
                        description='Language options', author='Gravewright', license='MIT',
                        sdk={'requires': '>=1.0.0 <2.0.0', 'tested': '1.0.0'}, entry='main.js',
                        locales={key: {'name': key, 'path': f'locales/{key}.json'} for key in catalogs})
        manifest.update(changes)
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w') as archive:
            archive.writestr('manifest.json', json.dumps(manifest))
            archive.writestr('main.js', 'export default {start(){},stop(){}}')
            for key, messages in catalogs.items():
                archive.writestr(f'locales/{key}.json', json.dumps(messages))
        raw = output.getvalue()
        record = dict(id=manifest['id'], version=manifest['version'], sdk=manifest['sdk']['requires'],
                      download='https://publisher.example/translator.zip', sha256=hashlib.sha256(raw).hexdigest(), keyId='publisher')
        record['signature'] = base64.b64encode(self.key.sign(canonical(record))).decode()
        return record, raw

    def activate(self, enabled=True):
        return self.client.post('/api/module-packages/activation',
            {'id': 'gravewright.translator', 'version': '0.1.0', 'enabled': enabled}, content_type='application/json')

    def install(self):
        host().install(*self.release())

    def test_installed_language_is_available_without_an_installation_switch(self):
        self.assertEqual(self.client.post('/inside/language', {'locale': 'pt-BR'}).status_code, 400)
        self.install()
        listed = self.client.get('/api/module-packages').json()[0]
        self.assertEqual(listed['name'], 'Translator')
        self.assertNotIn('globalEnabled', listed)
        # Languages, like every module, are switched in each table, never installation-wide.
        response = self.activate()
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()['error'], 'invalid_data')
        response = self.client.post('/inside/language', {'locale': 'pt-BR'})
        self.assertEqual(response.status_code, 302, response.content)
        self.user.name = 'Settings'; self.user.save()
        response = self.client.get('/inside?section=profile')
        self.assertContains(response, '>Perfil</h1>')
        self.assertContains(response, 'value="Settings"')
        self.assertContains(response, 'lang="pt-BR"')
        self.assertEqual(UserPreference.objects.get(user=self.user).locale, 'pt-BR')
        player = User.objects.create_user(email='localization@player.test', name='Settings')
        from django.test import Client
        other = Client(); other.force_login(player)
        self.assertContains(other.get('/inside?section=profile'), '>Profile</h1>')
        self.assertEqual(other.post('/api/module-packages/activation', {'id':'gravewright.translator','version':'0.1.0','enabled':False},content_type='application/json').status_code,403)
        Package.objects.update(revoked=True)
        response = self.client.get('/inside?section=profile')
        self.assertNotContains(response, 'data-language-settings')
        self.assertContains(response, '>Profile</h1>')

    def test_installed_catalog_is_used_as_published(self):
        from .localization import catalogs
        from gravewright.web.localization import native_messages, translate_tree

        host().install(*self.release({'pt-BR': {'Create table': 'Criar a tabela'}, 'es': {'Create table': 'Crear mesa'}}))
        available = catalogs()
        self.assertEqual(available['en']['messages'], {})
        self.assertEqual(available['pt-BR']['messages'], {'Create table': 'Criar a tabela'})
        self.assertEqual(available['es']['messages'], {'Create table': 'Crear mesa'})
        self.assertEqual(translate_tree(native_messages(), available['es']['messages'])['inside']['campaigns']['create'],
                         'Crear mesa')

    def test_a_new_language_package_works_installed_removed_and_installed_again(self):
        """French is unknown to the application: only its package brings it."""
        french = {'Settings': 'Réglages', 'Create table': 'Créer une table', 'Profile': 'Profil', 'Language': 'Langue'}
        def install():
            host().install(*self.release({'fr': french}, id='publisher.french', name='French'))
        self.assertEqual(self.client.post('/inside/language', {'locale': 'fr'}).status_code, 400)
        install()
        self.assertEqual(self.client.post('/inside/language', {'locale': 'fr'}).status_code, 302)
        saved = self.client.post('/api/admin/settings/app', {'default_locale': 'fr'}, content_type='application/json')
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertContains(self.client.get('/inside'), 'Créer une table')
        # Without the package the pages are in English and both choices are kept.
        Package.objects.update(revoked=True)
        response = self.client.get('/inside')
        self.assertContains(response, 'Create table')
        self.assertContains(response, 'lang="en"')
        from gravewright.administration.models import HostSettings
        self.assertEqual(UserPreference.objects.get(user=self.user).locale, 'fr')
        self.assertEqual(HostSettings.objects.get(pk=1).default_locale, 'fr')
        self.assertEqual(self.client.post('/api/admin/settings/app', {'app_name': 'Table'},
                                           content_type='application/json').status_code, 200)
        self.assertEqual(HostSettings.objects.get(pk=1).default_locale, 'fr')
        Package.objects.update(revoked=False)
        self.assertContains(self.client.get('/inside'), 'Créer une table')

    def test_runner_continues_in_english_without_a_connection_and_installs_later(self):
        from scripts import gravewright_runner as runner
        for locale, offline in (('pt-BR', 'Sem conexão. Continuando em inglês.'),
                                ('es', 'Sin conexión. Se continúa en inglés.')):
            with self.subTest(locale=locale), patch.object(runner, 'LANGUAGE', runner.RunnerLanguage()), \
                    patch.object(runner, 'ROOT', self.directory), \
                    patch('sys.stdout', new_callable=io.StringIO) as output:
                Package.objects.all().delete()
                runner.LANGUAGE.configure(locale)
                state = self.directory / 'state'
                with patch.object(runner, 'build_opener') as opener, self.assertLogs(runner.LOGGER, 'WARNING'):
                    opener.return_value.open.side_effect = OSError('Network is unreachable')
                    runner.ensure_translation(state)
                self.assertIn(offline, output.getvalue())
                with patch.object(runner, '_download_default_keys', return_value=self.keyfile.read_bytes()), \
                        patch('gravewright.modules.views.download', side_effect=ModuleFailure('unavailable')), \
                        self.assertLogs(runner.LOGGER, 'WARNING'):
                    runner.ensure_translation(state)
                self.assertEqual(output.getvalue().count(offline), 2)
                self.assertFalse(Package.objects.exists())
                record, raw = self.release()
                with patch.object(runner, '_download_default_keys', return_value=self.keyfile.read_bytes()), \
                        patch('gravewright.modules.views.download', side_effect=[json.dumps([record]).encode(), raw]):
                    runner.ensure_translation(state)
                self.assertIn(locale, Package.objects.get().locale_catalogs)

    def test_new_installation_opens_in_the_language_chosen_in_the_launcher(self):
        from scripts import gravewright_runner as runner
        from gravewright.administration.models import HostSettings
        settings_file = self.directory / 'data/launcher/settings.json'
        settings_file.parent.mkdir(parents=True)
        settings_file.write_text(json.dumps({'language': 'es', 'port': 3000, 'browser': True}), encoding='utf-8')
        with patch.object(runner, 'ROOT', self.directory), patch.object(runner, 'LANGUAGE', runner.RunnerLanguage()):
            self.assertEqual(runner.saved_preferences()['default_locale'], 'es')
            # An installation with accounts keeps its own setting.
            runner.keep_launcher_language()
            self.assertFalse(HostSettings.objects.filter(default_locale='es').exists())
            User.objects.all().delete()
            runner.keep_launcher_language()
            self.assertEqual(HostSettings.objects.get(pk=1).default_locale, 'es')

    def test_label_beside_an_icon_is_translated(self):
        env = Environment(extensions=[LocalizationExtension], autoescape=True)
        env.globals.update(tr=tr, icon=lambda *_, **__: '*')
        template = env.from_string(env.preprocess(
            "<strong>{{ icon('RpgJournal','duotone') }}Journals</strong><p>{{ icon('X') }}{{ name }} by {{ author }}</p>", 'test.html'))
        self.assertEqual(template.render(name='Journals', author='A', language={'messages': {'Journals': 'Journaux', 'by': '!'}}),
                         '<strong>*Journaux</strong><p>*Journals by A</p>')

    def test_invalid_language_returns_controlled_error(self):
        self.install()
        self.assertEqual(self.client.post('/inside/language', {'locale':'de'}).status_code,400)

    def test_rejects_invalid_catalog_and_placeholders(self):
        for catalogs in [{'en':{'Settings':'X'}}, {'pt-BR': []}, {'pt-BR': {'Hello {name}':'Olá'}}, {'pt-BR':{'Settings':''}}]:
            with self.subTest(catalogs=catalogs), self.assertRaises(ModuleFailure):
                host().install(*self.release(catalogs))
        self.assertFalse(Package.objects.exists())

    def test_revoked_and_tampered_language_cannot_be_turned_on_in_a_table(self):
        from .localization import catalogs
        from gravewright.campaigns.models import Campaign
        self.install()
        campaign = Campaign.objects.create(owner=self.user, name='Settings')
        package = Package.objects.get()
        package.revoked = True; package.save()
        self.assertNotIn('pt-BR', catalogs())
        with self.assertRaises(ModuleFailure):
            host().configure(campaign.pk, {'gravewright.translator': '0.1.0'}, {}, '0')
        package.revoked = False; package.save()
        (self.directory / 'modules/archives' / (package.digest + '.zip')).write_bytes(b'changed')
        with self.assertRaises(ModuleFailure):
            host().configure(campaign.pk, {'gravewright.translator': '0.1.0'}, {}, '0')

    def test_language_pack_is_turned_on_per_table(self):
        from .localization import catalogs
        from gravewright.campaigns.models import Campaign, Membership
        self.install()
        campaign = Campaign.objects.create(owner=self.user, name='Settings')
        Membership.objects.create(campaign=campaign, user=self.user, role='gm')
        UserPreference.objects.update_or_create(user=self.user, defaults={'locale': 'pt-BR'})
        self.assertEqual(list(catalogs(campaign.pk)), ['en'])
        self.assertContains(self.client.get(f'/game/{campaign.pk}'), 'lang="en"')
        state = host().configure(campaign.pk, {'gravewright.translator': '0.1.0'}, {}, '0')
        self.assertEqual(state['modules'], [{
            'id': 'gravewright.translator', 'version': '0.1.0', 'language': True,
            'baseUrl': f"/api/module-packages/gravewright.translator/0.1.0/{Package.objects.get().digest}/"}])
        self.assertIn('pt-BR', catalogs(campaign.pk))
        self.assertContains(self.client.get(f'/game/{campaign.pk}'), 'lang="pt-BR"')
        # Pages outside tables keep the installed language either way.
        host().configure(campaign.pk, {}, {}, state['moduleSetRevision'])
        self.assertContains(self.client.get(f'/game/{campaign.pk}'), 'lang="en"')
        self.assertContains(self.client.get('/inside?section=profile'), 'lang="pt-BR"')

    def test_account_without_preference_does_not_inherit_other_account_cookie(self):
        self.install()
        self.client.post('/inside/language', {'locale':'pt-BR'})
        player = User.objects.create_user(email='separate@test.local', name='Player')
        self.client.force_login(player)
        self.assertContains(self.client.get('/inside?section=profile'), '>Profile</h1>')

    def test_static_template_translation_escapes_and_preserves_user_data(self):
        env=Environment(extensions=[LocalizationExtension],autoescape=True)
        env.globals['tr']=tr
        source='<h1>Settings</h1><input value="{{ name }}" title="Settings"><script>const x="Settings";</script><p>{{ name }}</p>'
        template=env.from_string(env.preprocess(source, 'test.html'))
        result=template.render(name='Settings',language={'messages':{'Settings':'<img src=x onerror=alert(1)>'}})
        self.assertIn('&lt;img',result)
        self.assertIn('value="Settings"',result)
        self.assertIn('<p>Settings</p>',result)
        self.assertIn('const x="Settings";',result)

    def marketplace_install(self, record, raw):
        with patch('gravewright.modules.views.download', side_effect=[json.dumps([record]).encode(), raw]):
            return self.client.post('/api/marketplace/install', {'id': record['id'], 'version': record['version']},
                                    content_type='application/json')

    def test_installing_a_language_package_makes_it_available_at_once(self):
        from .localization import catalogs
        response = self.marketplace_install(*self.release())
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn('pt-BR', catalogs())

    def test_new_tables_start_with_installed_languages_on(self):
        from gravewright.campaigns.models import Campaign
        from gravewright.modules.models import ModuleSet
        self.install()
        response = self.client.post('/api/containers', json.dumps({'name': 'Fresh table', 'description': '',
                                                                   'system': '', 'image': ''}),
                                    content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        campaign = Campaign.objects.get(name='Fresh table')
        self.assertEqual(ModuleSet.objects.get(campaign=campaign).modules.get('gravewright.translator'), '0.1.0')

    def test_migration_turns_languages_on_in_existing_tables(self):
        import importlib
        from django.apps import apps
        from gravewright.campaigns.models import Campaign
        from gravewright.modules.models import ModuleSet
        migration = importlib.import_module('gravewright.modules.migrations.0003_language_in_tables')
        self.install()
        first = Campaign.objects.create(owner=self.user, name='First')
        ModuleSet.objects.create(campaign=first, modules={'publisher.dice': '1.0.0'}, revision='r1')
        second = Campaign.objects.create(owner=self.user, name='Second')
        migration.activate_in_tables(apps, None)
        self.assertFalse(ModuleSet.objects.filter(modules__has_key='gravewright.translator').exists())
        Package.objects.update(global_enabled=True)
        migration.activate_in_tables(apps, None)
        self.assertEqual(ModuleSet.objects.get(campaign=first).modules,
                         {'publisher.dice': '1.0.0', 'gravewright.translator': '0.1.0'})
        self.assertNotEqual(ModuleSet.objects.get(campaign=first).revision, 'r1')
        self.assertEqual(ModuleSet.objects.get(campaign=second).modules, {'gravewright.translator': '0.1.0'})
