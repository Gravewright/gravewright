"""Exercise the actual Windows BAT, private tools and local server.

Run ``python tests/windows/runner.py`` on Windows. A temporary source copy and
legacy profile keep developer files untouched. Tools, caches and Runner state
must stay in the extracted project. The next BAT reuses local tools offline.
The harness then runs the frontend unit tests and the real browser Runner E2E.

``--source-check`` checks for obsolete launcher implementations on any OS.
``--skip-browser`` omits Playwright installation and the browser E2E.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = "Install Windows.bat"
PROFILE_NAME = "Private profile ç"


def check_sources():
    batch = (ROOT / LAUNCHER).read_text(encoding="utf-8-sig").lower()
    for obsolete in ("powershell", "pwsh", ".ps1"):
        if obsolete in batch:
            raise AssertionError(f"The native BAT still references {obsolete}.")
    for obsolete in ("scripts/windows/bootstrap.ps1", "scripts/windows/tools.ps1",
                     "tests/windows/tooling.ps1"):
        if (ROOT / obsolete).exists():
            raise AssertionError(f"Obsolete launcher implementation remains: {obsolete}")
    if ('%localappdata%\\gravewright' in batch or 'if not defined localappdata' in batch
            or '"%gw_system%\\where.exe"' in batch):
        raise AssertionError("The installer must not discover another installation's AppData/PATH tools.")
    for expected in (
        'set "gw_runtime=%gravewright_root%\\data\\runner"',
        'set "gw_data=%gravewright_root%\\data"',
        'set "uv_cache_dir=%gw_runtime%\\cache"',
        'set "uv_python_install_dir=%gw_runtime%\\python"',
        'set "uv_python_preference=only-managed"',
        'set "npm_config_cache=%gw_runtime%\\npm-cache"',
        'set "cargo_home=%gw_runtime%\\cargo"',
        'set "rustup_home=%gw_runtime%\\rustup"',
        'set "temp=%gw_runtime%\\tmp"',
        'set "tmp=%gw_runtime%\\tmp"',
        'set "localappdata=%gw_runtime%\\profile\\local"',
        'set "appdata=%gw_runtime%\\profile\\roaming"',
    ):
        if expected not in batch:
            raise AssertionError(f"A local installer storage default is missing: {expected}")
    print("Native BAT source checks passed.", flush=True)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_snapshot(directory):
    """Detect writes to an unrelated profile, including directories and new files."""
    paths = [directory, *directory.rglob('*')]
    return {path.relative_to(directory).as_posix(): (
        'file' if path.is_file() else 'directory',
        digest(path) if path.is_file() else None, path.stat().st_mtime_ns,
    ) for path in paths}


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def registry_paths():
    """Read the persisted PATH values; the Runner must never modify them."""
    import winreg

    values = []
    for hive, key in ((winreg.HKEY_CURRENT_USER, r"Environment"),
                      (winreg.HKEY_LOCAL_MACHINE,
                       r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        with winreg.OpenKey(hive, key) as handle:
            try:
                values.append(winreg.QueryValueEx(handle, "Path"))
            except FileNotFoundError:
                values.append(None)
    return values


def run_command(command, *, cwd, env, log, label, timeout=600, expected=0, executable=None, input_text=None):
    print(label, flush=True)
    process = subprocess.Popen(
        command, executable=executable, cwd=cwd, env=env,
        stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    try:
        output, _ = process.communicate(input=input_text, timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        # Only this test's process tree is terminated; uv/node may own children.
        subprocess.run(
            [str(Path(env["SYSTEMROOT"]) / "System32/taskkill.exe"),
             "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        )
        output, _ = process.communicate(timeout=15)
        log.write_text(output, encoding="utf-8")
        raise
    log.write_text(output, encoding="utf-8")
    if (expected == 0 and process.returncode != 0) or (expected != 0 and process.returncode == 0):
        raise AssertionError(f"{label} Exit code {process.returncode}; inspect {log}\n{output[-16000:]}")
    return output


def run_batch(project, arguments, *, env, log, label, cwd, expected=0, timeout=600,
              launcher=LAUNCHER, input_text=None):
    """Call CMD directly and keep paths containing %, ! and & as data.

    CMD expands these test variables once. Substituted percent signs are not
    recursively expanded, and delayed expansion is disabled for literal '!'.
    The BAT is the actual entry point, with no alternate installer involved.
    """
    child = dict(env)
    parts = []
    for index, value in enumerate((str(project / launcher), *arguments)):
        if any(character in str(value) for character in '\r\n"'):
            raise ValueError("Test batch arguments may not contain quotes or newlines.")
        name = f"GRAVEWRIGHT_TEST_ARGUMENT_{index}"
        child[name] = str(value)
        parts.append(f'"%{name}%"')
    comspec = str(Path(env["SYSTEMROOT"]) / "System32/cmd.exe")
    command = f'"{comspec}" /d /s /v:off /c "' + " ".join(parts) + '"'
    return run_command(command, executable=comspec, cwd=cwd, env=child,
                       log=log, label=label, expected=expected, timeout=timeout, input_text=input_text)


def single_match(directory, pattern):
    # uv keeps a minor-version directory alias beside the installed patch version.
    # Require one real executable while accepting aliases to that same file.
    matches = []
    for candidate in directory.glob(pattern):
        resolved = candidate.resolve(strict=True)
        if not any(resolved.samefile(existing) for existing in matches):
            matches.append(resolved)
    if len(matches) != 1:
        raise AssertionError(f"Expected one {pattern} under {directory}; found {len(matches)}")
    return matches[0]


def check_running_bat_replacement(work, output):
    project = work / 'Running BAT & 100% !'
    (project / 'scripts/windows').mkdir(parents=True)
    shutil.copy2(ROOT / 'scripts/windows/runner.bat', project / 'scripts/windows/runner.bat')
    shutil.copy2(ROOT / 'scripts/windows/launch_runner.py', project / 'scripts/windows/launch_runner.py')
    spec = importlib.util.spec_from_file_location('runner_generator', ROOT / 'scripts/windows/create_runner.py')
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    for code in (0, 1):
        (project / 'scripts/gravewright_runner.py').write_text(
            'from pathlib import Path\n'
            'Path("new.bat").write_text("@echo off\\necho REPLACEMENT_EXECUTED\\nexit /b 99\\n")\n'
            'Path("new.bat").replace("Gravewright Runner.bat")\n'
            f'raise SystemExit({code})\n', encoding='utf-8')
        generator.create_runner(project, sys.executable, project / 'data')
        result = run_batch(project, ['--no-pause'], launcher='Gravewright Runner.bat',
                           cwd=work, env=os.environ, log=output / f'bat-swap-{code}.log', expected=code,
                           label=f'Replacing the running project BAT and preserving exit status {code}...')
        if 'REPLACEMENT_EXECUTED' in result:
            raise AssertionError('CMD resumed the replacement BAT instead of finishing its private copy.')


def check_private_python(work, uv, output):
    """Exercise the real BAT subroutines without a shared/registered Python."""
    source = (ROOT / LAUNCHER).read_text(encoding='utf-8')
    block = source[source.index('\n:resolve_python\n'):source.index('\n:resolve_node\n')]
    directory = work / 'Python download probe'
    directory.mkdir()
    script = directory / 'probe.bat'
    script.write_text('@echo off\nsetlocal DisableDelayedExpansion\n'
                      'call :resolve_python\nexit /b %errorlevel%\n' + block, encoding='utf-8')
    env = dict(os.environ, GW_RUNTIME=str(directory), GW_WORK=str(directory), GW_UV=str(uv),
               UV_PYTHON_INSTALL_DIR=str(directory / 'empty-discovery'), UV_PYTHON_NO_REGISTRY='1',
               UV_PYTHON_INSTALL_REGISTRY='0', UV_PYTHON_INSTALL_BIN='0', GW_PYTHON_PROBE=str(script),
               UV_CACHE_DIR=str(directory / 'cache'), TEMP=str(directory), TMP=str(directory))
    env.pop('UV_OFFLINE', None)
    env['PATH'] = str(Path(env['SYSTEMROOT']) / 'System32')
    comspec = str(Path(env['SYSTEMROOT']) / 'System32/cmd.exe')
    command = f'"{comspec}" /d /s /v:off /c ""%GW_PYTHON_PROBE%""'
    first = run_command(command, executable=comspec, cwd=work, env=env,
                        log=output / 'private-python.log', label='Downloading private Python with the real BAT resolver...')
    if 'Installing a private copy' not in first or not list((directory / 'python').glob('*/python.exe')):
        raise AssertionError('The resolver did not download and validate a private Python.')
    env['UV_OFFLINE'] = '1'
    repeated = run_command(command, executable=comspec, cwd=work, env=env,
                           log=output / 'private-python-repeat.log', label='Reusing private Python offline...')
    if 'Installing a private copy' in repeated:
        raise AssertionError('The resolver tried to reinstall its private Python.')


@contextmanager
def exclusive_file(path):
    """Hold the real Windows file sharing lock used by CMD redirection."""
    import ctypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                                   ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                   ctypes.c_void_p]
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.restype = ctypes.c_int
    handle = kernel.CreateFileW(str(path), 0xC0000000, 0, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        if not kernel.CloseHandle(handle):
            raise ctypes.WinError(ctypes.get_last_error())


def check_shortcut(project, output):
    """Read the actual shell link back through COM, without another shell."""
    import ctypes

    source = ROOT / "scripts/windows/create_shortcut.py"
    spec = importlib.util.spec_from_file_location("runner_shortcut", source)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    report = {"shortcut": str(project / "Gravewright Runner.lnk")}
    with helper.shell_link() as link, helper.interface(link, helper.IID_PERSIST_FILE) as persist:
        helper.checked(helper.method(persist, 5, ctypes.c_wchar_p, ctypes.c_uint32)(
            persist, str(project / "Gravewright Runner.lnk"), 0), "Load shortcut")
        buffer = ctypes.create_unicode_buffer(32768)
        helper.checked(helper.method(link, 3, ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p,
                                     ctypes.c_uint32)(link, buffer, len(buffer), None, 0), "Read target")
        report["target"] = buffer.value
        helper.checked(helper.method(link, 3, ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p,
                                     ctypes.c_uint32)(link, buffer, len(buffer), None, 4), "Read raw target")
        report["target_raw"] = buffer.value  # SLGP_RAWPATH; retain alongside the resolved target.
        icon_index = ctypes.c_int()
        helper.checked(helper.method(link, 16, ctypes.c_wchar_p, ctypes.c_int,
                                     ctypes.POINTER(ctypes.c_int))(
            link, buffer, len(buffer), ctypes.byref(icon_index)), "Read icon")
        report["icon"] = buffer.value
        report["icon_index"] = icon_index.value
        helper.checked(helper.method(link, 8, ctypes.c_wchar_p, ctypes.c_int)(
            link, buffer, len(buffer)), "Read working directory")
        report["working_directory"] = buffer.value

    expected = {"target": project / 'Gravewright Runner.bat',
                "icon": project / "scripts/windows/gravewright.ico",
                "working_directory": project}
    report["expected"] = {name: str(path) for name, path in expected.items()}
    report["same_file"] = {}
    failures = []
    for name, path in expected.items():
        try:
            # TEMP may contain RUNNER~1 while the Shell returns runneradmin.
            # Require actual file identity, not merely similar path strings.
            matches = bool(report[name]) and Path(report[name]).samefile(path)
        except OSError as error:
            matches = False
            report.setdefault("errors", {})[name] = str(error)
        report["same_file"][name] = matches
        if not matches:
            failures.append(f"{name}: received {report[name]!r}; expected {str(path)!r}")
    if report["icon_index"] != 0:
        failures.append(f"icon index: received {report['icon_index']}; expected 0")
    destination = output / "shortcut-diagnostics.json"
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if failures:
        raise AssertionError(f"Runner shortcut validation failed; inspect {destination}\n" + "\n".join(failures))
    print("Shortcut target, project icon and working directory identify the expected files.", flush=True)


def diagnose_failure(work, output):
    """Retain tool startup evidence before deleting the temporary test profile."""
    runtime = work / "Gravewright & (test) ! 100% ç/data/runner"
    system = Path(os.environ["SYSTEMROOT"]) / "System32"
    report = {"runtime_exists": runtime.exists(), "executables": []}

    def probe(arguments):
        try:
            result = subprocess.run(arguments, stdin=subprocess.DEVNULL, capture_output=True,
                                    cwd=work, timeout=15, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            return {"error": str(error)}
        return {"exit_code": result.returncode, "stdout_bytes": repr(result.stdout),
                "stderr_bytes": repr(result.stderr)}

    for directory, pattern in (("uv", "*/uv.exe"), ("node", "*/node.exe")):
        for executable in (runtime / directory).glob(pattern):
            item = {"path": str(executable.relative_to(runtime)),
                    "size": executable.stat().st_size, "sha256": digest(executable)}
            item["version"] = probe([str(executable), "--version"])
            item["certutil"] = probe([str(system / "certutil.exe"), "-hashfile", str(executable), "SHA256"])
            report["executables"].append(item)
    destination = output / "tool-diagnostics.json"
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Additional native tool diagnostics: {destination}", flush=True)


def exercise(work, output, *, skip_browser):
    check_running_bat_replacement(work, output)
    project = work / "Gravewright & (test) ! 100% ç"
    data = project / 'data'
    profile = work / PROFILE_NAME
    shutil.copytree(
        ROOT, project,
        ignore=shutil.ignore_patterns(".git", ".venv", "node_modules", "__pycache__",
                                     "test-results", ".env", "data", "media", "staticfiles"),
    )
    source_env = project / ".env"
    sentinel = project / ".venv/developer-data.txt"
    sentinel.parent.mkdir()
    sentinel.write_text("existing developer environment", encoding="utf-8")
    protected = [sentinel, project / "uv.lock",
                 project / "gravewright/maps/frontend/package-lock.json"]
    original = {path: digest(path) for path in protected}
    persisted_paths = registry_paths()
    process_path = os.environ.get("PATH", "")
    legacy_runtime = profile / 'Gravewright/runner'
    legacy_state = profile / 'Gravewright/data'
    foreign = legacy_state / 'updates/releases/foreign-install'
    foreign.mkdir(parents=True)
    (foreign / 'manage.py').write_text('raise SystemExit("FOREIGN_INSTALL_EXECUTED")\n', encoding='utf-8')
    (legacy_state / 'updates/active.json').write_text(json.dumps({
        'path': str(foreign), 'python': str(legacy_runtime / 'old-python/python.exe'),
    }), encoding='utf-8')
    (legacy_runtime / 'cache').mkdir(parents=True)
    (legacy_runtime / 'cache/keep.txt').write_text('legacy installation cache', encoding='utf-8')
    legacy_before = tree_snapshot(profile)
    env = dict(os.environ, LOCALAPPDATA=str(profile), APPDATA=str(profile / 'Roaming'),
               USERPROFILE=str(profile), UV_PYTHON_INSTALL_DIR=str(legacy_runtime / 'old-python'),
               UV_CACHE_DIR=str(legacy_runtime / 'cache'), npm_config_cache=str(profile / 'npm-cache'))
    env.pop('GRAVEWRIGHT_RUNNER_ROOT', None)
    env.pop('UV_OFFLINE', None)
    env.pop('npm_config_offline', None)
    # No default may follow another installation's AppData state or inherited caches.
    env["PATH"] = str(Path(env["SYSTEMROOT"]) / "System32")
    port = str(free_port())
    arguments = ["--check", "--no-browser", "--no-pause", "--port", port]
    first = run_batch(project, arguments, cwd=work, env=env, log=output / "first-bootstrap.log",
                      label="Installing entirely inside the extracted project, ignoring old AppData state...")
    if str(data) not in first or str(legacy_state) in first or 'FOREIGN_INSTALL_EXECUTED' in first:
        raise AssertionError('The installer did not isolate default Runner state from the legacy profile.')
    if tree_snapshot(profile) != legacy_before:
        raise AssertionError('The installer wrote to the unrelated legacy AppData profile.')
    runtime = data / 'runner'
    uv = single_match(runtime / "uv", "*/uv.exe")
    check_private_python(work, uv, output)
    node = single_match(runtime / "node", "*/node.exe")
    python = single_match(runtime / "environments", "*/Scripts/python.exe")
    base_python = single_match(runtime / 'python', '*/python.exe')
    if not all(path.resolve().is_relative_to(project.resolve()) for path in (uv, node, python, base_python)):
        raise AssertionError('The installer selected a runtime outside the extracted project.')
    for name in ('cache', 'npm-cache', 'tmp'):
        if not (runtime / name).is_dir():
            raise AssertionError(f'The installer did not create its local {name}.')
    if not (data / 'logs/runner.log').is_file():
        raise AssertionError('Default Runner logs did not stay in project data.')
    check_shortcut(project, output)
    for expected in (source_env, project / "data/gravewright.sqlite3"):
        if not expected.is_file():
            raise AssertionError(f"First bootstrap did not create {expected}.")
    if (data / '.env').exists():
        raise AssertionError('Configuration must be created in the project root.')
    user_configuration = digest(source_env)
    installed_lock = project / "gravewright/maps/frontend/node_modules/.package-lock.json"
    bundle = project / "gravewright/table/static/gravewright_table/media-workspace.js"
    timestamps = {path: path.stat().st_mtime_ns for path in (installed_lock, bundle, uv, node)}

    database_time = (project / "data/gravewright.sqlite3").stat().st_mtime_ns
    with exclusive_file(runtime / "prepare.lock"):
        locked = run_batch(project, arguments, cwd=work, env=env, log=output / "preparation-lock.log",
                           label="Rejecting a concurrent preparation before installing or migrating...",
                           expected=1, timeout=30)
    if "[1/7] Checking uv" in locked:
        raise AssertionError("The competing launcher entered preparation while its lock was held.")
    if (project / "data/gravewright.sqlite3").stat().st_mtime_ns != database_time:
        raise AssertionError("The competing launcher changed the database while preparation was locked.")

    # Place valid tools from another profile on PATH; local copies must still win.
    legacy_uv = legacy_runtime / 'uv/external'
    legacy_node = legacy_runtime / 'node/external'
    legacy_uv.mkdir(parents=True)
    legacy_node.mkdir(parents=True)
    shutil.copy2(uv, legacy_uv / 'uv.exe')
    shutil.copy2(node, legacy_node / 'node.exe')
    legacy_before = tree_snapshot(profile)
    env["PATH"] = os.pathsep.join((str(legacy_uv), str(legacy_node), process_path))
    env["UV_OFFLINE"] = "1"
    env["npm_config_offline"] = "true"
    repeated = run_batch(project, arguments, cwd=work, env=env, log=output / "repeat-bootstrap.log",
                         label="Reusing installed tools, packages and frontend assets offline...")
    for message in ("Frontend dependencies are already current.", "Frontend assets are already current."):
        if message not in repeated:
            raise AssertionError(f"The unchanged bootstrap did not report: {message}")
    if str(legacy_runtime) in repeated or tree_snapshot(profile) != legacy_before:
        raise AssertionError('The repeated installer used or changed the legacy AppData runtime.')
    for path, timestamp in timestamps.items():
        if path.stat().st_mtime_ns != timestamp:
            raise AssertionError(f"The unchanged bootstrap rewrote {path.name}.")
    if digest(source_env) != user_configuration:
        raise AssertionError("The repeated bootstrap changed the user configuration.")
    if {path: digest(path) for path in protected} != original:
        raise AssertionError("The BAT changed a source lockfile or developer environment.")
    if registry_paths() != persisted_paths or os.environ.get("PATH", "") != process_path:
        raise AssertionError("The BAT changed the user, machine or parent process PATH.")

    wizard_data = data
    wizard_arguments = ['--no-pause']
    configured = run_batch(project, wizard_arguments, cwd=work, env=env, log=output / 'configure.log',
                label='Saving interactive configuration with the installed Python...',
                input_text='Mesa São Paulo\npt-BR\n3001\n')
    marketplace_question = 'Instalar o Gravewright Marketplace padrão? [s/N]:'
    if marketplace_question in configured or 'Marketplace padrão instalado. Chaves públicas:' not in configured:
        raise AssertionError('The installer did not configure the official marketplace automatically.')
    configuration = source_env.read_text(encoding='utf-8')
    for expected in ('GRAVEWRIGHT_PORT="3001"',):
        if expected not in configuration:
            raise AssertionError(f'The configuration wizard did not save {expected}.')
    from contextlib import closing
    with closing(sqlite3.connect(project / 'data/gravewright.sqlite3')) as connection:
        saved = connection.execute('SELECT app_name, default_locale FROM gravewright_administration_hostsettings WHERE id=1').fetchone()
    if saved != ('Mesa São Paulo', 'pt-BR'):
        raise AssertionError('The wizard did not save name/language in VTT Settings.')
    expected_catalog = 'https://raw.githubusercontent.com/Gravewright/marketplace/main/gravewright.marketplace.json'
    if f'GRAVEWRIGHT_MARKETPLACE_URL="{expected_catalog}"' not in configuration:
        raise AssertionError('The installer did not persist the default marketplace catalog.')
    keys = list((wizard_data / 'marketplace').glob('*/trusted-keys.json'))
    if len(keys) != 1 or set(json.loads(keys[0].read_bytes())) != {'gravewright-2026', 'gravewright-2026-10'}:
        raise AssertionError('The installer did not persist the reviewed official public keys.')
    key_time = keys[0].stat().st_mtime_ns
    choices = list((wizard_data / 'marketplace').glob('*/.default-marketplace-choice'))
    if len(choices) != 1 or choices[0].read_text(encoding='utf-8') != 'installed\n':
        raise AssertionError('The installer did not record the automatic marketplace installation.')
    repeated_questions = run_batch(project, wizard_arguments, cwd=work, env=env, log=output / 'configure-repeat.log',
                                    label='Asking again and keeping saved settings with Enter...', input_text='\n' * 3)
    if 'Nome da mesa [Mesa São Paulo]' not in repeated_questions:
        raise AssertionError('The repeated launch did not ask with the saved default.')
    if marketplace_question in repeated_questions:
        raise AssertionError('Repeated configuration asked a marketplace installation question.')
    if 'Marketplace padrão instalado. Chaves públicas:' in repeated_questions or keys[0].stat().st_mtime_ns != key_time:
        raise AssertionError('Repeated configuration installed the already validated marketplace keys again.')
    if source_env.read_text(encoding='utf-8') != configuration:
        raise AssertionError('Repeated configuration changed the project .env.')

    started = run_batch(project, ['--check', '--no-pause'], launcher='Gravewright Runner.bat',
                        cwd=work, env=env, log=output / 'generated-runner.log',
                        label='Running the generated launcher offline without configuration or tool preparation...')
    if 'Verificações do Gravewright Runner concluídas com sucesso.' not in started or any(
        text in started for text in ('[1/7]', 'Table name', 'Nome da mesa', 'npm ci',
                                    'Configuration saved.', 'Configuração salva.', marketplace_question)
    ):
        raise AssertionError('The generated runner must only execute the prepared application.')
    if str(wizard_data) not in started:
        raise AssertionError('The generated runner lost the configured data directory.')
    if str(legacy_state) in started or tree_snapshot(profile) != legacy_before:
        raise AssertionError('The generated launcher reused or changed old AppData state.')

    override_data = project / 'Custom state & ã'
    overridden = run_batch(project, ['--check', '--data-dir', override_data.name],
                           launcher='Gravewright Runner.bat', cwd=work, env=env,
                           log=output / 'explicit-data-dir.log',
                           label='Preserving an explicitly selected local Runner state directory...')
    if str(override_data) not in overridden or not (override_data / 'logs/runner.log').is_file():
        raise AssertionError('The explicit --data-dir override was not honored.')

    installer_state = project / 'Installer state & ã'
    run_batch(project, ['--check', '--data-dir', installer_state.name], cwd=work, env=env,
              log=output / 'relative-installer-state.log',
              label='Resolving relative installer state from the installation, without a pause...')
    if not (installer_state / 'logs/runner.log').is_file() or (work / installer_state.name).exists():
        raise AssertionError('Relative installer state was resolved against the caller directory.')

    run_batch(project, ["--port", "70000", "--no-pause"], launcher='Gravewright Runner.bat', cwd=work, env=env,
              log=output / "invalid-port.log", label="Rejecting an invalid port without pausing...", expected=1)
    run_command([str(python), "-X", "utf8", "-m", "unittest", "config.test_frontend_preparation"],
                cwd=project, env=env, log=output / "frontend-tests.log",
                label="Running frontend preparation and repair regression tests...")
    if skip_browser:
        return

    env.pop("UV_OFFLINE", None)
    env.pop("npm_config_offline", None)
    env["UV_PROJECT_ENVIRONMENT"] = str(work / "Browser test environment")
    env["UV_PYTHON_INSTALL_DIR"] = str(runtime / "python")
    env["UV_CACHE_DIR"] = str(runtime / "cache")
    env["UV_PYTHON_INSTALL_BIN"] = "0"
    env["UV_PYTHON_INSTALL_REGISTRY"] = "0"
    env['npm_config_cache'] = str(runtime / 'npm-cache')
    env['TEMP'] = str(runtime / 'tmp')
    env['TMP'] = str(runtime / 'tmp')
    env['PLAYWRIGHT_BROWSERS_PATH'] = str(runtime / 'test-browsers')
    env['PYTHONPYCACHEPREFIX'] = str(work / 'browser-pycache')
    run_command([str(uv), "--no-config", "sync", "--project", str(project), "--locked", "--python", str(python)],
                cwd=project, env=env, log=output / "browser-dependencies.log",
                label="Preparing isolated browser test dependencies...")
    browser_python = Path(env["UV_PROJECT_ENVIRONMENT"]) / "Scripts/python.exe"
    run_command([str(browser_python), "-m", "playwright", "install", "chromium"],
                cwd=project, env=env, log=output / "browser-install.log", label="Installing test Chromium...")
    try:
        run_command([str(browser_python), "-X", "utf8", str(project / "tests/e2e/runner.py")],
                    cwd=project, env=env, log=output / "browser-e2e.log",
                    label="Testing the real server, chat, persistence and shutdown in Chromium...", timeout=300)
    finally:
        server_logs = project / "test-results/runner"
        if server_logs.exists():
            shutil.copytree(server_logs, output / "server", dirs_exist_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-check", action="store_true")
    parser.add_argument("--skip-browser", action="store_true")
    arguments = parser.parse_args()
    check_sources()
    if arguments.source_check:
        return
    if os.name != "nt":
        parser.error("Native BAT tests require Windows; --source-check is available on this OS.")
    output = ROOT / "test-results/windows-runner"
    output.mkdir(parents=True, exist_ok=True)
    temporary_root = ROOT / 'data'
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gw-", dir=temporary_root) as temporary:
        # Hosted Windows TEMP can use an 8.3 profile alias (RUNNER~1), while
        # the launcher prints canonical paths. Derive all fixture paths from
        # the same resolved root without weakening the data-directory check.
        work = Path(temporary).resolve()
        try:
            exercise(work, output, skip_browser=arguments.skip_browser)
        except Exception:
            try:
                diagnose_failure(work, output)
            except Exception as diagnostic_error:
                (output / "diagnostic-error.txt").write_text(str(diagnostic_error), encoding="utf-8")
            raise
    print(f"Native Windows Runner checks passed. Logs: {output}", flush=True)


if __name__ == "__main__":
    main()
