"""Offline executable contracts for the graphical launcher on every platform."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.launcher.core import Controller, project_root, read_settings, save_settings, external_environment
from scripts.project_files import source_files
from scripts.launcher.recovery import recover_source


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(dir=ROOT / 'data'))
        self.root = Path(self.temp) / 'Mesa ç & (test) ! 100%'
        self.root.mkdir()
        self.enterContext(patch.object(tempfile, 'tempdir', tempfile.tempdir))
        self.enterContext(patch.dict(os.environ, {'GRAVEWRIGHT_RUNNER_ROOT': str(self.root / 'data/runner')}))
        (self.root / 'manage.py').write_text('')
        (self.root / 'pyproject.toml').write_text('[project]\n')

    def test_settings_preserve_env_and_validate_port(self):
        env = self.root / '.env'
        env.write_text('GRAVEWRIGHT_PORT="3007"\nDJANGO_SECRET_KEY=private\n')
        before = env.read_bytes()
        self.assertEqual(read_settings(self.root)['port'], 3007)
        settings = save_settings(self.root, {'language': 'pt-BR', 'port': '00400', 'browser': False})
        self.assertEqual(read_settings(self.root), settings)
        self.assertEqual(settings['port'], 400)
        for value in (0, 65536, '-1', 'abc', '3\n00'):
            with self.assertRaises(ValueError):
                save_settings(self.root, {**settings, 'port': value})
        self.assertEqual(env.read_bytes(), before)

    def test_frozen_root_uses_appimage_location_not_mount_or_cwd(self):
        with patch.object(sys, 'frozen', True, create=True), patch.dict(os.environ, {'APPIMAGE': str(self.root / 'Gravewright.AppImage')}):
            self.assertEqual(project_root(), self.root.resolve())
        with self.assertRaises(ValueError):
            project_root(self.root / 'missing')

    def test_two_installations_and_window_locks_are_independent(self):
        first = Controller(self.root)
        first.acquire()
        self.addCleanup(first.close)
        duplicate = Controller(self.root)
        with self.assertRaises(OSError):
            duplicate.acquire()
        second_root = self.root / 'second'
        with patch.dict(os.environ, {'GRAVEWRIGHT_RUNNER_ROOT': str(second_root / 'data/runner')}):
            second = Controller(second_root)
        second.acquire()
        self.addCleanup(second.close)
        self.assertNotEqual(first.directory, second.directory)
        (first.directory / 'installation.json').write_text(json.dumps({'project': str(self.root), 'format': 2}))
        with patch('scripts.launcher.core.bootstrap.load_prepared', return_value=object()):
            self.assertTrue(first.prepared)
            self.assertFalse(second.prepared)

    def test_updater_preserves_native_bundles_including_app_symlinks(self):
        (self.root / 'Gravewright.exe').write_text('binary')
        (self.root / 'Gravewright.AppImage').write_text('binary')
        (self.root / 'Gravewright-1.0.0-x86_64.AppImage').write_text('binary')
        notices = self.root / 'LICENSES/launcher-runtime'
        notices.mkdir(parents=True)
        (notices / 'LICENSE.txt').write_text('runtime license')
        app = self.root / 'Gravewright.app/Contents'
        app.mkdir(parents=True)
        (app / 'binary').write_text('binary')
        if os.name != 'nt':
            (app / 'link').symlink_to('binary')
        (self.root / 'launcher').mkdir()
        (self.root / 'launcher/python.dll').write_text('binary')
        self.assertEqual(source_files(self.root), ['manage.py', 'pyproject.toml'])

    def test_external_tools_do_not_inherit_frozen_python_or_libraries(self):
        with patch.object(sys, 'frozen', True, create=True), patch.dict(os.environ, {
            'PYTHONHOME': 'frozen', 'TCL_LIBRARY': 'bundled',
            'LD_LIBRARY_PATH': 'frozen', 'LD_LIBRARY_PATH_ORIG': 'original',
        }):
            env = external_environment()
        self.assertEqual(env['LD_LIBRARY_PATH'], 'original')
        self.assertNotIn('PYTHONHOME', env)
        self.assertNotIn('TCL_LIBRARY', env)

    def test_progress_flood_keeps_completion_and_failure_events(self):
        controller = Controller(self.root)
        for index in range(2000):
            controller.emit('log', str(index))
        controller.emit('error', 'failed')
        controller.emit('done', 'check')
        events = []
        while not controller.events.empty():
            events.append(controller.events.get_nowait())
        self.assertIn(('error', 'failed'), events)
        self.assertIn(('done', 'check'), events)

    @unittest.skipIf(os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0), 'POSIX user permissions')
    def test_unwritable_installation_fails_without_global_fallback(self):
        self.root.chmod(0o500)
        try:
            with self.assertRaises(PermissionError):
                Controller(self.root)
        finally:
            self.root.chmod(0o700)
        self.assertFalse((self.root / 'data').exists())

    def test_control_channel_requests_orderly_shutdown(self):
        session = self.root / 'session'
        session.mkdir()
        (session / 'heartbeat').touch()
        script = '''import signal,sys,time
from scripts.launcher_protocol import LauncherSession
def stop(*args): raise KeyboardInterrupt
signal.signal(signal.SIGTERM,stop)
session=LauncherSession(sys.argv[1]);session.start();session.ready('http://127.0.0.1:3000')
try:
 while True: time.sleep(.1)
except KeyboardInterrupt:
 print('orderly shutdown',flush=True)
finally: session.close()
'''
        process = subprocess.Popen([sys.executable, '-c', script, str(session)], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 10
            while not (session / 'ready.json').exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertTrue((session / 'ready.json').exists())
            (session / 'stop').touch()
            out, err = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, err)
            self.assertIn('orderly shutdown', out)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

    def runtime(self):
        return SimpleNamespace(python=Path(sys.executable), environment=external_environment())

    def service_fixture(self):
        script = self.root / 'scripts/gravewright_runner.py'
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(
            'import json,sys\nfrom pathlib import Path\n'
            'with Path("calls.jsonl").open("a") as f: f.write(json.dumps(sys.argv[1:])+"\\n")\n'
            'print("service completed")\n')

    def test_managed_service_receives_literal_arguments_without_shell(self):
        self.service_fixture()
        controller = Controller(self.root)
        arguments = ['--value', '%PATH% & $(touch injected) ! "literal"']
        with controller.log.open('w') as log:
            controller.execute(self.runtime(), arguments, log)
        actual = json.loads((self.root / 'calls.jsonl').read_text())
        self.assertEqual(actual, ['--data-dir', str(self.root / 'data'), *arguments])
        self.assertFalse((self.root / 'injected').exists())
        self.assertIn('service completed', controller.log.read_text())

    def test_first_start_prepares_and_configures_then_reuses_runtime_without_wrappers(self):
        self.service_fixture()
        controller = Controller(self.root)
        runtime = self.runtime()
        with patch('scripts.launcher.core.bootstrap.load_prepared', return_value=runtime), \
                patch('scripts.launcher.core.bootstrap.prepare', return_value=runtime) as prepare:
            controller.begin('start', {'language': 'en', 'port': 3017, 'browser': False})
            controller.thread.join(timeout=10)
            self.assertFalse(controller.busy)
            self.assertIsNone(controller.failure)
            self.assertTrue(controller.prepared)
            self.assertEqual(prepare.call_count, 1)
            controller.begin('check', {'language': 'en', 'port': 3017, 'browser': False})
            controller.thread.join(timeout=10)
            self.assertIsNone(controller.failure)
            self.assertEqual(prepare.call_count, 1)
        calls = [json.loads(row) for row in (self.root / 'calls.jsonl').read_text().splitlines()]
        self.assertIn('--configure-marketplace', calls[0])
        self.assertIn('--launcher-session', calls[1])
        self.assertIn('3017', calls[1])
        self.assertIn('--check', calls[2])
        self.assertFalse(list(self.root.glob('Gravewright Runner*')))
        self.assertFalse(list(self.root.glob('Install*')))
        self.assertFalse(list(controller.directory.glob('session-*')))

    def test_failed_repair_keeps_user_data_and_does_not_mark_prepared(self):
        controller = Controller(self.root)
        (self.root / '.env').write_text('private configuration')
        (self.root / 'data/campaign').write_bytes(b'private campaign')
        (controller.directory / 'installation.json').write_text(json.dumps({'project': str(self.root), 'format': 2}))
        with patch('scripts.launcher.core.bootstrap.load_prepared', return_value=self.runtime()), \
                patch('scripts.launcher.core.bootstrap.prepare', side_effect=OSError('download unavailable')):
            controller.begin('repair', {'language': 'en', 'port': 3000, 'browser': False})
            controller.thread.join(timeout=10)
            self.assertIn('download unavailable', controller.failure)
            self.assertFalse(controller.prepared)
        self.assertEqual((self.root / '.env').read_text(), 'private configuration')
        self.assertEqual((self.root / 'data/campaign').read_bytes(), b'private campaign')

    def test_embedded_recovery_restores_missing_project_entrypoints(self):
        backup = self.root / 'data/updates/backups/fixture/project'
        backup.mkdir(parents=True)
        (backup / 'manage.py').write_text('restored entrypoint')
        (self.root / 'manage.py').unlink()
        (self.root / 'pyproject.toml').unlink()
        (self.root / 'partial-file').write_text('incomplete update')
        journal = self.root / 'data/updates/transaction.json'
        journal.write_text(json.dumps({'backup': 'fixture', 'project_files': ['manage.py'],
            'incoming_files': ['manage.py', 'partial-file'], 'previous_python': sys.executable}))
        self.assertEqual(project_root(self.root), self.root)
        self.assertEqual(recover_source(self.root), sys.executable)
        self.assertEqual((self.root / 'manage.py').read_text(), 'restored entrypoint')
        self.assertFalse((self.root / 'partial-file').exists())
        self.assertTrue(journal.exists(), 'Database recovery must still read its journal')


if __name__ == '__main__':
    unittest.main()
