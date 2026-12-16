"""Django transport for browser packages and trusted server app packages."""

import json
import asyncio
import mimetypes
from contextlib import nullcontext
import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, JsonResponse, StreamingHttpResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from gravewright.accounts.views import read_json
from gravewright.administration.views import audit, owner
from gravewright.campaigns.models import Membership
from gravewright.campaigns.services import get_campaign
from gravewright.campaigns.views import authenticated

from .models import ContextLease, Package
from .packages import (
    MAX_ARCHIVE,
    MarketplaceConfigurationError,
    ModuleFailure,
    compatible,
    host,
    package_type,
    safe_path,
    trusted_keys,
)
from scripts.gravewright_runner import (
    DEFAULT_MARKETPLACE_URL,
    RunnerError,
    install_default_marketplace,
)

# A mount lease lasts this long. Calls extend it only during its second half, so a
# lease in use never expires while ordinary calls cost no write.
CONTEXT_LEASE = timedelta(minutes=30)


def module_directory():
    return str(settings.GRAVEWRIGHT_MODULES_ROOT or Path(settings.MEDIA_ROOT) / 'modules')


class HTTPSRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).scheme != "https":
            raise ModuleFailure("permission_denied")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, limit, progress=None):
    """Fetch a bounded catalog/archive while keeping redirects on HTTPS."""
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
        ):
            raise ValueError()
        parsed.port  # Validate an explicitly configured port before opening a socket.
    except ValueError:
        raise ModuleFailure("invalid_data") from None
    try:
        with build_opener(HTTPSRedirects()).open(
            Request(url, headers={"User-Agent": "Gravewright-Marketplace/1"}),
            timeout=30,
        ) as response:
            length = response.headers.get('Content-Length', '')
            total = int(length) if length.isdecimal() and int(length) <= limit else None
            chunks, received = [], 0
            while chunk := response.read(min(64 * 1024, limit + 1 - received)):
                chunks.append(chunk)
                received += len(chunk)
                if progress:
                    progress(received, total)
                if received > limit:
                    break
            raw = b''.join(chunks)
        if len(raw) > limit:
            raise ModuleFailure("invalid_data")
        return raw
    except ModuleFailure:
        raise
    except Exception:
        raise ModuleFailure("unavailable") from None


def catalog_url():
    """Validate local configuration without contacting the publisher."""
    url = settings.GRAVEWRIGHT_MARKETPLACE_URL
    if not url:
        raise MarketplaceConfigurationError("marketplace_catalog_missing")
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
        ):
            raise ValueError()
        parsed.port
    except ValueError:
        raise MarketplaceConfigurationError("marketplace_catalog_invalid") from None
    return url


def missing_keys_code():
    return (
        "marketplace_keys_empty"
        if settings.GRAVEWRIGHT_MARKETPLACE_KEYS_FILE
        else "marketplace_keys_missing"
    )


def catalog(engine):
    """Validate the configured publisher catalog and apply its signed revocations."""
    url = catalog_url()
    if not engine.keys:
        raise MarketplaceConfigurationError(missing_keys_code())
    try:
        rows = json.loads(download(url, 2 * 1024 * 1024))
    except (ValueError, RecursionError):
        raise ModuleFailure("invalid_data") from None
    if not isinstance(rows, list) or len(rows) > 5000:
        raise ModuleFailure("invalid_data")
    seen = set()
    for record in rows:
        engine.verify(record, require_compatible=False)
        identity = (record["id"], record["version"])
        if identity in seen:
            raise ModuleFailure("invalid_data")
        seen.add(identity)
    for record in rows:
        if record.get("status") == "revoked":
            engine.revoke(record)
    return rows


@require_GET
@owner
def marketplace_status(request):
    errors = []
    try:
        catalog_url()
    except MarketplaceConfigurationError as error:
        errors.append({"field": "catalog", "code": error.code})
    try:
        if not trusted_keys():
            raise MarketplaceConfigurationError(missing_keys_code())
    except MarketplaceConfigurationError as error:
        errors.append({"field": "keys", "code": error.code})
    return JsonResponse(
        {
            "catalogConfigured": not any(e["field"] == "catalog" for e in errors),
            "trustedKeysConfigured": not any(e["field"] == "keys" for e in errors),
            "ready": not errors,
            "errors": errors,
            "sdk": "1.0.0",
        }
    )


def default_marketplace_state():
    try:
        keys_ready = bool(trusted_keys())
    except MarketplaceConfigurationError:
        keys_ready = False
    url = settings.GRAVEWRIGHT_MARKETPLACE_URL
    return {
        "configured": bool(url and keys_ready),
        "default": url == DEFAULT_MARKETPLACE_URL and keys_ready,
        "catalogUrl": url,
    }


@require_http_methods(["GET", "POST"])
@owner
def default_marketplace(request):
    if request.method == "POST":
        directory = Path(getattr(settings, "RUNNER_DATA", settings.BASE_DIR))
        try:
            result = install_default_marketplace(directory)
        except RunnerError:
            raise ModuleFailure("unavailable") from None
        settings.GRAVEWRIGHT_MARKETPLACE_URL = result["GRAVEWRIGHT_MARKETPLACE_URL"]
        settings.GRAVEWRIGHT_MARKETPLACE_KEYS_FILE = result["GRAVEWRIGHT_MARKETPLACE_KEYS_FILE"]
        audit(request, "marketplace.default_install")
    return JsonResponse(default_marketplace_state(), headers={"Cache-Control": "no-store"})


@require_GET
@owner
def marketplace(request):
    records = [
        r
        for r in catalog(host(require_trust=True))
        if compatible(r["sdk"]) and r.get("status") != "revoked"
    ]
    if request.GET.get("latest") == "1":
        latest = {}
        for record in records:
            version = package_version(record["version"])
            current = latest.get(record["id"])
            if current is None or version > current[0]:
                latest[record["id"]] = (version, record)
        records = [record for _, record in latest.values()]
    return JsonResponse(records, safe=False)


def package_version(value):
    """Order the stable numeric versions supported by the package contract."""
    if not isinstance(value, str) or not re.fullmatch(
        r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", value
    ):
        raise ModuleFailure("invalid_data")
    try:
        return tuple(map(int, value.split(".")))
    except ValueError:
        raise ModuleFailure("invalid_data") from None


def installation_stream(request, data):
    async def events():
        loop = asyncio.get_running_loop()
        queue = asyncio.Queue()
        def emit(stage, **values):
            loop.call_soon_threadsafe(queue.put_nowait, {"stage": stage, **values})
        def work():
            from django.db import close_old_connections
            close_old_connections()
            try:
                emit('catalog')
                engine = host(require_trust=True)
                record = next((r for r in catalog(engine) if r['id'] == data['id'] and r['version'] == data['version']), None)
                if record is None:
                    raise ModuleFailure('not_found')
                from .lifecycle import check_replacement
                check_replacement(record['id'], record['version'], record.get('type', 'module'))
                emit('download', received=0, total=None)
                raw = download(record['download'], MAX_ARCHIVE,
                               progress=lambda received, total: emit('download', received=received, total=total))
                emit('verify')
                manifest = engine.install(record, raw)
                result = install_replacing(request, engine, manifest)
                emit('complete', manifest=manifest, **result)
            except ModuleFailure as error:
                emit('error', error=error.code)
            except Exception:
                emit('error', error='unavailable')
            finally:
                close_old_connections()
        task = asyncio.create_task(asyncio.to_thread(work))
        # Retain the task until its worker finishes even if the browser disconnects.
        task.add_done_callback(lambda done: done.exception() if not done.cancelled() else None)
        while True:
            event = await queue.get()
            yield (json.dumps(event) + '\n').encode()
            if event['stage'] in {'complete', 'error'}:
                await task
                break
    response = StreamingHttpResponse(events(), content_type='application/x-ndjson')
    response['Cache-Control'] = 'no-store'
    response['X-Accel-Buffering'] = 'no'
    return response


def install_replacing(request, engine, manifest, **details):
    """Make a newly installed release the only installed release of its package."""
    from .lifecycle import supersede
    audit(request, "module.install", module=manifest["id"], version=manifest["version"], **details)
    with transaction.atomic():
        replacement = Package.objects.select_for_update().get(module_id=manifest["id"], version=manifest["version"])
        result = supersede(engine, replacement, server_active)
        if result["replaced"]:
            audit(request, "module.update", module=replacement.module_id, version=replacement.version,
                  replaced=result["replaced"])
    # An active Django release switches after a supervised restart.
    return {"replaced": result["replaced"], **({"restartRequired": True} if result.get("restartRequired") else {})}


@require_POST
@owner
def install(request):
    data = read_json(request)
    if set(data) != {"id", "version"} or any(
        not isinstance(v, str) for v in data.values()
    ):
        raise ModuleFailure("invalid_data")
    if request.headers.get('Accept') == 'application/x-ndjson':
        return installation_stream(request, data)
    engine = host(require_trust=True)
    record = next(
        (
            r
            for r in catalog(engine)
            if r["id"] == data["id"] and r["version"] == data["version"]
        ),
        None,
    )
    if record is None:
        raise ModuleFailure("not_found")
    from .lifecycle import check_replacement
    check_replacement(record["id"], record["version"], record.get("type", "module"))
    manifest = engine.install(record, download(record["download"], MAX_ARCHIVE))
    # Without a replacement the response keeps its original manifest shape.
    result = install_replacing(request, engine, manifest)
    return JsonResponse({**manifest, **{key: value for key, value in result.items() if value}})


@require_http_methods(["GET", "POST"])
@owner
def local_install(request):
    if request.method == "GET":
        return JsonResponse({"directory": module_directory(), "maxBytes": MAX_ARCHIVE})
    upload = request.FILES.get("file")
    kind = request.POST.get("kind")
    if (upload is None or set(request.FILES) != {"file"} or set(request.POST) != {"kind"}
            or kind not in {"module", "system"} or upload.size > MAX_ARCHIVE):
        raise ModuleFailure("invalid_data")
    raw = upload.read(MAX_ARCHIVE + 1)
    if len(raw) > MAX_ARCHIVE:
        raise ModuleFailure("invalid_data")
    from .lifecycle import check_replacement
    engine = host()
    incoming = engine.archive_manifest(raw)
    check_replacement(incoming["id"], incoming["version"], package_type(incoming))
    manifest = engine.install_local(raw, expected_type=kind)
    result = install_replacing(request, engine, manifest, source="local")
    return JsonResponse({"manifest": manifest, "directory": module_directory(), **result})


@require_GET
@authenticated
def installed(request):
    from config.marketplace_apps import selections
    server_apps = selections(module_directory())
    return JsonResponse(
        [
            {**row.manifest, "revoked": row.revoked,
             **({"tags": row.record["tags"]} if "tags" in row.record else {}),
             **({"globalEnabled": server_apps.get(row.module_id, {}).get('version') == row.version}
                if 'django' in row.manifest else {})}
            for row in Package.objects.order_by("module_id", "version")
        ],
        safe=False,
    )


def selected_package(request, *, removal=False):
    data = read_json(request)
    fields = set(data) - ({'confirmedTables'} if removal else set())
    if fields != {'id', 'version'} or any(not isinstance(data[key], str) for key in ('id', 'version')):
        raise ModuleFailure('invalid_data')
    if removal and (not isinstance(data.get('confirmedTables', []), list)
                    or any(not isinstance(value, str) for value in data.get('confirmedTables', []))):
        raise ModuleFailure('invalid_data')
    row = Package.objects.filter(module_id=data['id'], version=data['version']).first()
    if row is None:
        raise ModuleFailure('not_found')
    return row


@require_POST
@owner
def removal_preview(request):
    from .lifecycle import usage
    row = selected_package(request)
    system = 'system' in row.manifest
    return JsonResponse({'tables': usage(host(), row), 'system': system,
                         'resetsSystem': system and not Package.objects.filter(
                             module_id=row.module_id, revoked=False).exclude(pk=row.pk).exists()})


def server_active(engine, row):
    from config.marketplace_apps import selections
    return ('django' in row.manifest
            and selections(engine.directory).get(row.module_id, {}).get('version') == row.version)


@require_POST
@owner
def update_package(request):
    from .lifecycle import supersede
    row = selected_package(request)
    engine = host(require_trust=True)
    candidates = [record for record in catalog(engine)
                  if record['id'] == row.module_id and record.get('status', 'active') == 'active'
                  and compatible(record['sdk']) and package_version(record['version']) > package_version(row.version)
                  and record.get('type', 'module') == package_type(row.manifest)]
    if not candidates:
        return JsonResponse({'updated': False, 'version': row.version})
    record = max(candidates, key=lambda value: package_version(value['version']))
    engine.install(record, download(record['download'], MAX_ARCHIVE))
    with transaction.atomic():
        row = Package.objects.select_for_update().filter(pk=row.pk).first()
        if row is None:
            raise ModuleFailure('not_found')
        replacement = Package.objects.select_for_update().get(module_id=row.module_id, version=record['version'])
        if package_type(row.manifest) != package_type(replacement.manifest) or bool(row.locale_catalogs) != bool(replacement.locale_catalogs):
            raise ModuleFailure('invalid_data')
        audit(request, 'module.update', module=row.module_id, version=replacement.version)
        # Every older release of this package is replaced, so the library keeps one.
        result = supersede(engine, replacement, server_active)
    result.pop('replaced')
    return JsonResponse({'updated': True, 'version': replacement.version, **result})


@require_POST
@owner
@transaction.atomic
def remove_package(request):
    from gravewright.campaigns.models import Campaign
    from .lifecycle import replace_release, usage
    row = selected_package(request, removal=True)
    row = Package.objects.select_for_update().filter(pk=row.pk).first()
    if row is None:
        raise ModuleFailure('not_found')
    engine = host()
    list(Campaign.objects.select_for_update().order_by('pk'))
    affected = {table['id'] for table in usage(engine, row)}
    if not affected <= set(read_json(request).get('confirmedTables', [])):
        return JsonResponse({'error': 'removal_confirmation_required'}, status=409)
    if server_active(engine, row):
        from .server_apps import queue_activation
        return JsonResponse(queue_activation(row, False), status=202)
    audit(request, 'module.remove', module=row.module_id, version=row.version)
    replace_release(engine, row)
    return JsonResponse({'removed': True})


@require_POST
@owner
@transaction.atomic
def global_activation(request):
    data = read_json(request)
    if (set(data) != {'id', 'version', 'enabled'} or type(data['enabled']) is not bool
            or not isinstance(data['id'], str) or not isinstance(data['version'], str)):
        raise ModuleFailure('invalid_data')
    row = Package.objects.select_for_update().filter(module_id=data['id'], version=data['version']).first()
    if row is None:
        raise ModuleFailure('not_found')
    if 'django' in row.manifest:
        from .server_apps import queue_activation
        result = queue_activation(row, data['enabled'])
        audit(request, 'module.django_activation', module=row.module_id, version=row.version, enabled=data['enabled'])
        return JsonResponse(result, status=202)
    # Language packages, like every other module, are turned on in each table.
    raise ModuleFailure('invalid_data', 'Turn modules on or off in each table.')


def table_systems(campaign):
    """Every installed system, marking the one this table uses."""
    from gravewright.campaigns.catalog import list_rulesets
    from gravewright.campaigns.systems import resolve_system_id
    current = resolve_system_id(campaign.system)
    return [{"id": row["systemId"], "title": row["title"], "active": row["systemId"] == current}
            for row in list_rulesets()]


def broadcast_modules(table_id, value):
    from asgiref.sync import async_to_sync
    from channels.layers import get_channel_layer
    async_to_sync(get_channel_layer().group_send)(
        f"table.{table_id.hex}", {"type": "room.modules", "state": value}
    )


@require_POST
@authenticated
def table_system(request, table_id):
    """Keep the table menu's system read-only, including requests from old clients."""
    data = read_json(request)
    if set(data) != {"system"} or not isinstance(data["system"], str):
        raise ModuleFailure("invalid_data")
    from gravewright.campaigns.systems import resolve_system_id
    campaign = get_campaign(request.user, table_id, manage=True)
    if data["system"] != resolve_system_id(campaign.system):
        raise ModuleFailure("permission_denied")
    value = host().state(table_id)
    value["systems"] = table_systems(campaign)
    value["role"] = Membership.objects.get(campaign_id=table_id, user=request.user).role
    return JsonResponse(value)


@require_http_methods(["GET", "POST"])
@authenticated
def state(request, table_id):
    campaign = get_campaign(request.user, table_id, manage=request.method == "POST")
    engine = host()
    if request.method == "POST":
        data = read_json(request)
        if set(data) != {"modules", "replacements", "expectedRevision"}:
            raise ModuleFailure("invalid_data")
        from gravewright.campaigns.systems import resolve_system_id
        from .models import ModuleSet
        selected = resolve_system_id(campaign.system)
        current = ModuleSet.objects.filter(campaign=campaign).values_list('modules', flat=True).first() or {}
        if isinstance(data['modules'], dict) and selected in current and data['modules'].get(selected) != current[selected]:
            raise ModuleFailure('permission_denied')
        value = engine.configure(
            table_id, data["modules"], data["replacements"], data["expectedRevision"]
        )
        audit(
            request, "modules.configure", table=str(table_id), modules=data["modules"]
        )
        # The runtime also reconciles after reconnect; state never depends on delivery.
        broadcast_modules(table_id, value)
    else:
        value = engine.state(table_id)
    value["systems"] = table_systems(campaign)
    value["role"] = Membership.objects.get(campaign_id=table_id, user=request.user).role
    return JsonResponse(value)


@require_POST
@authenticated
def acknowledge(request, table_id):
    get_campaign(request.user, table_id)
    if (
        read_json(request).get("moduleSetRevision")
        != host().state(table_id)["moduleSetRevision"]
    ):
        raise ModuleFailure("stale_context")
    return JsonResponse({"ok": True})


def identity(request, table_id, module_id, data, *, check=True):
    """Bind calls to authenticated membership, activation revision and mount lease.

    The optional scene must be visible to the same user. ``check=False`` is used
    only while opening a lease; normal operations also require a live matching row.
    """
    get_campaign(request.user, table_id)
    for key in ("mountId", "moduleSetRevision"):
        if not isinstance(data.get(key), str) or not 1 <= len(data[key]) <= (
            128 if key == "mountId" else 32
        ):
            raise ModuleFailure("invalid_data")
    engine = host()
    engine.check(table_id, module_id, data["moduleSetRevision"])
    scene = data.get("sceneId")
    if scene is not None:
        from gravewright.journals.services import member
        from gravewright.maps.services import scene as get_scene

        try:
            scene = get_scene(scene, member(table_id, request.user.pk)).pk
        except Exception:
            raise ModuleFailure("not_found") from None
    query = ContextLease.objects.filter(
        campaign_id=table_id,
        user=request.user,
        module_id=module_id,
        mount=data["mountId"],
    )
    if check:
        lease = query.first()
        now = timezone.now()
        if (
            not lease
            or lease.closed
            or lease.expires_at <= now
            or lease.revision != data["moduleSetRevision"]
            or lease.scene_id != scene
        ):
            raise ModuleFailure("stale_context")
        if lease.expires_at - now < CONTEXT_LEASE / 2:
            query.update(expires_at=now + CONTEXT_LEASE)
    return engine, query, scene


@require_POST
@authenticated
@transaction.atomic
def context(request, table_id, module_id):
    """Open/renew a 30-minute mount lease or permanently close that mount ID."""
    data = read_json(request)
    if set(data) - {"action", "mountId", "moduleSetRevision", "sceneId"} or data.get(
        "action"
    ) not in ("open", "close"):
        raise ModuleFailure("invalid_data")
    if data["action"] == "close":
        get_campaign(request.user, table_id)
        ContextLease.objects.filter(
            campaign_id=table_id,
            user=request.user,
            module_id=module_id,
            mount=data.get("mountId"),
        ).update(closed=True)
    else:
        _, query, scene = identity(request, table_id, module_id, data, check=False)
        lease = query.first()
        if lease and (
            lease.closed
            or lease.revision != data["moduleSetRevision"]
            or lease.scene_id != scene
        ):
            raise ModuleFailure("stale_context")
        ContextLease.objects.filter(expires_at__lt=timezone.now()).delete()
        if ContextLease.objects.count() >= 10000:
            raise ModuleFailure("unavailable")
        ContextLease.objects.update_or_create(
            campaign_id=table_id,
            user=request.user,
            module_id=module_id,
            mount=data["mountId"],
            defaults={
                "revision": data["moduleSetRevision"],
                "scene_id": scene,
                "expires_at": timezone.now() + CONTEXT_LEASE,
            },
        )
    return JsonResponse({"ok": True})


@require_POST
@authenticated
def storage(request, table_id, module_id):
    """Module storage; only ``set`` and ``delete`` run in a write transaction.

    Modules poll ``get`` and ``list``. Under SQLite's IMMEDIATE transactions a
    read inside ``transaction.atomic`` held the table's write lock for the whole
    request, so presence renewals, moves and chat waited behind module polling.
    """
    data = read_json(request)
    if (
        set(data)
        - {
            "scope",
            "action",
            "key",
            "value",
            "expectedRevision",
            "moduleSetRevision",
            "mountId",
            "sceneId",
        }
        or data.get("scope") not in ("user", "table")
        or data.get("action") not in ("get", "list", "set", "delete")
    ):
        raise ModuleFailure("invalid_data")
    writes = data["action"] in ("set", "delete")
    with transaction.atomic() if writes else nullcontext():
        get_campaign(request.user, table_id, manage=data["scope"] == "table" and writes)
        engine, _, _ = identity(request, table_id, module_id, data)
        value = engine.storage(
            table_id,
            module_id,
            str(request.user.pk) if data["scope"] == "user" else "",
            data["moduleSetRevision"],
            data["action"],
            data.get("key", ""),
            data.get("value"),
            data.get("expectedRevision"),
        )
    return JsonResponse({"value": value})


@require_GET
@authenticated
def asset(request, module_id, version, digest, asset):
    """Serve authenticated package bytes after checking their signed archive copy."""
    row = Package.objects.filter(
        module_id=module_id, version=version, digest=digest, revoked=False
    ).first()
    if not row or 'django' in row.manifest:
        raise ModuleFailure("not_found")
    name = str(safe_path(asset))
    # Collections require table-scoped read grants. The generic asset URL has
    # no table identity, so documents are served only through the catalog API.
    protected = row.manifest.get('content', {}).get('compendiums', [])
    if name.casefold() in {path.casefold() for path in protected}:
        raise ModuleFailure("not_found")
    engine = host()
    engine.verify_installed(row, name)
    path = engine.directory / "packages" / module_id / version / digest / name
    return FileResponse(
        path.open("rb"),
        content_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
        headers={
            "Cache-Control": "private, no-cache",
            "X-Content-Type-Options": "nosniff",
        },
    )


@require_POST
@authenticated
@transaction.atomic
def call(request, table_id, module_id):
    """Validate and dispatch an original SDK operation with JSON or binary transport."""
    if request.content_type == "multipart/form-data":
        try:
            data = json.loads(request.POST["metadata"])
            upload = request.FILES["file"]
            data["payload"]["file"] = {
                "name": upload.name,
                "contentType": upload.content_type,
                "size": upload.size,
            }
        except KeyError, ValueError, TypeError:
            raise ModuleFailure("invalid_data") from None
    else:
        data, upload = read_json(request), None
    if not isinstance(data, dict) or set(data) - {
        "name",
        "payload",
        "moduleSetRevision",
        "mountId",
        "sceneId",
    }:
        raise ModuleFailure("invalid_data")
    engine, _, scene = identity(request, table_id, module_id, data)
    contract = engine.contracts.registry["operations"].get(data.get("name"))
    if not contract or contract["scope"] == "local":
        raise ModuleFailure("unavailable")
    engine.contracts.validate(contract["input"], data.get("payload"))
    if contract["scope"] == "scene" and scene is None:
        raise ModuleFailure("stale_context")
    from .operations import invoke

    result = invoke(request, table_id, scene, data["name"], data["payload"], upload)
    if contract.get("transport") == "binary":
        return result
    engine.contracts.validate(contract["output"], result)
    return JsonResponse({"value": result})
