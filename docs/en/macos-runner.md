# Installing and running on macOS

[Documentation](../README.md) · [Português](../pt-BR/macos-runner.md) · [Launcher](launcher.md)

Use the native **`Gravewright.app`** application to install, configure, start, stop,
verify and repair Gravewright. No terminal is required.

## Requirements and package

- macOS 13.5 or newer, with the package matching Intel or Apple Silicon.
- A writable local folder and a modern WebGL browser.
- Internet during first preparation for missing tools and dependencies.
  Prepared installations reuse verified downloads; new dependencies still need
  a connection.

Download the **macOS Intel / Apple Silicon** package (`Gravewright-0.5.0-macos-arm64.zip` / `Gravewright-0.5.0-macos-x86_64.zip`) and its SHA-256 checksum from the
[0.5.0 release](https://github.com/Gravewright/gravewright/releases/tag/v0.5.0).
Extract the complete folder with your file manager. Keep the application beside
`manage.py`, `pyproject.toml` and the other included files. Python and Node are
prepared automatically inside the installation.

## Prepare and play

1. Open **`Gravewright.app`** from your file manager.
2. Use the launcher's **Settings** to choose its language, port and automatic
   browser opening. A new VTT opens in that language: English is built in, and
   Portuguese or Spanish installs the official Translator. Without a connection
   the VTT opens in English and Translator is installed on a later start. Table
   configuration and VTT language are managed in their own Settings after first
   access.
3. Click **Prepare and start**. The window shows progress and diagnostics.
   Wait until preparation finishes; the browser opens when the server is ready.
4. Create the first owner account in the browser. The default address is
   **http://127.0.0.1:3000**.
5. For later sessions, open the same application and use **Start VTT**.
   Use **Stop VTT** to shut down; closing only the browser leaves the server running.

The application allows one window per installation. Two extracted folders keep
independent configuration, campaigns, tools and state.

## Settings, verification and repair

The launcher's **Settings** controls its interface and port; VTT Settings controls
name, language, network and installation preferences. Preparation preserves
existing secrets and settings and configures the official Marketplace when no
custom catalog exists.

**Verify installation** checks the prepared environment and may apply migrations
and collect assets. **Repair installation** repeats preparation and reuses
verified downloads. These actions preserve campaigns but write files; back up
important data before upgrading or repairing an installation. **Open logs**
shows diagnostics without requiring commands.

## Data and updates

Data stays in the extracted folder: `.env` stores the private secret;
`data/gravewright.sqlite3` is the default database; `data/media/` stores uploads
and modules; `data/configuration.json` stores settings; `data/launcher/` and
`data/logs/` hold logs and preferences. Tools and caches remain in `data/runner/`.
Keep `data/updates/` and `data/.runner-launchers/` during recovery. Existing custom
storage paths are preserved.

**The first upgrade from 0.4.0 or earlier to 0.4.1 requires the complete platform
package**, with a coordinated backup and preservation of `.env`, `data/` and
extensions. The old updater depends on the removed installers. Follow the
[transition procedure](upgrading.md). After that transition,
use **Updates** in the launcher or **Administration → Updates** in the VTT.
Keep the launcher open until the update finishes. To replace the native
application, stop the VTT, close the launcher and use the complete platform
package, preserving `.env`, `data/` and local extensions. Then open the new
application and use **Prepare and start**. When moving an installation, keep
the complete folder and prepare the new location through the launcher.
See [upgrading and recovery](upgrading.md).

## Troubleshooting

| Situation | Action in the interface |
| --- | --- |
| Download or checksum fails | Check connectivity, open logs and retry repair; retain integrity checks |
| Port is occupied | Stop the other installation or change the port in launcher Settings |
| Tool is missing or folder moved | Open the application in the correct folder and choose Repair installation |
| Another window owns the installation | Close the other window normally before retrying |
| Permission or disk-space failure | Choose a writable folder or free space; do not move data files separately |
| Server does not start | Open logs and redact private information before sharing diagnostics |

macOS packages are unsigned and not notarized. Use Apple's per-application
approval flow for a trusted download. Intel preparation also needs Apple's
Command Line Tools. If they are missing, preparation requests Apple's graphical
installer automatically and reports that setup is needed. Complete the Apple
installer, then choose **Repair installation** in Gravewright. If the Apple
installer cannot open, the diagnostic identifies that failure; install the
prerequisite through Apple's supported interface before retrying. Intel
dependency compilation can take longer on the first run;
follow the launcher's progress and retain the private cache for reuse.

Review [network and hosting](deployment.md) before inviting players over a
network or the internet. The launcher does not automatically configure tunnels
or HTTPS.
