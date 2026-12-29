# Upgrading and recovery

[Documentation](../README.md) · [Português](../pt-BR/upgrading.md)

This guide covers **Gravewright 0.5.2 — Alpha**. Users install and update through
the native application and complete Windows, Linux or macOS packages.
`Gravewright-0.5.2-django.zip` is an internal payload for compatible managed
updates, not a public installer. See the [release notes](../releases/0.5.2.md).

## Before upgrading

1. Record the running version and configured paths. Stop all table and campaign
   manager writes, then stop the VTT through the launcher and every ASGI/maintenance process using
   the installation. A browser closed by itself does not stop the server.
2. Back up `.env`, the configured database, its adjacent `configuration.json`
   and private media together. Include
   external module/content directories, local `extensions/`, trust keys and
   private runtime/update recovery state. By default, `.env` and `extensions/` are at the
   installation root; the database, media and runtime/recovery state are under
   `data/`. Protect this backup: it contains accounts, GM secrets, private sheets
   and retained deleted attachments.
3. Retain the matching application source and lock files with the backup. Test
   recovery in a separate directory with separate database/media settings before
   using an important campaign as the first upgrade check.
4. Use the complete release archive and its matching SHA-256 value. Never reuse
   the checksum of a different ZIP or replace only the native executable.

Do not redirect defaults to a shared OS profile to repair an installation. A
non-writable installation must report the failing path. Explicit operator
storage overrides remain supported, and must be backed up as well.

## Upgrade paths

### First transition to the native 0.4.1 interface

The updater in **0.4.0 and earlier releases** requires public installers that
are no longer distributed. **Do not use Administration → Updates for this first
transition.** Use the complete platform package:

1. Click **Stop VTT**, close the launcher and take the coordinated backup above.
2. Download the Windows, Linux or macOS ZIP for your architecture and verify its checksum.
3. Replace application files with the complete package while preserving `.env`,
   `data/`, local extensions and any configured external storage.
4. Open `Gravewright.exe`, `Gravewright.AppImage` or `Gravewright.app` in the updated
   folder and click **Prepare and start**. Private preparation applies migrations
   and retains existing data.
5. Confirm the version in Administration and reload player browser tabs.

Do not move only the executable or use a source archive as an installer. When
moving an entire installation, prepare its new location through the launcher
before playing.

### Updates after the transition

Installations already using the compatible native runtime offer **Updates** in
the launcher and **Administration → Updates → Install update** in the VTT.
From 0.4.6 on, that page first lists what stops working, what may stop and what
changes, naming each module and its tables. When something stops, installing asks
for confirmation and the copy for rollback is always kept.
Leave **Keep a .old copy for rollback** enabled when you want recovery retained
after success. The private supervisor downloads, verifies, prepares dependencies,
snapshots data, migrates, replaces files and restarts. Keep the launcher open
until completion and never start another server against the same database.

Code updates preserve the graphical binary. To replace it, stop the VTT, close
the launcher and install the complete platform package while preserving
configuration and data. The updater consumes `*-django.zip` internally; users
do not open scripts. See [launcher](launcher.md).

Python procedures for contributors and server maintenance are documented in
[development](development.md) and [deployment](deployment.md); they are not the
installation or operation workflow for playing.

### Numbering and same-version packages

The release identifier is **0.5.2**, following **0.5.1**. The updater compares
version numbers; the first transition from the old installer runtime requires
the complete platform package described above. The project remains in Alpha.
Optional APIs still need capability checks. Historical release
notes retain their original identifiers.

An installation reporting the earlier incorrectly numbered **3.0.1** considers
0.5.2 a lower version and will not receive it through automatic discovery.
Back up its matching source, database and media, then use the manual installation
procedure with the complete 0.5.2 archive and matching checksum. This corrects
the release numbering; do not try to downgrade the database by swapping older
code over it. If recovery is needed, restore matching source, database and media
together.

A host already reporting **0.5.2** will not receive a reissued 0.5.2 through
version discovery. Use the manual upgrade procedure with the replacement ZIP
and its own checksum. Do not downgrade a database by swapping older source over
it; recovery requires matching source, database and media.

## Updating from 0.5.2 to the next version

- The code of modules and systems published up to 0.5.2 does not run: update each package as soon as its new release is out.
  Their data, compendiums and translations stay valid. Package publishers read
  [Updating an old package](module-upgrade.md).
- Django modules are no longer accepted or loaded. One that was active stops running, appears in Modules as **Not accepted**
  and can be removed; its database tables and the files in `extensions/django` are not deleted. The
  `GRAVEWRIGHT_DJANGO_MODULES_ROOT`, `GRAVEWRIGHT_SERVER_APPS` and `GRAVEWRIGHT_SERVER_APP_PATHS` lines of `.env` no longer
  apply.

## Updating from 0.5.1 to 0.5.2

Apply the compatible update through the native application or Administration, only on
the computer that runs Gravewright. There are no migrations or new dependencies.
Reload table tabs after updating. The Chrome flag for insecure origins is no longer
needed on a local network or a VPN.

## Updating from 0.5.0 to 0.5.1

Apply the compatible update through the native application or Administration. There
are no migrations or new dependencies. Items added to merchants in 0.5.0 keep their
price, 0 included: correct it there, or remove and add them again. Reload table tabs
after updating.

## Updating from 0.4.6 to 0.5.0

Back up the installation and apply the compatible update through the native
application or Administration. The update applies additive migrations for maps,
campaigns and trade; there are no new dependencies. Existing scenes stay square.
Manual fog already painted now hides everything under it from players. Update
Translator to 0.2.0 for the new texts in Portuguese and Spanish. Reload table
tabs after updating.

## Updating from 0.4.5 to 0.4.6

Back up the installation and apply the compatible update through the native
application or Administration. The update applies additive migrations for combat,
tokens and administration; there are no new dependencies. Tokens already in a
running combat enter each player's list when that player next sees them. Update
Translator to 0.1.8 for the new texts in Portuguese and Spanish. The updater of
0.4.5 does not list what changes before installing; read the
[release notes](../releases/0.4.6.md) first. Reload table tabs after updating.

## Updating from 0.4.4 to 0.4.5

Back up the installation and apply the compatible update through the native
application or Administration. There are no new migrations or dependencies.
Existing clock, clue and mind-map access is kept until the GM saves explicit
permissions for a document. Update the VTT before installing a system that
declares `system.variants`, such as DnD 5e SRD 0.2.3; older hosts reject that
manifest. Reload open table tabs after updating.

## Updating from 0.4.3 to 0.4.4

Back up the installation and apply the compatible update through the native
application or Administration. There are no new migrations or dependencies.
Wall training no longer has a sample quota, so a campaign that had reached the
0.4.3 limit can continue from its saved annotations. Confirming a detection now
discards that scene's temporary training data; back up the database first if you
want to keep those samples. Reload table tabs after updating.

## Updating from 0.4.2 to 0.4.3

Back up the installation and apply the compatible update through the native
application or Administration. The update installs the locked machine-learning
dependencies and applies additive map migrations 0017–0019 for private training
sets, compact sample masks and optional ignored regions. Existing scene walls
are preserved. Detection produces a preview; only confirmation creates walls.
No sample image crops are written to disk. Whole-database backups include these
samples; campaign exports and restore points do not include training data yet.
Exploration memory is personal to the browser. Reload table tabs after updating.
See [wall detection](wall-training.md) for the workflow and its accuracy limits.

## Updating from 0.4.1 to 0.4.2

Use the native application or Administration's compatible-update workflow after
backing up the installation. The complete platform package is still required
when moving from 0.4.0 or earlier to the native runtime.

Migration `gravewright_campaigns.0006_onboarding_entry_settings_dismissed` stores
the entry-settings opt-out separately from legacy onboarding. Existing members
see the new prompt unless they explicitly save the opt-out. Campaign content and
previous interface preferences remain intact. Reload table tabs after updating.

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

On native runtime startup, recognized legacy `.env` settings move into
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

After startup, check that Administration reports **0.5.2**. Sign in as a GM and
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

A retained `.old` folder contains previous source and matching data under
`.gravewright-rollback`. Preserve the complete folder, environments and logs
with your backup. The supervisor recovers interrupted transactions at the next
launch. For manual recovery, restore a matching coordinated backup with every
instance closed; never mix old code with a migrated database. The interface
does not offer an additional rollback button. Internal maintenance procedures
are in [deployment](deployment.md). Restoring a backup discards later changes.

When inspecting a restored full database, use
`GRAVEWRIGHT_AUTOMATION_WORKER_ENABLED=false` before startup if overdue Blueprint
waits must remain paused during inspection. Re-enable only when the recovery
copy is intended to execute its automation. A campaign-only archive does not
restore that pending queue.

## Local tool storage

The native application configures tool caches and temporary storage inside
`data/runner/` automatically. The following commands are only for contributors
and internal maintenance using uv/npm. They are not required to install or play.
From the writable installation root,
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

## Update notifications

The bell on the owner's Inside page checks both VTT releases and installed
Marketplace modules and systems. It lists each available package's installed
and newer version, with links to Modules or Systems. Package checks reuse a
five-minute cache and only offer verified, compatible, non-revoked releases
of the same package type. Local ZIPs without a matching Marketplace entry
cannot be checked automatically. A failed package check does not suppress a
VTT update, and a failed VTT check does not suppress package updates.
Opening the notification never installs an update.
