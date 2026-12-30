"""Bounded committed facts, captured and reread under each recipient's authority."""
from datetime import timedelta

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from gravewright.campaigns.models import Campaign, Membership
from . import execution
from .models import CommittedEvent, EventCursor
from .packages import ModuleFailure

from .document_events import TYPES as DOCUMENT_TYPES

TYPES = {"tokens.moved", "tokens.created", "tokens.removed", "combat.changed", "doors.changed", "workflows.published", *DOCUMENT_TYPES}
RETENTION = timedelta(days=7)
MAX_EVENTS = 10000


def listening(campaign):
    return campaign.module_events_until is not None and campaign.module_events_until > timezone.now()


def append(campaign_id, event_type, operation_id, resource, data, audience=()):
    """Call inside the native transaction; the journal itself is the durable outbox."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Committed facts must share the native transaction.")
    execution.bounded(data)
    row = CommittedEvent.objects.create(campaign_id=campaign_id, type=event_type, operation_id=operation_id,
        resource=resource, data=data, audience=[str(value) for value in audience])
    # Bounded retention, including its continuation handles. A lost cursor is explicit.
    oldest = CommittedEvent.objects.filter(campaign_id=campaign_id).order_by("-id").values_list("id", flat=True)[MAX_EVENTS:MAX_EVENTS + 1]
    floor = next(iter(oldest), None)
    if floor:
        CommittedEvent.objects.filter(campaign_id=campaign_id, id__lte=floor).delete()
        EventCursor.objects.filter(campaign_id=campaign_id, position__lt=floor).delete()
    expired = CommittedEvent.objects.filter(campaign_id=campaign_id, created_at__lt=timezone.now() - RETENTION)
    expired_floor = expired.aggregate(n=Max("id"))["n"]
    if expired_floor:
        EventCursor.objects.filter(campaign_id=campaign_id, position__lt=expired_floor).delete()
        expired.delete()
    EventCursor.objects.filter(campaign_id=campaign_id, expires_at__lte=timezone.now()).delete()
    return row


def token_event(token, operation_id, event_type, path=(), *, who, teleported=False):
    if not listening(who.campaign):
        return
    from gravewright.tokens.services import control
    from gravewright.modules.database import Documents
    members = list(Membership.objects.filter(campaign_id=token.scene.campaign_id, user__is_active=True).select_related("campaign", "user"))
    data = {"tokenId": str(token.pk), "sceneId": str(token.scene_id), "version": token.version}
    if event_type != "tokens.removed":
        data["position"] = {"x": token.grid_x, "y": token.grid_y, "elevation": token.elevation}
        if teleported:
            data["teleported"] = True
    viewers, owners = [], []
    for who in members:
        if who.role == "gm":
            continue
        if Documents(who).reads("token", token):
            viewers.append(str(who.user_id))
            if control(token, who):
                owners.append(str(who.user_id))
    append(token.scene.campaign_id, event_type, operation_id,
           {"kind": "token", "id": str(token.pk), "sceneId": str(token.scene_id)},
           {"public": data, "path": list(path), "owners": owners}, viewers)


def native_event(who, domain, action, payload, operation_id):
    """Capture only declared domain facts, not arbitrary command payloads/results."""
    if not listening(who.campaign):
        return
    from gravewright.maps.services import scene, MapError
    scene_id = payload.get("sceneId") or payload.get("mapId")
    if domain == "combat":
        from gravewright.combat.services import state
        event_type, kind = "combat.changed", "combat"
        def projection(reader):
            if reader.role != "gm":
                from gravewright.combat.models import Encounter
                from gravewright.tokens.models import Token
                from .database import Documents
                encounter = Encounter.objects.filter(scene_id=scene_id).first()
                if encounter and encounter.active and encounter.combatants:
                    current = encounter.combatants[encounter.turn % len(encounter.combatants)]
                    documents = Documents(reader)
                    target_kind = "token" if current.get("tokenId") else "actor"
                    target_id = current.get("tokenId") or current.get("actorId")
                    documents.load([(target_kind, target_id)])
                    if target_id and not documents.readable(target_kind, target_id):
                        return None
            value = state(reader, scene_id)
            return {key: value[key] for key in ("active", "round", "turn", "version")}
        resource = {"kind": kind, "sceneId": str(scene_id)}
    elif domain == "maps" and action == "objects" and payload.get("area") == "walls" and payload.get("action") == "door":
        from gravewright.maps.models import SceneObject
        from gravewright.maps.concealment import shows_object
        from gravewright.maps.objects import concealed
        obj = SceneObject.objects.filter(pk=payload.get("data", {}).get("wall_id"), scene__campaign_id=who.campaign_id).select_related("scene").first()
        if obj is None:
            return
        event_type, kind = "doors.changed", "door"
        def projection(reader):
            if reader.role != "gm" and (concealed(obj.data) or not shows_object(obj.scene, reader, obj)):
                return None
            return {"doorId": str(obj.pk), "state": obj.data["door_state"], "version": obj.version}
        resource = {"kind": kind, "id": str(obj.pk), "sceneId": str(obj.scene_id)}
    else:
        return
    previous = CommittedEvent.objects.filter(campaign_id=who.campaign_id, type=event_type, resource=resource).order_by("-id").first()
    readers, audience, public = {}, [], None
    for reader in Membership.objects.filter(campaign_id=who.campaign_id, user__is_active=True).select_related("campaign", "user"):
        try:
            scene(resource["sceneId"], reader)
            value = projection(reader)
        except MapError:
            continue
        if value is None:
            continue
        key = str(reader.user_id)
        readers[key] = value
        if reader.role == "gm":
            public = value
        old = previous.data.get("readers", {}).get(key) if previous else None
        if reader.role == "gm" or old is None or {k:v for k,v in value.items() if k != "version"} != {k:v for k,v in old.items() if k != "version"}:
            audience.append(key)
    append(who.campaign_id, event_type, operation_id, resource,
           {"public": public or {}, "readers": readers}, audience)


def projected(who, row, module_id=None):
    if who.role != "gm" and str(who.user_id) not in row.audience:
        return None
    from gravewright.maps.services import scene, MapError
    resource = row.resource
    if row.type in DOCUMENT_TYPES:
        from .document_events import projected as document_projection
        data = document_projection(who, row)
        if data is None:
            return None
        return {"id": str(row.public_id), "type": row.type, "schemaVersion": 1,
                "operationId": str(row.operation_id), "occurredAt": row.created_at.isoformat(),
                "resource": resource, "revision": data["version"], "data": data}
    if resource.get("kind") == "workflow":
        from .workflows import read, publication
        try:
            workflow = read(who, module_id, resource["id"])
        except ModuleFailure:
            return None
        step = workflow.steps.filter(name=resource["stepId"], kind="publish", completed=True).first()
        value = publication(who, workflow, step) if step else None
        if value is None:
            return None
        return {"id": str(row.public_id), "type": row.type, "schemaVersion": 1,
                "operationId": str(row.operation_id), "occurredAt": row.created_at.isoformat(),
                "resource": resource, "revision": step.version, "data": value}
    try:
        if resource.get("sceneId"):
            scene(resource["sceneId"], who)
    except MapError:
        return None
    data = dict(row.data.get("public", {}) if who.role == "gm" else row.data.get("readers", {}).get(str(who.user_id), row.data.get("public", {})))
    if resource.get("kind") == "door" and who.role != "gm":
        from gravewright.maps.models import SceneObject
        from gravewright.maps.objects import concealed
        from gravewright.maps.concealment import shows_object
        door = SceneObject.objects.filter(pk=resource["id"], scene__campaign_id=who.campaign_id).select_related("scene").first()
        if door is None or concealed(door.data) or not shows_object(door.scene, who, door):
            return None
    if resource.get("kind") == "token" and row.type != "tokens.removed":
        from gravewright.tokens.models import Token
        from gravewright.tokens.services import control
        from .database import Documents
        token = Token.objects.filter(pk=resource["id"], scene__campaign_id=who.campaign_id).select_related("scene", "actor").first()
        if token is None or who.role != "gm" and not Documents(who).reads("token", token):
            return None
        if who.role == "gm" or str(who.user_id) in row.data.get("owners", []) and control(token, who):
            data["path"] = row.data.get("path", [])
    return {"id": str(row.public_id), "type": row.type, "schemaVersion": 1,
        "operationId": str(row.operation_id), "occurredAt": row.created_at.isoformat(),
        "resource": resource, "revision": data.get("version"), "data": data}


def query(payload):
    execution.fields(payload, {"types", "sceneId", "cursor", "limit"})
    types = payload.get("types", sorted(TYPES))
    if not isinstance(types, list) or not types or any(not isinstance(item, str) or item not in TYPES for item in types):
        raise ModuleFailure("invalid_data")
    scene = str(execution.identifier(payload["sceneId"])) if payload.get("sceneId") else None
    limit = payload.get("limit", 100)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ModuleFailure("invalid_data")
    return {"types": sorted(set(types)), "sceneId": scene}, limit


@transaction.atomic
def cursor(who, module_id, question, position):
    Campaign.objects.select_for_update().filter(pk=who.campaign_id).first()
    rows = EventCursor.objects.filter(campaign_id=who.campaign_id, module_id=module_id, user_id=who.user_id)
    # Old handles expire explicitly; no module can fill the table with baselines.
    if rows.count() >= 128:
        oldest = rows.order_by("expires_at").first()
        oldest.delete()
    expires = timezone.now() + RETENTION
    Campaign.objects.filter(pk=who.campaign_id).update(module_events_until=expires)
    return EventCursor.objects.create(campaign_id=who.campaign_id, module_id=module_id, user_id=who.user_id,
        query=question, role=who.role, position=position, expires_at=expires)


def dispatch(who, module_id, action, payload, request_id):
    if action != "read":
        raise ModuleFailure("invalid_data")
    question, limit = query(payload)
    if question["sceneId"]:
        from gravewright.maps.services import scene, MapError
        try:
            scene(question["sceneId"], who)
        except MapError:
            raise ModuleFailure("not_found") from None
    if not payload.get("cursor"):
        # This short snapshot transaction also writes the private cursor; it closes
        # before the client processes anything and leaves no baseline/stream gap.
        with transaction.atomic():
            Campaign.objects.select_for_update().get(pk=who.campaign_id)
            latest = CommittedEvent.objects.filter(campaign_id=who.campaign_id).aggregate(n=Max("id"))["n"] or 0
            baseline = {}
            if DOCUMENT_TYPES & set(question["types"]):
                from .document_events import baseline as document_baseline
                baseline["documents"] = document_baseline(who, question["types"], question["sceneId"])
                # A fixed marker reveals no count of skipped private candidates.
                baseline["documentsPartial"] = True
            if question["sceneId"] and any(t.startswith("tokens.") for t in question["types"]):
                from gravewright.tokens.services import state
                baseline["tokens"] = state(who.campaign_id, who.user_id, question["sceneId"])
            if question["sceneId"] and "combat.changed" in question["types"]:
                from gravewright.combat.services import state as combat_state
                baseline["combat"] = combat_state(who, question["sceneId"])
            if question["sceneId"] and "doors.changed" in question["types"]:
                from gravewright.maps.models import SceneObject
                from gravewright.maps.concealment import shows_object
                from gravewright.maps.objects import concealed
                baseline["doors"] = [{"doorId": str(door.pk), "state": door.data["door_state"], "version": door.version}
                    for door in SceneObject.objects.filter(scene_id=question["sceneId"], kind="walls", data__kind="door").select_related("scene")
                    if who.role == "gm" or not concealed(door.data) and shows_object(door.scene, who, door)]
            if not question["sceneId"] and "workflows.published" in question["types"]:
                publications = []
                recent = CommittedEvent.objects.filter(campaign_id=who.campaign_id, type="workflows.published", id__lte=latest)
                for event in recent.order_by("-id").iterator(chunk_size=100):
                    value = projected(who, event, module_id)
                    if value is not None:
                        publications.append(value)
                        if len(publications) == limit:
                            break
                baseline["publications"] = list(reversed(publications))
            mark = cursor(who, module_id, question, latest)
        return {"events": [], "cursor": str(mark.pk), "hasMore": False, "baseline": baseline}
    mark = EventCursor.objects.filter(pk=execution.identifier(payload["cursor"]), campaign_id=who.campaign_id,
        module_id=module_id, user_id=who.user_id, role=who.role, query=question, expires_at__gt=timezone.now()).first()
    if mark is None:
        raise ModuleFailure("stale_context")
    rows = CommittedEvent.objects.filter(campaign_id=who.campaign_id, id__gt=mark.position, type__in=question["types"])
    if question["sceneId"]:
        rows = rows.filter(resource__sceneId=question["sceneId"])
    found, last, more = [], mark.position, False
    for row in rows.order_by("id").iterator(chunk_size=100):
        value = projected(who, row, module_id)
        if value is not None and len(found) == limit:
            more = True
            break
        last = row.pk
        if value is not None:
            found.append(value)
    # Do not change the visible cursor just because a secret event happened.
    if found:
        mark = cursor(who, module_id, question, last)
    return {"events": found, "cursor": str(mark.pk), "hasMore": more}


call = execution.endpoint(dispatch, {"read"})
