"""Offline bootstrap boundaries; fixtures never use the operator installation."""
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.launcher import bootstrap as boot
from scripts.process_control import instance_lock


class Response(BytesIO):
    def __init__(self, content, length=None, url='https://example.test/tool.tar.gz'):
        super().__init__(content)
        self.headers = {} if length is None else {'Content-Length': str(length)}
        self.url = url

    def geturl(self):
        return self.url


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='gui-bootstrap-', dir=ROOT / 'data')))
        self.root = self.directory / 'Mesa ç 100% & (local)'
        self.root.mkdir()
        self.env = {'PATH': os.environ.get('PATH', ''), 'HOME': str(self.directory / 'old-profile')}
        self.emit = Mock()
        for name in ('manage.py', 'scripts/gravewright_runner.py', *boot.FINGERPRINT_FILES):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('fixture')

    def test_environments_are_local_independent_and_do_not_mutate_gui(self):
        original = dict(os.environ)
        temporary = tempfile.tempdir
        dirty = {**self.env, 'PYTHONHOME': '/foreign', 'PYTHONPATH': '/foreign',
                 'UV_PROJECT_ENVIRONMENT': '/foreign', 'UV_PYTHON_INSTALL_MIRROR': 'https://foreign.test',
                 'UV_CACHE_DIR': '/foreign', 'npm_config_cache': '/foreign',
                 'GRAVEWRIGHT_DATABASE': '/explicit/database', 'UV_OFFLINE': '1'}
        tools, env = boot.local_environment(self.root, dirty)
        other, other_env = boot.local_environment(self.root / 'other', dirty)
        self.assertEqual(tools, self.root / 'data/runner')
        self.assertNotEqual(tools, other)
        self.assertNotEqual(env['UV_PROJECT_ENVIRONMENT'], other_env['UV_PROJECT_ENVIRONMENT'])
        self.assertNotIn('PYTHONHOME', env)
        self.assertNotIn('UV_PYTHON_INSTALL_MIRROR', env)
        self.assertEqual(env['GRAVEWRIGHT_DATABASE'], '/explicit/database')
        self.assertEqual(env['UV_OFFLINE'], '1')
        for key in ('UV_CACHE_DIR', 'UV_PYTHON_INSTALL_DIR', 'TEMP', 'TMPDIR', 'npm_config_cache', 'CARGO_HOME'):
            self.assertTrue(Path(env[key]).is_relative_to(tools), key)
        self.assertEqual(os.environ, original)
        self.assertEqual(tempfile.tempdir, temporary)
        self.assertFalse(tools.exists())

    def test_explicit_tools_overrides_and_frozen_library_cleanup(self):
        for value, expected in [('custom tools', self.root / 'custom tools'),
                                (str(self.directory / 'explicit'), self.directory / 'explicit')]:
            inherited = {**self.env, 'GRAVEWRIGHT_RUNNER_ROOT': value,
                         'LD_LIBRARY_PATH': '/frozen', 'LD_LIBRARY_PATH_ORIG': '/system',
                         'DYLD_LIBRARY_PATH': '/frozen'}
            with self.subTest(value=value), patch.object(sys, 'frozen', True, create=True), \
                    patch.dict(os.environ, inherited, clear=True):
                tools, env = boot.local_environment(self.root)
                self.assertEqual(tools, expected)
                self.assertEqual(env['LD_LIBRARY_PATH'], '/system')
                self.assertNotIn('DYLD_LIBRARY_PATH', env)
                self.assertEqual(dict(os.environ), inherited)

    def test_core_external_environment_reaches_bootstrap_without_second_library_cleanup(self):
        from scripts.launcher.core import external_environment
        cases = [
            ({'LD_LIBRARY_PATH': '/frozen/linux', 'LD_LIBRARY_PATH_ORIG': '/native/linux',
              'DYLD_LIBRARY_PATH': '/frozen/mac', 'DYLD_LIBRARY_PATH_ORIG': '/native/mac'},
             {'LD_LIBRARY_PATH': '/native/linux', 'DYLD_LIBRARY_PATH': '/native/mac'}),
            ({'LD_LIBRARY_PATH': '/frozen/linux', 'DYLD_LIBRARY_PATH': '/frozen/mac',
              'DYLD_LIBRARY_PATH_ORIG': ''}, {}),
        ]
        for inherited_paths, expected in cases:
            inherited = {**self.env, **inherited_paths}
            with self.subTest(paths=expected), patch.object(sys, 'frozen', True, create=True), \
                    patch.dict(os.environ, inherited, clear=True):
                external = external_environment()
                original = dict(external)
                tools, child = boot.local_environment(self.root, external)
                repeated_tools, repeated = boot.local_environment(self.root, child)
                for key in ('LD_LIBRARY_PATH', 'DYLD_LIBRARY_PATH'):
                    self.assertEqual(child.get(key), expected.get(key))
                    self.assertNotIn(key + '_ORIG', child)
                self.assertEqual(child, repeated)
                self.assertEqual(tools, repeated_tools)
                self.assertEqual(external, original)
                self.assertEqual(dict(os.environ), inherited)

    def test_normal_environment_library_paths_are_preserved(self):
        inherited = {**self.env, 'LD_LIBRARY_PATH': '/custom/linux', 'DYLD_LIBRARY_PATH': '/custom/mac'}
        with patch.object(sys, 'frozen', False, create=True), patch.dict(os.environ, inherited, clear=True):
            for source in (None, inherited):
                with self.subTest(explicit=source is not None):
                    _, child = boot.local_environment(self.root, source)
                    self.assertEqual(child['LD_LIBRARY_PATH'], '/custom/linux')
                    self.assertEqual(child['DYLD_LIBRARY_PATH'], '/custom/mac')
            self.assertEqual(dict(os.environ), inherited)

    @unittest.skipIf(os.name == 'nt', 'Creating symlinks needs Windows developer privileges.')
    def test_cache_subdirectory_cannot_redirect_to_another_installation(self):
        tools = self.root / 'data/runner'; tools.mkdir(parents=True)
        foreign = self.directory / 'other-installation'; foreign.mkdir()
        (tools / 'cache').symlink_to(foreign, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'escapes the tools directory'):
            boot.local_environment(self.root, self.env)
        self.assertFalse(list(foreign.iterdir()))

    def test_native_platform_paths_and_rejected_unsupported_targets(self):
        for name, machine, expected in [('linux', 'x86_64', ('linux', 'x64', 'gnu')),
                                        ('darwin', 'arm64', ('darwin', 'arm64', 'none')),
                                        ('win32', 'AMD64', ('win32', 'x64', 'none'))]:
            with self.subTest(name=name), patch.object(sys, 'platform', name), \
                    patch.object(boot.platform, 'machine', return_value=machine), \
                    patch.object(boot.platform, 'libc_ver', return_value=('glibc', '2.28')), \
                    patch.object(boot.platform, 'mac_ver', return_value=('13.5', (), '')):
                self.assertEqual(boot.system(), expected)
        for name, machine, version in [('win32', 'ARM64', '14.0'), ('darwin', 'x86_64', '13.4')]:
            with self.subTest(name=name), patch.object(sys, 'platform', name), \
                    patch.object(boot.platform, 'machine', return_value=machine), \
                    patch.object(boot.platform, 'mac_ver', return_value=(version, (), '')), self.assertRaises(RuntimeError):
                boot.system()
        uv, node, npm = boot._paths(self.directory, ('win32', 'x64', 'none'))
        self.assertEqual(uv, self.directory / 'uv/0.12.13-x64/uv.exe')
        self.assertEqual(node, self.directory / 'node/24.19.0-x64/node.exe')
        self.assertEqual(npm, node.parent / 'node_modules/npm/bin/npm-cli.js')

    def test_windows_cached_binary_must_match_pin_before_execution(self):
        executable = self.directory / 'uv.exe'; executable.write_bytes(b'changed binary')
        with patch.object(boot, '_run') as run:
            self.assertFalse(boot._probe('uv', executable, self.root, self.env, self.emit, ('win32', 'x64', 'none')))
            run.assert_not_called()

    def test_download_checks_hash_before_publish_and_reuses_verified_offline_cache(self):
        destination = self.directory / 'cache/tool'
        raw = b'original archive'
        expected = hashlib.sha256(raw).hexdigest()
        opener = Mock(); opener.open.return_value = Response(raw, len(raw))
        with patch.object(sys, 'platform', 'linux'), patch.object(boot, 'build_opener', return_value=opener):
            boot.download('https://example.test/tool', destination, expected, self.env)
            self.assertEqual(destination.read_bytes(), raw)
            opener.reset_mock()
            boot.download('https://example.test/tool', destination, expected, {**self.env, 'UV_OFFLINE': 'true'})
            opener.open.assert_not_called()
            opener.open.return_value = Response(b'bad')
            with self.assertRaisesRegex(ValueError, 'SHA256'):
                boot.download('https://example.test/new', destination, '0' * 64, self.env)
        self.assertEqual(destination.read_bytes(), raw)
        self.assertFalse(list(destination.parent.glob('.download-*')))

    def test_download_bounds_redirects_and_offline_failure(self):
        destination = self.directory / 'download'
        for response in (Response(b'123456789', 100), Response(b'123456789'), Response(b'x', url='http://unsafe.test/')):
            with self.subTest(response=response.url), patch.object(sys, 'platform', 'linux'), patch.object(boot, 'MAX_DOWNLOAD', 8), \
                    patch.object(boot, 'build_opener', return_value=Mock(open=Mock(return_value=response))):
                with self.assertRaises(ValueError):
                    boot.download('https://example.test/tool', destination, '0' * 64, self.env)
                self.assertFalse(destination.exists())
        with self.assertRaisesRegex(RuntimeError, 'cached download'):
            boot.download('https://example.test/tool', destination, '0' * 64, {'UV_OFFLINE': '1'})
        with self.assertRaises(ValueError):
            boot.download('file:///secret', destination, '0' * 64, self.env)
        with self.assertRaises(ValueError):
            boot._HTTPSRedirect().redirect_request(None, None, 302, '', {}, 'http://unsafe.test')

    def zip(self, names):
        archive = self.directory / 'archive.zip'
        with zipfile.ZipFile(archive, 'w') as stream:
            for name in names:
                # Keep malicious names intact even on Windows, where ZipInfo's
                # constructor would otherwise normalize the fixture itself.
                info = zipfile.ZipInfo('placeholder')
                info.filename = info.orig_filename = name
                stream.writestr(info, b'content')
        return archive

    def test_zip_traversal_absolute_duplicate_and_symlink_rejected(self):
        for index, names in enumerate([['../escape'], ['/absolute'], ['C:/escape'], ['a\\b'], ['a', 'A']]):
            with self.subTest(names=names), self.assertRaises(ValueError):
                boot.extract(self.zip(names), self.directory / f'zip-{index}')
        info = zipfile.ZipInfo('link'); info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive = self.directory / 'linked.zip'
        with zipfile.ZipFile(archive, 'w') as stream:
            stream.writestr(info, 'outside')
        with self.assertRaises(ValueError):
            boot.extract(archive, self.directory / 'linked')
        self.assertFalse((self.directory / 'escape').exists())

    def test_zip_original_names_are_checked_before_platform_normalization(self):
        for index, name in enumerate(('a\\b', 'safe\x00hidden')):
            archive = self.zip([name])
            with self.subTest(name=name), patch.object(zipfile.os, 'sep', '\\'):
                with zipfile.ZipFile(archive) as stream:
                    member = stream.infolist()[0]
                    self.assertEqual(member.orig_filename, name)
                    self.assertNotEqual(member.filename, name)
                target = self.directory / f'normalized-{index}'
                with self.assertRaises(ValueError):
                    boot.extract(archive, target)
                self.assertFalse(list(target.iterdir()))

    def tar(self, link=None, special=False):
        archive = self.directory / 'archive.tar.gz'
        with tarfile.open(archive, 'w:gz') as stream:
            regular = tarfile.TarInfo('package/bin/node'); regular.size = 4; regular.mode = 0o755
            stream.addfile(regular, BytesIO(b'node'))
            if link:
                entry = tarfile.TarInfo('package/bin/npm'); entry.type = tarfile.SYMTYPE; entry.linkname = link
                stream.addfile(entry)
            if special:
                entry = tarfile.TarInfo('package/device'); entry.type = tarfile.FIFOTYPE; stream.addfile(entry)
        return archive

    def test_tar_keeps_safe_links_and_modes_rejects_escape_and_special_files(self):
        target = self.directory / 'safe'
        boot.extract(self.tar('node'), target)
        self.assertEqual((target / 'package/bin/npm').read_bytes(), b'node')
        if os.name != 'nt':
            self.assertTrue((target / 'package/bin/node').stat().st_mode & 0o100)
        for index, kwargs in enumerate([{'link': '../../../escape'}, {'link': '/absolute'}, {'special': True}]):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                boot.extract(self.tar(**kwargs), self.directory / f'unsafe-{index}')

    def test_archive_limits_are_checked_before_writing_contents(self):
        archive = self.zip(['one', 'two'])
        for name, value in [('MAX_MEMBERS', 1), ('MAX_EXPANDED', 1)]:
            target = self.directory / name
            with patch.object(boot, name, value), self.assertRaises(ValueError):
                boot.extract(archive, target)
            self.assertFalse(list(target.iterdir()))

    def test_windows_waits_for_a_held_directory_and_other_failures_stay_immediate(self):
        denied = PermissionError(13, 'Access is denied')
        with patch.object(boot.os, 'name', 'nt'), patch.object(boot.time, 'sleep') as sleep:
            source = Mock(); source.rename.side_effect = [denied, denied, None]
            boot._rename(source, 'destination')
            self.assertEqual((source.rename.call_count, sleep.call_count), (3, 2))
            source = Mock(); source.rename.side_effect = denied
            with patch.object(boot.time, 'monotonic', side_effect=[0, 5, 14, 15]), self.assertRaises(PermissionError):
                boot._rename(source, 'destination')
            self.assertEqual(source.rename.call_count, 3)
            source = Mock(); source.rename.side_effect = FileNotFoundError()
            with self.assertRaises(FileNotFoundError):
                boot._rename(source, 'destination')
            source.rename.assert_called_once()
        with patch.object(boot.os, 'name', 'posix'), patch.object(boot.time, 'sleep') as sleep:
            source = Mock(); source.rename.side_effect = denied
            with self.assertRaises(PermissionError):
                boot._rename(source, 'destination')
            source.rename.assert_called_once(); sleep.assert_not_called()

    def test_publish_failure_restores_previous_runtime(self):
        destination = self.directory / 'tool'; destination.mkdir(); (destination / 'old').write_text('good')
        stage = self.directory / 'new'; stage.mkdir(); (stage / 'new').write_text('replacement')
        rename = Path.rename
        def fail(path, target):
            if path == stage:
                raise PermissionError('synthetic destination permission error')
            return rename(path, target)
        with patch.object(Path, 'rename', fail), self.assertRaises(PermissionError):
            boot._publish(stage, destination)
        self.assertEqual((destination / 'old').read_text(), 'good')
        self.assertEqual((stage / 'new').read_text(), 'replacement')
        self.assertFalse(list(self.directory.glob('tool.previous-*')))

    def test_tool_cache_reuse_detects_mutation_and_does_not_adopt_path_tools(self):
        tools, env = boot.local_environment(self.root, self.env)
        target = ('linux', 'x64', 'gnu')
        uv = boot._paths(tools, target)[0]; uv.parent.mkdir(parents=True); uv.write_text('verified')
        expected = boot.UV_PINS[target][1]
        boot._record(uv.parent, expected)
        work = self.directory / 'work'; work.mkdir()
        with patch.object(boot, '_probe', return_value=True), patch.object(boot, 'download') as download:
            self.assertEqual(boot._tool('uv', self.root, tools, env, self.emit, target, work), uv)
            download.assert_not_called()
        uv.write_text('changed')
        with patch.object(boot, '_probe', return_value=True), patch.object(boot, 'download', side_effect=RuntimeError('offline')) as download:
            with self.assertRaisesRegex(RuntimeError, 'offline'):
                boot._tool('uv', self.root, tools, env, self.emit, target, work)
            download.assert_called_once()

    def flow(self, fail=False):
        target = ('linux', 'x64', 'gnu')
        tools, env = boot.local_environment(self.root, self.env)
        uv, node, npm = boot._paths(tools, target)
        base = tools / 'python/private/bin/python'
        python = Path(env['UV_PROJECT_ENVIRONMENT']) / 'bin/python'
        for path in (uv, node, npm, base):
            path.parent.mkdir(parents=True, exist_ok=True); path.write_text('fixture')
        def run(args, root, child_env, emit, **kwargs):
            self.assertEqual(root, self.root)
            self.assertTrue(Path(child_env['TMPDIR']).is_relative_to(tools))
            if 'sync' in args:
                self.assertIn('--locked', args); self.assertIn('--no-dev', args)
                if fail:
                    raise RuntimeError('synthetic sync failure')
                python.parent.mkdir(parents=True, exist_ok=True); python.write_text('fixture')
            return ''
        self.enterContext(patch.object(boot, 'system', return_value=target))
        self.enterContext(patch.object(boot, '_tool', side_effect=lambda kind, *args: uv if kind == 'uv' else node))
        self.enterContext(patch.object(boot, '_python', return_value=base))
        self.enterContext(patch.object(boot, '_mac_tools'))
        runner = self.enterContext(patch.object(boot, '_run', side_effect=run))
        return tools, python, runner

    def test_prepare_returns_paths_secret_free_descriptor_and_fast_validated_reload(self):
        self.env['SECRET_FIXTURE'] = 'must-not-be-saved'
        tools, python, runner = self.flow()
        result = boot.prepare(self.root, self.emit, self.env)
        self.assertEqual(result.python, python)
        self.assertEqual(result.environment['SECRET_FIXTURE'], 'must-not-be-saved')
        descriptor = self.root / 'data/launcher/runtime.json'
        self.assertNotIn('must-not-be-saved', descriptor.read_text())
        self.assertEqual([call.args[1] for call in self.emit.call_args_list if call.args[0] == 'progress'], [1, 2, 3, 4, 5])
        calls = str(runner.call_args_list)
        self.assertIn('prepare_frontend.py', calls)
        self.assertNotIn('create_runner', calls)
        self.assertNotIn('Install ', calls)
        runner.reset_mock()
        self.assertEqual(boot.load_prepared(self.root, self.env).python, python)
        runner.assert_not_called()
        (self.root / 'uv.lock').write_text('new locked graph')
        self.assertIsNone(boot.load_prepared(self.root, self.env))
        self.assertFalse((self.root / '.env').exists())
        self.assertFalse(list(self.root.glob('Gravewright Runner*')))

    def test_failed_preparation_keeps_user_data_and_never_advertises_success(self):
        tools, python, runner = self.flow(fail=True)
        descriptor = self.root / 'data/launcher/runtime.json'; descriptor.parent.mkdir(parents=True)
        descriptor.write_text('{}')
        private = self.root / 'data/gravewright.sqlite3'; private.write_bytes(b'campaign sentinel')
        config = self.root / '.env'; config.write_bytes(b'operator sentinel')
        with self.assertRaisesRegex(RuntimeError, 'synthetic sync failure'):
            boot.prepare(self.root, self.emit, self.env)
        self.assertFalse(descriptor.exists())
        self.assertEqual(private.read_bytes(), b'campaign sentinel')
        self.assertEqual(config.read_bytes(), b'operator sentinel')
        self.assertFalse(list((tools / 'tmp').glob('bootstrap-*')))

    def test_bootstrap_lock_blocks_second_writer_and_releases_after_failure(self):
        tools, python, runner = self.flow()
        with instance_lock(tools / 'bootstrap.lock'), self.assertRaises(OSError):
            boot.prepare(self.root, self.emit, self.env)
        runner.assert_not_called()
        self.assertEqual(boot.prepare(self.root, self.emit, self.env).python, python)

    def test_unwritable_tools_path_never_falls_back_to_profile(self):
        self.flow()
        original = Path.mkdir
        def fail(path, *args, **kwargs):
            if path.name == 'tmp':
                raise PermissionError(str(path))
            return original(path, *args, **kwargs)
        with patch.object(Path, 'mkdir', fail), self.assertRaises(PermissionError) as caught:
            boot.prepare(self.root, self.emit, self.env)
        self.assertEqual(Path(str(caught.exception)), self.root / 'data/runner/tmp')
        self.assertFalse((self.directory / 'old-profile').exists())

    def test_mac_intel_reports_missing_clt_and_arm_does_not_require_build_tools(self):
        tools, env = boot.local_environment(self.root, self.env)
        with patch.object(boot, '_run', side_effect=FileNotFoundError('xcrun')) as run:
            boot._mac_tools(self.root, tools, env, self.emit, ('darwin', 'arm64', 'none'), Path('python'), self.directory)
            self.assertEqual(env['AUTOBAHN_USE_NVX'], '0'); run.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, 'Apple Command Line Tools'):
                boot._mac_tools(self.root, tools, env, self.emit, ('darwin', 'x64', 'none'), Path('python'), self.directory)

    def test_missing_mac_clt_requests_apple_gui_once_and_requires_repair_after_completion(self):
        tools, env = boot.local_environment(self.root, self.env)
        with patch.object(boot, '_run', side_effect=[RuntimeError('no SDK'), '']) as run:
            with self.assertRaisesRegex(RuntimeError, 'Finish the Apple installer.*Repair'):
                boot._mac_tools(self.root, tools, env, self.emit, ('darwin', 'x64', 'none'), Path('python'), self.directory)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[0], ['/usr/bin/xcode-select', '--install'])

    def test_subprocess_uses_literal_arguments_reports_exit_and_preserves_environment(self):
        tools, env = boot.local_environment(self.root, self.env)
        literal = 'ç $(touch forbidden) & 100%'
        result = boot._run([sys.executable, '-c', 'import sys; print(sys.argv[1])', literal], self.root, env, self.emit)
        self.assertEqual(result, literal)
        with self.assertRaisesRegex(RuntimeError, 'code 7'):
            boot._run([sys.executable, '-c', 'raise SystemExit(7)'], self.root, env, self.emit)
        self.assertFalse((self.root / 'forbidden').exists())


if __name__ == '__main__':
    unittest.main()
