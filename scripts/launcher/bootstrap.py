"""Prepare a private runtime directly from the frozen graphical application.

Only the standard library is required. No global tool discovery, installer
wrapper, Runner launcher, shortcut, shell profile or application data is changed.
Downloads retain the pins used by the previous native installers.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
import uuid
import zipfile

from scripts.process_control import instance_lock


UV_VERSION = '0.12.13'
NODE_VERSION = '24.19.0'
UV_PINS = {
    ('linux', 'x64', 'gnu'): ('x86_64-unknown-linux-gnu', '745765a3b6e360ad76743599ae5c42e9278c7edf8bbff9fc76d05bf2623a04dd'),
    ('linux', 'arm64', 'gnu'): ('aarch64-unknown-linux-gnu', '2eaa5d94f5db7b3a1a092156b9420459e42ab0217d917fe74a876309cef9b5e9'),
    ('linux', 'x64', 'musl'): ('x86_64-unknown-linux-musl', '4e2bfd0c9007b1032a50e539e965fd0a6037d87ad93ae1580d220a92d4c94098'),
    ('linux', 'arm64', 'musl'): ('aarch64-unknown-linux-musl', 'f44bc1037a17889fe562fffd2002d4ed108e499fbe68b4f022af244dc7b8244f'),
    ('darwin', 'x64', 'none'): ('x86_64-apple-darwin', '5e287ef61cb6a9b61b3a83fef124fd143e400468a7dac794230147a810e17119'),
    ('darwin', 'arm64', 'none'): ('aarch64-apple-darwin', '7e6ddb9316acc00f2296c82ff4d99977870ee34b2f0ddcae9444d714db9364ed'),
    ('win32', 'x64', 'none'): ('x86_64-pc-windows-msvc', 'a86c9dc7bad9b03f388583b7187c05fe9951c2e0d392217e8fd43d97787f6ec2'),
}
NODE_PINS = {
    ('linux', 'x64'): 'f625d97cd707df4ff96254916fbc5ff014f09c09effe5a1e0ca8f6d41a8789d4',
    ('linux', 'arm64'): 'd28c8a5bf0a808f0ed434a1dce8c54ae98f0371c0bd86ac58abc613f73e6643f',
    ('darwin', 'x64'): 'd1b5e999db158c62fe8f7267a4476b035d8bd93b1a605bac24a3f0dd166e3316',
    ('darwin', 'arm64'): '8294b7aa9b03997481c06babf1e8b270c859358f27da57a11509afe537ac381d',
    ('win32', 'x64'): '57f71ab3652e797d84acddc79c81cc9ff1c6ddb2a1974cdb83f00fee9bff4c73',
}
WINDOWS_BINARIES = {'uv': 'e43cc6ca110540ad845ad6aa1e468e224813eb1da76e145413a262d7073d05e7',
                    'node': '3602f2bb1a10f2cbab4c36886218a33c1ab3db87290e73b033c46c77147d0237'}
RUST_VERSION, RUST_TARGET, RUST_DATE = '1.99.0', 'x86_64-apple-darwin', '2026-10-01'
RUST_PINS = {'rustc': '4b909ba0153d4a67eb83a31ef11157b7c54e5c04a323d80e46436b778c18df52',
             'cargo': 'ec5bd1c782e5b9d58cfcafbc4131d19fd7ca2ec6b1a197f2fd1a1f953802a26a',
             'rust-std': '7321ff86554726b8ab7b0a5c0d9ba0a3e763824f5d09b0c997e36bd72b80fa06'}
OPENSSL_VERSION = '3.5.9'
OPENSSL_SHA = '603f5602e2eef00d77fbd429d34dcd5822bb301757a1bc9cdb24c670f1eb859a'
MAX_DOWNLOAD = 512 * 1024**2
MAX_EXPANDED = 2 * 1024**3
MAX_MEMBERS = 100_000
FINGERPRINT_FILES = ('pyproject.toml', 'uv.lock', 'gravewright/maps/frontend/package-lock.json',
                     'scripts/prepare_frontend.py', 'gravewright/maps/scripts/build.cjs')
MANIFEST = '.gravewright-bootstrap.json'


@dataclass(frozen=True)
class Prepared:
    python: Path
    environment: dict
    uv: Path
    node: Path


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def system():
    name, machine = sys.platform, platform.machine().lower()
    arch = {'x86_64': 'x64', 'amd64': 'x64', 'aarch64': 'arm64', 'arm64': 'arm64'}.get(machine)
    if name not in ('linux', 'darwin', 'win32') or not arch:
        raise RuntimeError(f'Unsupported runtime platform: {name}/{machine}.')
    if name == 'win32' and arch != 'x64':
        raise RuntimeError('The Windows runtime requires an x64 installation.')
    libc = 'none'
    if name == 'linux':
        label, version = platform.libc_ver()
        if label == 'glibc':
            if tuple(map(int, version.split('.')[:2])) < (2, 28):
                raise RuntimeError('Linux glibc 2.28 or newer is required.')
            libc = 'gnu'
        elif label == 'musl' or any(Path('/lib').glob('ld-musl-*.so.1')):
            libc = 'musl'
        else:
            raise RuntimeError('Cannot identify Linux libc; glibc 2.28 or native musl tools are required.')
    elif name == 'darwin':
        if tuple(map(int, platform.mac_ver()[0].split('.')[:2])) < (13, 5):
            raise RuntimeError('macOS 13.5 or newer is required.')
    return name, arch, libc


def local_environment(root, environment=None):
    """Return child state without mutating GUI os.environ or tempfile defaults.

    An explicit ``environment`` is already an external-child environment (for
    example, ``core.external_environment()``). Preserve its library search paths;
    PyInstaller restoration belongs to the process-inheritance boundary only.
    """
    root = Path(root).resolve()
    env = dict(os.environ if environment is None else environment)
    configured = Path(env.get('GRAVEWRIGHT_RUNNER_ROOT') or 'data/runner').expanduser()
    tools = (configured if configured.is_absolute() else root / configured).resolve()
    for key in ('VIRTUAL_ENV', 'PYTHONHOME', 'PYTHONPATH', 'NODE_OPTIONS', 'NODE_PATH',
                'TCL_LIBRARY', 'TK_LIBRARY', 'UV_PROJECT', 'UV_PYTHON', 'UV_SYSTEM_PYTHON',
                'UV_MANAGED_PYTHON', 'UV_NO_MANAGED_PYTHON', 'UV_FROZEN', 'UV_NO_SYNC',
                'UV_WORKING_DIR', 'UV_CONFIG_FILE', 'UV_PROJECT_ENVIRONMENT',
                'UV_PYTHON_INSTALL_MIRROR', 'UV_PYTHON_DOWNLOADS_JSON_URL', 'NPM_CONFIG_CACHE'):
        env.pop(key, None)
    if environment is None and getattr(sys, 'frozen', False):
        for key in ('LD_LIBRARY_PATH', 'DYLD_LIBRARY_PATH'):
            original = env.pop(key + '_ORIG', None)
            env.pop(key, None)
            if original:
                env[key] = original
    checkout = hashlib.sha256(os.fsencode(str(root))).hexdigest()[:20]
    paths = {'UV_CACHE_DIR': 'cache', 'UV_PYTHON_INSTALL_DIR': 'python',
             'UV_PYTHON_BIN_DIR': 'python-bin', 'npm_config_cache': 'npm-cache',
             'CARGO_HOME': 'cargo', 'RUSTUP_HOME': 'rustup', 'XDG_CACHE_HOME': 'xdg-cache',
             'XDG_DATA_HOME': 'xdg-data', 'XDG_CONFIG_HOME': 'xdg-config',
             'TEMP': 'tmp', 'TMP': 'tmp', 'TMPDIR': 'tmp'}
    # The explicitly chosen tools root may itself be an alias. Its children
    # must not silently redirect preparation into another installation/profile.
    for name in {*paths.values(), 'profile/local', 'profile/roaming', 'uv', 'node',
                 'downloads', 'rust', 'openssl', 'build-logs', 'environments', 'frontend'}:
        if not (tools / name).resolve().is_relative_to(tools):
            raise ValueError(f'A runtime storage path escapes the tools directory: {tools / name}')
    env.update({key: str(tools / value) for key, value in paths.items()})
    env.update(GRAVEWRIGHT_RUNNER_ROOT=str(tools), UV_PYTHON_INSTALL_BIN='0',
               UV_PYTHON_INSTALL_REGISTRY='0', UV_PYTHON_NO_REGISTRY='1',
               UV_PYTHON_PREFERENCE='only-managed', UV_PYTHON_DOWNLOADS='automatic',
               UV_LINK_MODE='copy', UV_NO_ENV_FILE='1', PYTHONUTF8='1',
               PYTHONIOENCODING='utf-8', PYTHONUNBUFFERED='1',
               UV_PROJECT_ENVIRONMENT=str(tools / 'environments' / checkout))
    if os.name == 'nt':
        env.update(LOCALAPPDATA=str(tools / 'profile/local'), APPDATA=str(tools / 'profile/roaming'))
    return tools, env


def _run(args, root, env, emit, *, quiet=False):
    """Spawn argv directly; console windows never flash over the GUI."""
    options = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
    # PyInstaller adjusts Windows DLL lookup outside the environment. Restore it
    # immediately after creating each external child.
    @contextmanager
    def libraries():
        if os.name == 'nt' and getattr(sys, 'frozen', False):
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
            try:
                yield
            finally:
                ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)
        else:
            yield
    with libraries():
        process = subprocess.Popen(list(map(str, args)), cwd=root, env=env,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', **options)
    output, captured = [], 0
    with process:
        try:
            while line := process.stdout.readline(8192):
                if not quiet:
                    emit('log', line.rstrip())
                if captured < 1024**2:
                    output.append(line)
                    captured += len(line)
            code = process.wait()
        except BaseException:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait()
            raise
    result = ''.join(output).strip()
    if code:
        raise RuntimeError(f'{Path(args[0]).name} exited with code {code}.\n{result[-8192:]}')
    return result


class _HTTPSRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).scheme != 'https':
            raise ValueError('Runtime downloads cannot redirect outside HTTPS.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, destination, expected, env):
    destination = Path(destination)
    if urlsplit(url).scheme != 'https' or not re.fullmatch('[0-9a-f]{64}', expected):
        raise ValueError('Runtime downloads require HTTPS and a pinned SHA256.')
    if destination.is_file() and digest(destination) == expected:
        return destination
    if env.get('UV_OFFLINE', '').lower() in ('1', 'true'):
        raise RuntimeError(f'A verified cached download is missing: {destination}. Connect once and retry.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix='.download-', dir=destination.parent)
    partial = Path(name)
    started, total, checksum = time.monotonic(), 0, hashlib.sha256()
    try:
        with os.fdopen(descriptor, 'wb') as output:
            # Apple's curl uses system trust, independent of the frozen Python's
            # build-machine OpenSSL certificate paths. No shell is involved.
            if sys.platform == 'darwin':
                with tempfile.TemporaryFile(dir=destination.parent) as errors:
                    process = subprocess.Popen(['/usr/bin/curl', '--fail', '--location', '--silent', '--show-error',
                                                '--proto', '=https', '--proto-redir', '=https', '--connect-timeout', '20',
                                                '--max-time', '300', '--max-filesize', str(MAX_DOWNLOAD), url],
                                               env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors)
                    try:
                        while chunk := process.stdout.read(1024**2):
                            total += len(chunk)
                            if total > MAX_DOWNLOAD or time.monotonic() - started > 300:
                                raise ValueError('Runtime download exceeds its size or time limit.')
                            checksum.update(chunk); output.write(chunk)
                        if process.wait(timeout=10):
                            errors.seek(0)
                            raise RuntimeError(errors.read(8192).decode('utf-8', errors='replace'))
                    finally:
                        if process.poll() is None:
                            process.kill(); process.wait()
                        process.stdout.close()
            else:
                with build_opener(_HTTPSRedirect()).open(url, timeout=20) as response:
                    if urlsplit(response.geturl()).scheme != 'https':
                        raise ValueError('Runtime downloads require HTTPS.')
                    declared = response.headers.get('Content-Length')
                    if declared and (not declared.isdecimal() or int(declared) > MAX_DOWNLOAD):
                        raise ValueError('Runtime download exceeds its size limit.')
                    while chunk := response.read(1024**2):
                        total += len(chunk)
                        if total > MAX_DOWNLOAD or time.monotonic() - started > 300:
                            raise ValueError('Runtime download exceeds its size or time limit.')
                        checksum.update(chunk); output.write(chunk)
        if checksum.hexdigest() != expected:
            raise ValueError('Runtime download failed its pinned SHA256 check.')
        partial.replace(destination)
        return destination
    finally:
        partial.unlink(missing_ok=True)


def _member_path(name):
    path = PurePosixPath(name)
    if (not path.parts or path.is_absolute() or '..' in path.parts or '\\' in name
            or ':' in name or '\x00' in name):
        raise ValueError('Unsafe path in runtime archive.')
    return path


def extract(archive, destination):
    """Extract only a bounded archive into a new private directory."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as stream:
            entries = stream.infolist()
            if len(entries) > MAX_MEMBERS or sum(item.file_size for item in entries) > MAX_EXPANDED:
                raise ValueError('Runtime archive exceeds its expanded size limit.')
            seen = set()
            for item in entries:
                # ZipInfo normalizes Windows separators and truncates NULs in
                # filename. Validate the original archive name before either
                # transformation can hide an invalid member.
                path = _member_path(item.orig_filename)
                if path.as_posix().casefold() in seen or stat.S_ISLNK(item.external_attr >> 16):
                    raise ValueError('Duplicate or linked ZIP runtime path.')
                seen.add(path.as_posix().casefold())
            stream.extractall(destination)
    else:
        with tarfile.open(archive, 'r:gz') as stream:
            entries = []
            total, seen = 0, set()
            for item in stream:
                total += item.size
                if len(entries) >= MAX_MEMBERS or total > MAX_EXPANDED:
                    raise ValueError('Runtime archive exceeds its expanded size limit.')
                path = _member_path(item.name)
                if path.as_posix().casefold() in seen:
                    raise ValueError('Duplicate runtime archive path.')
                seen.add(path.as_posix().casefold())
                if not (item.isfile() or item.isdir() or item.issym() or item.islnk()):
                    raise ValueError('Special files are not permitted in runtime archives.')
                if item.issym() or item.islnk():
                    target = ((destination / path.parent / item.linkname) if item.issym()
                              else destination / item.linkname)
                    if ('\\' in item.linkname or ':' in item.linkname
                            or not target.resolve().is_relative_to(destination.resolve())):
                        raise ValueError('Runtime archive link escapes its directory.')
                entries.append(item)
            stream.extractall(destination, members=entries, filter='data')


def _inventory(root):
    result = {}
    for path in sorted(root.rglob('*')):
        if path.name == MANIFEST:
            continue
        if path.is_symlink():
            if not path.resolve().is_relative_to(root.resolve()):
                raise ValueError('A cached runtime link escapes its directory.')
            result[path.relative_to(root).as_posix()] = {'link': os.readlink(path)}
        elif path.is_file():
            result[path.relative_to(root).as_posix()] = {'sha256': digest(path)}
    return result


def _record(root, expected):
    (root / MANIFEST).write_text(json.dumps({'archive': expected, 'files': _inventory(root)}, sort_keys=True), encoding='utf-8')


def _trusted_cache(root, expected):
    """Legacy local caches were verified by the native installer before writing."""
    manifest = root / MANIFEST
    if not manifest.exists():
        return not root.is_symlink()
    try:
        data = json.loads(manifest.read_text(encoding='utf-8'))
        return data['archive'] == expected and data['files'] == _inventory(root)
    except (OSError, ValueError, KeyError):
        return False


def _rename(source, destination, patience=15):
    """Move a directory, waiting while Windows still holds its new files.

    Another program, such as an antivirus, can keep a file that was just
    extracted open for a moment. Windows then refuses to move its directory.
    """
    deadline = time.monotonic() + patience
    while True:
        try:
            return source.rename(destination)
        except PermissionError:
            if os.name != 'nt' or time.monotonic() >= deadline:
                raise
            time.sleep(.25)


def _publish(stage, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink():
        raise ValueError(f'Runtime destination cannot be a symlink: {destination}')
    backup = destination.with_name(destination.name + '.previous-' + uuid.uuid4().hex)
    existed = destination.exists()
    if existed:
        _rename(destination, backup)
    try:
        _rename(stage, destination)
    except BaseException:
        if existed:
            _rename(backup, destination)
        raise
    if existed:
        shutil.rmtree(backup)


def _paths(tools, target):
    name, arch, libc = target
    uv_target = UV_PINS[target][0]
    uv_root = tools / 'uv' / (f'{UV_VERSION}-{arch}' if name == 'win32' else f'{UV_VERSION}-{uv_target}')
    node_root = tools / 'node' / (f'{NODE_VERSION}-{arch}' if name == 'win32' else f'{NODE_VERSION}-{name}-{arch}')
    if libc == 'musl':
        node_root = tools / 'node/native'
    uv = uv_root / ('uv.exe' if name == 'win32' else 'uv')
    node = node_root / ('node.exe' if name == 'win32' else 'bin/node')
    npm = node_root / ('node_modules/npm/bin/npm-cli.js' if name == 'win32' else 'lib/node_modules/npm/bin/npm-cli.js')
    return uv, node, npm


def _probe(kind, executable, root, env, emit, target, npm=None):
    if not executable.is_file():
        return False
    if target[0] == 'win32' and digest(executable) != WINDOWS_BINARIES[kind]:
        return False
    try:
        version = _run([executable, '--version'], root, env, emit, quiet=True)
        if kind == 'uv':
            return bool(re.fullmatch(r'uv 0\.12\.13(?: .*)?', version))
        if not re.fullmatch(r'v(?:22|24)\.\d+\.\d+', version) or not npm.is_file():
            return False
        identity = _run([executable, '-p', 'process.platform+"/"+process.arch'], root, env, emit, quiet=True)
        npm_version = _run([executable, npm, '--version'], root, env, emit, quiet=True)
        return identity == f'{target[0]}/{target[1]}' and bool(re.fullmatch(r'\d+\.\d+\.\d+', npm_version)) and int(npm_version.split('.')[0]) >= 10
    except (OSError, RuntimeError):
        return False


def _tool(kind, root, tools, env, emit, target, work):
    uv, node, npm = _paths(tools, target)
    executable = uv if kind == 'uv' else node
    destination = executable.parent if kind == 'uv' or target[0] == 'win32' else executable.parent.parent
    if not destination.resolve().is_relative_to(tools):
        raise ValueError(f'A cached runtime escapes the tools directory: {destination}')
    if kind == 'node' and target[2] == 'musl':
        if _probe(kind, executable, root, env, emit, target, npm):
            return executable
        raise RuntimeError(f'Musl requires native Node.js 22 or 24 and npm 10 or newer under {destination}.')
    archive_target, expected = UV_PINS[target]
    extension = 'zip' if target[0] == 'win32' else 'tar.gz'
    prefix = '' if target[0] == 'win32' else f'uv-{archive_target}'
    url = f'https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/uv-{archive_target}.{extension}'
    if kind == 'node':
        expected = NODE_PINS[target[:2]]
        prefix = f'node-v{NODE_VERSION}-{"win" if target[0] == "win32" else target[0]}-{target[1]}'
        url = f'https://nodejs.org/download/release/v{NODE_VERSION}/{prefix}.{extension}'
    if (executable.resolve().is_relative_to(destination.resolve())
            and _trusted_cache(destination, expected) and _probe(kind, executable, root, env, emit, target, npm)):
        return executable
    emit('log', f'Preparing private {kind}: {destination}')
    archive = download(url, tools / 'downloads' / url.rsplit('/', 1)[-1], expected, env)
    unpacked = work / kind
    extract(archive, unpacked)
    stage = unpacked / prefix if prefix else unpacked
    relative = executable.relative_to(destination)
    staged_npm = stage / npm.relative_to(destination) if kind == 'node' else None
    if not _probe(kind, stage / relative, root, env, emit, target, staged_npm):
        raise RuntimeError(f'The verified {kind} runtime cannot execute on this platform.')
    _record(stage, expected)
    _publish(stage, destination)
    return executable


def _python(uv, root, tools, env, emit, target):
    name, arch, libc = target
    # Explicit target prevents free-threaded or foreign-architecture selection.
    key = 'cpython-3.14-' + {'darwin': 'macos', 'win32': 'windows'}.get(name, name) + '-' + ('x86_64' if arch == 'x64' else 'aarch64') + '-' + libc
    def find():
        candidate = Path(_run([uv, '--no-config', 'python', 'find', '--system', '--no-project', '--no-python-downloads', key], root, env, emit, quiet=True))
        if not candidate.is_file() or not candidate.resolve().is_relative_to((tools / 'python').resolve()):
            raise RuntimeError('The managed Python interpreter is outside this installation.')
        _run([candidate, '-I', '-c', 'import platform,sys,sysconfig,struct; '
              'machine=platform.machine().lower(); '
              'arch=machine in (("amd64","x86_64") if sys.argv[2]=="x64" else ("arm64","aarch64")); '
              'assert sys.implementation.name=="cpython" and sys.version_info[:2]==(3,14) '
              'and sys.version_info.releaselevel=="final" and sys.platform==sys.argv[1] and arch '
              'and struct.calcsize("P")==8 and not sysconfig.get_config_var("Py_GIL_DISABLED")', name, arch],
             root, env, emit, quiet=True)
        return candidate
    try:
        return find()
    except (OSError, RuntimeError):
        _run([uv, '--no-config', 'python', 'install', key], root, env, emit)
        return find()


def _mac_tools(root, tools, env, emit, target, python, work):
    if target[0] != 'darwin':
        return
    env['AUTOBAHN_USE_NVX'] = '0'
    if target[1] != 'x64':
        return
    try:
        clang = _run(['/usr/bin/xcrun', '--sdk', 'macosx', '--find', 'clang'], root, env, emit, quiet=True)
        sdk = _run(['/usr/bin/xcrun', '--sdk', 'macosx', '--show-sdk-path'], root, env, emit, quiet=True)
        _run(['/usr/bin/make', '--version'], root, env, emit, quiet=True)
        _run(['/usr/bin/perl', '-e', 'use File::Spec; use FindBin; use IPC::Cmd;'], root, env, emit, quiet=True)
        if not Path(clang).is_file() or not Path(sdk).is_dir():
            raise RuntimeError('Missing Apple compiler or SDK.')
    except (OSError, RuntimeError) as error:
        try:
            _run(['/usr/bin/xcode-select', '--install'], root, env, emit, quiet=True)
        except (OSError, RuntimeError) as request_error:
            raise RuntimeError('Apple Command Line Tools are required. The Apple installer could not be opened. '
                               'Install the tools through Apple Software Update or Apple Developer downloads, '
                               'then choose Repair in Gravewright.\n' + str(request_error)) from error
        raise RuntimeError('Apple Command Line Tools setup was requested. Finish the Apple installer, '
                           'then choose Repair in Gravewright.') from error
    for key in ('RUSTC', 'CARGO', 'RUSTDOC', 'RUSTFLAGS', 'CARGO_ENCODED_RUSTFLAGS', 'RUSTUP_TOOLCHAIN'):
        env.pop(key, None)
    helper = [python, '-I', root / 'scripts/posix/mac_build.py']
    rust = tools / 'rust' / f'{RUST_VERSION}-{RUST_TARGET}'
    openssl = tools / 'openssl' / f'{OPENSSL_VERSION}-darwin-x64'
    for kind, version, destination in [('rust', RUST_VERSION, rust), ('openssl', OPENSSL_VERSION, openssl)]:
        try:
            _run([*helper, 'verify', '--root', destination, '--kind', kind, '--version', version], root, env, emit, quiet=True)
        except (OSError, RuntimeError):
            stage = work / (kind + '-install')
            if kind == 'rust':
                archives = [download(f'https://static.rust-lang.org/dist/{RUST_DATE}/{component}-{version}-{RUST_TARGET}.tar.gz',
                                     tools / 'downloads/mac' / f'{component}-{version}-{RUST_TARGET}.tar.gz', expected, env)
                            for component, expected in RUST_PINS.items()]
                _run([*helper, 'install-rust', '--root', stage, '--version', version, '--archives', *archives,
                      '--hashes', *RUST_PINS.values()], root, env, emit)
            else:
                archive = download(f'https://github.com/openssl/openssl/releases/download/openssl-{version}/openssl-{version}.tar.gz',
                                   tools / 'downloads/mac' / f'openssl-{version}.tar.gz', OPENSSL_SHA, env)
                _run([*helper, 'build-openssl', '--archive', archive, '--sha256', OPENSSL_SHA, '--root', stage,
                      '--final-root', destination, '--version', version, '--clang', clang, '--sdk', sdk,
                      '--log', tools / 'build-logs' / f'openssl-{version}-darwin-x64.log'], root, env, emit)
            _run([*helper, 'record', '--root', stage, '--kind', kind, '--version', version], root, env, emit)
            _publish(stage, destination)
    _run([rust / 'bin/rustc', '--version'], root, env, emit)
    _run([rust / 'bin/cargo', '--version'], root, env, emit)
    _run([*helper, 'probe-openssl', '--root', openssl, '--clang', clang, '--sdk', sdk], root, env, emit)
    env.update(OPENSSL_DIR=str(openssl), OPENSSL_STATIC='1', GRAVEWRIGHT_BUILD_TOOLS_PATH=str(rust / 'bin'))
    env['PATH'] = str(rust / 'bin') + os.pathsep + env.get('PATH', '')


def _fingerprint(root):
    return {name: digest(root / name) for name in FINGERPRINT_FILES}


def _runtime_environment(env, uv, node, tools, target):
    env = dict(env)
    env['GW_UV'] = str(uv)
    env['PATH'] = str(node.parent) + os.pathsep + env.get('PATH', '')
    if target[0] == 'darwin':
        env['AUTOBAHN_USE_NVX'] = '0'
        if target[1] == 'x64':
            rust = tools / 'rust' / f'{RUST_VERSION}-{RUST_TARGET}' / 'bin'
            env.update(GRAVEWRIGHT_BUILD_TOOLS_PATH=str(rust), OPENSSL_DIR=str(tools / 'openssl' / f'{OPENSSL_VERSION}-darwin-x64'), OPENSSL_STATIC='1')
            env['PATH'] = str(rust) + os.pathsep + env['PATH']
    return env


def load_prepared(root, environment=None):
    """Read only the local descriptor; never spawn a tool or load operator secrets."""
    root = Path(root).resolve()
    try:
        tools, env = local_environment(root, environment)
        data = json.loads((root / 'data/launcher/runtime.json').read_text(encoding='utf-8'))
        target = system()
        uv, node, _ = _paths(tools, target)
        python = Path(env['UV_PROJECT_ENVIRONMENT']) / ('Scripts/python.exe' if target[0] == 'win32' else 'bin/python')
        if (data != {'schema': 1, 'root': str(root), 'tools': str(tools), 'target': list(target),
                     'fingerprint': _fingerprint(root), 'python': str(python), 'uv': str(uv), 'node': str(node)}
                or not all(path.is_file() and path.resolve().is_relative_to(tools) for path in (python, uv, node))):
            return None
        return Prepared(python, _runtime_environment(env, uv, node, tools, target), uv, node)
    except (OSError, ValueError, KeyError, RuntimeError, TypeError):
        return None


def prepare(root, emit, environment=None):
    """Resolve verified private tools and locked dependencies; return runtime argv state."""
    root = Path(root).resolve()
    for name in ('manage.py', 'scripts/gravewright_runner.py', *FINGERPRINT_FILES):
        if not (root / name).is_file():
            raise RuntimeError(f'The extracted project is incomplete: {root / name}')
    tools, env = local_environment(root, environment)
    target = system()
    for name in ('tmp', 'profile/local', 'profile/roaming') if os.name == 'nt' else ('tmp',):
        (tools / name).mkdir(parents=True, exist_ok=True)
    with instance_lock(tools / 'bootstrap.lock'):
        # A failed repair must not leave a descriptor advertising successful prep.
        descriptor = root / 'data/launcher/runtime.json'
        descriptor.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(prefix='bootstrap-', dir=tools / 'tmp') as directory:
            work = Path(directory)
            emit('progress', 1)
            uv = _tool('uv', root, tools, env, emit, target, work)
            env['GW_UV'] = str(uv)
            emit('progress', 2)
            base_python = _python(uv, root, tools, env, emit, target)
            emit('progress', 3)
            node = _tool('node', root, tools, env, emit, target, work)
            env['PATH'] = str(node.parent) + os.pathsep + env.get('PATH', '')
            _mac_tools(root, tools, env, emit, target, base_python, work)
            emit('progress', 4)
            _run([uv, '--no-config', 'sync', '--project', root, '--locked', '--no-dev',
                  '--no-python-downloads', '--python', base_python], root, env, emit)
            python = Path(env['UV_PROJECT_ENVIRONMENT']) / ('Scripts/python.exe' if target[0] == 'win32' else 'bin/python')
            if not python.is_file() or not python.resolve().is_relative_to(tools):
                raise RuntimeError(f'The managed environment was not created: {python}')
            emit('progress', 5)
            npm = _paths(tools, target)[2]
            state = tools / 'frontend' / Path(env['UV_PROJECT_ENVIRONMENT']).name
            _run([python, '-X', 'utf8', root / 'scripts/prepare_frontend.py', '--node', node,
                  '--npm-cli', npm, '--state-dir', state], root, env, emit)
        descriptor.parent.mkdir(parents=True, exist_ok=True)
        value = {'schema': 1, 'root': str(root), 'tools': str(tools), 'target': list(target),
                 'fingerprint': _fingerprint(root), 'python': str(python), 'uv': str(uv), 'node': str(node)}
        temporary = descriptor.with_suffix('.tmp')
        temporary.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
        temporary.replace(descriptor)
        return Prepared(python, env, uv, node)
