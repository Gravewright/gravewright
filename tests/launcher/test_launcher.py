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
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.launcher.core import Controller, project_root, read_settings, save_settings, external_environment
from scripts.project_files import source_files
from scripts.windows.create_runner import create_runner as windows_runner
from scripts.posix.create_runner import create_runner as posix_runner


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
        (first.directory / 'installation.json').write_text(json.dumps({'project': str(self.root)}))
        first.runner.write_text('prepared')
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

    def test_windows_template_does_not_expand_placeholder_text_in_paths(self):
        target = self.root / '@@DATA@@'
        for name in ('scripts/windows/runner.bat', 'scripts/windows/launch_runner.py'):
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, path)
        windows_runner(target, sys.executable)
        saved = next((target / 'data/.runner-launchers').glob('*.bat')).read_text()
        self.assertIn('@@DATA@@', saved)
        self.assertIn('--launcher-session', saved)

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

    def test_generated_help_skips_recovery_and_never_pauses(self):
        for name in ('scripts/windows/runner.bat', 'scripts/windows/launch_runner.py', 'scripts/posix/runner.sh'):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, path)
        (self.root / 'scripts/gravewright_runner.py').write_text(
            'import argparse\np=argparse.ArgumentParser(description="Public Runner help")\n'
            'p.add_argument("--data-dir")\np.add_argument("--launcher-session")\np.parse_args()\n')
        generated = (windows_runner if os.name == 'nt' else posix_runner)(self.root, sys.executable)
        journal = self.root / 'data/updates/transaction.json'
        journal.parent.mkdir(parents=True)
        journal.write_text('invalid recovery journal must not be read for help')
        controller = Controller(self.root)
        command, env = controller.command(generated, ['--help'])
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Public Runner help', result.stdout)
        self.assertNotIn('--project', result.stdout)
        self.assertTrue(journal.exists())

    @unittest.skipUnless(os.name == 'nt', 'Requires native CMD')
    def test_windows_port_validation_accepts_all_digits_and_normalizes_zeroes(self):
        installer = (ROOT / 'Install Windows.bat').read_text()
        validator = installer.split('\n:validate_port\n', 1)[1].split('\n:help\n', 1)[0]
        script = self.root / 'validate-port.bat'
        script.write_text(
            '@echo off\nsetlocal EnableExtensions DisableDelayedExpansion\n'
            'set "GW_PORT=%~1"\ncall :validate_port\nif errorlevel 1 exit /b 1\n'
            'echo %GW_PORT%\nexit /b 0\n:validate_port\n' + validator)
        controller = Controller(self.root)
        for port in ('1', '80', '3000', '00400', '12345', '56789', '65535', '8888', '9999'):
            with self.subTest(port=port):
                command, env = controller.command(script, [port])
                result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(result.stdout.strip(), str(int(port)))

    @unittest.skipUnless(os.name == 'nt', 'Requires native CMD')
    def test_windows_invalid_ports_fail_before_installation_without_pause(self):
        script = self.root / 'Install Windows.bat'
        shutil.copy2(ROOT / script.name, script)
        controller = Controller(self.root)
        for port in ('70000', '0', ';', '3x', '000000', '-1'):
            with self.subTest(port=port):
                command, env = controller.command(script, ['--port', port, '--check'])
                result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=10)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('[1/7]', result.stdout)


if __name__ == '__main__':
    unittest.main()
