# Gravewright Launcher

[Documentation](../README.md) · [Português](../pt-BR/launcher.md)

The native application is the interface for installing, configuring, starting,
stopping, verifying, repairing and updating Gravewright. Choose **Windows**,
**Linux** or **macOS** (Apple Silicon or Intel) on the [website](https://gravewright.com/).
Download the complete platform ZIP and its checksum from the
[0.4.1 release](https://github.com/Gravewright/gravewright/releases/tag/v0.4.1).
The `*-django.zip` archive is an internal updater payload, not an installation
option for playing.

Extract the complete folder into a writable location. Open `Gravewright.exe`
on Windows, `Gravewright.AppImage` on Linux or `Gravewright.app` on macOS.
Keep the application beside `manage.py`, `pyproject.toml` and the other files.
No terminal or preinstalled Python or Node is needed. Preparation uses private
Python services without invoking shell/batch installers or generating Runner launchers.

Linux requires x86_64, glibc 2.35+ and FUSE. macOS packages are separate for Intel
and Apple Silicon and require macOS 13.5+; Intel also needs Apple's Command Line
Tools. Windows uses x64. Packages remain unsigned, and macOS packages are not
notarized. See the [Windows](windows-runner.md), [Linux](linux-runner.md) and
[macOS](macos-runner.md) guides for requirements and diagnostics.

## Prepare, start and configure

Click **Prepare and start**. The window shows progress and diagnostics until
the server is ready, then opens the browser. Missing tools and dependencies
need internet; later launches reuse the prepared environment. Create the first
owner account in the browser. Use **Start VTT** for subsequent sessions and
**Stop VTT** for orderly shutdown. Closing only the browser does not stop the
server; closing the launcher asks you to confirm shutdown in the window. Wait
for preparation to finish before closing.

**Settings** controls the launcher's language, port and automatic browser
opening. VTT language, table name, network and other preferences belong to the
VTT's own Settings. The initial port respects an existing `.env`; saving launcher
preferences does not rewrite it. Preparation preserves secrets and settings
and configures the official Marketplace when no custom catalog exists.

One window controls each installation. All preferences, tools and data stay in
the extracted folder: `data/launcher/` for the launcher, `data/runner/` for tools
and caches, and `data/logs/` for application logs. Two installations remain
independent, without a global active-release pointer.

## Verify, repair and update

**Verify installation** checks the environment and may apply migrations and
collect assets. **Repair installation** repeats preparation and reuses verified
downloads. Both preserve campaigns but write files. Back up important data
before upgrading or repairing. **Open logs** opens diagnostics in the interface.
After moving the folder, prepare the new location through the launcher.

**The first upgrade from 0.4.0 or earlier to 0.4.1 requires the complete platform
package.** The old updater depends on the removed public installers. Stop the
VTT, close the launcher, back up and replace application files while preserving
`.env`, `data/` and extensions, then open the new native application.
See [upgrading and recovery](upgrading.md).

On installations using the new runtime, **Updates** opens Administration in the
browser with owner authentication. Downloads, validation, migrations, restart
and recovery remain managed by the private supervisor. Keep the launcher open
throughout the operation. Code updates preserve the graphical binary; replacing
it requires the complete platform package with the application and launcher
closed. Normal use requires no scripts or commands.

The launcher checks for a new version when it opens, when the VTT starts and when
**Updates** is pressed, with the VTT running or stopped. It shows beside the button
how many modules stop, may stop and change; **View changes** opens the list. On an
installation that was never prepared, **Updates** prepares it first. The analysis
is the one Administration shows: the launcher runs `manage.py check_updates`, which
writes it to `data/launcher/update.json`.

This part of the launcher belongs to the native binary. A code update preserves the
installed binary, so an earlier launcher shows it only after the complete platform
package replaces it.

## Build and validation

The [Graphical launcher workflow](../../.github/workflows/launcher.yml) builds
Windows x64, Linux x64 and both macOS architectures. It runs on relevant source
changes, release tags and manual dispatch. Its distributable artifacts are
complete platform ZIPs and their SHA-256 files; it does not publish a GitHub
Release. Package versions come from the existing project manifests. The Linux
AppImage is a private build intermediate in `data/launcher-build/`, copied into
the complete platform ZIP rather than offered as a separate download.

`python scripts/build_launcher.py` builds only for the current OS, from public
Git-tracked files selected by `scripts/build_release.py`. Build dependencies,
downloads and temporary files stay in `data/launcher-build/`; outputs go to
`dist/launcher/`. `--freeze-only` is an internal build option that prepares the
executable without creating a distributable platform ZIP.
The build uses PyInstaller's directory mode, avoiding one-file extraction of
Python into a global temp directory. AppImage mounts its read-only image using
the platform runtime; writable application state remains beside the AppImage.
AppImage tooling/runtime downloads are SHA-256 pinned; an upstream replacement
fails the build until its pin is reviewed.

CI opens the actual frozen GUI before uploading, and runs
`python tests/launcher/native.py` against a disposable installation: real native
bootstrap, HTTP readiness, orderly stop, offline restart, repair and verification.
It also checks preparation with dependencies isolated in an installed module's runtime.
`python -m unittest discover -s tests/launcher -v` checks private session control,
paths, preference validation, independent installations and updater exclusions.
Native runtime and update workflows cover their own contracts; mocked or
source-only checks do not replace native execution.
