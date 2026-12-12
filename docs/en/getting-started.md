# Getting started

[Documentation](../README.md) · [Português](../pt-BR/getting-started.md)

For local play, download the complete **0.4.1 platform ZIP** from the
[release page](https://github.com/Gravewright/gravewright/releases/tag/v0.4.1)
and verify its matching `.sha256` file. Extract it into a writable folder,
keep the project files together, then open the [graphical launcher](launcher.md):

| Platform | Package | Open |
| --- | --- | --- |
| Windows x64 | `Gravewright-0.4.1-windows-x64.zip` | `Gravewright.exe` |
| Linux x86_64 | `Gravewright-0.4.1-linux-x86_64.zip` | `Gravewright.AppImage` |
| macOS Apple Silicon | `Gravewright-0.4.1-macos-arm64.zip` | `Gravewright.app` |
| macOS Intel | `Gravewright-0.4.1-macos-x86_64.zip` | `Gravewright.app` |
| Source code / manual installation | `Gravewright-0.4.1-django.zip` | Platform installer or the terminal workflow below |

Click **Prepare and start**. Missing tools and dependencies are downloaded,
then the VTT opens at `http://127.0.0.1:3000` by default. Future launches reuse
the prepared environment. Use **Stop VTT** to stop the server; closing the
browser alone leaves it running. Python and Node need not be installed beforehand.

The Linux AppImage requires x86_64, glibc 2.35+ and FUSE. The standalone
AppImage also needs the extracted source beside it; the platform ZIP already
contains both. The shell installer supports additional Linux configurations,
including ARM64. macOS requires 13.5 or newer; Intel preparation also requires
Apple's Command Line Tools. Native packages are unsigned and macOS packages
are not notarized. See [Linux](linux-runner.md), [macOS](macos-runner.md) or
[Windows](windows-runner.md) for platform requirements and terminal alternatives.

For an existing installation, follow [upgrading](upgrading.md) before replacing
files. The [0.4.1 release notes](../releases/0.4.1.md) cover Room drawing, object spray, procedural maps,
credited artwork, the asset library and image-metadata migration.

## Manual source installation

Use Python 3.14 or newer as required by [pyproject.toml](../../pyproject.toml). The project uses Python 3.14 syntax; selecting an older interpreter is not supported. Install uv using its [official installation instructions](https://docs.astral.sh/uv/getting-started/installation/). Run the following commands from the directory containing `manage.py`, after setting [installation-local tool storage](upgrading.md#local-tool-storage) in that shell. The native installers configure this storage automatically.

```bash
uv sync --locked
cp -n .env.example .env
uv run --locked python manage.py migrate
uv run --locked python main.py
```

`uv sync` includes the development dependency group. The lock file supplies the reproducible package versions. This terminal workflow serves the existing JavaScript and CSS assets. To rebuild them, use the npm project under `gravewright/maps/frontend` as described in [frontend](frontend.md); the platform installers perform that preparation automatically. In Windows CMD, replace the copy command with `if not exist .env copy .env.example .env`.

## First access

Open `http://127.0.0.1:3000`. Before an owner exists, `/setup` creates the VTT owner and signs in. Choose a name, email and a password of at least 12 characters. `/register` creates participant accounts after setup; `/login` signs in existing users.

The owner can create campaigns through `/inside`, invite players and enter the table. A GM can also choose **Manage campaign** on a campaign card to prepare sessions, journals, quests, clocks and clues without joining the table. Campaign membership determines GM/player permissions. See the [user guide](user-guide.md) and [campaign management](campaign-management.md).

If you need Django's separate `/admin/` interface:

```bash
uv run --locked python manage.py createsuperuser
```

This creates an administrative account, not a VTT owner. Do not use it as a replacement for `/setup`.

## Files and settings

The owner changes installation options in **Settings**, saved in
`data/configuration.json` beside the default database. These changes apply
without restarting. Account language and identity are in **Profile**. `.env`
holds the port, private secret and optional integrations; restart after editing
it. Exported process variables take precedence; `${NAME}` in `.env` remains
literal. See the complete [configuration reference](configuration.md).

The generated Runner uses the project `.env` and its database/media paths, while enforcing its local network profile. All default storage stays in the extracted project folder on Windows, Linux and macOS: `data/` for runtime state, logs and collected assets, and `data/runner/` for managed tools, environments and caches. It does not share state through the operating-system user profile. Runner `--data-dir` changes state/logs/collected assets; change `.env` to relocate the database or uploads. Back up the configured database, `configuration.json`, media, `.env` and local extensions together before upgrades.

| Path | Purpose |
| --- | --- |
| `.env` | Port, private secret and optional integrations |
| `data/configuration.json` | Installation settings; follows the database directory when its path changes |
| `data/launcher/` | Graphical launcher preferences and logs |
| `data/gravewright.sqlite3` | Default application database |
| `data/media/` | Default private uploads and installed module packages |
| `data/compendiums/` | Runner's disk content collections; standard source settings use `data/vtt/compendiums/` |
| `data/staticfiles/` | Runner's collected assets; standard source deployment uses root `staticfiles/` |
| `data/runner/` | Managed tools, environments, caches and temporary files |
| `data/updates/` | Managed update transactions, releases and retained recovery copies |
| `data/test-gravewright.sqlite3` | Django test database |
| `test-results/` | Browser test logs, reports and screenshots |

If you override database/media paths, create their parent directories and ensure the service account can write to them. Normal local development uses a single ASGI process and an in-memory Channels layer. Public hosting and multiple workers require additional setup; see [deployment](deployment.md).

## Common problems

| Symptom | Check |
| --- | --- |
| Missing table / `no such table` | Run migrations against the intended `GRAVEWRIGHT_DATABASE` |
| Existing campaigns appear missing | Confirm the database path; root `db.sqlite3` is not the configured default |
| Startup rejects a setting | Read the named variable; booleans and limits are validated |
| Startup requests a secret or Redis | Standard server settings with `DJANGO_DEBUG=false` require a persistent secret and Redis URL; generated Runners have a separate local profile |
| Installer or Runner reports missing prepared tools | Rerun the platform installer from the complete project folder; the generated Runner does not install tools |
| Linux/macOS script will not open | Run its quoted filename with `bash` in a terminal; see the platform guide for executable permissions and macOS download restrictions |
| Login or WebSocket fails behind a proxy | Preserve the browser-facing host and port; forward the scheme from a trusted proxy and check **Settings → Network**. See [deployment](deployment.md) |
| Old `.env` network flags have no effect | Use **Settings → Network**; accepted addresses and HTTPS cookie handling no longer use `GRAVEWRIGHT_PUBLIC_ORIGIN` or `DJANGO_SECURE_COOKIES` |
| Port 3000 is occupied | Change the port in launcher **Settings**; for terminal execution, set `GRAVEWRIGHT_PORT` |
| Changes are not visible across processes | Configure all processes with the same Redis channel layer |
| Blank board or render failures | Check browser console, WebGL availability and asset/network errors |

For contributor checks and browser setup, continue to [testing](testing.md).
