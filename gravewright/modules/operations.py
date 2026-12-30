"""Atomic, receipt-backed composition of a deliberately small native command set."""
from copy import deepcopy
from uuid import uuid5

from django.db import transaction
from django.db.models import Sum

from . import execution
from .database import Collection
from .frontend import caller, invoke
from .models import Operation
from .packages import ModuleFailure

COMMANDS = {"actors.saveSheet", "tokens.configure", "tokens.addCondition", "tokens.removeCondition",
            "database.insert", "database.update"}


def target(who, command):
    """Read through domain access checks before inspecting its revision or inverse."""
    from gravewright.actors import services as actors
    from gravewright.tokens import services as tokens
    from gravewright.maps.services import MapError
    try:
        p, kind = command["payload"], command["operation"]
        if kind == "actors.saveSheet":
            if p.get("tokenId"):
                token = tokens.get(p["tokenId"], who)
                if not tokens.control(token, who):
                    raise ModuleFailure("permission_denied")
                return token.actor if token.linked else token
            return actors.get(p.get("actorId"), who, True)
        if kind.startswith("tokens."):
            ids = p.get("tokenIds")
            if not isinstance(ids, list) or len(ids) != 1:
                raise ModuleFailure("invalid_data")
            token = tokens.get(ids[0], who)
            if not tokens.control(token, who):
                raise ModuleFailure("permission_denied")
            return token
    except MapError as error:
        raise ModuleFailure("permission_denied" if error.code == "forbidden" else "not_found") from None


def stamp(who, module_id, command):
    if command["operation"].startswith("database."):
        p = command["payload"]
        collection = Collection(who, module_id, p["collection"])
        row = collection.visible().filter(pk=execution.identifier(p.get("id"))).first()
        if row is None:
            raise ModuleFailure("not_found")
        return {"version": row.version}
    row = target(who, command)
    return {"version": row.version, **({"sheetVersion": row.sheet_version} if command["operation"] == "actors.saveSheet" else {})}


def apply(who, module_id, command, request_id, *, restoring=False):
    """Return result, possible inverse and a reference for the final revision guard."""
    execution.fields(command, {"key", "operation", "payload"}, {"key", "operation", "payload"})
    execution.name(command["key"])
    kind, p = command["operation"], deepcopy(command["payload"])
    if not isinstance(kind, str) or kind not in COMMANDS or not isinstance(p, dict):
        raise ModuleFailure("invalid_data")
    inverse = None
    if kind.startswith("database."):
        if who.role != "gm":
            raise ModuleFailure("permission_denied")
        action = kind.split(".")[1]
        execution.fields(p, {"collection", "data", "patch", "id", "ifVersion", "owner"}, {"collection"})
        execution.name(p["collection"])
        collection = Collection(who, module_id, p["collection"])
        if action == "update":
            before = collection.visible().filter(pk=execution.identifier(p.get("id"))).first()
            if before is None:
                raise ModuleFailure("not_found")
            inverse = {"operation": kind, "payload": {"collection": p["collection"], "id": p["id"],
                "patch": {field: before.data.get(field) for field in collection.fields},
                **({"owner": before.owner_id or None} if collection.owned else {})}}
            if restoring:
                p["ifVersion"] = before.version
        value = collection.write(action, p)
        reference = {"operation": "database.update", "payload": {"collection": p["collection"], "id": value["id"]}}
    else:
        row = target(who, command)
        if kind == "actors.saveSheet":
            is_token = hasattr(row, "snapshot")
            inverse = {"operation": kind, "payload": {
                **({"tokenId": str(row.pk)} if is_token else {"actorId": str(row.pk), "name": row.name}),
                "data": deepcopy(row.snapshot if is_token else row.data)}}
            if restoring:
                p.update(version=row.version, sheetVersion=row.sheet_version)
        else:
            expected = p.get("expectedVersion")
            if restoring:
                p["expectedVersion"] = row.version
            elif type(expected) is not int or expected != row.version:
                raise ModuleFailure("conflict" if type(expected) is int else "invalid_data")
            if kind == "tokens.configure":
                # Elevation can trigger arbitrary native blueprints. It is not an invertible batch primitive.
                execution.fields(p.get("values"), {"rotation", "appearance"})
                from gravewright.tokens.services import appearance, presentation
                inverse = {"operation": kind, "payload": {"tokenIds": [str(row.pk)], "mapId": str(row.scene_id),
                    "values": {key: deepcopy(appearance(row, presentation(row)["token"]) if key == "appearance"
                                             else getattr(row, key)) for key in p["values"]}}}
        domain, method = kind.split(".")
        with caller(who.campaign_id, module_id):
            value = invoke(who.campaign_id, who.user_id, domain, method, p, request_id)
        if domain == "tokens":
            selected = set(p["tokenIds"])
            value = {"tokens": [token for token in value.get("tokens", []) if token["id"] in selected]}
        reference = {"operation": kind, "payload": {key: p[key] for key in ("actorId", "tokenId", "tokenIds") if key in p}}
    if inverse:
        inverse["key"] = command["key"]
    return value, inverse, reference


def visible(who, module_id, row):
    if who.role != "gm":
        raise ModuleFailure("permission_denied")
    if row.invalidated:
        raise ModuleFailure("stale_context")
    for guard in row.guards:
        stamp(who, module_id, guard["command"])
    return {**row.result, "revertedBy": str(row.reverted_by) if row.reverted_by else None}


def reserve(who, module_id, value):
    size = execution.size(value)
    rows = Operation.objects.filter(campaign_id=who.campaign_id, module_id=module_id)
    used = rows.aggregate(n=Sum("stored_bytes"))["n"] or 0
    if used + size > 64 * 1024 * 1024 or rows.count() >= 10000:
        raise ModuleFailure("limit")
    return size


@transaction.atomic
def commit(who, module_id, batch, request_id):
    if who.role != "gm":
        raise ModuleFailure("permission_denied")
    execution.fields(batch, {"commands"}, {"commands"})
    execution.bounded(batch)
    commands = batch["commands"]
    if not isinstance(commands, list) or not 1 <= len(commands) <= 32:
        raise ModuleFailure("limit")
    keys = [row.get("key") if isinstance(row, dict) else None for row in commands]
    if any(not isinstance(key, str) for key in keys) or len(set(keys)) != len(keys):
        raise ModuleFailure("invalid_data")
    request_id = execution.identifier(str(request_id))
    previous = Operation.objects.filter(campaign_id=who.campaign_id, module_id=module_id, request_id=request_id).first()
    if previous:
        if not execution.same(previous.payload, batch):
            raise ModuleFailure("conflict")
        return visible(who, module_id, previous)
    results, inverses, references = [], [], []
    for command in commands:
        value, inverse, reference = apply(who, module_id, command, uuid5(request_id, f"{module_id}:{command['key']}"))
        results.append({"key": command["key"], "value": value})
        inverses.append(inverse)
        references.append(reference)
    guards = [{"command": command, "revision": stamp(who, module_id, command)} for command in references]
    result = {"id": str(request_id), "results": results, "reversible": all(inverses)}
    execution.bounded(result)
    row = Operation.objects.create(campaign_id=who.campaign_id, module_id=module_id, user_id=who.user_id,
        request_id=request_id, payload=batch, result=result, guards=guards,
        stored_bytes=reserve(who, module_id, [batch, result, guards, inverses]),
        inverse=list(reversed(inverses)) if all(inverses) else [])
    return visible(who, module_id, row)


def get(who, module_id, value):
    row = Operation.objects.filter(campaign_id=who.campaign_id, module_id=module_id,
                                   request_id=execution.identifier(value)).first()
    if row is None:
        raise ModuleFailure("not_found")
    return row


def dispatch(who, module_id, action, payload, request_id):
    if action == "commit":
        return commit(who, module_id, payload, request_id)
    execution.fields(payload, {"id"}, {"id"})
    row = get(who, module_id, payload["id"])
    value = visible(who, module_id, row)
    if action == "get":
        return value
    if action != "revert":
        raise ModuleFailure("invalid_data")
    rid = execution.identifier(request_id)
    if row.reverted_by:
        if row.reverted_by != rid:
            raise ModuleFailure("conflict")
        return visible(who, module_id, get(who, module_id, str(rid)))
    if not row.inverse or Operation.objects.filter(campaign_id=who.campaign_id, module_id=module_id, request_id=rid).exists():
        raise ModuleFailure("conflict")
    for guard in row.guards:
        if stamp(who, module_id, guard["command"]) != guard["revision"]:
            raise ModuleFailure("conflict")
    results = []
    for inverse in row.inverse:
        result, _, _ = apply(who, module_id, inverse, uuid5(rid, f"{module_id}:{inverse['key']}"), restoring=True)
        results.append({"key": inverse["key"], "value": result})
    row.reverted_by = rid
    row.save(update_fields=["reverted_by"])
    result = {"id": str(rid), "results": results, "reversible": False}
    undo = Operation.objects.create(campaign_id=who.campaign_id, module_id=module_id, user_id=who.user_id,
        request_id=rid, payload={"revert": payload["id"]}, result=result, guards=row.guards,
        stored_bytes=reserve(who, module_id, [payload, result, row.guards]))
    return visible(who, module_id, undo)


call = execution.endpoint(dispatch, {"get"})
