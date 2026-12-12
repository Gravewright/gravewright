# Gravewright VTT

[English](README.md) · [Português (Brasil)](README.pt-BR.md)

[Website](https://gravewright.com/) · [Browser demo](https://gravewright.com/play/) · [Downloads](https://github.com/Gravewright/gravewright/releases/latest) · [User wiki](https://gravewright.com/wiki/en/)

> **Alpha software.** Recommended for testing, preparation and experimental sessions.
> Long-running campaigns are not recommended yet. Keep backups before updating.

Gravewright is a self-hosted virtual tabletop for running role-playing games in a browser. This repository contains the Django implementation: server-rendered Jinja2 pages, Datastar interactions, a JavaScript/PixiJS board and Django Channels WebSockets.

The current project version is **0.4.1**, an alpha preview. The source includes campaigns, maps and scenes, independent system sheets and the bundled PDF System, tokens, chat and dice, journals and quests, progress clocks and clues, collaborative mind maps, audio, cards, combat, compendiums and installable browser modules and trusted Django apps. Game rules and document types belong to their system providers. See the [user guide](docs/en/user-guide.md) for the main workflows and current limitations, and [release identifiers](docs/en/development.md#release-identifiers) for package and tag names.

## Campaign preparation and play

| Tool | What you can do |
| --- | --- |
| [Journals and references](docs/en/journals.md) | Organize pages in independent chapters and subchapters, and link sheets, journals, quests and other resources in rich text using each target's permissions |
| [Campaign manager](docs/en/campaign-management.md) | Open **Manage campaign** before entering the table. Use the campaign's native documents, file library, sheets and scene tools, with a personal dashboard, session planner, timeline/calendar, quest columns, connections, player preview and journal history/trash |
| [Progress clocks](docs/en/clocks.md) | Track segmented goals in the table and campaign manager, with campaign/scene scope, audience controls, optional player progress changes and pinned displays |
| [Clues](docs/en/clues.md) | Prepare findings and private GM notes; reveal the finding to players when its discovery progress is complete |
| [Mind maps](docs/en/mindmaps.md) | Organize linked topics in the table and campaign manager, grant selected players editing access and link 37 native resource types using current permissions |
| [PDF System](docs/en/pdf-system.md) | Map text, numeric and checkbox fields onto a non-editable PDF; bind fields to token bars, add saved dice rolls and calculations, and reuse mappings |
| [Map Builder](docs/en/map-builder.md) | Create editable maps, adopt compatible existing scenes, synchronize supported game edits and connect Smart Object mechanisms to native tools, clocks, clues and mind maps |
| [Universal VTT](docs/en/universal-vtt.md) | Import `.uvtt`, `.dd2vtt` and `.df2vtt` maps as native scenes or editable Builder projects, with warnings for approximations and format limits |

The manager and table share campaign records. GM-only preparation, undiscovered
clues and private documents are filtered on the server. A scene or document link
does not grant permission to its target. See the guides for authorization,
concurrent editing and backup behavior.

## Install and run locally

Gravewright **0.4.1** expands the [Map Builder](docs/en/map-builder.md):

- Draw rooms in six shapes with editable floors and walls; scatter objects with
  adjustable quantity and spacing.
- Generate curved dungeon rooms, organic caves, connected cities and forests
  spread across the grid, with capacity and settings specific to each map type.
- Use collapsible panels, map-only mode, favorites, recent images and collections
  to organize your library and procedural materials.
- Optionally install 985 credited top-down images or image packs supplied by
  modules. Licenses are available in the installer and
  [third-party notices](THIRD_PARTY_NOTICES.md); 2-Minute Tabletop remains excluded
  while permission is pending.

See the [complete 0.4.1 notes](docs/releases/0.4.1.md#english).

Download the complete platform ZIP from the [0.4.1 release](https://github.com/Gravewright/gravewright/releases/tag/v0.4.1),
verify its SHA-256 and extract it into a writable folder. Open the launcher
beside the project files and click **Prepare and start**.

| Platform | Graphical launcher | Terminal alternative |
| --- | --- | --- |
| Windows x64 | `Gravewright.exe` | [Windows installer and Runner](docs/en/windows-runner.md) |
| Linux x64 | `Gravewright.AppImage` | [Linux installer and Runner](docs/en/linux-runner.md), also ARM64 |
| macOS Intel / Apple Silicon | `Gravewright.app`, matching your architecture | [macOS installer and Runner](docs/en/macos-runner.md) |

The [launcher](docs/en/launcher.md) shows progress, starts and stops the server,
opens logs and offers verification and repair. Keep the complete extracted
folder together. First preparation needs internet for missing dependencies;
managed tools, caches, preferences and campaigns remain inside that folder.
Linux AppImage needs glibc 2.35+ and FUSE. macOS requires 13.5+; Intel preparation
also requires Apple's Command Line Tools. Packages are unsigned and macOS
packages are not notarized.

The source ZIP **`Gravewright-0.4.1-django.zip`** includes the three terminal
installers and remains the managed updater artifact. Existing installations can
use **Administration → Updates**. Stop the VTT and back up `.env`, `data/` and
local extensions together before upgrading; preserve those paths during manual
replacement. Run the installer or managed update to apply the image-metadata migration and any earlier pending migrations. Reload connected browser tabs afterwards.
See [upgrade and recovery](docs/en/upgrading.md).

Most installation preferences now live in **Settings** and
`data/configuration.json`; the Runner migrates recognized legacy `.env` values
with a private recovery copy. Settings for individual tables stay with each
table. The server listens on all interfaces; review
[network and hosting settings](docs/en/deployment.md) before inviting players.

Start with [Map Builder](docs/en/map-builder.md) for editable maps and
[Universal VTT](docs/en/universal-vtt.md) for supported map imports. The
[assistant guide](docs/en/mcp.md) explains external model setup, MCP permissions,
image imports and the optional ComfyUI workflow.

## Run locally from a terminal

Requirements: **Python 3.14 or newer**, [uv](https://docs.astral.sh/uv/), and a modern browser with WebGL support. Standard server settings require Redis when `DJANGO_DEBUG=false` and whenever multiple ASGI processes need to communicate. The generated Runners use a separate local profile; their installers manage Node.js/npm for frontend preparation. The terminal workflow below serves the committed assets; rebuilding them or running JavaScript tests requires Node.js.

From a source checkout, first configure [installation-local tool storage](docs/en/upgrading.md#local-tool-storage) in the shell. The native installers do this automatically.

```bash
uv sync --locked
cp -n .env.example .env
uv run --locked python manage.py migrate
uv run --locked python main.py
```

The copy command preserves an existing `.env`. Open **http://127.0.0.1:3000** and use `/setup` to create the first VTT owner. Later accounts register as participants. `createsuperuser` grants Django administration privileges; it does not create the VTT owner.

The default database is `data/gravewright.sqlite3`; private uploads and installed modules live under `data/media/`. The root-level `db.sqlite3` is not the configured default. Keep `.env` and runtime data out of source control.

See [getting started](docs/en/getting-started.md) for prerequisites, first login and troubleshooting. For public HTTPS and secure WebSockets, follow [deployment and backups](docs/en/deployment.md), including the Nginx proxy example and network settings.

## For developers

Start with the [documentation index](docs/README.md), [architecture](docs/en/architecture.md) and [code map](docs/en/code-map.md).

| Area | Where to start |
| --- | --- |
| Startup, settings and routing | `main.py`, `manage.py`, `config/` |
| Public Python facade | `api/` |
| Business rules and persistence | `gravewright/<domain>/services.py`, `models.py` |
| WebSocket authentication and command dispatch | `gravewright/realtime/` |
| Table composition and browser code | `gravewright/table/`, `gravewright/maps/frontend/` |
| Modules, contracts and SDK | `gravewright/modules/` |
| Browser regression scenarios | `tests/e2e/` |

The [API guide](docs/en/api.md) distinguishes Python calls, HTTP routes and WebSocket/browser contracts. The [module guide](docs/en/modules.md) explains manifests, package verification, lifecycle and examples. The [frontend guide](docs/en/frontend.md) describes assets, rendering and generated contracts.

Systems using `system.combat`, `content.compendiums` or the module modal API require **VTT 0.2.1 or newer**. These are additive host capabilities; the browser SDK remains **1.0.0**, and an SDK range alone does not establish support in older VTT releases. Systems and their content ship separately from the VTT. Check each package's installation guide and host requirements in the [Marketplace](https://github.com/Gravewright/marketplace).

For a quick check:

```bash
uv run --locked python manage.py check
uv run --locked python manage.py test config gravewright --noinput
node --test tests/modules/*.test.mjs tests/effects/*.test.mjs
```

The Django test runner uses `data/test-gravewright.sqlite3`; `--noinput` permits replacing that test database. Do not run concurrent suites against it. See [testing](docs/en/testing.md) for the full JavaScript suite, controlled environment settings and Playwright scenarios.

## Contribute

Read [CONTRIBUTING.md](CONTRIBUTING.md) and the [development guide](docs/en/development.md). English is the primary documentation language; Portuguese guides are maintained alongside it. Code comments and docstrings use English. The default interface language is English; the official [Translator](https://github.com/Gravewright/translator) supplies installable languages, including Portuguese and Spanish. Modules and systems register private catalogs through the host's translation API. User-authored content retains its original text.

Report ordinary bugs through the repository's issue tracker, including reproduction steps and relevant versions. Follow [SECURITY.md](SECURITY.md) for vulnerability reports.

## License

Gravewright's first-party code and documentation are licensed under **GNU GPL version 3 only (`GPL-3.0-only`)**, with the [independent module permission](LICENSE-EXCEPTION) under section 7. Independently written third-party modules may use **any license, including proprietary licenses**, whether or not they use the provided APIs. Copies and modifications of Gravewright core remain subject to GPL-3.0-only; naming copied core code a module does not change its license.

Read the [licensing policy](LICENSING.md), the unmodified [GPLv3 text](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md). Bundled dependencies, inherited assets and user-provided content retain their own applicable terms.
