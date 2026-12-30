"""Native document facts: compare authorized views, persist references only."""
from copy import deepcopy
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
from uuid import UUID

from gravewright.campaigns.models import Membership
from gravewright.journals.services import JournalError
from gravewright.maps.services import MapError


TYPES = {"sheets.changed", "items.changed", "journals.changed", "scenes.changed", "tokens.changed"}
TOKEN_ACTIONS = {"configure", "hidden", "vision", "condition-add", "condition-remove"}
BASELINE_LIMIT = 100
BASELINE_SCAN = 256
MAX_PROJECTIONS = 2048
_operation = ContextVar("native_document_operation", default=None)
_budget = ContextVar("native_document_projection_budget", default=None)


@contextmanager
def operation(identifier):
    marker = _operation.set(identifier)
    budget_marker = _budget.set({'remaining': MAX_PROJECTIONS}) if _budget.get() is None else None
    try:
        yield
    finally:
        _operation.reset(marker)
        if budget_marker is not None:
            _budget.reset(budget_marker)


def current_operation():
    return _operation.get()


def identity(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def targets(who, domain, action, payload, result=None):
    """Only explicit document commands participate; folders/imports are separate."""
    from .database import Documents
    result = result or {}
    if domain == "actors" and action == "sheet.save":
        if payload.get("tokenId"):
            token_id = identity(payload["tokenId"])
            row = Documents(who).rows("token", [token_id]).first() if token_id else None
            if row is None:
                return "sheets.changed", []
            kind, values = ("actor", [str(row.actor_id)]) if row.linked else ("token", [token_id])
        else:
            kind, values = "actor", [payload.get("actorId")]
        event_type = "sheets.changed"
    elif domain == "items" and action in {"create", "duplicate", "update", "permissions", "delete"}:
        event_type, kind = "items.changed", "item"
        values = [result.get("id") if action in {"create", "duplicate"} else payload.get("id")]
    elif domain == "journals" and not action.startswith("folder-") and action not in {"present", "trash-purge"}:
        event_type, kind = "journals.changed", "journal"
        values = [result.get("journal_id") or payload.get("journal_id")]
    elif domain == "maps" and action in {"update", "activate", "move", "layer", "delete"}:
        event_type, kind, values = "scenes.changed", "scene", [payload.get("mapId")]
    elif domain == "tokens" and action in TOKEN_ACTIONS:
        event_type, kind = "tokens.changed", "token"
        values = payload.get("tokenIds") if isinstance(payload.get("tokenIds"), list) else []
    else:
        return None, []
    resources = []
    for value in values:
        identifier = identity(value)
        if identifier:
            resource = {"kind": kind, "id": identifier}
            if kind == "scene":
                resource["sceneId"] = identifier
            elif kind == "token":
                row = Documents(who).rows(kind, [identifier]).first()
                if row is not None:
                    resource["sceneId"] = str(row.scene_id)
            if resource not in resources:
                resources.append(resource)
    return event_type, resources


def view(who, event_type, resource):
    """Use native read authority and native field filtering before comparison."""
    budget = _budget.get()
    if budget is not None:
        from .packages import ModuleFailure
        if budget['remaining'] <= 0:
            raise ModuleFailure('limit')
        budget['remaining'] -= 1
    from .database import Documents
    kind, identifier = resource["kind"], resource["id"]
    documents = Documents(who)
    row = documents.rows(kind, [identifier]).first()
    if row is None or not documents.reads(kind, row):
        return None
    try:
        if event_type == "sheets.changed":
            from gravewright.actors.services import sheet
            projected = sheet(who.campaign_id, who.user_id,
                              row.actor_id if kind == "token" else row.pk,
                              row.pk if kind == "token" else None)
        elif kind == "item":
            from gravewright.items.services import project
            projected = project(row, who)
        elif kind == "journal":
            from gravewright.journals.services import projection
            projected = projection(row, who, _resolve_links=False)
        elif kind == "token":
            from gravewright.tokens.services import project
            projected = project(row, who)
        else:
            from gravewright.maps.services import DEFAULTS, shown_name, view as scene_view
            from gravewright.maps.audience import destination
            from gravewright.maps.levels import catalog
            current = destination(who)
            floors = catalog([row], who)[row.pk]
            projected = {**DEFAULTS, **scene_view(row), "name": shown_name(row, who),
                         "levelId": floors['selected'], "sceneLevels": floors['levels'],
                         "active": current is not None and current.pk == row.pk}
            if who.role == "gm":
                from gravewright.maps.models import SceneAssignment
                projected['parentId'] = str(row.parent_id) if row.parent_id else None
                projected["assignedPlayers"] = list(SceneAssignment.objects.filter(scene=row)
                    .order_by('membership__user_id').values_list('membership__user_id', flat=True))
                projected["assignedPlayers"] = list(map(str, projected["assignedPlayers"]))
            else:
                projected.pop('playerNavigation', None)
    except (MapError, JournalError):
        return None
    metadata = {"version": row.version}
    if event_type == "sheets.changed":
        metadata["sheetVersion"] = row.sheet_version
    # Revisions/timestamps alone cannot disclose an otherwise private edit.
    visible = {key: value for key, value in projected.items()
               if key not in {"version", "sheetVersion", "updatedAt", "updated_at"}}
    fingerprint = hashlib.sha256(json.dumps(visible, sort_keys=True, separators=(',', ':'),
                                            ensure_ascii=True, allow_nan=False).encode()).hexdigest()
    return {"visible": fingerprint, "metadata": metadata}


def members(who, resources):
    from .packages import ModuleFailure
    maximum = MAX_PROJECTIONS // (2 * max(1, resources))
    readers = list(Membership.objects.filter(campaign_id=who.campaign_id, user__is_active=True)
                   .select_related("campaign", "user").order_by("pk")[:maximum + 1])
    if len(readers) > maximum:
        raise ModuleFailure('limit')
    return readers


def before(who, domain, action, payload):
    from .events import listening
    if not listening(who.campaign):
        return None
    event_type, resources = targets(who, domain, action, payload)
    if event_type is None:
        return None
    snapshots = {}
    for reader in members(who, len(resources)):
        snapshots[str(reader.user_id)] = {resource["id"]: view(reader, event_type, resource) for resource in resources}
    return {"type": event_type, "resources": resources, "snapshots": snapshots}


def after(who, domain, action, payload, result, operation_id, captured):
    if captured is None:
        return
    from .events import append
    event_type, resources = targets(who, domain, action, payload, result)
    resources = {entry["id"]: entry for entry in [*captured["resources"], *resources]}
    readers = members(who, len(resources))  # Do not retain pre-command grant caches.
    removed = action == "delete"
    for identifier, resource in resources.items():
        audience, metadata = [], None
        for reader in readers:
            old = captured["snapshots"].get(str(reader.user_id), {}).get(identifier)
            current = None if removed else view(reader, event_type, resource)
            if removed and old is not None or current is not None and (
                    old is None or old["visible"] != current["visible"]):
                audience.append(str(reader.user_id))
                metadata = (current or old)["metadata"]
        if not audience:
            continue
        change = "removed" if removed else "activated" if domain == "maps" and action == "activate" else (
            "created" if action in {"create", "duplicate", "restore-deleted"} else "updated")
        append(who.campaign_id, event_type, operation_id, resource,
               {"document": True, "public": {"change": change, **metadata},
                "roles": {str(reader.user_id): reader.role for reader in readers if str(reader.user_id) in audience}}, audience)


def projected(who, row):
    """Historical audience is necessary even for a newly promoted GM."""
    if str(who.user_id) not in row.audience:
        return None
    from .database import Documents
    resource = row.resource
    if row.data["public"]["change"] == "removed":
        current = Documents(who).rows(resource["kind"], [resource["id"]]).first()
        if current is None and row.data.get("roles", {}).get(str(who.user_id)) == who.role:
            return deepcopy(row.data["public"])
    return deepcopy(row.data["public"]) if view(who, row.type, resource) is not None else None


def baseline(who, types, scene_id):
    """Current revision metadata under the same snapshot as the stream cursor."""
    from .database import Documents
    mapping = {"sheets.changed": ("actor", "token"), "items.changed": ("item",),
               "journals.changed": ("journal",), "scenes.changed": ("scene",), "tokens.changed": ("token",)}
    result, scanned = [], 0
    for event_type in sorted(TYPES & set(types)):
        for kind in mapping[event_type]:
            rows = Documents(who).rows(kind, [])
            # Start from the model, retaining campaign isolation without enumerating IDs first.
            rows = rows.model.objects.filter(**{"scene__campaign_id" if kind == "token" else "campaign_id": who.campaign_id})
            if kind == "token":
                if scene_id:
                    rows = rows.filter(scene_id=scene_id)
                if event_type == "sheets.changed":
                    rows = rows.filter(linked=False)
            elif scene_id:
                if kind != "scene":
                    continue
                rows = rows.filter(pk=scene_id)
            for row in rows.order_by("pk")[:BASELINE_SCAN - scanned].iterator(chunk_size=100):
                scanned += 1
                resource = {"kind": kind, "id": str(row.pk)}
                if kind in {"scene", "token"}:
                    resource["sceneId"] = str(row.scene_id if kind == "token" else row.pk)
                current = view(who, event_type, resource)
                if current is not None:
                    result.append({"type": event_type, "resource": resource, **current["metadata"]})
                if scanned == BASELINE_SCAN or len(result) == BASELINE_LIMIT:
                    return result
    return result
