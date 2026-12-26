"""Desktop orchestration using installation-local state and native bootstraps."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import time
import uuid

from scripts.process_control import instance_lock
from scripts.runtime_storage import configure_runtime_storage
from scripts.launcher import bootstrap
from scripts.launcher.languages import LANGUAGES
from scripts.launcher.recovery import recover_source


def project_root(explicit=None):
    if explicit:
        candidates = [Path(explicit).resolve()]
    elif getattr(sys, 'frozen', False):
        executable = Path(os.environ.get('APPIMAGE') or sys.executable).resolve()
        candidates = list(executable.parents)
    else:
        candidates = [Path(__file__).resolve().parents[2]]
    for root in candidates:
        if ((root / 'manage.py').is_file() and (root / 'pyproject.toml').is_file()) or (root / 'data/updates/transaction.json').is_file():
            return root
    raise ValueError('Extract the complete Gravewright package to a writable folder. '
                     'Keep the launcher with manage.py and pyproject.toml.')


def read_settings(root):
    path = root / 'data/launcher/settings.json'
    defaults = {'language': 'en', 'port': 3000, 'browser': True}
    # Respect an existing installation's port without importing Django or
    # loading its secrets into the graphical process environment.
    env = root / '.env'
    if env.exists():
        for line in env.read_text(encoding='utf-8').splitlines():
            match = re.fullmatch(r'\s*(?:export\s+)?GRAVEWRIGHT_PORT\s*=\s*["\']?(\d+)["\']?\s*', line)
            if match and 1 <= int(match[1]) <= 65535:
                defaults['port'] = int(match[1])
    if path.exists():
        defaults.update(json.loads(path.read_text(encoding='utf-8')))
    return validate_settings(defaults)


def validate_settings(value):
    if value.get('language') not in LANGUAGES:
        raise ValueError('Invalid language')
    port = str(value.get('port', ''))
    if not re.fullmatch(r'[0-9]{1,5}', port) or not 1 <= int(port) <= 65535:
        raise ValueError('Port must be between 1 and 65535')
    if not isinstance(value.get('browser'), bool):
        raise ValueError('Invalid browser preference')
    return {'language': value['language'], 'port': int(port), 'browser': value['browser']}


def save_settings(root, value):
    value = validate_settings(value)
    target = root / 'data/launcher/settings.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    temporary.replace(target)
    return value


def external_environment():
    env = os.environ.copy()
    for name in ('PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV', 'NODE_OPTIONS', 'NODE_PATH',
                 'TCL_LIBRARY', 'TK_LIBRARY'):
        env.pop(name, None)
    # Frozen libraries must not leak into curl, the managed Python or browsers.
    if getattr(sys, 'frozen', False):
        for name in ('LD_LIBRARY_PATH', 'DYLD_LIBRARY_PATH'):
            original = env.pop(name + '_ORIG', None)
            env.pop(name, None)
            if original:
                env[name] = original
    env['PYTHONUNBUFFERED'] = '1'
    env['PYTHONUTF8'] = '1'
    return env


@contextmanager
def system_libraries():
    """PyInstaller's Windows DLL directory is process state, not an env var."""
    if os.name == 'nt' and getattr(sys, 'frozen', False):
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            yield
        finally:
            ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)
    else:
        yield


class Controller:
    def __init__(self, root):
        self.root = Path(root).resolve()
        configure_runtime_storage(self.root)
        self.directory = self.root / 'data/launcher'
        self.directory.mkdir(parents=True, exist_ok=True)
        self.events = queue.Queue()
        self.busy = False
        self.session = None
        self.thread = None
        self.log = self.directory / 'launcher.log'
        self.url = None
        self.failure = None
        self._lock = None
        self.checking = False
        self.check_process = None

    def acquire(self):
        self._lock = instance_lock(self.directory / 'window.lock')
        self._lock.__enter__()

    def close(self):
        if self.busy:
            raise RuntimeError('Wait for the running task to finish')
        process = self.check_process
        if process and process.poll() is None:
            process.terminate()
        if self._lock:
            self._lock.__exit__(None, None, None)
            self._lock = None

    @property
    def prepared(self):
        marker = self.directory / 'installation.json'
        try:
            return (json.loads(marker.read_text(encoding='utf-8')) == {
                'project': str(self.root), 'format': 2,
            } and bootstrap.load_prepared(self.root, external_environment()) is not None)
        except (OSError, ValueError):
            return False

    def emit(self, kind, value):
        # Bound bulk output, but never drop a readiness, failure or completion
        # event. The worker cannot block waiting for the GUI to drain logs.
        if kind == 'log' and self.events.qsize() >= 1000:
            return
        self.events.put_nowait((kind, value))

    def spawn(self, runtime, arguments):
        command = [str(runtime.python), '-X', 'utf8',
                   str(self.root / 'scripts/gravewright_runner.py'),
                   '--data-dir', str(self.root / 'data'), *map(str, arguments)]
        env = runtime.environment
        options = {}
        if os.name == 'nt':
            # A hidden console lets the service deliver CTRL_BREAK to its own
            # server group during graceful shutdown; CREATE_NO_WINDOW cannot.
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = subprocess.SW_HIDE
            options = {'creationflags': subprocess.CREATE_NEW_CONSOLE, 'startupinfo': startup}
        with system_libraries():
            return subprocess.Popen(command, cwd=self.root, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding='utf-8', errors='replace', **options)

    def check_updates(self):
        """Ask the installed VTT code for the analysis; it runs beside any other task."""
        if self.checking or not self.prepared:
            return False
        self.checking = True

        def work():
            failure = None
            try:
                runtime = bootstrap.load_prepared(self.root, external_environment())
                self.check_process = self.spawn(runtime, ['--check-updates'])
                with self.check_process as process:
                    output = process.stdout.read()
                    if process.wait():
                        failure = output.strip() or f'Process exited with code {process.returncode}.'
            except Exception as error:
                failure = str(error)
            finally:
                self.check_process = None
                self.checking = False
                self.emit('updates', failure)

        threading.Thread(target=work, daemon=True).start()
        return True

    def execute(self, runtime, arguments, log):
        with self.spawn(runtime, arguments) as process:
            for line in process.stdout:
                log.write(line)
                log.flush()
                self.emit('log', line.rstrip())
                match = re.match(r'\[(\d)/7\]', line)
                if match:
                    self.emit('progress', int(match[1]))
            code = process.wait()
        if code:
            raise RuntimeError(f'Process exited with code {code}. {self.log}')

    def begin(self, action, settings):
        if self.busy:
            return
        if action not in ('start', 'repair', 'check'):
            raise ValueError('Invalid action')
        settings = validate_settings(settings)
        self.busy, self.url, self.failure = True, None, None

        def work():
            try:
                if self.log.exists() and self.log.stat().st_size > 2 * 1024 * 1024:
                    self.log.replace(self.log.with_suffix('.previous.log'))
                with self.log.open('a', encoding='utf-8') as log:
                    log.write(f'\n--- {action} {time.strftime("%Y-%m-%d %H:%M:%S")} ---\n')
                    # This recovery module is embedded in the executable: it
                    # can restore a source update interrupted between file writes.
                    recover_source(self.root, self.root / 'data')
                    runtime = bootstrap.load_prepared(self.root, external_environment())
                    if action == 'repair' or not self.prepared:
                        (self.directory / 'installation.json').unlink(missing_ok=True)
                        self.emit('state', 'preparing')
                        def progress(kind, value):
                            if kind == 'log':
                                log.write(str(value) + '\n')
                                log.flush()
                            self.emit(kind, value)
                        with system_libraries():
                            runtime = bootstrap.prepare(self.root, progress, external_environment())
                        self.emit('progress', 6)
                        self.emit('state', 'checking')
                        self.execute(runtime, ['--check', '--configure-marketplace'], log)
                        self.emit('progress', 7)
                        marker = self.directory / 'installation.json'
                        temporary = marker.with_suffix('.tmp')
                        temporary.write_text(json.dumps({'project': str(self.root), 'format': 2}), encoding='utf-8')
                        temporary.replace(marker)
                    if action == 'start':
                        self.session = self.directory / ('session-' + uuid.uuid4().hex)
                        self.session.mkdir(mode=0o700)
                        self.heartbeat()
                        self.emit('state', 'starting')
                        arguments = ['--no-browser', '--port', str(settings['port']),
                                     '--launcher-session', str(self.session)]
                    else:
                        self.emit('state', 'checking')
                        arguments = ['--check']
                    self.execute(runtime, arguments, log)
            except Exception as error:
                self.failure = str(error)
                self.emit('error', self.failure)
            finally:
                try:
                    if self.session:
                        # Only files created by this session; never remove a
                        # recovery directory or another launcher's state.
                        for name in ('heartbeat', 'stop', 'ready.json', 'ready.tmp'):
                            (self.session / name).unlink(missing_ok=True)
                        self.session.rmdir()
                except OSError as error:
                    self.failure = str(error)
                    self.emit('error', self.failure)
                self.session = None
                self.url = None
                self.busy = False
                self.emit('done', action)

        self.thread = threading.Thread(target=work, daemon=False)
        self.thread.start()

    def heartbeat(self):
        session = self.session
        if session and session.exists():
            try:
                (session / 'heartbeat').touch()
                ready = session / 'ready.json'
                if ready.exists():
                    value = json.loads(ready.read_text(encoding='utf-8'))['url']
                    if re.fullmatch(r'http://127\.0\.0\.1:[0-9]{1,5}', value) and value != self.url:
                        self.url = value
                        self.emit('ready', value)
            except FileNotFoundError:
                pass  # The worker just finished and removed its session.

    def stop(self):
        session = self.session
        if session:
            try:
                (session / 'stop').touch()
                self.emit('state', 'stopping')
            except FileNotFoundError:
                pass  # The service finished between the click and this write.

    def open_external(self, target):
        """Open a local path or our ready URL using the desktop's own tools."""
        with system_libraries():
            if os.name == 'nt':
                os.startfile(str(target))
            else:
                subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(target)],
                                 env=external_environment(), stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
