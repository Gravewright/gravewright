# Gravewright VTT

[English](README.md) · [Português (Brasil)](README.pt-BR.md)

[Website](https://gravewright.com/) · [Browser demo](https://gravewright.com/play/) · [Downloads](https://github.com/Gravewright/gravewright/releases/latest) · [User wiki](https://gravewright.com/wiki/en/)

> **Alpha software.** Recommended for testing, preparation and experimental sessions.
> Long-running campaigns are not recommended yet. Keep backups before updating.

Gravewright is a self-hosted virtual tabletop for running role-playing games in a browser. This repository contains the Django implementation: server-rendered Jinja2 pages, Datastar interactions, a JavaScript/PixiJS board and Django Channels WebSockets.

The current project version is **0.6.1**, an alpha preview. The source includes campaigns, maps and scenes, independent system sheets and the bundled PDF System, tokens, chat and dice, journals and quests, progress clocks and clues, collaborative mind maps, audio, cards, combat, compendiums and installable modules. Game rules and document types belong to their system providers. See the [user guide](docs/en/user-guide.md) for the main workflows and current limitations, and [release identifiers](docs/en/development.md#release-identifiers) for package and tag names.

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

## New in 0.6.1

- Reuse aligned maps as floors, with shared scene tools, openings and automatic stairs. Existing campaigns are converted only on explicit request.
- Floor traversal preserves token identities, permissions and the shared encounter. SDK 1.0.1 adds compatible floor operations.
- Update Translator to 0.2.1 for the new interface texts. Features are frozen for the first stable version; the API remains open to development.

## New in 0.6.0

- Modules and systems use `setup(api)`: areas, windows, live data, persistent records and a shared PDF reader. Packages written for the previous API need compatible updates.
- Package files can follow compendium permissions. Update Translator to 0.2.1 for the new interface texts.

## New in 0.5.2

- Tables opened over HTTP on the local network or a VPN open the character sheets of every system, with no browser flag.

## New in 0.5.1

- Merchants and chests work in every system: the list has only equipment, the price comes from the item, and an item can be written on the spot.
- Buying and selling stand side by side in the merchant's window.

## New in 0.5.0

- Hexagonal scenes and Map Builder projects, with whole-hexagon tiles, fog and generated world maps.
- Maps inside maps: regions and points of interest open a continent, a forest or a dungeon, and a trail leads back.
- Exploration cell by cell, and travel with routes, terrain costs, dates, encounters and a log.
- Merchants that buy and sell, treasure chests, and loot that appears on creatures marked as dead.
- Manual fog and total darkness are applied by the server: players receive nothing of what is hidden.

## New in 0.4.6

- Players and streamers receive only the tokens, combatants, sounds and map objects they may see or hear. Undiscovered secret doors reach them as ordinary walls.
- Mark a token as dead from its menu or the initiative list; modules and systems can use the same API.
- Before installing an update, the owner sees which modules stop working and in which tables.
- Portuguese, Spanish and any other language come from packages such as Translator.

## New in 0.4.5

- **Show Players** in journal, character, token-sheet, item, clock, clue and mind-map windows opens a temporary read-only view for the chosen players without changing saved permissions.
- Set a default access level and individual player exceptions for clocks, clues and mind maps.
- Systems can apply one rules variant to the whole table; documents from the other variant stay stored and hidden until it is selected again.
- The owner's update bell also lists newer Marketplace modules and systems.
- Compendiums scroll continuously and load a document only when its preview opens.

## New in 0.4.4

- Wall training no longer stops at a sample quota shared by every map in the campaign.
- Confirming a detection keeps the reviewed walls and discards that map's temporary training data; pending work on other maps is preserved.

## New in 0.4.3

- Paint wall, non-wall and ignored samples directly on the map; preview detection with architecture-specific training models.
- Refine wall centerlines, edit individual nodes and remove selected walls or doors.
- Keep explored terrain visible in gray, optionally restrict GM movement through walls, and follow moving tokens with the camera.
- Move tokens diagonally with the mouse or simultaneous arrow keys.
- Training and refinement release the database during computation, keeping presence updates responsive.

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

See the [complete 0.6.1 notes](docs/releases/0.6.1.md#english).

Download the complete platform ZIP from the [0.6.1 release](https://github.com/Gravewright/gravewright/releases/tag/v0.6.1),
verify its SHA-256 and extract it into a writable folder. Open the launcher
beside the project files and click **Prepare and start**.

| Platform | Native application | Guide |
| --- | --- | --- |
| Windows x64 | `Gravewright.exe` | [Windows installation](docs/en/windows-runner.md) |
| Linux x86_64 | `Gravewright.AppImage` | [Linux installation](docs/en/linux-runner.md) |
| macOS Intel / Apple Silicon | `Gravewright.app`, matching your architecture | [macOS installation](docs/en/macos-runner.md) |

The [launcher](docs/en/launcher.md) shows progress, starts and stops the server,
opens logs and offers verification and repair. Keep the complete extracted
folder together. First preparation needs internet for missing dependencies;
managed tools, caches, preferences and campaigns remain inside that folder.
Linux AppImage needs glibc 2.35+ and FUSE. macOS requires 13.5+; Intel preparation
also requires Apple's Command Line Tools. Packages are unsigned and macOS
packages are not notarized.

Installation, configuration and operation use the graphical interface.
**The first upgrade from 0.4.0 or earlier to 0.4.1 requires the complete platform
package**: the old updater depends on the removed installers. Stop the VTT,
close the launcher and back up `.env`, `data/` and local extensions together.
Preserve those paths when replacing files, then open the new native application
and choose **Prepare and start**. Reload browser tabs afterwards. The new runtime
retains future updates and recovery through the interface.
See [upgrading and recovery](docs/en/upgrading.md).

Most installation preferences now live in **Settings** and
`data/configuration.json`; the application migrates recognized legacy `.env` values
with a private recovery copy. Settings for individual tables stay with each
table. The server listens on all interfaces; review
[network and hosting settings](docs/en/deployment.md) before inviting players.

Start with [Map Builder](docs/en/map-builder.md) for editable maps and
[Universal VTT](docs/en/universal-vtt.md) for supported map imports. The
[assistant guide](docs/en/mcp.md) explains external model setup, MCP permissions,
image imports and the optional ComfyUI workflow.

## For developers

Contributors can use the [development environment](docs/en/development.md) and
its internal Python commands. Installation for play uses the native applications
above.

Start with the [documentation index](docs/README.md), [architecture](docs/en/architecture.md) and [code map](docs/en/code-map.md).

| Area | Where to start |
| --- | --- |
| Startup, settings and routing | `main.py`, `manage.py`, `config/` |
| Business rules and persistence | `gravewright/<domain>/services.py`, `models.py` |
| WebSocket authentication and command dispatch | `gravewright/realtime/` |
| Table composition and browser code | `gravewright/table/`, `gravewright/maps/frontend/` |
| Modules, contracts and SDK | `gravewright/modules/` |
| Browser regression scenarios | `tests/e2e/` |

To write a module, start with the [module API](docs/en/module-api.md); its [data methods](docs/en/api.md) and the [package guide](docs/en/modules.md) complete it. The [frontend guide](docs/en/frontend.md) describes assets, rendering and generated contracts.

Systems and their content ship separately from the VTT. Check each package's installation guide and host requirements in the [Marketplace](https://github.com/Gravewright/marketplace).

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
