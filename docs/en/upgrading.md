# Upgrading and recovery

[Documentation](../README.md) · [Português](../pt-BR/upgrading.md)

This guide covers the **Gravewright 0.4.1 — Alpha** release. Its source
artifact is `Gravewright-0.4.1-django.zip`, with the matching
`Gravewright-0.4.1-django.zip.sha256`. See the [release notes](../releases/0.4.1.md)
for features and [deployment](deployment.md) for public-server configuration.

## Before upgrading

1. Record the running version and configured paths. Stop all table and campaign
   manager writes, then stop the Runner and every ASGI/maintenance process using
   the installation. A browser closed by itself does not stop the server.
2. Back up `.env`, the configured database, its adjacent `configuration.json`
   and private media together. Include
   external module/content directories, local `extensions/`, trust keys and
   Runner/update recovery state. By default, `.env` and `extensions/` are at the
   installation root; the database, media and runtime/recovery state are under
   `data/`. Protect this backup: it contains accounts, GM secrets, private sheets
   and retained deleted attachments.
3. Retain the matching application source and lock files with the backup. Test
   recovery in a separate directory with separate database/media settings before
   using an important campaign as the first upgrade check.
4. Use the complete release archive and its matching SHA-256 value. Never reuse
   the checksum of a different ZIP or replace only an installer entrypoint.

Do not redirect defaults to a shared OS profile to repair an installation. A
non-writable installation must report the failing path. Explicit operator
storage overrides remain supported, and must be backed up as well.

## Upgrade paths

After completing the stopped-instance backup, restart the **current** Runner
for a compatible managed installation, then use
**Administration → Updates → Install update**. Keep **Keep a .old copy for rollback**
enabled when recovery is wanted. Leave that Runner open while the supervisor
downloads, verifies, prepares dependencies, snapshots data, migrates, replaces
files and restarts. Reconnecting browsers reload after the target version is
confirmed. Do not run a second server against that database during this process.

The graphical launcher's **Updates** button opens that same screen. Keep the
launcher window open while the managed update runs. Source updates preserve
`Gravewright.exe`, `Gravewright.AppImage`, `Gravewright.app/` and `launcher/`;
they do not replace the graphical launcher. To update its binary, stop the VTT
and close the launcher, then install the complete platform ZIP while preserving
your configuration and data. See [launcher](launcher.md).

For a manual upgrade, stop the installation, preserve the configuration and
data listed above, replace application files with the complete release, then run
the platform installer and use its regenerated Runner:

| Platform | Prepare the upgrade | Start |
| --- | --- | --- |
| Windows | `Install Windows.bat` | `Gravewright Runner.bat` |
| Linux | `bash "./Install Linux.sh"` | `bash "./Gravewright Runner.sh"` |
| macOS | `bash "./Install macOS.command"` | `bash "./Gravewright Runner.command"` |

The installers preserve project `.env` and prepare locked Python/frontend
dependencies. They apply migrations before startup. Rerun installation after
moving the source because launchers and environments refer to its location.
Do not copy a generated Runner from another machine or installation.

Source deployments started directly with Daphne require an operator-managed
upgrade. Configure local tool storage below, prepare the frontend as described
in [frontend](frontend.md), and run from the installation root with the intended
configuration:

```bash
uv sync --locked --no-dev
uv run --locked --no-dev python manage.py migrate --plan
uv run --locked --no-dev python manage.py migrate --noinput
uv run --locked --no-dev python manage.py collectstatic --noinput
uv run --locked --no-dev python manage.py check
```

Retain `--extra vips` on dependency synchronization if that installation uses
the optional libvips tiler. After these commands, restart the service using its
existing deployment profile. `check --deploy` and public HTTPS/WSS verification
also apply to public deployments.

### Numbering and same-version packages

The release identifier is **0.4.1**, following **0.4.0**. The updater compares
version numbers; compatible earlier installations discover this release through
the configured repository. The project remains in Alpha and the browser SDK
remains `1.0.0`; optional APIs still need capability checks. Historical release
notes retain their original identifiers.

An installation reporting the earlier incorrectly numbered **3.0.1** considers
0.4.1 a lower version and will not receive it through automatic discovery.
Back up its matching source, database and media, then use the manual installation
procedure with the complete 0.4.1 archive and matching checksum. This corrects
the release numbering; do not try to downgrade the database by swapping older
code over it. If recovery is needed, restore matching source, database and media
together.

A host already reporting **0.4.1** will not receive a reissued 0.4.1 through
version discovery. Use the manual upgrade procedure with the replacement ZIP
and its own checksum. Do not downgrade a database by swapping older source over
it; recovery requires matching source, database and media.

## Database and settings migration in 0.4.1

Compared with 0.4.0, this release adds:

| Migration | Stored capability |
| --- | --- |
| [maps/0016_mapasset_builder_metadata.py](../../gravewright/maps/migrations/0016_mapasset_builder_metadata.py) | `MapAsset.builder_metadata` JSON field for imported module image roles, collections, families and credits |

Existing images receive empty metadata; the migration installs no packs and
changes no saved placements. Imported module images remain in the campaign
with their credits when the module is disabled or removed. The included library
is optional and only adds images when a GM installs a pack.

### Earlier 0.4.0 migrations

When upgrading from a release older than 0.4.0, also retain these migrations,
introduced after 0.3.10:

| Migration | Stored capability |
| --- | --- |
| [assistant/0001_initial.py](../../gravewright/assistant/migrations/0001_initial.py) | Campaign-scoped assistant grants |
| [assistant/0002_assistant_session.py](../../gravewright/assistant/migrations/0002_assistant_session.py) | Assistant sessions and messages |
| [assistant/0003_assistant_changes.py](../../gravewright/assistant/migrations/0003_assistant_changes.py) | Recorded map changes and undo state |
| [assistant/0004_image_uploads.py](../../gravewright/assistant/migrations/0004_image_uploads.py) | Assistant image uploads |
| [assistant/0005_comfy_image_jobs.py](../../gravewright/assistant/migrations/0005_comfy_image_jobs.py) | Optional ComfyUI generation jobs |
| [modules/0003_language_in_tables.py](../../gravewright/modules/migrations/0003_language_in_tables.py) | Previously global language packages activated in existing tables, preserving explicit selections |

Run the normal migration command; Django orders dependencies and includes all
earlier pending migrations. No ComfyUI installation or AI subscription is
required to migrate or use the VTT. Enable integrations separately as described
in [MCP and ComfyUI](mcp.md).

On Runner startup, recognized legacy `.env` settings move into
`configuration.json` beside the database. Existing saved settings take priority;
custom paths and unrecognized operator values are preserved. A private
`data/.env.before-settings-*` copy retains the old file. Review **Settings →
Network** after upgrading: the server listens on all interfaces, and the
accepted-address list belongs to Settings. See [configuration](configuration.md).

Keep the pre-upgrade source, database, settings and media together. Do not assume
older application code can safely open a migrated database.

## Campaign archives and instance backups

| Recovery material | What it preserves |
| --- | --- |
| Complete campaign export or clone | Selected campaign content, clocks/clues, mind maps, preparation, timeline, portable dashboard metadata and journal history/trash; typed references are remapped |
| Campaign snapshot | Campaign recovery data, including the new preparation/history content; dashboard restoration applies to current GM memberships |
| Coordinated full instance backup | Database, private files, accounts, permissions, host/module state and pending automation, together with configuration and matching application source |

The `preparation` selection controls session plans, timeline events and dashboard
metadata. The `journals` selection controls journal history/trash. Portable
imports do not recreate source users or campaign memberships; individual access
grants are sanitized. A full snapshot can preserve permissions, while it cannot
turn an absent user into a current member. Portable import assigns suitable
dashboard metadata to the importing GM; merge preserves an existing dashboard.

Trashed documents can retain physical attachments. Complete campaign exports,
clones and snapshots include these files; an export that excludes files is
rejected when they are needed to preserve the trash. Do not manually delete
retained files from media storage. Restoration validates file availability,
resource ownership, revisions and quest prerequisites before committing.

Archives from older versions remain importable. If they lack preparation
metadata, restoring them preserves existing preparation/history instead of
deleting data that the archive never contained. Campaign packages still omit
pending Blueprint continuations and command receipts; a full database backup
includes them. See [campaign management](campaign-management.md) for detailed
selection rules.

## Verification and recovery

After startup, check that Administration reports **0.4.1**. Sign in as a GM and
a player using a synthetic or copied campaign. Verify the campaign manager and
table, a mapped PDF, map upload/Universal VTT import, a clock, and a clue whose
content remains hidden until completion. Check private journal visibility,
session save/reopen, history/trash restoration and a representative backup round
trip. Verify a [mind map](mindmaps.md) with a selected player editor: unreadable
links stay unavailable, ordinary graph edits preserve those links, and a copied
graph targets copied campaign resources. Use the [testing guide](testing.md) for
isolated automated scenarios. Also check individual scene assignments, the saved
blank-map grid, cursor preferences, token bar audiences and a reusable Builder
object. Rehearse a Smart Object shader action before applying it to a live scene.
Generate and undo a procedural map, reopen a saved Builder project and check
its door artwork. Draw and undo a room, test object spray and check the credits
on an imported module image. If assistant integrations are enabled, test a small map edit
and undo; verify ComfyUI job import separately when configured. Check that the
launcher stops and restarts the same installation with its saved preferences.

If managed installation fails, retain updater transactions, backups and logs;
the supervisor attempts recovery and handles interrupted transactions on the
next launch. Preserve `.env`, `data/`, tool environments and immutable launcher
copies together. Avoid deleting recovery directories to suppress a failure.

A retained `.old` folder contains the previous source and matching data under
`.gravewright-rollback`. Its name comes from the installation directory, with a
unique suffix for collisions. Runner defaults place it under
`data/updates/retained/`; normal `main.py` places it under
`data/updates/<installation-hash>/retained/`. With every server stopped, invoke
[rollback_update.py](../../scripts/rollback_update.py) using the installation's
Python and the actual retained path, as shown in [deployment](deployment.md).
This returns data to the backup time and discards subsequent changes.

When inspecting a restored full database, use
`GRAVEWRIGHT_AUTOMATION_WORKER_ENABLED=false` before startup if overdue Blueprint
waits must remain paused during inspection. Re-enable only when the recovery
copy is intended to execute its automation. A campaign-only archive does not
restore that pending queue.

## Local tool storage

Native installers, generated Runners and `main.py` configure tool caches and
temporary storage inside `data/runner/` automatically. Manual uv/npm commands
need the same environment before they run. From the writable installation root,
use a fresh shell and keep these variables scoped to that shell.

On Linux/macOS Bash:

```bash
export GRAVEWRIGHT_RUNNER_ROOT="$PWD/data/runner"
mkdir -p "$GRAVEWRIGHT_RUNNER_ROOT/tmp"
export UV_CACHE_DIR="$GRAVEWRIGHT_RUNNER_ROOT/cache"
export UV_PYTHON_INSTALL_DIR="$GRAVEWRIGHT_RUNNER_ROOT/python"
export UV_PYTHON_BIN_DIR="$GRAVEWRIGHT_RUNNER_ROOT/python-bin"
export UV_PYTHON_INSTALL_BIN=0 UV_PYTHON_INSTALL_REGISTRY=0 UV_PYTHON_NO_REGISTRY=1
export npm_config_cache="$GRAVEWRIGHT_RUNNER_ROOT/npm-cache"
export CARGO_HOME="$GRAVEWRIGHT_RUNNER_ROOT/cargo"
export RUSTUP_HOME="$GRAVEWRIGHT_RUNNER_ROOT/rustup"
export XDG_CACHE_HOME="$GRAVEWRIGHT_RUNNER_ROOT/xdg-cache"
export XDG_DATA_HOME="$GRAVEWRIGHT_RUNNER_ROOT/xdg-data"
export XDG_CONFIG_HOME="$GRAVEWRIGHT_RUNNER_ROOT/xdg-config"
export TEMP="$GRAVEWRIGHT_RUNNER_ROOT/tmp" TMP="$GRAVEWRIGHT_RUNNER_ROOT/tmp" TMPDIR="$GRAVEWRIGHT_RUNNER_ROOT/tmp"
```

On Windows PowerShell:

```powershell
$env:GRAVEWRIGHT_RUNNER_ROOT = Join-Path (Get-Location).Path 'data/runner'
$gravewrightTools = $env:GRAVEWRIGHT_RUNNER_ROOT
New-Item -ItemType Directory -Force -Path (Join-Path $gravewrightTools 'tmp') | Out-Null
$gravewrightPaths = @{
    UV_CACHE_DIR = 'cache'; UV_PYTHON_INSTALL_DIR = 'python'; UV_PYTHON_BIN_DIR = 'python-bin'
    npm_config_cache = 'npm-cache'; CARGO_HOME = 'cargo'; RUSTUP_HOME = 'rustup'
    XDG_CACHE_HOME = 'xdg-cache'; XDG_DATA_HOME = 'xdg-data'; XDG_CONFIG_HOME = 'xdg-config'
    TEMP = 'tmp'; TMP = 'tmp'; TMPDIR = 'tmp'; LOCALAPPDATA = 'profile/local'; APPDATA = 'profile/roaming'
}
foreach ($entry in $gravewrightPaths.GetEnumerator()) {
    $gravewrightPath = Join-Path $gravewrightTools $entry.Value
    New-Item -ItemType Directory -Force -Path $gravewrightPath | Out-Null
    [Environment]::SetEnvironmentVariable($entry.Key, $gravewrightPath, 'Process')
}
$env:UV_PYTHON_INSTALL_BIN = '0'
$env:UV_PYTHON_INSTALL_REGISTRY = '0'
$env:UV_PYTHON_NO_REGISTRY = '1'
```

These commands do not change HOME or permanent OS configuration. An operator's
explicit tool-root override can replace `data/runner/`; use an absolute path or
resolve it against this installation, never another installation's active state.
For two independent installations, prepare each inside its own shell and root.
