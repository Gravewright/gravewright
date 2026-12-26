# Configuration

[Documentation](../README.md) · [Português](../pt-BR/configuration.md)

Gravewright keeps its configuration in three places:

- **`.env`** holds the few lines that stay outside the VTT: the port, the private
  secret, the module catalog and the switches that let the VTT run programs on
  the server computer. Restart after changing it.
- **Settings**, in the VTT, holds everything else the installation owner may
  tune. Changes apply to the next request or command, without a restart.
- **Server environment variables** hold storage paths and process switches for
  people who host the server themselves. They are not in `.env` by default.

Each account's own name, email, password and language are in **Profile**, which
every user opens from the top bar.

The source of truth is [config/options.py](../../config/options.py) (the
Settings catalog), [config/settings.py](../../config/settings.py),
[config/engine.py](../../config/engine.py) and [.env.example](../../.env.example).

## The `.env` file

`.env` lives in the installation root, beside `manage.py`. Values are literal:
`${VALUE}` is not interpolated. Exported environment variables take precedence
over `.env`.

| Line | Default | Purpose |
| --- | --- | --- |
| `GRAVEWRIGHT_PORT` | `3000` | Port, 1–65535. The server listens on it on every network interface |
| `DJANGO_SECRET_KEY` | generated | Private secret for sessions and signatures; the Runner creates one. Required when debug mode is off |
| `GRAVEWRIGHT_MARKETPLACE_URL` | empty | HTTPS address of the module catalog JSON. The Runner fills in the official catalog; point it at another catalog to switch |
| `GRAVEWRIGHT_MARKETPLACE_KEYS_FILE` | empty | Ed25519 public keys that sign the catalog, as a JSON file; relative paths start at the installation root |
| `GRAVEWRIGHT_MCP_ENABLED` | `false` | Serve the GM [MCP endpoint](mcp.md) at `/mcp` |
| `GRAVEWRIGHT_MCP_ALLOW_REMOTE` | `false` | Also accept MCP clients from other computers, over HTTPS only |
| `GRAVEWRIGHT_ASSISTANT_CLI` | empty | `claude`, `codex` or `claude,codex` shows the GM [assistant](mcp.md#assistant-in-the-table) in the table; empty turns it off |
| `GRAVEWRIGHT_COMFYUI_URL` | empty | Optional ComfyUI server address for [image generation](mcp.md#generate-through-comfyui); empty disables it |
| `GRAVEWRIGHT_COMFYUI_WORKFLOWS` | `data/comfyui/workflows` | Operator-managed API workflow profiles; relative to the installation root |

Booleans accept `1/true/yes/y/on` and `0/false/no/n/off`, in any case. An
invalid value stops the server at startup with the name of the line.

The MCP endpoint and the assistant run programs on the server computer, so they
are switched on in `.env` and not in the VTT. Installing a module from a ZIP file
needs no catalog.

## Settings in the VTT

The installation owner opens **Settings** from the top bar. The screen has one
tab per group; **Save settings** validates every changed value on the server and
stores them together. Values apply right away in every process that serves the
installation. When two owners edit at once, the second save is refused and the
screen shows the current values to review.

The values are stored in `configuration.json` beside the database
(`data/configuration.json` by default), never in a user profile folder. A value
that Settings never saved keeps its default below. If the file cannot be read
or written, the screen reports its path.

| Tab | Setting | Default | Range |
| --- | --- | --- | --- |
| General | Installation name, default language | `Gravewright`, `en` | stored with the host preferences |
| Tables | Join codes | on | |
| Tables | Default join code lifetime / longest lifetime | 168 h / 720 h | 1–8760 h; the default cannot exceed the longest |
| Tables | Most uses of one join code | 1000 | 1–100000 |
| Tables | Campaign snapshots / snapshots kept per campaign | on / 20 | 1–500 |
| Tables | Days of administrative history | 180 | 1–3650 |
| Table and realtime | Tokens created at once | 50 | 1–500 |
| Table and realtime | Keep unseen tokens on the server | on | When off, tokens behind walls or in the dark reach every browser and the GM sees a warning. [How it decides](architecture.md#which-tokens-a-player-receives) |
| Table and realtime | Markers per scene | 500 | 1–10000 |
| Table and realtime | Saved measurements per player | 50 | 1–1000 |
| Table and realtime | Commands per second / burst per connection | 20 / 40 | 1–1000 / 1–5000 |
| Uploads | Journal images / journal PDFs / character sheet PDFs | 10 / 25 / 10 MB | 1–1024 / 1–2048 / 1–1024 MB |
| Uploads | Map images | 51200 MB | 1–102400 MB; other map limits still apply |
| Maps | Largest map image | 64000000 px | 1000000–1000000000 px |
| Maps | Map preparation | Automatic | Automatic, libvips, Pillow |
| Maps | Map tile quality | 0 (lossless) | 0–100 |
| Maps | Most tiles per map | 4096 | 1–65536 |
| Map Builder | Map width and height | 400 cells | 50–1000 cells |
| Map Builder | Generated scene size | 64000000 px | at most the largest map image |
| Map Builder | Floors, walls, doors and objects per project | 8000 | 500–20000 |
| Map Builder | Lights, effects and regions per project | 20000 | 1000–50000 |
| Map Builder | Images per project / layers per project | 1024 / 64 | 64–4096 / 8–256 |
| Map Builder | Objects per procedural map | 5000 | 500–20000; at most the objects per project |
| Network | Only these addresses | empty (any address) | up to 64 domains or IP addresses |
| Security | Sign-in attempts per address / attempt window | 30 / 300 s | 3–1000 / 10–86400 s |
| Assistant | Time per assistant request | 600 s | 10–3600 s |
| Diagnostics | Table renderer diagnostics | off | |
| Diagnostics | Detailed action logging | off | Applies without restarting; use temporarily for diagnosis |
| Diagnostics | Log slow realtime handlers / slow database writes | 500 / 250 ms | 0–60000 ms; 0 turns the warning off |

Byte sizes use 1 MB = 1024 × 1024 bytes. The Map Builder work budgets (floor
shape points, paint and terrain brush work, saved document size) grow in
proportion to the scene size and object count chosen here; the saved document
never exceeds one request body (8 MiB).

The slow-realtime warning (`gravewright.realtime.metrics`) reports queue wait
and run time with SQL, frame and byte counts, never payloads. The slow-database
warning (`gravewright.database`) names the realtime operation and the project
code that opened the transaction, with lock, commit and SQL times; a statement
appears only as its verb and table. SQLite lock errors are always logged.

Enable **Settings → Diagnostics → Detailed action logging** to record fast and
slow server operations while reproducing a problem. Saving takes effect on open
connections too; disabling stops detailed output. The underlying setting is
`GRAVEWRIGHT_ACTION_LOG_ENABLED`, off by default and independent of the slow-warning
thresholds. In the native application, `data/logs/server.log` contains timestamped
`INFO gravewright.actions: Action` lines with one JSON object per completed
operation; console output also appears in the launcher log. The server log retains
its 5 MiB rotation and three backups. Direct source hosting writes these entries
to the server console.

Entries include a unique diagnostic `trace_id`, start time, operation type,
available table/user/connection/request/scene UUIDs, queue and processing time,
SQL counts/time, outgoing frame sizes and outcome. HTTP entries identify the
resolved endpoint and status; resource synchronization identifies the built-in
resource; change deliveries identify the projections refreshed. Common native
command actions are allowlisted; other action values are recorded as `unknown`.
Slow database warnings carry the same trace ID when a diagnostic action is active.
`completed` means the handler returned, not proof that the browser rendered it.
Normal disconnects, rejected replies, failures and cancellation are distinguished.
HTTP diagnostics preserve native synchronous and ASGI execution. Client
disconnection propagates cancellation without converting it into a server error;
SQL counts are collected on the database connection that executes each query.

Dice entries summarize initial dice by number of sides, total generated dice,
repeat count and whether the result was replayed. For `99d100`, `dice` is
`{"100":99}`. Claim, evaluation and persistence timings separate engine work
from database waits. Expressions, labels, die faces, totals, chat text, request
bodies, URL parameters and credentials are excluded. This is server diagnosis,
not a gameplay transcript or a measurement of browser animation/FPS. HTTP timing
ends when the response is created, before any streaming body finishes sending.

## Server environment variables

These variables are read from the process environment (or `.env`, when added
there). The Runner sets the storage paths itself; people who host the server
may change them.

| Variable | Default | Purpose |
| --- | --- | --- |
| `DJANGO_DEBUG` | `true` | Django debug mode. `false` requires `DJANGO_SECRET_KEY` and `GRAVEWRIGHT_REDIS_URL`; the Runner always runs with `false` and in-process realtime |
| `GRAVEWRIGHT_DATABASE` | `data/gravewright.sqlite3` | SQLite file; `:memory:` is supported. Settings are stored beside it |
| `GRAVEWRIGHT_MEDIA_ROOT` | `data/media` | Private uploads and installed packages |
| `GRAVEWRIGHT_MODULES_ROOT` | `GRAVEWRIGHT_MEDIA_ROOT/modules` | Installed module archives and extracted packages |
| `GRAVEWRIGHT_CONTENT_ROOT` | `data/vtt/compendiums` | Disk content collections; the Runner uses its data folder's `compendiums/` |
| `GRAVEWRIGHT_API_MODULES_ROOT` | `extensions/api` | Browser module sources |
| `GRAVEWRIGHT_DJANGO_MODULES_ROOT` | `extensions/django` | Trusted Django apps; added to `sys.path` when it exists |
| `GRAVEWRIGHT_SERVER_APPS` | empty | Comma-separated import paths of trusted Django apps added to `INSTALLED_APPS` |
| `GRAVEWRIGHT_SERVER_APP_PATHS` | empty | Extra package roots for those apps (`:` on Linux/macOS, `;` on Windows) |
| `GRAVEWRIGHT_REDIS_URL` | empty | Channels Redis URL; empty uses in-process delivery, allowed only in debug mode |
| `GRAVEWRIGHT_AUTOMATION_WORKER_ENABLED` | `true` | Run the [Blueprint Delay worker](#blueprint-delay-worker) |
| `GRAVEWRIGHT_RELEASES_REPOSITORY` | `Gravewright/gravewright` | owner/repo used for release discovery; empty leaves it unconfigured |
| `GRAVEWRIGHT_RUNNER_ROOT` | `data/runner` | Managed tools, environments, caches and temporary files |
| `GRAVEWRIGHT_CONTAINER` | unset | `1`, `true` or `yes` labels the install format in release discovery |
| `DJANGO_SETTINGS_MODULE` | `config.settings` | Python settings module |

Relative paths resolve against the installation root, and `~` expands to the
service user's home.

## Older `.env` files

Earlier versions kept every setting in `.env`. When the Runner starts, it
shrinks such a file:

1. Lines that Settings now holds are copied into `configuration.json`, unless
   Settings already has a value. The installation name and language are kept
   for **Settings → General**. Byte limits written in bytes keep their size.
2. Lines that no longer do anything are dropped (see below), and so are storage
   paths that hold their default.
3. The previous file is saved as `data/.env.before-settings-<date>` and `.env`
   is rewritten from the short template. Lines it could not convert, custom
   storage paths and unknown lines are kept at the end, and still apply.

A server started without the Runner keeps applying the old lines until the
owner saves the same setting in Settings. The Settings screen lists the lines
that can be deleted.

These lines no longer do anything:

| Lines | Now |
| --- | --- |
| `GRAVEWRIGHT_HOST`, `DJANGO_ALLOWED_HOSTS`, `GRAVEWRIGHT_PUBLIC_ORIGIN`, `GRAVEWRIGHT_ALLOW_TUNNELS`, `TRUSTED_PROXIES`, `DJANGO_SECURE_COOKIES` | [Open network](#network) on every interface |
| `APP_NAME`, `DEFAULT_LOCALE`, `PRIVACY_ENABLED` | Settings → General and Privacy |
| `CAMPAIGN_CLONE_ENABLED`, `CAMPAIGN_EXPORT_ENABLED`, `TARGETED_HANDOUTS_ENABLED`, `ADMINISTRATIVE_AUDIT_ENABLED`, `COMMAND_PALETTE_ENABLED`, `LOBBY_READY_CHECK_ENABLED`, `DYNAMIC_LIGHTING_ENABLED`, `FOG_REQUIRE_EXPECTED_VERSION` | Always on |
| `JOIN_CODE_MIN_EXPIRES_HOURS`, `JOIN_CODE_REDEEM_MAX_ATTEMPTS`, `JOIN_CODE_REDEEM_WINDOW_SECONDS` | 1 hour; 10 attempts per 600 seconds |
| `DATABASE_POOL_TIMEOUT`, `DATABASE_ECHO`, `DATABASE_JOURNAL_MODE` | 30-second lock wait, no SQL echo, WAL journal |
| `WS_MAX_MESSAGE_MB`, `GRAVEWRIGHT_REALTIME_PROJECTION_CONCURRENCY` | 64 KiB per socket message; 2 heavy projection reads per event loop |
| `SCENE_VIEWPORT_MAX_*_CHUNKS`, `FOG_MAX_*` | 16 × 16 chunks (256 in area); 64 fog operations, 128 points, coordinates within 100000 |
| `GRAVEWRIGHT_MAP_PILLOW_MAX_PIXELS`, `MAP_IMAGE_MAX_WIDTH`, `MAP_IMAGE_MAX_HEIGHT` | 64 million pixels for Pillow; 500000 pixels per side |
| `GRAVEWRIGHT_ASSISTANT_CLAUDE_COMMAND`, `GRAVEWRIGHT_ASSISTANT_CODEX_COMMAND` | The CLI is found on PATH, then `~/.local/bin` |

## Network

The server listens on every network interface at `GRAVEWRIGHT_PORT`. It answers
any address: `localhost`, the computer's address on the local network, a domain,
a tunnel or a reverse proxy, over HTTP or HTTPS. **Settings → Network** shows
the addresses players on the same network can open.

Requests still have to come from the page that the VTT served:

- Forms and API calls carry a CSRF token tied to the session.
- A WebSocket is accepted only when the browser's `Origin` has the same host and
  port as the request, and a page served over HTTP cannot open a socket that
  arrived over TLS. Forwarded host headers cannot change this check.
- Cookies are marked `Secure` on every HTTPS response, so the same installation
  can be used over HTTP on the local network and over HTTPS through a tunnel.

**Settings → Network → Only these addresses** restricts the installation to some
domains or IP addresses, one per line; `*.example.com` accepts every subdomain
of `example.com`. Other addresses get an error page and their sockets are
refused. This computer (`localhost`, `127.0.0.1`, `::1`) is always accepted, so
a wrong list never locks the owner out.

A proxy or tunnel agent on this computer or on a private network (`127.0.0.0/8`,
`::1`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `fc00::/7`) may report
HTTPS with a single `X-Forwarded-Proto` header and the client address with
`X-Forwarded-For`; the [ASGI proxy adapter](../../config/proxy.py) ignores
those headers from any other peer, and duplicate or comma-separated schemes.
When a tunnel sends no scheme header, a browser `Origin` that matches the exact
Host establishes it. See [deployment](deployment.md) for proxies, Redis and
storage.

## Blueprint Delay worker

The ASGI host starts the Delay worker automatically. Daphne uses its reactor
startup/shutdown hooks, including normal Runner execution; other ASGI hosts must
deliver lifespan startup/shutdown events. Importing Django or running a management
command does not start a scheduler. The worker checks due database rows every
250 ms, processing at most 20 per pass; actual execution can be later under load
or after downtime. It does not require connected browsers, HTTP polling, Redis
jobs or a separately launched process.

Pending waits live in the configured SQLite database and survive a server
restart. `GRAVEWRIGHT_AUTOMATION_WORKER_ENABLED=false` disables processing for
that process without discarding the queue. Scene-level **Pause automation**
instead holds only that scene's waits until resume. The updater's existing
managed maintenance flag holds the queue through health verification until the
update is committed or rolled back. Apply the normal migrations
before starting the host; the worker reports database failures in server logs
and retries, rather than treating them as successful executions. See
[Persistent Delay](map-builder.md#persistent-delay) for cancellation and copying.

## Map tiling and large images

**Settings → Maps → Largest map image** is the exact map pixel limit. Pillow's
header guard is raised to at least that value, so it does not impose an unrelated
lower limit. Exceeding either guard reports a pixel-limit error. The upload size,
500000 pixels per side and tile-count limits still apply.

**Map preparation** set to Automatic uses libvips when available and otherwise
Pillow. Pillow always selects Pillow; libvips can be saved only when libvips is
installed. The default dependencies and native installers do not select the
optional `vips` extra. For a source environment, install it with:

```bash
uv sync --locked --extra vips
```

For a native Runner, install into the Python environment named by its generated launcher; the checkout's `.venv` may be a different environment. Keep `--extra vips` on subsequent dependency syncs. A plain exact `uv sync`, a native reinstall or preparation for a managed core update selects the default dependencies and can remove or omit the extra. Check availability again after those operations; choosing libvips in Settings does not install it.

Pillow decodes the entire map, so it prepares maps of at most 64 million pixels
even when the largest map image is higher; larger maps need libvips. This bounds
accepted image size, not resident memory: decoding, orientation, resampling and
codecs also allocate memory. Libvips streams ordinary maps in strips, but
formats, codecs and EXIF rotations can require additional memory and temporary
disk space.

Only one map pyramid is generated at a time per server process, including decoding. Separate workers can still process maps concurrently. Both engines produce WebP tiles, lossless by default, with the same 512-pixel layout and partial edge tiles; reduced levels can differ because the resampling filters differ.

**Map tile quality** allows lossy compression to reduce tile transfer sizes,
which can help tables served over a slow upload link. 0 (the default) keeps
lossless tiles. A whole number from 1 to 100 encodes the tiles of uploaded,
imported and Map Builder maps as lossy WebP of that quality; transparency is
kept. Solid-color maps stay lossless. The setting applies to maps prepared after
saving it; existing tiles are not re-encoded. Compare the size and appearance of
a representative map before choosing a value: even 100 uses lossy encoding.

Native tiling stages the source image and generated tiles under installation-root `data/runner/tmp/`. An explicit `GRAVEWRIGHT_RUNNER_ROOT` changes the tool root, and a Django `FILE_UPLOAD_TEMP_DIR` override takes precedence for tiling scratch space; relative paths resolve against the installation root. The directory must be writable and have room for the source, staged tiles and any codec spill files while final tiles are saved to media storage. Storage or native generation failures remain server errors, and already saved tiles are removed if the upload fails. See [deployment](deployment.md) for synchronous upload timeouts and capacity planning.

The HTTP content security policy permits same-origin generic resource requests, including Firefox source inspection. Scripts, styles, images, fonts, media and connections retain their explicit directives. Objects, frames, child browsing contexts and manifests are denied explicitly; workers are limited to the same origin.

## Settings fixed in code

| Setting | Current behavior |
| --- | --- |
| `DATABASES.default.TEST.NAME` | `data/test-gravewright.sqlite3`, regardless of `GRAVEWRIGHT_DATABASE` |
| `GRAVEWRIGHT_HEARTBEAT_SECONDS` / `GRAVEWRIGHT_PRESENCE_TTL` | 5-second heartbeat / 20-second presence TTL |
| `DATA_UPLOAD_MAX_MEMORY_SIZE` | 8 MiB for Django request-data handling; not a universal uploaded-file byte cap |
| `SESSION_COOKIE_AGE` | 12 hours; session data is stored in the database |
| `TIME_ZONE` | `America/Sao_Paulo`, with timezone-aware datetimes |
| `STATIC_ROOT` | Source-root `staticfiles/`; the Runner uses its state directory's `staticfiles/` |
| `MAILERS.default` | Console email backend |

Authentication bodies are separately limited to 16 KiB in middleware. Archive imports/exports have limits in `gravewright/administration/archives.py`. Map uploads have independent byte, decoded-image and generated-tile bounds. Check the owning code before assuming one limit governs every path.

## Host preferences

`gravewright.administration.preferences` stores the installation name, default
language, update channels and privacy content in the `HostSettings` singleton,
edited in **Settings → General** and **Privacy**. English is built in; the
other languages come only from installed, compatible language packages. The
native installer installs the official Translator when `pt-BR` or `es` is chosen;
without a connection it continues in English and tries again on the next start.
Each user's own language choice in Profile takes precedence over the default
language. A saved choice whose package is missing shows English and is kept.
Privacy texts nobody edited follow the reader's language. Snapshot and audit retention are enforced by the
operations that create them, not by a background scheduler.

## Installation-local runtime storage

Default state remains inside the extracted project: `data/` for the database,
Settings (`configuration.json`), logs, locks, collected assets and content
collections; `data/runner/` for managed tools, environments, caches and
temporary files; `data/updates/` for update transactions and recovery. The
native launcher and private Python services configure their child-process storage before
launching tools. No default selects configuration or an active release from
AppData, HOME, XDG or macOS Library directories.

The native [Windows](windows-runner.md), [Linux](linux-runner.md) and
[macOS](macos-runner.md) application prepares configuration inside the installation
and preserves existing paths. If `.env` is missing, private preparation creates
it with a new secret. Normal configuration uses launcher and VTT Settings.
Explicit developer/maintenance overrides retain their semantics:
`GRAVEWRIGHT_RUNNER_ROOT` selects tools/caches without relocating the database or
uploads; relative paths start at the installation root. An unwritable directory
is an error, never a fallback to shared user profiles. Internal uv/npm commands
use [local tool storage](upgrading.md#local-tool-storage).
