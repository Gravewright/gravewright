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


def project_root(explicit=None):
    if explicit:
        candidates = [Path(explicit).resolve()]
    elif getattr(sys, 'frozen', False):
        executable = Path(os.environ.get('APPIMAGE') or sys.executable).resolve()
        candidates = list(executable.parents)
    else:
        candidates = [Path(__file__).resolve().parents[2]]
    for root in candidates:
        if (root / 'manage.py').is_file() and (root / 'pyproject.toml').is_file():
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
    if value.get('language') not in ('en', 'pt-BR', 'es'):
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

    def acquire(self):
        self._lock = instance_lock(self.directory / 'window.lock')
        self._lock.__enter__()

    def close(self):
        if self.busy:
            raise RuntimeError('Wait for the running task to finish')
        if self._lock:
            self._lock.__exit__(None, None, None)
            self._lock = None

    @property
    def runner(self):
        suffix = '.bat' if os.name == 'nt' else '.command' if sys.platform == 'darwin' else '.sh'
        return self.root / ('Gravewright Runner' + suffix)

    @property
    def prepared(self):
        marker = self.directory / 'installation.json'
        try:
            return self.runner.is_file() and json.loads(marker.read_text(encoding='utf-8')) == {'project': str(self.root)}
        except (OSError, ValueError):
            return False

    def emit(self, kind, value):
        # Bound bulk output, but never drop a readiness, failure or completion
        # event. The worker cannot block waiting for the GUI to drain logs.
        if kind == 'log' and self.events.qsize() >= 1000:
            return
        self.events.put_nowait((kind, value))

    def command(self, script, arguments):
        env = external_environment()
        if os.name == 'nt':
            # CMD expands each variable once. Paths containing %, &, ! or
            # parentheses are never inserted into command text or CALL.
            env['GW_LAUNCH_TARGET'] = str(script)
            references = []
            for index, argument in enumerate(arguments):
                if any(char in str(argument) for char in '\r\n"'):
                    raise ValueError('Invalid launcher argument')
                key = f'GW_LAUNCH_ARG_{index}'
                env[key] = str(argument)
                references.append('"%' + key + '%"')
            command = '"%GW_LAUNCH_TARGET%" ' + ' '.join(references)
            executable = os.environ.get('COMSPEC', r'C:\Windows\System32\cmd.exe')
            return f'"{executable}" /d /s /v:off /c "{command}"', env
        return ['/bin/bash', str(script), *map(str, arguments)], env

    def execute(self, script, arguments, log):
        command, env = self.command(script, arguments)
        options = {}
        if os.name == 'nt':
            # A hidden console lets the Runner deliver CTRL_BREAK to its own
            # server group during graceful shutdown; CREATE_NO_WINDOW cannot.
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = subprocess.SW_HIDE
            options = {'creationflags': subprocess.CREATE_NEW_CONSOLE, 'startupinfo': startup}
        with system_libraries():
            process = subprocess.Popen(command, cwd=self.root, env=env, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding='utf-8', errors='replace', **options)
        with process:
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
                    if action == 'repair' or not self.prepared:
                        self.emit('state', 'preparing')
                        name = 'Install Windows.bat' if os.name == 'nt' else (
                            'Install macOS.command' if sys.platform == 'darwin' else 'Install Linux.sh')
                        self.execute(self.root / name, ['--check', '--no-pause', '--no-browser'], log)
                        self.emit('state', 'checking')
                        arguments = ['--check', '--configure-marketplace']
                        if os.name == 'nt':
                            arguments.append('--no-pause')
                        self.execute(self.runner, arguments, log)
                        (self.directory / 'installation.json').write_text(
                            json.dumps({'project': str(self.root)}), encoding='utf-8')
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
                    if os.name == 'nt':
                        arguments.append('--no-pause')
                    self.execute(self.runner, arguments, log)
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
                pass  # The Runner finished between the click and this write.

    def open_external(self, target):
        """Open a local path or our ready URL using the desktop's own tools."""
        with system_libraries():
            if os.name == 'nt':
                os.startfile(str(target))
            else:
                subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(target)],
                                 env=external_environment(), stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
