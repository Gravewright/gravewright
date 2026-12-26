"""Delivered packages have native GUI entry points and no terminal installers."""

import json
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
            self.write_list(root)
            with patch.object(build_release, 'git_files', return_value=names):
                result = build_release.build(root)
            published = Path(result['changes'])
            self.assertEqual(published.name, 'Gravewright-0.2.1-changes.json')
            self.assertEqual(published.read_bytes(), (root / 'docs/releases/0.2.1.changes.json').read_bytes())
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

    def write_list(self, root, *, sdk='1.1.0', methods=('t', 'register'), previous='0.2.0', **values):
        contracts = root / 'gravewright/modules/contracts'
        contracts.mkdir(parents=True, exist_ok=True)
        (contracts / 'frontend.json').write_text(json.dumps({'version': sdk, 'reads': {'i18n': list(methods)}}), encoding='utf-8')
        (contracts / 'released.json').write_text(json.dumps(
            {'version': previous, 'sdk': '1.1.0', 'api': ['i18n.register', 'i18n.t']}), encoding='utf-8')
        folder = root / 'docs/releases'
        folder.mkdir(parents=True, exist_ok=True)
        for version in ('0.1.9', '0.2.0'):
            (folder / f'{version}.md').write_text('notes', encoding='utf-8')
        (folder / '0.2.1.changes.json').write_text(json.dumps(
            {'format': 1, 'version': '0.2.1', 'sdk': sdk, 'changes': [], **values}), encoding='utf-8')

    def test_a_release_needs_a_valid_list_of_changes_and_the_right_sdk_number(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            with self.assertRaisesRegex(ValueError, 'Missing list of changes'):
                build_release.release_list(root, '0.2.1')
            self.write_list(root)
            build_release.release_list(root, '0.2.1')
            removed = {'api': {'removed': ['i18n.register']}}
            self.write_list(root, sdk='2.0.0', methods=('t',), **removed)
            build_release.release_list(root, '0.2.1')
            for error, values in (
                    ('needs SDK 2.0.0', {'sdk': '1.2.0', 'methods': ('t',), **removed}),
                    ('missing from api.removed', {'sdk': '2.0.0', 'methods': ('t',)}),
                    ('released.json describes 0.1.9', {'previous': '0.1.9'}),
                    ('English text is required', {'changes': [
                        {'id': 'a', 'area': 'game', 'severity': 'changes', 'text': {'pt-BR': 'x'}}]})):
                with self.subTest(error=error):
                    self.write_list(root, **values)
                    with self.assertRaisesRegex(ValueError, error):
                        build_release.release_list(root, '0.2.1')

    def test_native_archives_require_gui_and_source_on_every_platform(self):
        for executable in ('Gravewright.exe', 'Gravewright.AppImage',
                           'Gravewright.app/Contents/MacOS/Gravewright'):
            with self.subTest(executable=executable), tempfile.TemporaryDirectory() as directory:
                target = Path(directory) / 'native.zip'
                required = {executable, 'manage.py', 'pyproject.toml',
                            'scripts/launcher/bootstrap.py', 'scripts/launcher/languages.py',
                            'scripts/launcher/update_notice.py',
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
