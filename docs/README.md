# Documentation

[English](README.md) · [Português (Brasil)](README.pt-BR.md) · [Project home](../README.md)

English is the primary documentation. Each guide has a corresponding Portuguese version; source identifiers, API names and commands remain unchanged. Guides describe the implementation in this checkout, including its current limits. Design-direction documents identify proposed capabilities separately.

| Guide | What it explains |
| --- | --- |
| [Graphical launcher](en/launcher.md) | Choose a platform package, prepare, start, stop, repair and update a portable installation |
| [Windows application](en/windows-runner.md) | Native GUI preparation, settings, start/stop and private data |
| [Linux application](en/linux-runner.md) | AppImage preparation, platform requirements, settings and diagnostics |
| [macOS application](en/macos-runner.md) | Intel/Apple Silicon application, preparation, settings and diagnostics |
| [Getting started](en/getting-started.md) | Native application setup, graphical settings and first login |
| [Upgrade and recovery](en/upgrading.md) | Upgrading to 0.6.0, required migrations, dependency updates and recovery from a backup |
| [User guide](en/user-guide.md) | Campaigns, scenes, sheets, journals and table workflows |
| [Journals and references](en/journals.md) | Insert links to campaign resources in rich text, open native tools and preserve private targets during edits and campaign copies |
| [GM MCP endpoint](en/mcp.md) | Configure the GM assistant, edit maps and Smart Objects, publish scenes and generate assets with optional ComfyUI |
| [Campaign management](en/campaign-management.md) | GM workspace, personal dashboard, session planner, timeline, quest columns, connections, player preview and history/trash |
| [PDF System](en/pdf-system.md) | Manual fields for non-editable PDFs, token bars, saved dice rolls, calculations, reusable mappings, export and diagnostics |
| [Progress clocks](en/clocks.md) | Shared progress, audience controls, scene scope and pinned clocks on the table and in campaign management |
| [Clues](en/clues.md) | Progressive discoveries, private GM notes, player revelation and MapBuilder mechanisms |
| [Merchants](en/merchants.md) | Shops with linked items, prices, quantities, money and an image, opened to players by the GM |
| [Treasure chests](en/treasure.md) | Chests with items and money that players take or split, with hidden items and a place on the map, and drops of creatures that die |
| [Mind maps](en/mindmaps.md) | Collaborative topic graphs, permission-filtered links to 37 native resource types and MapBuilder actions |
| [Map Builder](en/map-builder.md) | Drawn rooms, object spray, procedural maps, image library and credited packs, Smart Objects and scene updates |
| [Universal VTT importer/exporter](en/universal-vtt.md) | Import workflows, native maps/walls/doors/lights, warnings and error recovery |
| [Smart Objects direction](en/smart-objects-direction.md) | Delivered node-editor stages, element capabilities, references and proposed extensions |
| [Realtime direction](en/realtime-direction.md) | Approved stages for socket lanes, recoverable contention, one envelope per commit, changed-only delivery and presence |
| [Procedural dungeons direction](en/procedural-dungeons-direction.md) | Delivered generator stages and twelve map types, with remaining design proposals identified separately |
| [Hexcrawl direction](en/hexcrawl-direction.md) | Coordinate rule and stages for hexagonal scenes, exploration and travel, with the delivered stage identified |
| [Architecture](en/architecture.md) | Request flow, persistence, authorization and realtime |
| [Code map](en/code-map.md) | What each domain does and where to make changes |
| [Development](en/development.md) | Contributor workflow, source conventions and contracts |
| [Module API](en/module-api.md) | `setup(api)`: areas of the table, drawing on the map, windows, live data, database and limits |
| [Module API evolution proposal](en/module-api-proposal.md) | SDK 1.0 implementation status, RPG system coverage and proposed execution, effects, scene levels and data lifecycle contracts |
| [Floors integrated with maps](en/scene-levels-plan.md) · [Português](pt-BR/scene-levels-plan.md) | Scene directory integration, legacy conversion, verified behavior and remaining spatial work |
| [Data methods](en/api.md) | Second part of the module API: reading and changing the data of the table |
| [Packages](en/modules.md) | Manifest, systems, compendiums, images, languages, trust, installation and publication |
| [Updating an old package](en/module-upgrade.md) | For packages published for VTT 0.5.2 or earlier |
| [Ethical module porting](en/ethical-module-porting.md) | Licenses, content rights and mapping features to native domains |
| [Frontend](en/frontend.md) | Jinja2, Datastar, JavaScript, rendering and vendor assets |
| [Configuration](en/configuration.md) | Environment variables, defaults and persisted preferences |
| [Testing](en/testing.md) | Django, Node.js and browser regression checks |
| [Deployment](en/deployment.md) | ASGI, Redis, private storage, backups and release limits |

Project policies: [contributing](../CONTRIBUTING.md), [security](../SECURITY.md), [licensing](../LICENSING.md), [module permission](../LICENSE-EXCEPTION), [third-party notices](../THIRD_PARTY_NOTICES.md).

For the dice implementation, see the existing [grammar architecture](../gravewright/dice/grammar/ARCHITECTURE.md) and [notation reference](../gravewright/dice/grammar/notation/GRAMMAR.md). Machine-readable module contracts live in [contracts/](../gravewright/modules/contracts/).

Current project version: [Gravewright 0.6.0 — Alpha](releases/0.6.0.md). Character sheets open over HTTP on the local network or a VPN. The [0.5.1 notes](releases/0.5.1.md) cover merchants and chests in any system; the [0.5.0 notes](releases/0.5.0.md) cover hexagonal maps, maps inside maps, exploration and travel. See [upgrade and recovery](en/upgrading.md) before updating.

Historical notes remain unchanged: [0.4.4](releases/0.4.4.md) covers wall training without a sample quota; [0.4.3](releases/0.4.3.md) covers wall training and refinement, explored terrain, token camera following and diagonal movement; [0.4.0](releases/0.4.0.md) covers the graphical launcher, assistant and settings migration; [0.3.9](releases/0.3.9.md) covers compendium modules, journal compendiums and independent scene-layer updates; [0.3.8](releases/0.3.8.md) covers batch initiative, the personal dock and shared measurements; [0.3.7](releases/0.3.7.md) covers realtime performance and bounded projection reads; [0.3.2](releases/0.3.2.md) covers campaign preparation, journal history/trash, clocks, clues, mind maps and PDF mapping; [0.3.1](releases/0.3.1.md) covers forms, object models and scene synchronization; [0.3.0](releases/0.3.0.md) covers the original Map Builder and Universal VTT support; [0.2.3](releases/0.2.3.md) retains the earlier release history. Historical numbering and migration statements describe those releases, not the current version.
