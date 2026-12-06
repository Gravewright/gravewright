# Gravewright Launcher

[Documentation](../README.md) · [Português](../pt-BR/launcher.md)

Choose the **Windows**, **macOS** (Apple Silicon or Intel), **Linux** or
**Source code** download on the [website](https://gravewright.com/).
The complete platform ZIP includes both the launcher and the application.
Verify the matching `.sha256` file from the
[0.4.0 release](https://github.com/Gravewright/gravewright/releases/tag/v0.4.0).
The source ZIP contains terminal installers but no frozen graphical binary.

Extract the complete package into a writable folder. Open `Gravewright.exe`
on Windows, `Gravewright.AppImage` on Linux, or `Gravewright.app` on macOS.
Keep it beside `manage.py`, `pyproject.toml` and the other project files.
The launcher includes its own Python and Tk; Python and Node do not need to
be installed beforehand. The first preparation needs internet for missing
dependencies. Linux AppImage targets x86_64/glibc 2.35+ and needs FUSE; the shell
installer remains available for other supported Linux configurations. macOS
packages are separate for Intel and Apple Silicon; use macOS 13.5 or newer.
Windows packages target x64. These packages are not signed or notarized yet.

Click **Prepare and start**. The window shows the native installer's seven
stages and diagnostic output, then opens the VTT when its Runner confirms
readiness. Create the first owner account in the browser. Subsequent launches
use the prepared environment. **Stop VTT** performs the Runner's orderly
shutdown. Closing the window asks whether to stop the running server; closing
the browser alone leaves the server running. Preparation must finish before
the window closes.

Initial preparation also configures the official signed Marketplace, preserving any custom catalog.

**Settings** controls the launcher's language (English, Portuguese or Spanish),
the port used for its launches and automatic browser opening. The initial port
respects an existing `.env`; saving launcher preferences does not rewrite it.
The VTT's own language, table name and installation settings remain inside the
VTT. Network access follows the VTT's network settings. Launcher preferences
and logs stay in `data/launcher/`; tools/caches remain in `data/runner/`.
One graphical window can own an installation at a time. Separate extracted
installations retain independent state. No global active-release pointer is used.

**Verify installation** runs the existing Runner checks, including migrations
and collected assets when needed. **Repair installation** repeats native
dependency preparation, reuses verified downloads and regenerates the Runner.
Neither action erases campaigns. They are not read-only checks. **Open logs**
opens the folder containing `launcher.log`; application logs remain under
`data/logs/`. Retain backups before upgrades or repairs involving new migrations.
After moving the folder, the launcher prepares its new location before starting.

With the VTT running, **Updates** opens its existing update screen in the browser, using the normal owner sign-in. The
graphical launcher does not introduce another update feed or bypass backup and
recovery. Native binaries (`Gravewright.exe`, `Gravewright.AppImage`,
`Gravewright.app/`, `launcher/`) are preserved during source updates; replacing
the graphical launcher itself requires the platform package with the application
closed. The `*-django.zip` source release remains the managed updater artifact.

The terminal installers and generated Runners remain available for automation
and recovery: [Windows](windows-runner.md), [Linux](linux-runner.md),
[macOS](macos-runner.md). Installer `--check` never pauses for a key on any OS.
Relative paths resolve from the installation, even when launched elsewhere.

## Build and validation

The [Graphical launcher workflow](../../.github/workflows/launcher.yml) builds
Windows x64, Linux x64 and both macOS architectures. It runs on relevant source
changes, release tags and manual dispatch. It creates platform ZIPs, SHA-256
files and a standalone AppImage in Actions artifacts; it does not publish a
GitHub Release. Package versions come from the existing project manifests.
The standalone AppImage must be placed beside the extracted VTT source.

`python scripts/build_launcher.py` builds only for the current OS, from public
Git-tracked files selected by `scripts/build_release.py`. Build dependencies,
downloads and temporary files stay in `data/launcher-build/`; outputs go to
`dist/launcher/`. `--freeze-only` builds the executable without a source package.
The build uses PyInstaller's directory mode, avoiding one-file extraction of
Python into a global temp directory. AppImage mounts its read-only image using
the platform runtime; writable application state remains beside the AppImage.
AppImage tooling/runtime downloads are SHA-256 pinned; an upstream replacement
fails the build until its pin is reviewed.

CI opens the actual frozen GUI before uploading, and runs
`python tests/launcher/native.py` against a disposable installation: real native
bootstrap, HTTP readiness, orderly stop, offline restart and verification.
`python -m unittest discover -s tests/launcher -v` checks private session control,
paths, preference validation, independent installations and updater exclusions.
Existing native Runner and update workflows continue to cover their own full
contracts; passing mocked/source checks does not replace those jobs.
