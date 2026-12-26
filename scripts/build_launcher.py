"""Build native launcher packages in CI; never bundle an operator installation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import urllib.request
import venv
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.runtime_storage import configure_runtime_storage
from scripts.build_release import legacy_entrypoint

APPIMAGE_TOOL = ('https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage',
                 'ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0')
APPIMAGE_RUNTIME = ('https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64',
                    '617aa77314d57c8b8e4fae9c3f0b35af7b30d5529cb69e98f64f92510ed98a46')


def download(directory, name, source):
    path = directory / name
    url, digest = source
    if not path.exists():
        with urllib.request.urlopen(url, timeout=60) as response:
            raw = response.read(50 * 1024 * 1024 + 1)
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f'Checksum mismatch: {name}. Review the upstream release before updating the pin.')
        path.write_bytes(raw)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f'Checksum mismatch: {name}')
    path.chmod(0o755)
    return path


def checksum(path):
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    path.with_name(path.name + '.sha256').write_text(f'{digest}  {path.name}\n', encoding='utf-8')


def check_package(path, executable):
    """Verify the complete GUI package, including paths added by the freezer."""
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        legacy = sorted(name for name in names if legacy_entrypoint(name))
        if legacy:
            raise ValueError('Native package contains legacy terminal entry points: ' + ', '.join(legacy))
        required = {executable, 'manage.py', 'pyproject.toml',
                    'scripts/launcher/bootstrap.py', 'scripts/launcher/languages.py',
                    'scripts/launcher/recovery.py', 'scripts/launcher/update_notice.py',
                    'scripts/gravewright_runner.py'}
        if missing := required - names:
            raise ValueError('Native package is incomplete: ' + ', '.join(sorted(missing)))
        if archive.testzip():
            raise RuntimeError('Package integrity check failed')


def runtime_notices(directory):
    """Retain upstream license texts for the Python/Tcl/Tk actually bundled."""
    import tkinter
    # Initialize Tk through Python's linked runtime. A bare Tcl interpreter's
    # package search cannot locate the bundled Windows DLL/macOS framework.
    window = tkinter.Tk()
    window.withdraw()
    try:
        tcl_version = window.tk.call('info', 'patchlevel')
        tk_version = window.tk.call('package', 'present', 'Tk')
    finally:
        window.destroy()
    versions = {'cpython': platform.python_version(), 'tcl': tcl_version, 'tk': tk_version}
    sources = {
        'cpython': f'https://raw.githubusercontent.com/python/cpython/v{versions["cpython"]}/LICENSE',
        'tcl': f'https://raw.githubusercontent.com/tcltk/tcl/core-{tcl_version.replace(".", "-")}/license.terms',
        'tk': f'https://raw.githubusercontent.com/tcltk/tk/core-{tk_version.replace(".", "-")}/license.terms',
    }
    directory.mkdir(parents=True, exist_ok=True)
    records = []
    for name, source in sources.items():
        with urllib.request.urlopen(source, timeout=30) as response:
            raw = response.read(1024 * 1024)
        path = directory / (name + '-LICENSE.txt')
        path.write_bytes(raw)
        records.append({'package': name, 'version': versions[name], 'source': source,
                        'file': path.name, 'sha256': hashlib.sha256(raw).hexdigest()})
    (directory / 'SOURCES.json').write_text(json.dumps(records, indent=2) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--freeze-only', action='store_true', help='Build the executable without a release archive')
    args = parser.parse_args()
    runtime = configure_runtime_storage(ROOT, ROOT / 'data/launcher-build')
    os.environ['PIP_CACHE_DIR'] = str(runtime / 'pip-cache')
    os.environ['PYINSTALLER_CONFIG_DIR'] = str(runtime / 'pyinstaller-cache')
    environment = runtime / 'venv'
    if not environment.exists():
        venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    subprocess.run([str(python), '-m', 'pip', 'install', '-r',
                    str(ROOT / 'scripts/launcher/requirements-build.txt')], check=True)
    output = ROOT / 'dist/launcher'
    output.mkdir(parents=True, exist_ok=True)
    frozen = runtime / 'frozen'
    command = [str(python), '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir',
               '--windowed', '--name', 'Gravewright', '--contents-directory', 'launcher',
               '--paths', str(ROOT), '--distpath', str(frozen), '--workpath', str(runtime / 'work'),
               '--specpath', str(runtime), str(ROOT / 'scripts/gravewright_launcher.py')]
    if os.name == 'nt':
        command.extend(['--icon', str(ROOT / 'scripts/windows/gravewright.ico')])
    subprocess.run(command, cwd=ROOT, check=True)
    if args.freeze_only:
        print(f'Frozen launcher: {frozen}')
        return
    from scripts.build_release import build
    release = build(output_dir=runtime / 'source')
    version = release['version']
    system = 'windows-x64' if os.name == 'nt' else ('macos-' + platform.machine() if sys.platform == 'darwin' else 'linux-x86_64')
    # Fresh staging avoids mixing old output or an operator's installation.
    import tempfile
    staging = Path(tempfile.mkdtemp(prefix='package-', dir=runtime))
    with zipfile.ZipFile(release['archive']) as source:
        source.extractall(staging)
        for item in source.infolist():
            if item.filename.endswith(('.sh', '.command')):
                (staging / item.filename).chmod(0o755)
    if os.name == 'nt':
        shutil.copytree(frozen / 'Gravewright', staging, dirs_exist_ok=True)
        executable = staging / 'Gravewright.exe'
    elif sys.platform == 'darwin':
        shutil.copytree(frozen / 'Gravewright.app', staging / 'Gravewright.app', symlinks=True)
        executable = staging / 'Gravewright.app/Contents/MacOS/Gravewright'
    else:
        if platform.machine() != 'x86_64':
            raise ValueError('The AppImage build currently targets Linux x86_64')
        appdir = runtime / 'Gravewright.AppDir'
        shutil.copytree(frozen / 'Gravewright', appdir / 'usr/bin', dirs_exist_ok=True)
        (appdir / 'AppRun').write_text('#!/bin/sh\nexec "$(dirname "$0")/usr/bin/Gravewright" "$@"\n')
        (appdir / 'AppRun').chmod(0o755)
        (appdir / 'gravewright.desktop').write_text('[Desktop Entry]\nName=Gravewright\nExec=Gravewright\nIcon=gravewright\nType=Application\nCategories=Game;RolePlaying;\n')
        shutil.copy2(ROOT / 'gravewright/web/static/gravewright_web/favicon.svg', appdir / 'gravewright.svg')
        shutil.copytree(ROOT / 'LICENSES/third-party/launcher', appdir / 'usr/share/licenses', dirs_exist_ok=True)
        runtime_notices(appdir / 'usr/share/licenses/runtime')
        tool = download(runtime, 'appimagetool.AppImage', APPIMAGE_TOOL)
        image_runtime = download(runtime, 'runtime-x86_64', APPIMAGE_RUNTIME)
        # Extract the build tool into our private build directory, not /tmp.
        subprocess.run([str(tool), '--appimage-extract'], cwd=runtime, check=True, stdout=subprocess.DEVNULL)
        # This launcher needs the adjacent application tree. Only the complete
        # platform ZIP is a public installation artifact.
        image = runtime / f'Gravewright-{version}-x86_64.AppImage'
        subprocess.run([str(runtime / 'squashfs-root/AppRun'), '--runtime-file', str(image_runtime),
                        str(appdir), str(image)], env={**os.environ, 'ARCH': 'x86_64'}, check=True)
        shutil.copy2(image, staging / 'Gravewright.AppImage')
        executable = staging / 'Gravewright.AppImage'
    runtime_notices(staging / 'LICENSES/launcher-runtime')
    # Run the packaged GUI against its actual surrounding source tree.
    marker = runtime / 'ui-smoke.txt'
    marker.unlink(missing_ok=True)
    subprocess.run([str(executable), '--smoke-test', '--smoke-output', str(marker)], check=True, timeout=30)
    if not marker.exists():
        raise RuntimeError('Packaged launcher did not initialize its GUI')
    # Smoke creates only disposable launcher state; exclude it from delivery.
    shutil.rmtree(staging / 'data/launcher')
    shutil.rmtree(staging / 'data/runner', ignore_errors=True)
    target = output / f'Gravewright-{version}-{system}.zip'
    if sys.platform == 'darwin':
        # ditto preserves .app symlinks, executable permissions and metadata.
        subprocess.run(['ditto', '-c', '-k', str(staging), str(target)], check=True)
    else:
        with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(staging.rglob('*')):
                if path.is_file():
                    archive.write(path, path.relative_to(staging))
    check_package(target, executable.relative_to(staging).as_posix())
    checksum(target)
    print(f'Package ready: {target}')


if __name__ == '__main__':
    main()
