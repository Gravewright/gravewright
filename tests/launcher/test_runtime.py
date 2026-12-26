"""Application preparation uses the selected overlay, with the data lock held."""
from contextlib import closing
import importlib.util
import json
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import patch
import venv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import gravewright_runner as runner
from scripts.update_supervisor import Supervisor


class RuntimeHandoffTests(unittest.TestCase):
    def test_selected_runtime_prepares_in_child_while_parent_retains_lock(self):
        with tempfile.TemporaryDirectory(prefix='runtime-handoff-', dir=ROOT / 'data') as temporary:
            root = Path(temporary) / 'Mesa ç & (runtime)'
            data = root / 'data'
            data.mkdir(parents=True)
            overlay = data / 'updates/releases/fixture/.venv'
            venv.EnvBuilder(with_pip=False).create(overlay)
            python = overlay / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
            site = Path(subprocess.check_output([str(python), '-I', '-X', 'utf8', '-c',
                'import sysconfig; print(sysconfig.get_path("purelib"))'], encoding='utf-8').strip())
            dependency = 'gravewright_selected_runtime_fixture'
            (site / (dependency + '.py')).write_text('VALUE = "selected-runtime-only"\n')
            self.assertIsNone(importlib.util.find_spec(dependency))
            scripts = root / 'scripts'
            scripts.mkdir()
            (scripts / '__init__.py').write_text('')
            shutil.copy2(ROOT / 'scripts/process_control.py', scripts / 'process_control.py')
            (scripts / 'gravewright_runner.py').write_text(textwrap.dedent("""
                import json, os, sys
                from scripts.process_control import instance_lock
                import gravewright_selected_runtime_fixture as dependency
                class Language:
                    def from_project(self):
                        self.loaded = True
                LANGUAGE = Language()
                def prepare_application(directory):
                    assert LANGUAGE.loaded
                    try:
                        with instance_lock(directory / 'runner.lock'):
                            raise AssertionError('Parent must retain the lock')
                    except OSError:
                        pass
                    (directory / 'prepared.json').write_text(json.dumps({
                        'python': sys.executable, 'value': dependency.VALUE}))
            """))
            (data / 'updates/active.json').write_text(json.dumps({'path': str(root), 'python': str(python)}))
            environment = {key: value for key, value in os.environ.items()
                           if not key.startswith(('GRAVEWRIGHT_', 'DJANGO_', 'PYTHON'))}
            environment['GRAVEWRIGHT_RUNNER_DATA'] = str(data)
            with patch.dict(os.environ, environment, clear=True):
                supervisor = Supervisor(root, data / 'updates', data / 'db.sqlite3',
                                        data / 'media', '127.0.0.1', 3000)
            with runner.instance_lock(data):
                runner.prepare_supervised_application(supervisor, data)
            result = json.loads((data / 'prepared.json').read_text())
            self.assertEqual(result, {'python': str(python), 'value': 'selected-runtime-only'})


@unittest.skipUnless(importlib.util.find_spec('django') and importlib.util.find_spec('dotenv'),
                     'The runtime integration needs the locked host dependencies')
class OverlayRuntimeTests(unittest.TestCase):
    def setUp(self):
        import django
        self.enterContext(patch.object(sys, 'path', list(sys.path)))
        self.enterContext(patch.dict(sys.modules))
        handlers = list(logging.getLogger().handlers)
        def close_logs():
            for handler in list(logging.getLogger().handlers):
                if handler not in handlers:
                    logging.getLogger().removeHandler(handler)
                    handler.close()
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='gui-runtime-', dir=ROOT / 'data')))
        self.addCleanup(close_logs)
        self.enterContext(patch.object(runner, 'LANGUAGE', runner.RunnerLanguage()))
        self.root = self.work / 'Mesa ç & (overlay)'
        self.data = self.root / 'data'
        self.data.mkdir(parents=True)
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(('DJANGO_', 'GRAVEWRIGHT_', 'PYTHON'))}
        self.env.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
                        DJANGO_SETTINGS_MODULE='fixture_settings',
                        GRAVEWRIGHT_DATABASE=str(self.data / 'fixture.sqlite3'),
                        GRAVEWRIGHT_MEDIA_ROOT=str(self.data / 'media'),
                        GRAVEWRIGHT_MODULES_ROOT=str(self.data / 'media/modules'),
                        GRAVEWRIGHT_RUNNER_DATA=str(self.data),
                        TEMP=str(self.data / 'tmp'), TMP=str(self.data / 'tmp'),
                        TMPDIR=str(self.data / 'tmp'))
        (self.data / 'tmp').mkdir()
        self.enterContext(patch.dict(os.environ, self.env, clear=True))
        self.enterContext(patch.object(runner, 'ROOT', self.root))
        self.enterContext(patch.object(runner.LANGUAGE, 'from_project'))
        runner.LANGUAGE.configure('en')
        self.enterContext(patch.object(runner, 'prepare_environment', return_value=3000))
        self.enterContext(patch('django.setup', side_effect=AssertionError('Django must not initialize in the base Runner')))
        self.write('.env', 'DEFAULT_LOCALE=en\n')
        self.write('config/__init__.py', '')
        self.write('config/env_cleanup.py', 'def legacy(path, key):\n    return None\n')
        self.write('scripts/__init__.py', '')
        shutil.copy2(ROOT / 'scripts/gravewright_runner.py', self.root / 'scripts/gravewright_runner.py')
        shutil.copy2(ROOT / 'scripts/process_control.py', self.root / 'scripts/process_control.py')
        self.write('scripts/launcher/__init__.py', '')
        shutil.copy2(ROOT / 'scripts/launcher/languages.py', self.root / 'scripts/launcher/languages.py')
        self.write('gravewright/__init__.py', '')
        self.write('gravewright/version.py', 'def release_label():\n    return "synthetic runtime"\n')
        self.write('gravewright/modules/__init__.py', '')
        self.write('gravewright/modules/localization.py', '''
            import json, os, sys
            from pathlib import Path
            import gravewright_overlay_fixture_dependency
            def catalogs():
                path = Path(os.environ['GRAVEWRIGHT_RUNNER_DATA']) / 'translator.json'
                path.write_text(json.dumps({'python': sys.executable, 'dependency': gravewright_overlay_fixture_dependency.VALUE}))
                return {'en': {'messages': {}}}
        ''')
        self.write('fixture_settings.py', '''
            import os
            from pathlib import Path
            SECRET_KEY = 'synthetic-runtime-fixture'
            INSTALLED_APPS = ['django.contrib.staticfiles', 'runtime_fixture.apps.RuntimeFixture']
            DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': os.environ['GRAVEWRIGHT_DATABASE']}}
            STATIC_URL = '/static/'
            STATIC_ROOT = str(Path(os.environ['GRAVEWRIGHT_RUNNER_DATA']) / 'staticfiles')
            DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'
        ''')
        self.write('runtime_fixture/__init__.py', '')
        self.write('runtime_fixture/apps.py', '''
            import json, os, sys
            from pathlib import Path
            from django.apps import AppConfig
            import gravewright_overlay_fixture_dependency
            from scripts.process_control import instance_lock
            class RuntimeFixture(AppConfig):
                name = 'runtime_fixture'
                def ready(self):
                    directory = Path(os.environ['GRAVEWRIGHT_RUNNER_DATA'])
                    try:
                        with instance_lock(directory / 'runner.lock'):
                            raise AssertionError('The parent released the data lock during preparation')
                    except OSError:
                        pass
                    with (directory / 'startup.jsonl').open('a') as stream:
                        stream.write(json.dumps({'python': sys.executable, 'dependency': gravewright_overlay_fixture_dependency.VALUE}) + '\\n')
        ''')
        self.write('runtime_fixture/migrations/__init__.py', '')
        self.write('runtime_fixture/migrations/0001_initial.py', '''
            from django.db import migrations, models
            class Migration(migrations.Migration):
                initial = True
                dependencies = []
                operations = [migrations.CreateModel(name='RuntimeRecord', fields=[('id', models.AutoField(primary_key=True))])]
        ''')
        self.write('runtime_fixture/static/runtime-fixture.txt', 'collected from selected runtime\n')
        self.write('manage.py', '''
            from django.core.management import execute_from_command_line
            execute_from_command_line()
        ''')
        self.overlay = self.data / 'updates/releases/fixture/.venv'
        venv.EnvBuilder(with_pip=False).create(self.overlay)
        self.python = self.overlay / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        result = subprocess.run([str(self.python), '-I', '-X', 'utf8', '-c', 'import sysconfig; print(sysconfig.get_path("purelib"))'],
                                capture_output=True, encoding='utf-8', check=True, env=self.env)
        site = Path(result.stdout.strip())
        # Reuse the already locked host dependencies; no network/global install.
        (site / 'host-fixture.pth').write_text(str(Path(django.__file__).resolve().parent.parent) + '\n')
        self.dependency = site / 'gravewright_overlay_fixture_dependency.py'
        self.dependency.write_text('VALUE = "overlay-only"\n')
        self.write('data/updates/active.json', json.dumps({'path': str(self.root), 'python': str(self.python)}))
        self.assertIsNone(importlib.util.find_spec('gravewright_overlay_fixture_dependency'))

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(content).lstrip('\n'), encoding='utf-8')
        return path

    def test_restart_prepares_migrations_static_assets_and_translator_in_overlay(self):
        self.assertEqual(runner.main(['--data-dir', str(self.data), '--check']), 0, (self.data / 'logs/runner.log').read_text())
        with closing(sqlite3.connect(self.data / 'fixture.sqlite3')) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM django_migrations WHERE app=?', ('runtime_fixture',)).fetchone()[0], 1)
            connection.execute('SELECT * FROM runtime_fixture_runtimerecord').fetchall()
        self.assertEqual((self.data / 'staticfiles/runtime-fixture.txt').read_text(), 'collected from selected runtime\n')
        translator = json.loads((self.data / 'translator.json').read_text())
        starts = [json.loads(line) for line in (self.data / 'startup.jsonl').read_text().splitlines()]
        self.assertEqual(len(starts), 2, 'Preparation and the subsequent check both use the active runtime')
        for row in [translator, *starts]:
            self.assertEqual(Path(row['python']), self.python)
            self.assertEqual(row['dependency'], 'overlay-only')
        self.assertFalse((self.root / '.venv').exists(), 'The base project environment must not be replaced')

    def test_missing_overlay_dependency_fails_without_running_migrations_in_base(self):
        self.dependency.unlink()
        self.assertEqual(runner.main(['--data-dir', str(self.data), '--check']), 1)
        self.assertFalse((self.data / 'fixture.sqlite3').exists())
        self.assertFalse((self.data / 'translator.json').exists())
        self.assertIn('gravewright_overlay_fixture_dependency', (self.data / 'updates/update.log').read_text())

    def test_pending_transaction_skips_preparation_until_supervisor_recovery(self):
        self.write('data/updates/transaction.json', '{}')
        with patch('scripts.update_supervisor.Supervisor.recover') as recover, \
                patch('scripts.update_supervisor.Supervisor.command') as command:
            self.assertEqual(runner.main(['--data-dir', str(self.data), '--check']), 0, (self.data / 'logs/runner.log').read_text())
        recover.assert_called_once()
        self.assertEqual(command.call_count, 1)
        self.assertNotIn('-c', command.call_args.args)
        self.assertFalse((self.data / 'translator.json').exists())


if __name__ == '__main__':
    unittest.main()
