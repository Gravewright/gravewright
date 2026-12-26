"""Delivered packages have native GUI entry points and no terminal installers."""

from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
import zipfile

from scripts import build_launcher, build_release


LEGACY = {
    'Install Windows.bat', 'Install Linux.sh', 'Install macOS.command',
    'scripts/posix/install.sh', 'scripts/posix/create_runner.py',
    'scripts/posix/runner.sh', 'scripts/posix/mac_tools.sh',
    'scripts/windows/create_runner.py', 'scripts/windows/runner.bat',
    'scripts/windows/launch_runner.py', 'scripts/windows/create_shortcut.py',
    'Gravewright Runner.bat',
    'Gravewright Runner.sh', 'Gravewright Runner.command',
    'Gravewright Runner.desktop', 'Gravewright Runner.lnk',
    '.Gravewright-staging.command', 'nested/INSTALL Windows.BAT',
}


class InstallerArchiveTests(TestCase):
    def test_updater_archive_keeps_internal_engine_without_terminal_entry_points(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            notes = 'docs/releases/0.2.1.md'
            names = build_release.required_files(notes) | LEGACY | {'.env', 'data/private.txt', 'logs.txt'}
            for name in names:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('fixture\n', encoding='utf-8')
            (root / 'pyproject.toml').write_text('[project]\nname = "gravewright-vtt"\nversion = "0.2.1"\n', encoding='utf-8')
            (root / 'uv.lock').write_text('[[package]]\nname = "gravewright-vtt"\nversion = "0.2.1"\n', encoding='utf-8')
            (root / 'gravewright/maps/frontend/package.json').write_text('{"version":"0.2.1"}', encoding='utf-8')
            (root / 'gravewright/maps/frontend/package-lock.json').write_text('{"version":"0.2.1","packages":{"":{"version":"0.2.1"}}}', encoding='utf-8')
            with patch.object(build_release, 'git_files', return_value=names):
                result = build_release.build(root)
            self.assertEqual(Path(result['archive']).name, 'Gravewright-0.2.1-django.zip')
            with zipfile.ZipFile(result['archive']) as archive:
                archived = set(archive.namelist())
                self.assertTrue(build_release.required_files(notes) <= archived)
                self.assertFalse(LEGACY & archived)
                self.assertNotIn('.env', archived)
                self.assertNotIn('data/private.txt', archived)
                self.assertNotIn('logs.txt', archived)
                for name in ('scripts/launcher/bootstrap.py', 'scripts/launcher/recovery.py',
                             'scripts/gravewright_runner.py', 'scripts/posix/mac_build.py'):
                    self.assertIn(name, archived)
            for name in ('scripts/launcher/bootstrap.py', 'scripts/launcher/recovery.py'):
                with self.subTest(missing=name):
                    (root / name).unlink()
                    with patch.object(build_release, 'git_files', return_value=names):
                        with self.assertRaisesRegex(ValueError, 'Required public files are not selected'):
                            build_release.build(root, check=True)
                    (root / name).write_text('fixture\n', encoding='utf-8')

    def test_native_archives_require_gui_and_source_on_every_platform(self):
        for executable in ('Gravewright.exe', 'Gravewright.AppImage',
                           'Gravewright.app/Contents/MacOS/Gravewright'):
            with self.subTest(executable=executable), tempfile.TemporaryDirectory() as directory:
                target = Path(directory) / 'native.zip'
                required = {executable, 'manage.py', 'pyproject.toml',
                            'scripts/launcher/bootstrap.py', 'scripts/launcher/languages.py',
                            'scripts/launcher/recovery.py', 'scripts/gravewright_runner.py'}
                with zipfile.ZipFile(target, 'w') as archive:
                    for name in required:
                        archive.writestr(name, b'fixture')
                build_launcher.check_package(target, executable)
                # Freezer-added content must be checked too, not just source selection.
                with zipfile.ZipFile(target, 'a') as archive:
                    archive.writestr('launcher/Install legacy.command', b'fixture')
                with self.assertRaisesRegex(ValueError, 'legacy terminal entry points'):
                    build_launcher.check_package(target, executable)
                with zipfile.ZipFile(target, 'w') as archive:
                    archive.writestr(executable, b'fixture')
                with self.assertRaisesRegex(ValueError, 'Native package is incomplete'):
                    build_launcher.check_package(target, executable)
