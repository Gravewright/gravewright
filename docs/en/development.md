# Development

[Documentation](../README.md) · [Português](../pt-BR/development.md)

## Find the owning layer

Read [architecture](architecture.md) and the [code map](code-map.md) before changing a cross-domain flow. Domain `services.py` files own authorization, validation and persistence. Views translate HTTP requests and responses; WebSocket consumers translate incoming messages, while realtime dispatch publishes committed changes. Keep business rules in services so browser and Python entry points share the same checks.

Use the public [API](api.md) when integrating with the core. A Python context identifies a caller; it does not grant authorization. Direct ORM writes are appropriate for controlled migrations/fixtures but can bypass service permissions, revision checks, file cleanup and notifications in ordinary application code.

For mutations, examine the domain's transaction, request ID and expected-version conventions. Preserve retry behavior and publish committed state. Player and streamer snapshots must exclude hidden data on the server, not merely hide it in the DOM.

## Typical workflow

This is an internal contributor and testing workflow. Users install, configure
and run through the [native application](launcher.md). For a source checkout,
use Python 3.14 or newer and uv, configure
[installation-local tool storage](upgrading.md#local-tool-storage) first and
preserve any existing `.env`. A new file can be copied from `.env.example`;
never publish it or share it with fixtures.

```bash
uv sync --locked
uv run --locked python manage.py migrate
uv run --locked python main.py
```

Edit the owning service and its views/templates/frontend only as needed. Write a regression test for a changed rule or boundary, and run the relevant [test suites](testing.md). Documentation-only edits usually need link/example review and a focused check, rather than new tests that repeat prose.

For model changes:

```bash
uv run --locked python manage.py makemigrations
uv run --locked python manage.py migrate
uv run --locked python manage.py makemigrations --check --dry-run
```

Review generated migrations before applying them to valuable data. App labels and model names are also used by portable campaign archives. A schema change may require archive import/export and snapshot tests in addition to model tests.

## Browser contracts and assets

The browser registry is generated from `gravewright/modules/contracts/frontend.json`:

```bash
uv run --locked python scripts/generate_frontend_api.py
```

Commit the source contract and generated `gravewright/modules/static/gravewright_modules/frontend-contract.js` together. Its `modules` block declares the areas, commands and limits of the [module API](module-api.md); [contracts/schemas/manifest.json](../../gravewright/modules/contracts/schemas/manifest.json) describes a package manifest. See [modules](modules.md) and [frontend](frontend.md) before changing them.

Frontend code is native JavaScript modules. Keep lifecycle cleanup explicit for listeners, timers, render objects and asynchronous work. Some third-party bundles have their own build metadata; rebuilding those is separate from launching the Django application. Preserve license banners and update [third-party notices](../../THIRD_PARTY_NOTICES.md) when replacing a bundle.

## Documentation conventions

English guides live under `docs/en/`; Portuguese guides use the same filename under `docs/pt-BR/`. Each guide links back to the index and to its translation. Use relative links so documentation works in forks and downloaded source trees. Do not embed a developer's absolute workspace paths or assume a repository URL that is not configured.

Explain why code exists, its responsibilities and constraints. Keep comments close to the boundary they explain. For important public functions, document accepted identifiers/payloads, return values, side effects and domain errors. Preserve concise existing explanations; do not add a redundant comment to every assignment.

The existing dice grammar documents are maintained next to their implementation. New project guides should link to those references rather than duplicate syntax rules that can drift.

## Release identifiers

The current project version is **0.6.0**. The application manifests and release use these identifiers, following the formats required by each tool:

| Location | Identifier |
| --- | --- |
| Full public release name | `Gravewright 0.6.0 — Alpha` |
| Application and private runtime version | `0.6.0` |
| Python project and `uv.lock` | `0.6.0` |
| Frontend package, package lock and update API | `0.6.0` |
| Release tag | `v0.6.0` |
| Internal managed-update payload | `Gravewright-0.6.0-django.zip` |

[`pyproject.toml`](../../pyproject.toml) is the source of the installed version. [`gravewright/version.py`](../../gravewright/version.py) derives its public identifier and label; keep the frontend package metadata aligned when changing it. API/SDK contract versions and third-party module versions have independent lifecycles.

Version `0.6.0` follows the `stable` update-discovery convention for numeric version identifiers; the project remains in Alpha. Administration displays the full release name without a channel selector. Existing host channel preferences are preserved; module API compatibility changes in this release. Version `0.6.0` is greater than `0.3.10`, but lower than the earlier incorrectly numbered `3.0.1`. Installations reporting `3.0.1` need a manual installation or migration after a coordinated backup of code, configuration, database and media; verify schema compatibility on a disposable copy first. Do not run older code against a newer database to force a version downgrade. Preserve the historical release notes as history. See the [0.6.0 release notes](../releases/0.6.0.md) and [upgrade guide](upgrading.md) for changes and required migrations.

The SDK has one number: `version` in `gravewright/modules/contracts/frontend.json`.
The current SDK is **1.0**, represented as `1.0.0` in contracts, manifests and release
metadata. The execution foundations in this checkout belong to that baseline;
their consolidation does not introduce a separate SDK release. Proposed features
remain unavailable until implemented and reflected in the public contract.
The browser API reports it as `api.version` and package installation compares each
manifest's `sdk.requires` with it. When an API that modules use is removed or
stops working as documented, the major number changes (`1.x` to `2.0.0`), and
packages that declare `<2.0.0` stop. An addition to a published SDK raises the minor number. `replaces` names the
last number of an API that was written again and restarted its numbering, as 1.0.0 did with
1.4.0; the release then lists the break without a new major number. Regenerate the frontend registry after changing its source
contract, then review the generated diff:

```bash
uv run --locked python scripts/generate_frontend_api.py
git diff -- gravewright/modules/static/gravewright_modules/frontend-contract.js
```

### List of changes

Each release has `docs/releases/<version>.changes.json`, published as
`Gravewright-<version>-changes.json` beside the update payload:

| Field | Content |
| --- | --- |
| `format`, `version`, `sdk` | `1`, the release and the SDK number it brings |
| `changes[]` | Fixed `id`; `area` (`modules`, `campaign`, `game`, `settings`); `severity` (`breaks`, `changes`); `text` by language, English required, up to 400 characters each |
| `api.removed`, `api.changed` | Module API names such as `maps.layers` |
| `texts` | English interface texts the release adds; installed language packages are compared with them |

The file may have up to 256 KiB. Before installing, the VTT verifies its SHA-256,
joins the lists of skipped versions and compares them with the installed
packages. A break in the module API is shown through the modules it reaches.
Texts are displayed as plain text. Code that reaches an API by a computed name is
not recognized.

`scripts/build_release.py` refuses a release without the file. It also compares the
module contract with `gravewright/modules/contracts/released.json`, the API of the
previous release, and refuses a removed API that is not listed or a break without
a new major SDK number. Prepare both files with:

```bash
# Right after publishing a release, record its module API.
uv run --locked python scripts/release_changes.py baseline 0.5.2
# Fill `texts` from two Translator packages.
uv run --locked python scripts/release_changes.py texts 0.6.0 translator-old.zip translator-new.zip
```

## Build a release archive

Align `pyproject.toml`, `uv.lock`, the frontend `package.json` and its lockfile;
add bilingual notes under `docs/releases/VERSION.md` and update both documentation
indexes and READMEs. Build the frontend with
`node gravewright/maps/scripts/build.cjs`, then run the checks in
[testing](testing.md), including fresh-install and upgrade scenarios.

Stage all new source, migration, test and documentation files before packaging:

```bash
uv run --locked python scripts/build_release.py --check
uv run --locked python scripts/build_release.py
```

The builder selects Git-tracked public files, validates version metadata and
required files, and writes `dist/Gravewright-VERSION-django.zip` plus its SHA-256
sidecar. It uses working-tree contents, so publish from the reviewed, committed
tree. `--include-untracked` allows a precommit review snapshot; ignored files
remain excluded. Installed extensions, local data, secrets, dependencies and
machine-specific launchers are excluded in both modes. Set `SOURCE_DATE_EPOCH`
to a fixed Unix timestamp for reproducible archive timestamps.

Test an extracted copy of the final ZIP with disposable storage. Publish the
matching commit as `vVERSION` with the ZIP, checksum and bilingual notes. Verify
the uploaded asset digest and applicable repository CI workflows; archive creation
alone does not validate application behavior or publish a release.

## Before submitting

Follow [CONTRIBUTING.md](../../CONTRIBUTING.md). Check translated docs, the generated registry, migrations and license notices as applicable. Describe the exact validation performed and any failures. Never include `.env`, runtime data, private uploads or test browser credentials from a real deployment.
