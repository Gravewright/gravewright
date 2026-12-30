"""Shared validation and authenticated transport for the durable module APIs."""
import json
import re
from contextlib import nullcontext
from uuid import UUID

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from gravewright.accounts.views import read_json
from gravewright.campaigns.models import Campaign
from gravewright.campaigns.views import authenticated
from gravewright.journals.services import member, JournalError
from .database import asked
from .models import ModuleSet, Package
from .packages import ModuleFailure, explained, host

MAX_BYTES = 1024 * 1024


def identifier(value):
    try:
        if isinstance(value, str) and len(value) == 36:
            return UUID(value)
    except ValueError:
        pass
    raise ModuleFailure("invalid_data")


def name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,79}", value):
        raise ModuleFailure("invalid_data")
    return value


def bounded(value, limit=MAX_BYTES):
    try:
        raw = json.dumps(value, allow_nan=False, separators=(",", ":"))
    except (ValueError, TypeError, RecursionError):
        raise ModuleFailure("invalid_data") from None
    if len(raw.encode()) > limit:
        raise ModuleFailure("limit")
    return value


def size(value):
    bounded(value, 4 * MAX_BYTES)
    return len(json.dumps(value, allow_nan=False, separators=(",", ":")).encode())


def same(first, second):
    """JSON request identity distinguishes booleans from numeric values."""
    return json.dumps(first, sort_keys=True, allow_nan=False) == json.dumps(second, sort_keys=True, allow_nan=False)


def fields(value, allowed, required=()):
    if not isinstance(value, dict) or value.keys() - set(allowed) or set(required) - value.keys():
        raise ModuleFailure("invalid_data")
    return value


def active(campaign_id, module_id, revision=None):
    if not isinstance(module_id, str) or not 1 <= len(module_id) <= 120:
        raise ModuleFailure("invalid_data")
    selected = ModuleSet.objects.filter(campaign_id=campaign_id).first()
    if not selected or revision is not None and selected.revision != revision:
        raise ModuleFailure("stale_context")
    package = Package.objects.filter(module_id=module_id, version=selected.modules.get(module_id), revoked=False).first()
    if not package or "entry" not in package.manifest:
        raise ModuleFailure("stale_context")
    # Retain the existing SDK/dependency/activation checks.
    host().check(campaign_id, module_id, selected.revision)
    return package.manifest


def membership(campaign_id, user_id, *, write=False):
    try:
        who = member(campaign_id, user_id)
    except JournalError:
        raise ModuleFailure("permission_denied") from None
    if write and who.role == "streamer":
        raise ModuleFailure("permission_denied")
    return who


def invalidate_campaign(campaign):
    """A restored content snapshot cannot reuse old execution revisions or cursors.

    Keep receipt identities so a retry fails explicitly instead of executing again.
    This runs inside the native restoration transaction, including its rollback.
    """
    from django.db.models import F
    from .models import Operation, Workflow, CommittedEvent, EventCursor, Presentation, PresentationReceipt
    Operation.objects.filter(campaign=campaign).update(invalidated=True)
    Workflow.objects.filter(campaign=campaign).exclude(state__in=("completed", "failed", "cancelled")).update(
        state="failed", lease=None, lease_until=None, version=F("version") + 1)
    EventCursor.objects.filter(campaign=campaign).delete()
    CommittedEvent.objects.filter(campaign=campaign).delete()
    from gravewright.realtime.models import NotificationOutbox
    NotificationOutbox.objects.filter(campaign=campaign).delete()
    Presentation.objects.filter(campaign=campaign).exclude(state="cancelled").update(
        state="cancelled", revision=F("revision") + 1)
    PresentationReceipt.objects.filter(campaign=campaign).update(invalidated=True)


def endpoint(surface, reads):
    """Keep native domain mutations, activation and permissions in one transaction."""
    @require_http_methods(["GET", "POST"])
    @authenticated
    @explained
    def call(request, table_id, module_id):
        data = asked(request) if request.method == "GET" else read_json(request)
        bounded(data)
        fields(data, {"action", "payload", "requestId", "moduleSetRevision"}, {"action", "moduleSetRevision"})
        action = data["action"]
        if not isinstance(action, str) or (action in reads) != (request.method == "GET"):
            raise ModuleFailure("invalid_data")
        writing = request.method == "POST"
        if writing:
            identifier(data.get("requestId"))
        with transaction.atomic() if writing else nullcontext():
            if writing:
                Campaign.objects.select_for_update().filter(pk=table_id).first()
            who = membership(table_id, request.user.pk, write=writing)
            active(table_id, module_id, data["moduleSetRevision"])
            value = surface(who, module_id, action, data.get("payload", {}), data.get("requestId"))
        return JsonResponse({"value": value}, headers={"Cache-Control": "no-store"})
    return call
