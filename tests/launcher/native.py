"""Real install/start/stop/offline-restart through the graphical controller."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.launcher.core import Controller, external_environment
from scripts.launcher import bootstrap
from scripts.project_files import source_files, copy_files
from scripts.runtime_storage import configure_runtime_storage
from scripts.build_release import public_path


def wait(controller, predicate, timeout=1200):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        controller.heartbeat()
        if controller.failure:
            raise AssertionError(controller.failure + '\n' + controller.log.read_text(encoding='utf-8')[-8000:])
        if predicate():
            return
        time.sleep(.2)
    raise AssertionError(f'Launcher operation timed out: {controller.log}')


def main():
    configure_runtime_storage(ROOT, ROOT / 'data/launcher-native-tools')
    output = ROOT / 'test-results/launcher'
    output.mkdir(parents=True, exist_ok=True)
    # npm includes deeply nested dependencies. Keep the disposable installation
    # below Windows' path limit while still exercising Unicode and CMD symbols.
    with tempfile.TemporaryDirectory(prefix='ln-', dir=ROOT / 'data') as directory:
        project = Path(directory) / 'Gravewright São Paulo & (test) ! 100%'
        files = [name for name in source_files(ROOT) if not name.startswith(('dist/', 'build/', 'extensions/'))
                 and public_path(name)]
        copy_files(ROOT, project, files)
        with socket.socket() as port_socket:
            port_socket.bind(('127.0.0.1', 0))
            port = port_socket.getsockname()[1]
        settings = {'language': 'en', 'port': port, 'browser': False}
        # A developer's runtime override must not select their real installation.
        os.environ['GRAVEWRIGHT_RUNNER_ROOT'] = str(project / 'data/runner')
        controller = Controller(project)
        controller.acquire()
        try:
            controller.begin('start', settings)
            wait(controller, lambda: bool(controller.url))
            opener = build_opener(ProxyHandler({}))
            with opener.open(controller.url, timeout=10) as response:
                assert response.status == 200
            controller.stop()
            wait(controller, lambda: not controller.busy, timeout=60)
            os.environ['UV_OFFLINE'] = '1'
            os.environ['npm_config_offline'] = 'true'
            controller.begin('start', settings)
            wait(controller, lambda: bool(controller.url), timeout=120)
            controller.stop()
            wait(controller, lambda: not controller.busy, timeout=60)
            controller.begin('check', settings)
            wait(controller, lambda: not controller.busy, timeout=120)
            controller.begin('repair', settings)
            wait(controller, lambda: not controller.busy, timeout=120)
            assert controller.prepared
            # Run dependency-overlay regressions with the actual managed Python;
            # the initial CI interpreter intentionally has no host dependencies.
            runtime = bootstrap.load_prepared(project, external_environment())
            assert runtime is not None
            with (output / 'runtime-tests.log').open('w', encoding='utf-8') as log:
                subprocess.run([str(runtime.python), '-B', '-m', 'unittest', 'discover',
                                '-s', str(ROOT / 'tests/launcher'), '-p', 'test_runtime.py', '-v'],
                               cwd=ROOT, env=runtime.environment, stdout=log,
                               stderr=subprocess.STDOUT, check=True, timeout=120)
            assert not list(project.glob('Install*'))
            assert not list(project.glob('Gravewright Runner*'))
            assert not (project / 'data/.runner-launchers').exists()
            (output / 'report.json').write_text(json.dumps({'platform': sys.platform,
                'installation': True, 'http': True, 'graceful_stop': True,
                'offline_restart': True, 'offline_repair': True,
                'check': True, 'graphical_only': True,
                'module_runtime': True}), encoding='utf-8')
        finally:
            if controller.session:
                controller.stop()
            if controller.thread:
                controller.thread.join(timeout=60)
            if controller.log.exists():
                shutil.copy2(controller.log, output / 'native.log')
            controller.close()
    print('Native graphical launcher lifecycle passed.')


if __name__ == '__main__':
    main()
