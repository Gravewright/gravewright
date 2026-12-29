# Deployment and backups

[Documentation](../README.md) · [Português](../pt-BR/deployment.md)

This is a technical reference for developers and server administrators: proxies,
storage, diagnostics and internal recovery. Installation, configuration and
operation for playing use the [native application](launcher.md). See
[Windows](windows-runner.md), [Linux](linux-runner.md) or [macOS](macos-runner.md)
and read [upgrading and recovery](upgrading.md) before updating to 0.5.2.

## Network, HTTPS and WebSockets

Gravewright listens on every network interface at `GRAVEWRIGHT_PORT` and answers any address: a domain, an IP address on the local network, a tunnel or a reverse proxy. Pages, forms and sockets must still come from the address that served them: CSRF tokens are tied to the session, and [SameOriginWebSocketMiddleware](../../gravewright/realtime/security.py) accepts a socket only when the browser's `Origin` has the same host and effective port as the request, and refuses an HTTP page opening a socket that arrived over TLS. This also works with Daphne **4.2.3**, whose WebSocket scope omits `scheme`. The installation owner can restrict the accepted addresses in **Settings → Network**; this computer is always accepted. See [configuration](configuration.md#network).

Behind a TLS-terminating reverse proxy or tunnel agent, [TrustedProxySchemeMiddleware](../../config/proxy.py) restores the HTTP/HTTPS or WS/WSS scheme before the ASGI router handles the request. It accepts exactly one `X-Forwarded-Proto: http` or `https` header only when the socket peer is on this computer or a private network (`127.0.0.0/8`, `::1`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `fc00::/7`). Untrusted, duplicate, comma-separated or malformed values leave the original scheme unchanged. This lets Django recognize HTTPS for CSRF checks, and cookies are then marked `Secure`.

Table WebSockets still require a valid matching browser origin, a valid session and campaign authorization. Keep Daphne's port reachable only by the proxy when the installation must be reached through it alone, or list the public domain in **Settings → Network**.

## Runtime configuration

Run from a versioned source checkout as an account that can write the configured database and private storage. Use a persistent, private `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false` and a Redis URL. Installation settings, including the accepted addresses, are edited in the VTT by the owner and stored in `configuration.json` beside the database.

Before invoking uv, configure [installation-local tool storage](upgrading.md#local-tool-storage) in the same shell. Generate a secret locally and put it in protected configuration, preserving it across restarts:

```bash
uv run --locked python -c 'import secrets; print(secrets.token_urlsafe(64))'
```

Do not paste the generated value into an issue, commit or shared log. See [configuration](configuration.md) for limits, paths and environment precedence.

```bash
uv sync --locked --no-dev
uv run --locked --no-dev python manage.py migrate --noinput
uv run --locked --no-dev python manage.py collectstatic --noinput
uv run --locked --no-dev python manage.py check --deploy
uv run --locked --no-dev daphne -b 127.0.0.1 -p 3000 config.asgi:application
```

These commands assume production values have already been set and storage directories exist. `check --deploy` can report settings requiring an operator decision. It reports the session and CSRF cookie `Secure` flags and HSTS as unset: Gravewright marks cookies `Secure` on each HTTPS response, and HSTS belongs on the TLS endpoint (see the Nginx example). Verify the public endpoint as described below as well. The last command binds plain HTTP to loopback behind the TLS proxy. Normal `main.py` execution starts the managed supervisor and Daphne; `main.py --dev` invokes Django's development `runserver`. Direct Daphne execution above leaves process supervision and upgrades to the operator. `config.wsgi` cannot serve WebSockets. Keep Daphne's `--websocket-max-message-size` at its 1 MiB default or higher: realtime messages over 512 KiB travel in parts that fit within it (see [architecture](architecture.md#commands-retries-and-revisions)).

## Nginx reverse proxy

For Nginx and Daphne on the same host, configure these values in protected application configuration, together with your private `DJANGO_SECRET_KEY`:

```dotenv
DJANGO_DEBUG=false
GRAVEWRIGHT_REDIS_URL=redis://127.0.0.1:6379/0
```

To accept only the public domain, add `vtt.example.com` in **Settings → Network → Only these addresses** after the first sign-in.

Use the loopback Daphne command above **without `--proxy-headers`**. That option rewrites the socket peer before Gravewright checks it and conflicts with application-managed proxy trust. Forwarded client addresses and schemes are trusted only from peers on this computer or a private network, which covers a proxy on the same host or in a container network. Keep Daphne's upstream port private, so that only the proxy can connect to it.

The following Nginx example belongs inside its `http` context. Replace the domain, existing certificate/key files and absolute checkout path before enabling it. The 100 MiB request-body limit is an example operational limit; size it for your uploads and server capacity. The TLS directives and WebSocket upgrade handling follow the [Nginx HTTPS guide](https://nginx.org/en/docs/http/configuring_https_servers.html) and [WebSocket proxy guide](https://nginx.org/en/docs/http/websocket.html).

```nginx
map $http_upgrade $gravewright_connection_upgrade {
    default upgrade;
    ''      close;
}

server {
    listen 80;
    server_name vtt.example.com;
    return 308 https://vtt.example.com$request_uri;
}

server {
    listen 443 ssl;
    server_name vtt.example.com;

    ssl_certificate /etc/letsencrypt/live/vtt.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/vtt.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;

    client_max_body_size 100m;

    location /static/ {
        alias /srv/gravewright/staticfiles/;
    }

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $gravewright_connection_upgrade;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header Forwarded "";
        proxy_set_header X-Forwarded-Host "";
        proxy_set_header X-Forwarded-Port "";
        proxy_buffering off;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
        add_header Strict-Transport-Security "max-age=31536000" always;
    }
}
```

`Host $http_host` preserves the browser-facing port; Nginx passes `Origin` through unchanged. The proxy overwrites the trusted forwarding values rather than appending client-supplied data. See [Nginx proxy header configuration](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_set_header). For a public port other than 443, include it in the TLS listener and redirect target; `Host $http_host` passes it on, so origins keep matching. Add HSTS only for a domain that is never served over plain HTTP.

Nginx handles the HTTP-to-HTTPS redirect; this checkout does not enable Django's global SSL redirect. Install a valid certificate and arrange renewal, validate the configuration with `nginx -t`, then reload Nginx through your service manager. After configuration changes, verify login, Secure session/CSRF cookies, the HSTS header from the proxy and an authenticated table connection with status `101` over WSS. Check two browser sessions and rejection of a foreign WebSocket origin. The automated direct-TLS and proxy regression is documented in [testing](testing.md).

## Static files and private storage

Serve `/static/` from the `staticfiles/` directory produced by `collectstatic`. Runtime app assets, including frontend modules served by custom views, still need their corresponding application routes. With debug disabled, Django does not automatically serve collected files through the development static handler.

Keep `MEDIA_ROOT` private: uploaded maps, PDFs, journal files, audio, cards and installed module packages are served by guarded routes. A public `/media/` alias would bypass these checks. Back up private storage together with the database, including attachments retained by deleted journal history. Optional disk compendium collections in the configured `GRAVEWRIGHT_CONTENT_ROOT` need backup too: standard settings default to `data/vtt/compendiums/`, while the native runtime uses `data/compendiums/`.

Configure upstream upload limits and timeouts explicitly for your deployment. The default map byte limit is 50 GiB, while decoded-pixel, dimension and tile limits apply separately; a high accepted byte limit does not imply that the server can process such a file within available memory.

### Large map uploads

Map generation remains synchronous within the upload request. It runs outside the event loop, but a large map or time spent waiting for another map can exceed a reverse proxy's response timeout. Size `proxy_read_timeout` for observed upload processing times; the example's `300s` is not a guarantee for every image. A proxy timeout can disconnect the uploader while the server continues processing, so check the scene list before retrying.

For larger maps, install the optional libvips dependencies into the environment that runs the server and raise **Settings → Maps → Largest map image** only as needed. In the source deployment commands above, use `uv sync --locked --no-dev --extra vips`; retain the extra on later syncs. The native installers and managed update preparation select default dependencies without this extra. Choose **Map preparation → libvips** only after installing it; Settings rejects unavailable libvips. **Automatic** falls back to Pillow, whose separate ceiling is 64 million pixels. See [configuration](configuration.md#map-tiling-and-large-images) before increasing either ceiling.

Generation is serialized per process; multiple ASGI workers can still add their memory and disk use. Libvips streams ordinary maps, while rotations and some codecs require additional resources. Reserve writable installation-local `data/runner/tmp/` space for the encoded source, the complete staged tile set and native spill files, in addition to final media storage. Explicit Runner-root or Django upload-temp overrides retain their documented precedence. Measure representative formats, transparency and orientations on the intended server before raising limits; this change does not add background jobs or a global memory quota.

## Persistent Blueprint waits

The ASGI application starts a database-backed Delay worker automatically when
Daphne's reactor starts. This includes the native application launch; no separate
worker command or browser connection is needed. Other ASGI hosts must enable
lifespan startup/shutdown. WSGI does not supply this lifecycle. Standard Django
management commands do not start the worker. The existing managed updater
maintenance flag holds the queue during server health verification until the
update is committed or rolled back.

Apply migrations before startup. Pending continuations live in the same private
database as the scene, survive process restarts and become eligible when their
deadline passes. A scene's paused automation keeps them pending until resumed.
The worker checks at 250 ms intervals in batches of 20; timing is subject to load
and availability. Shutdown waits for the current transaction to finish. If a
process ends during a transaction, its uncommitted continuation remains pending
for a later claim. Check server logs for database failures and the GM's
**Automation → Waiting** view for pending work.

Every ASGI process may run its own worker; database transactions serialize
claims and effects, preventing duplicate application across competing workers.
`GRAVEWRIGHT_AUTOMATION_WORKER_ENABLED=false` disables that process's worker
without deleting waits. Campaign exports, snapshots and clones omit pending
continuations; a full database backup includes them. A restored database can
therefore resume overdue work on startup. Use the disabled-worker setting while
inspecting a recovery copy before intentionally enabling its automation. See
[configuration](configuration.md#blueprint-delay-worker) and
[Persistent Delay](map-builder.md#persistent-delay).

## Multiple processes

All workers need the same database, media files, secret, module trust configuration and Redis channel layer. Standard server settings require `GRAVEWRIGHT_REDIS_URL` with debug disabled, even for one process. The dedicated local runner is a separate profile and cannot be used for this deployment. In-memory Channels cannot exchange events between workers.

SQLite is the configured database engine and uses `IMMEDIATE` transactions. Its write-ahead log (`DATABASE_JOURNAL_MODE=wal`, the default) lets readers continue while a writer commits; writers still take turns. A transaction that holds the write lock, or waits for it, for `GRAVEWRIGHT_DATABASE_SLOW_MS` or longer logs a `gravewright.database` warning naming the operation and the code that opened it, so the writer behind other operations' waits can be found in the server log. WAL keeps `-wal` and `-shm` files beside the database: they are part of it, so keep them with the database file whenever it is copied or moved, and never delete them while a server runs. WAL needs a local filesystem; for a database on a network folder set `DATABASE_JOURNAL_MODE=delete`. Redis provides event delivery, not a replacement database or durable record of gameplay. Multiple ASGI processes still share SQLite's write contention; the source does not supply a PostgreSQL configuration or claim horizontally distributed storage support. Size deployments based on observed workloads.

Use a service manager to supervise ASGI and Redis, retain logs, and shut down gracefully. Test two browser sessions, player/GM visibility, uploads, WebSocket reconnection and worker restarts after any hosting change.

## Backups and restoration

Campaign exports are portable content packages; snapshots are campaign recovery points. Complete exports, clones and snapshots include clocks, clues, session preparation, timeline events, dashboard metadata, journal history/trash with retained attachments, and what modules keep at the table (`api.storage.table` and their collections). Portable imports remap references and do not create campaign members or restore source-user permissions. Snapshots restore dashboards only for current GMs. Older archives without preparation metadata or module data preserve what the target already has. See [campaign management](campaign-management.md) for selection and dashboard rules and [archives.py](../../gravewright/administration/archives.py) for the content graph.

Neither format is a full instance backup: user accounts, host settings, installed packages, each user's module storage, command receipts and pending Blueprint waits are outside portable content packages. A full database/media backup includes them. Trashed attachments still consume private storage until released by history cleanup; do not prune those files manually.

For a consistent full backup:

1. Stop application writes, including every ASGI process and any maintenance process.
2. Copy the configured SQLite database and associated journal/WAL files if present, the Settings file `configuration.json` beside it, all private media, optional content collections, and required configuration/trust-key files. A SQLite backup operation is also suitable for the database, but it must be coordinated with the media snapshot.
3. Keep the matching source version, lock file and licenses with the backup record. Protect secrets separately and restrict access to the backup.
4. Restore into a separate directory first, with the same configuration paths adjusted for that environment. Verify login, a campaign, representative uploads and installed modules before switching traffic.

Do not copy only `db.sqlite3` in the source root or restore older code over a newer migrated database. Test a rollback using a matching database/media backup rather than assuming migrations can be reversed.

## Updates and optional services

Core update discovery uses `GRAVEWRIGHT_RELEASES_REPOSITORY`, defaulting to `Gravewright/gravewright`; an empty value disables it. Compatible Django release artifacts require SHA-256 metadata. After the required transition to the native runtime, managed installations can apply compatible updates from Administration, including file replacement, migrations, restart and recovery. Direct ASGI deployments require operator-managed upgrades.

Marketplace configuration uses an HTTPS catalog and a local file of trusted Ed25519 public keys. An empty URL leaves online discovery unconfigured. Review module authors and code before installation because modules execute on the application's origin. See [modules](modules.md).

Mail currently uses Django's console backend. Privacy text and publication settings are operator-managed content; enabling a flag does not supply a completed privacy policy or an operational email service. Dependency, Redis-server, browser and container-image licenses must also be considered for the actual distributed deployment; see [third-party notices](../../THIRD_PARTY_NOTICES.md).

### In-app updates on Windows, Linux and macOS

The first transition from 0.4.0 or earlier to 0.4.1 requires the complete platform
package with a coordinated backup and preservation of data: the old updater
requires the removed public installers. Follow [upgrading](upgrading.md).
After that transition, start through the native launcher. Its private Python
runtime enables update and recovery supervision without generated Runner
launchers. Code updates preserve the graphical binary; replacing it requires
the complete platform package with the application closed.

Use Administration → Updates → **Install update** on all three
platforms. The interface controls download, SHA-256 validation, isolated
locked dependencies, backup, migrations, restart and failure recovery.
The progress modal shows the confirmed stage and elapsed time. Download
percentages use received bytes; other stages use an activity indicator.
Keep the native launcher open during installation. Active table connections briefly
disconnect during the swap; connection checks become less frequent while
the server is unavailable, and pause when the page is hidden or offline.
The page reloads after the server confirms that the target version is running.

Releases require a higher version, the supervisor files, and a
`Gravewright-VERSION-django.zip` asset with a GitHub SHA-256 digest. The default
repository is `Gravewright/gravewright`; an explicitly empty value disables
discovery. The legacy initial `0.1.0-alpha.0` release predates the supervisor;
that old installation must first receive the updated launcher to support
in-app installation.

The published 0.1.1 package also uses the earlier supervisor. After updating it
to 0.1.2 from Administration, stop the old launcher, extract the new ZIP over the
original source folder and run its installer with the same personal data directory.
This one-time launcher replacement enables Django activation and the new file
replacement workflow. Preserve the personal data and `updates` directory.

Updates replace application files in the original project folder, including private Python services and assets, and remove obsolete code. Local `.env`, Python environments, caches and persistent data/extension directories are preserved. New dependencies are prepared in isolation before the replacement.

**Keep a .old copy for rollback** is checked by default. After success, the updater's `retained/` directory holds the previous code and matching data snapshots under `.gravewright-rollback`. The folder is named after the installation directory, for example `data/updates/retained/gravewright.old` for a native installation extracted as `gravewright`; collisions add a unique identifier. Normal `main.py` uses `data/updates/<installation-hash>/retained/` instead. Use the actual path recorded by your installation, rather than constructing it from the target release version. Unchecking removes the temporary recovery copy after success. Temporary recovery is always retained during installation: migration, file replacement or startup failures restore code, launchers and data. Interrupted transactions recover at next launch.

For internal maintenance only, stop the VTT through the launcher and use the
recorded installation Python to restore a retained copy. This is a developer
recovery procedure, not an application launch or installation command:

```bat
"PATH_TO_PYTHON\python.exe" -X utf8 scripts\rollback_update.py "data\updates\retained\gravewright.old"
```

Restoration also returns the database and media to the backup's point in time, discarding later changes. Keep updater state and environments together with the `.old` copy: it references the previous Python. Dirty Git checkouts remain protected. Never run another server against the same database during an update or restoration.

Native runtime updates live in the extracted project's `data/updates/` directory.
`main.py` also keeps its managed state under the project's `data/updates/` on
Windows, Linux and macOS. No default updater state is shared through AppData,
HOME or XDG directories. Preserve `data/` and reserve disk space for environments
and retained backups.

The `Automatic updates` workflow runs native Windows/Linux/macOS tests. Run
`uv run python tests/e2e/automatic_updates.py` and the same command with
`--runner` for isolated HTTPS upgrades and deliberate migration/startup failures.
