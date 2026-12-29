import hashlib
import io
from datetime import timedelta
from django.conf import settings
from django.utils import timezone
from functools import wraps

from django.core.files.base import ContentFile
from django.db import transaction
from django.http import FileResponse, JsonResponse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from gravewright.accounts.services import AuthError
from gravewright.accounts.views import read_json
from gravewright.campaigns.services import get_campaign
from gravewright.campaigns.views import authenticated

from . import archives, automatic_updates, module_archives, update_impact
from .models import AuditEvent, HostSettings, Snapshot
from .configuration import ConfigurationError, runtime
from .updates import CoreUpdateService


def owner(view):
    @wraps(view)
    @authenticated
    def wrapped(request, *args, **kwargs):
        if request.user.role != "owner":
            raise AuthError("owner_required", 403)
        return view(request, *args, **kwargs)

    return wrapped


def audit(request, action, **detail):
    if not settings.ADMINISTRATIVE_AUDIT_ENABLED:
        return
    AuditEvent.objects.filter(created_at__lt=timezone.now() - timedelta(days=runtime.ADMINISTRATIVE_AUDIT_RETENTION_DAYS)).delete()
    AuditEvent.objects.create(user=request.user, action=action, detail=detail)


@require_GET
@owner
def status(request):
    return JsonResponse(
        {
            "updates": {**CoreUpdateService().status(), "automatic": automatic_updates.status()},
            "features": {"clone": settings.CAMPAIGN_CLONE_ENABLED, "import": True},
        }
    )


@require_GET
@owner
def diagnostics(request):
    from gravewright.accounts.models import User
    from gravewright.campaigns.models import Campaign

    return JsonResponse(
        {
            "metrics": {
                "database": {
                    "campaigns": Campaign.objects.count(),
                    "users": User.objects.count(),
                    "backups": Snapshot.objects.count(),
                }
            },
            "recent_events": [
                {"ts": e.created_at.timestamp(), "event": e.action, "fields": e.detail}
                for e in AuditEvent.objects.all()[:100]
            ],
        },
        headers={"Cache-Control": "no-store"},
    )


@require_POST
@owner
def updates(request, action):
    if action == "notification":
        from gravewright.modules.update_notifications import notification

        result = CoreUpdateService().notification()
        result["packages"] = notification()
        automatic_updates.impact(marketplace=True)
        return JsonResponse(result, headers={"Cache-Control": "no-store"})
    if action == "impact":
        return JsonResponse({"impact": automatic_updates.impact(marketplace=True)},
                            headers={"Cache-Control": "no-store"})
    if action in ("stopped", "stopped-seen"):
        host, _ = HostSettings.objects.get_or_create(pk=1)
        rows = update_impact.stopped(host.stopped_seen)
        if action == "stopped-seen":
            host.stopped_seen = host.stopped_seen + [f"{row['id']}@{row['version']}" for row in rows]
            host.save(update_fields=["stopped_seen"])
            rows = []
        return JsonResponse({"modules": rows}, headers={"Cache-Control": "no-store"})
    if action == "apply":
        data = read_json(request)
        if (set(data) - {"version", "keep_old"} or not isinstance(data.get("version"), str)
                or not isinstance(data.get("keep_old", True), bool)):
            raise AuthError("invalid_input")
        result = automatic_updates.request_update(data["version"], keep_old=data.get("keep_old", True))
        audit(request, "updates.apply", version=data["version"], keep_old=data.get("keep_old", True))
        return JsonResponse(result, status=202)
    if action == "channel":
        data = read_json(request)
        if set(data) != {"channel"} or data["channel"] not in (
            "stable",
            "testing",
            "dev",
        ):
            raise AuthError("invalid_channel")
        HostSettings.objects.update_or_create(
            pk=1, defaults={"channel": data["channel"], "update_status": {}}
        )
        audit(request, "updates.channel", channel=data["channel"])
        return JsonResponse(CoreUpdateService().status())
    if action != "check":
        raise AuthError("not_found", 404)
    result = CoreUpdateService().check()
    audit(request, "updates.check", status=result["status"])
    return JsonResponse(result)


@require_POST
@owner
def clone(request, campaign_id, action):
    if not settings.CAMPAIGN_CLONE_ENABLED:
        raise AuthError("feature_disabled", 403)
    campaign = get_campaign(request.user, campaign_id, manage=True)
    data = read_json(request)
    selected = archives.options(data.get("options"))
    rows = archives.records(campaign, selected)
    summary = {
        key: sum(r["model"] in labels for r in rows)
        if key != "settings"
        else selected[key]
        for key, labels in archives.GROUPS.items()
    }
    summary["modules"] = module_archives.count(campaign) if selected["modules"] else 0
    if action == "preview":
        return JsonResponse({"campaignId": str(campaign.pk), "summary": summary})
    if action != "create":
        raise AuthError("invalid_action")
    result = archives.import_campaign(
        archives.export_campaign(campaign, selected),
        request.user,
        data.get("title", ""),
    )
    audit(request, "campaign.clone", source=str(campaign.pk), campaign=str(result.pk))
    return JsonResponse({"campaignId": str(result.pk), "summary": summary})


@require_POST
@owner
def import_campaign(request):
    upload = request.FILES.get("archive")
    if upload is None:
        raise AuthError("archive_required")
    result = archives.import_campaign(
        upload.read(archives.MAX_ARCHIVE + 1),
        request.user,
        request.POST.get("title", ""),
    )
    audit(request, "campaign.import", campaign=str(result.pk))
    return JsonResponse({"campaignId": str(result.pk)})


@require_GET
@authenticated
def export_campaign(request, campaign_id):
    if not settings.CAMPAIGN_EXPORT_ENABLED:
        raise AuthError("feature_disabled", 403)
    campaign = get_campaign(request.user, campaign_id, manage=True)
    raw = archives.export_campaign(campaign)
    audit(request, "campaign.export", campaign=str(campaign.pk))
    return FileResponse(
        io.BytesIO(raw),
        as_attachment=True,
        filename=f"gravewright-{campaign.pk}.zip",
        content_type="application/zip",
    )


def snapshot_data(row):
    return {
        "id": str(row.pk),
        "name": row.name,
        "description": row.description,
        "createdAt": row.created_at.isoformat(),
        "sha256": row.digest,
    }


@require_http_methods(["GET", "POST"])
@authenticated
def snapshots(request, campaign_id):
    if not runtime.CAMPAIGN_SNAPSHOTS_ENABLED:
        raise AuthError("feature_disabled", 403)
    campaign = get_campaign(request.user, campaign_id, manage=True)
    if request.method == "GET":
        return JsonResponse(
            {
                "snapshots": [
                    snapshot_data(row)
                    for row in Snapshot.objects.filter(campaign=campaign).order_by(
                        "-created_at"
                    )
                ]
            }
        )
    data = read_json(request)
    name = data.get("name", "")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        raise AuthError("invalid_name")
    raw = archives.export_campaign(campaign, snapshot=True)
    row = Snapshot(
        campaign=campaign,
        name=name.strip(),
        description=str(data.get("description", ""))[:1000],
        digest=hashlib.sha256(raw).hexdigest(),
    )
    row.archive.save(f"{row.pk}.zip", ContentFile(raw), save=False)
    try:
        row.save()
    except Exception:
        row.archive.delete(save=False)
        raise
    with transaction.atomic():
        from gravewright.campaigns.models import Campaign
        Campaign.objects.select_for_update().get(pk=campaign.pk)
        expired = list(Snapshot.objects.filter(campaign=campaign).order_by('-created_at', '-pk')[runtime.CAMPAIGN_SNAPSHOT_RETENTION:])
        for old in expired:
            storage, path = old.archive.storage, old.archive.name
            old.delete()
            transaction.on_commit(lambda storage=storage, path=path: storage.delete(path))
    audit(request, "snapshot.create", campaign=str(campaign.pk), snapshot=str(row.pk))
    return JsonResponse(snapshot_data(row), status=201)


@require_POST
@authenticated
@transaction.atomic
def snapshot_action(request, campaign_id, snapshot_id, action):
    if not runtime.CAMPAIGN_SNAPSHOTS_ENABLED:
        raise AuthError("feature_disabled", 403)
    campaign = get_campaign(request.user, campaign_id, manage=True)
    from gravewright.campaigns.models import Campaign
    Campaign.objects.select_for_update().get(pk=campaign.pk)
    row = Snapshot.objects.filter(campaign=campaign, pk=snapshot_id).first()
    if row is None:
        raise AuthError("not_found", 404)
    data = read_json(request)
    if action not in ("preview", "restore", "delete"):
        raise AuthError("invalid_action")
    if action != "preview" and data.get("confirm") != action.upper():
        raise AuthError("confirmation_required")
    if action == "delete":
        path = row.archive.name
        row.delete()
        transaction.on_commit(lambda: row.archive.storage.delete(path))
    else:
        with row.archive.open("rb") as source:
            raw = source.read(archives.MAX_ARCHIVE + 1)
        if hashlib.sha256(raw).hexdigest() != row.digest:
            raise AuthError("invalid_archive")
        payload, _ = archives.read_archive(raw)
        if action == "preview":
            return JsonResponse(
                {
                    "snapshot": snapshot_data(row),
                    "preview": {
                        "records": len(payload["records"]),
                        "files": len(payload["files"]),
                    },
                }
            )
        from django.utils import timezone

        from gravewright.realtime.models import PresenceConnection

        if PresenceConnection.objects.filter(
            membership__campaign=campaign, expires_at__gt=timezone.now()
        ).exists():
            raise AuthError("campaign_in_use", 409)
        archives.import_campaign(raw, request.user, target=campaign)
    audit(
        request,
        f"snapshot.{action}",
        campaign=str(campaign.pk),
        snapshot=str(snapshot_id),
    )
    return JsonResponse({"ok": True})


@require_GET
@owner
def module_data(request):
    """What each module's collections hold at each table, installed or not."""
    from django.db.models import Sum
    from gravewright.modules.models import ModuleCollection, Package
    names = {row.module_id: row.manifest["name"] for row in Package.objects.filter(revoked=False)}
    rows = (ModuleCollection.objects.filter(records_count__gt=0).values("module_id", "campaign_id", "campaign__name")
            .annotate(records=Sum("records_count"), bytes=Sum("bytes_used")).order_by("module_id", "campaign__name", "campaign_id"))
    return JsonResponse([{
        "module": row["module_id"], "name": names.get(row["module_id"], row["module_id"]), "installed": row["module_id"] in names,
        "table": {"id": str(row["campaign_id"]), "name": row["campaign__name"]}, "records": row["records"], "bytes": row["bytes"]}
        for row in rows], safe=False)


@require_POST
@owner
@transaction.atomic
def remove_module_data(request):
    """Delete the records of one module at one table for good."""
    from gravewright.campaigns.models import Campaign
    from gravewright.journals.services import identifier
    from gravewright.modules.models import ModuleCollection
    data = read_json(request)
    if data.keys() != {"module", "table"} or any(not isinstance(value, str) for value in data.values()):
        raise AuthError("invalid_data")
    campaign = Campaign.objects.select_for_update().filter(pk=identifier(data["table"])).first()
    rows = ModuleCollection.objects.filter(campaign=campaign, module_id=data["module"])
    if campaign is None or not rows.exists():
        raise AuthError("not_found", 404)
    records = sum(rows.values_list("records_count", flat=True))
    rows.delete()
    audit(request, "module.data_remove", module=data["module"], campaign=str(campaign.pk), records=records)
    return JsonResponse({"ok": True})


@require_GET
@owner
def preferences(request):
    from gravewright.modules.localization import for_request
    from .preferences import read
    return JsonResponse(read(for_request(request)['messages']),headers={'Cache-Control':'no-store'})


@require_POST
@owner
def update_preferences(request,section):
    from gravewright.modules.localization import for_request
    from .preferences import update
    result=update(request.user,section,read_json(request),for_request(request)['messages'])
    audit(request,'settings.'+section)
    return JsonResponse(result,headers={'Cache-Control':'no-store'})


@require_http_methods(["GET", "POST"])
@owner
def configuration(request):
    """Settings: the installation's options, editable without a restart."""
    from . import configuration as options
    try:
        if request.method == "GET":
            result = options.describe()
        else:
            data = read_json(request)
            if not isinstance(data, dict) or set(data) - {"revision", "changes"}:
                raise ConfigurationError("invalid_input", "Invalid settings.")
            result, changed = options.save(data.get("revision"), data.get("changes"))
            audit(request, "settings.configuration", keys=changed)
    except ConfigurationError as error:
        from config.options import BY_KEY
        option = BY_KEY.get(error.field)
        return JsonResponse({"error": error.code, "message": error.message, "field": error.field,
                             "minimum": option.minimum if option else None,
                             "maximum": option.maximum if option else None},
                            status=error.status, headers={"Cache-Control": "no-store"})
    return JsonResponse(result, headers={"Cache-Control": "no-store"})


@require_GET
def public_privacy(request):
    from gravewright.modules.localization import for_request
    from .preferences import public_privacy as read
    return JsonResponse(read(for_request(request)['messages']),headers={'Cache-Control':'no-store'})
