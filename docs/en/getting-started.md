# Getting started

[Documentation](../README.md) · [Português](../pt-BR/getting-started.md)

For local play, download the complete **0.5.2 platform ZIP** from the
[release page](https://github.com/Gravewright/gravewright/releases/tag/v0.5.2)
and verify its matching `.sha256` file. Extract it into a writable folder,
keep the project files together, then open the [graphical launcher](launcher.md):

| Platform | Package | Open |
| --- | --- | --- |
| Windows x64 | `Gravewright-0.5.2-windows-x64.zip` | `Gravewright.exe` |
| Linux x86_64 | `Gravewright-0.5.2-linux-x86_64.zip` | `Gravewright.AppImage` |
| macOS Apple Silicon | `Gravewright-0.5.2-macos-arm64.zip` | `Gravewright.app` |
| macOS Intel | `Gravewright-0.5.2-macos-x86_64.zip` | `Gravewright.app` |

Click **Prepare and start**. Missing tools and dependencies are downloaded,
then the VTT opens at `http://127.0.0.1:3000` by default. Future launches reuse
the prepared environment. Use **Stop VTT** to stop the server; closing the
browser alone leaves it running. Python and Node need not be installed beforehand.

The Linux package requires x86_64, glibc 2.35+ and FUSE. Its AppImage and
application files are distributed together in the complete platform ZIP; keep
the extracted folder together. macOS requires 13.5 or newer; Intel preparation also requires
Apple's Command Line Tools. Native packages are unsigned and macOS packages
are not notarized. See [Linux](linux-runner.md), [macOS](macos-runner.md) or
[Windows](windows-runner.md) for platform requirements and graphical workflows.

**Upgrading from 0.4.0 or earlier requires the complete platform package**,
because the old updater depends on the removed installers.

For an existing installation, follow [upgrading](upgrading.md) before replacing
files. The [0.5.2 release notes](../releases/0.5.2.md) list what
changes; the [0.5.1 notes](../releases/0.5.1.md) cover merchants
and chests; the [0.5.0 notes](../releases/0.5.0.md) cover hexagonal maps, exploration and
travel; the [0.4.6 notes](../releases/0.4.6.md) cover what players receive,
the death marker and languages in packages; the [0.4.5 notes](../releases/0.4.5.md) cover table-wide system
variants, Show Players and per-player tool permissions; the [0.4.4 notes](../releases/0.4.4.md)
cover the wall training fix; the [0.4.3 notes](../releases/0.4.3.md) cover wall detection, explored terrain and token movement.

## First access

Open `http://127.0.0.1:3000`. Before an owner exists, `/setup` creates the VTT owner and signs in. Choose a name, email and a password of at least 12 characters. `/register` creates participant accounts after setup; `/login` signs in existing users.

The owner can create campaigns through `/inside`, invite players and enter the table. A GM can also choose **Open** on a campaign card and then **Manage campaign** to prepare sessions, journals, quests, clocks and clues without joining the table. Campaign membership determines GM/player permissions. See the [user guide](user-guide.md) and [campaign management](campaign-management.md).

## Files and settings

The owner changes installation options in **Settings**, saved in
`data/configuration.json` beside the default database. These changes apply
without restarting. Account language and identity are in **Profile**. `.env`
retains the private secret and existing integration settings. The launcher
prepares it automatically. See the complete [configuration reference](configuration.md).

The launcher prepares its private runtime and preserves existing database and
media paths. All defaults stay in the extracted folder: `data/` for campaigns,
state and logs, and `data/runner/` for tools and caches. Use launcher Settings
for the port and VTT Settings for installation options. Back up database, media,
configuration and extensions together.

| Path | Purpose |
| --- | --- |
| `.env` | Port, private secret and optional integrations |
| `data/configuration.json` | Installation settings; follows the database directory when its path changes |
| `data/launcher/` | Graphical launcher preferences and logs |
| `data/gravewright.sqlite3` | Default application database |
| `data/media/` | Default private uploads and installed module packages |
| `data/compendiums/` | Local content collections |
| `data/staticfiles/` | Collected assets |
| `data/runner/` | Managed tools, environments, caches and temporary files |
| `data/updates/` | Managed update transactions, releases and retained recovery copies |
| `data/test-gravewright.sqlite3` | Django test database |
| `test-results/` | Browser test logs, reports and screenshots |

If you override database/media paths, create their parent directories and ensure the service account can write to them. Normal local development uses a single ASGI process and an in-memory Channels layer. Public hosting and multiple workers require additional setup; see [deployment](deployment.md).

## Common problems

| Symptom | Check |
| --- | --- |
| Missing table / `no such table` | Use Verify installation and inspect the reported database path |
| Existing campaigns appear missing | Confirm the database path; root `db.sqlite3` is not the configured default |
| Startup rejects a setting | Read the named variable; booleans and limits are validated |
| Startup requests a secret or Redis | Standard server settings with `DJANGO_DEBUG=false` require a persistent secret and Redis URL; the native application prepares its local runtime automatically |
| Prepared tool is missing | Use Repair installation in the native launcher |
| Native application will not open | Check its file permissions and platform requirements in the corresponding guide |
| Login or WebSocket fails behind a proxy | Preserve the browser-facing host and port; forward the scheme from a trusted proxy and check **Settings → Network**. See [deployment](deployment.md) |
| Old `.env` network flags have no effect | Use **Settings → Network**; accepted addresses and HTTPS cookie handling no longer use `GRAVEWRIGHT_PUBLIC_ORIGIN` or `DJANGO_SECURE_COOKIES` |
| Port 3000 is occupied | Change the port in launcher **Settings** |
| Changes are not visible across processes | Configure all processes with the same Redis channel layer |
| Blank board or render failures | Check browser console, WebGL availability and asset/network errors |

For contributor checks and browser setup, continue to [testing](testing.md).
