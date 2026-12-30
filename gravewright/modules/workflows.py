"""Persist browser-owned workflows without running extension code on the server."""
from copy import deepcopy
from datetime import timedelta
from uuid import uuid5

from django.utils import timezone
from django.db.models import Q
from django.db.models import Sum
from jsonschema import Draft202012Validator, SchemaError, ValidationError

from gravewright.campaigns.models import Membership
from . import execution, operations
from .frontend import invoke
from .models import Workflow, WorkflowStep
from .packages import ModuleFailure

TERMINAL = {"completed", "cancelled", "failed"}
LEASE_SECONDS = 30
STEP_KINDS = {"checkpoint", "ask", "roll", "commit", "publish"}


def publication_visible(who, row, data):
    """A publication grants access to its selected result, never its execution."""
    audience = data["audience"]
    allowed = (audience == {"owner": True} and who.user_id == row.owner_id
               or audience == {"gm": True} and who.role == "gm"
               or str(who.user_id) in audience.get("users", []))
    if not allowed:
        return False
    from .database import Documents
    documents = Documents(who)
    for reference in data.get("references", []):
        found = documents.rows(reference["kind"], [reference["id"]]).first()
        if found is None or not documents.reads(reference["kind"], found):
            return False
    return True


def publication(who, row, step):
    if step.kind != "publish" or not step.completed or not publication_visible(who, row, step.payload):
        return None
    return {"id": str(uuid5(row.pk, "publication:" + step.name)), "stepId": step.name,
            "schemaVersion": 1, "value": step.payload["value"]}


def publish(who, row, step_id, data, definition):
    execution.fields(data, {"value", "audience", "references"}, {"value", "audience"})
    validate(data["value"], definition.get("schema", True))
    audience = data["audience"]
    if not isinstance(audience, dict) or len(audience) != 1:
        raise ModuleFailure("invalid_data")
    if set(audience) == {"users"}:
        users = audience["users"]
        if not isinstance(users, list) or not 1 <= len(users) <= 32:
            raise ModuleFailure("limit")
        identifiers = {execution.identifier(user) for user in users}
        if len(identifiers) != len(users) or Membership.objects.filter(
                campaign_id=who.campaign_id, user_id__in=identifiers, user__is_active=True).count() != len(users):
            raise ModuleFailure("not_found")
    elif audience != {"owner": True} and audience != {"gm": True}:
        raise ModuleFailure("invalid_data")
    elif type(next(iter(audience.values()))) is not bool:
        raise ModuleFailure("invalid_data")
    references = data.get("references", [])
    if not isinstance(references, list) or len(references) > 32:
        raise ModuleFailure("limit")
    from .database import Documents
    documents = Documents(who)
    for reference in references:
        execution.fields(reference, {"kind", "id"}, {"kind", "id"})
        if not isinstance(reference["kind"], str) or reference["kind"] not in {"actor", "token", "item", "journal", "scene"}:
            raise ModuleFailure("invalid_data")
        identifier = execution.identifier(reference["id"])
        found = documents.rows(reference["kind"], [identifier]).first()
        if found is None or not documents.reads(reference["kind"], found):
            raise ModuleFailure("not_found")
    return {"publicationId": str(uuid5(row.pk, "publication:" + step_id))}


def schema(value):
    """A bounded JSON Schema subset with no references or user-defined regexes."""
    execution.bounded(value, 16384)
    allowed = {"type", "properties", "required", "additionalProperties", "items", "enum", "const",
               "minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems", "description"}
    def walk(node, depth=0):
        if isinstance(node, bool):
            return
        if depth > 12 or not isinstance(node, dict) or node.keys() - allowed:
            raise ValueError("Unsupported workflow schema.")
        for child in node.get("properties", {}).values():
            walk(child, depth + 1)
        for key in ("items", "additionalProperties"):
            if key in node:
                walk(node[key], depth + 1)
    try:
        Draft202012Validator.check_schema(value)
        walk(value)
    except (SchemaError, AttributeError, TypeError) as error:
        raise ValueError("Invalid workflow schema.") from error


def validate_manifest(manifest):
    declarations = manifest.get("workflows", {})
    if not isinstance(declarations, dict) or len(declarations) > 32 or declarations and "entry" not in manifest:
        raise ValueError("Invalid workflow declarations.")
    for key, declaration in declarations.items():
        execution.name(key)
        execution.fields(declaration, {"version", "coordinator", "input", "steps", "timeout"},
                         {"version", "coordinator", "input", "steps"})
        if (type(declaration["version"]) is not int or not 1 <= declaration["version"] <= 65535
                or declaration["coordinator"] not in ("owner", "gm")
                or type(declaration.get("timeout", 3600)) is not int
                or not 1 <= declaration.get("timeout", 3600) <= 86400):
            raise ValueError("Invalid workflow policy.")
        schema(declaration["input"])
        steps = declaration["steps"]
        if not isinstance(steps, dict) or not 1 <= len(steps) <= 64:
            raise ValueError("A workflow declares up to 64 steps.")
        for step, definition in steps.items():
            execution.name(step)
            execution.fields(definition, {"kind", "schema"}, {"kind"})
            if definition["kind"] not in STEP_KINDS:
                raise ValueError("Invalid workflow step.")
            schema(definition.get("schema", True))


def validate(value, definition):
    execution.bounded(value, 65536)
    try:
        Draft202012Validator(definition).validate(value)
    except (ValidationError, SchemaError, RecursionError):
        raise ModuleFailure("invalid_data") from None


def declared(campaign_id, module_id, name):
    manifest = execution.active(campaign_id, module_id)
    declaration = manifest.get("workflows", {}).get(name)
    if declaration is None:
        raise ModuleFailure("not_found")
    return declaration


def read(who, module_id, value):
    row = Workflow.objects.filter(pk=execution.identifier(value), campaign_id=who.campaign_id).first()
    if row is None or module_id not in (row.module_id, row.caller_module):
        raise ModuleFailure("not_found")
    if (who.role != "gm" and who.user_id != row.owner_id and not row.steps.filter(recipient_id=who.user_id).exists()
            and not any(publication(who, row, step) is not None for step in row.steps.filter(kind="publish", completed=True))):
        raise ModuleFailure("not_found")
    return row


def project(who, row):
    coordinator = who.role == "gm" or row.declaration["coordinator"] == "owner" and row.owner_id == who.user_id
    can_coordinate = who.role == "gm" if row.declaration["coordinator"] == "gm" else row.owner_id == who.user_id and who.role != "streamer"
    expired = row.deadline <= timezone.now() and row.state not in TERMINAL
    publications = [value for step in row.steps.filter(kind="publish", completed=True)
                    if (value := publication(who, row, step)) is not None]
    result = {"id": str(row.pk), "provider": row.module_id, "name": row.name,
        "typeVersion": row.declaration["version"], "state": "failed" if expired else row.state,
        "canCoordinate": can_coordinate,
        "version": row.version, "approved": row.approved, "deadline": row.deadline.isoformat(),
        "publications": publications,
        "steps": [{"id": step.name, "kind": step.kind, "version": step.version, "completed": step.completed,
                   "canRespond": step.kind == "ask" and step.recipient_id == who.user_id and not step.completed,
                   "expired": bool(step.deadline and step.deadline <= timezone.now() and not step.completed),
                   **({"prompt": step.payload.get("prompt"), "result": step.result} if step.kind == "ask" else
                      {"result": step.result} if coordinator else {})}
                  for step in row.steps.all() if coordinator or step.recipient_id == who.user_id]}
    if coordinator or row.owner_id == who.user_id:
        result["input"] = row.input
    if coordinator:
        result.update(checkpoint=row.checkpoint, result=row.result)
    return result


def coordinating(who, module_id, row, payload):
    if type(payload.get("generation")) is not int:
        raise ModuleFailure("invalid_data")
    if (module_id != row.module_id or row.state in TERMINAL or row.deadline <= timezone.now()
            or row.coordinator_id != who.user_id or row.lease != execution.identifier(payload.get("lease"))
            or row.generation != payload.get("generation") or not row.lease_until or row.lease_until <= timezone.now()):
        raise ModuleFailure("stale_context")
    if row.declaration != declared(who.campaign_id, row.module_id, row.name):
        raise ModuleFailure("stale_context")
    if row.declaration["coordinator"] == "gm" and who.role != "gm" or row.declaration["coordinator"] == "owner" and row.owner_id != who.user_id:
        raise ModuleFailure("permission_denied")


def advance(row, **values):
    for key, value in values.items():
        setattr(row, key, value)
    row.version += 1
    row.save()


def reserve(row, value):
    size = execution.size(value)
    total = Workflow.objects.filter(campaign_id=row.campaign_id, module_id=row.module_id).aggregate(n=Sum("stored_bytes"))["n"] or 0
    if row.stored_bytes + size > 1024 * 1024 or total + size > 64 * 1024 * 1024:
        raise ModuleFailure("limit")
    row.stored_bytes += size
    return size


def start(who, module_id, payload, request_id):
    execution.fields(payload, {"provider", "name", "input"}, {"provider", "name", "input"})
    execution.name(payload["name"])
    request_id = execution.identifier(request_id)
    declaration = declared(who.campaign_id, payload["provider"], payload["name"])
    validate(payload["input"], declaration["input"])
    previous = Workflow.objects.filter(campaign_id=who.campaign_id, caller_module=module_id, request_id=request_id).first()
    if previous:
        if (previous.owner_id != who.user_id or previous.module_id != payload["provider"]
                or previous.name != payload["name"] or not execution.same(previous.input, payload["input"])):
            raise ModuleFailure("conflict")
        return project(who, previous)
    if Workflow.objects.filter(campaign_id=who.campaign_id, module_id=payload["provider"]).count() >= 10000:
        raise ModuleFailure("limit")
    row = Workflow.objects.create(campaign_id=who.campaign_id, module_id=payload["provider"], caller_module=module_id,
        request_id=request_id, owner_id=who.user_id, name=payload["name"], input=payload["input"], declaration=declaration,
        approved=who.role == "gm" or declaration["coordinator"] == "owner",
        deadline=timezone.now() + timedelta(seconds=declaration.get("timeout", 3600)))
    reserve(row, [declaration, payload["input"]])
    row.save(update_fields=["stored_bytes"])
    return project(who, row)


def step(who, module_id, row, payload):
    step_id, kind, data = payload.get("stepId"), payload.get("kind"), payload.get("data")
    execution.name(step_id)
    definition = row.declaration["steps"].get(step_id)
    if definition is None or definition["kind"] != kind or not isinstance(data, dict):
        raise ModuleFailure("invalid_data")
    execution.bounded(data)
    previous = row.steps.filter(name=step_id).first()
    if previous:
        if not execution.same(previous.payload, data):
            raise ModuleFailure("conflict")
        if previous.deadline and previous.deadline <= timezone.now() and not previous.completed:
            advance(row, state="failed", lease=None)
            return {"completed": False, "expired": True}
        if kind == "publish":
            # Publication retries still recheck the coordinator's referenced documents.
            publish(who, row, step_id, data, definition)
        return {"completed": previous.completed, "value": previous.result}
    if kind == "ask":
        execution.fields(data, {"recipient", "prompt", "timeout"}, {"recipient", "prompt"})
        recipient = execution.identifier(data["recipient"])
        if not Membership.objects.filter(campaign_id=who.campaign_id, user_id=recipient, role__in=("gm", "player"), user__is_active=True).exists():
            raise ModuleFailure("not_found")
        timeout = data.get("timeout", 300)
        if type(timeout) is not int or not 1 <= timeout <= 86400:
            raise ModuleFailure("invalid_data")
        row.steps.create(name=step_id, kind=kind, payload=data, recipient_id=recipient,
                         deadline=min(row.deadline, timezone.now() + timedelta(seconds=timeout)))
        reserve(row, data)
        advance(row, state="waiting")
        return {"completed": False}
    if kind == "checkpoint":
        validate(data, definition.get("schema", True))
        value = data
        row.checkpoint = {"stepId": step_id, "value": data}
    elif kind == "commit":
        value = operations.commit(who, module_id, data, uuid5(row.pk, step_id))
    elif kind == "roll":
        execution.fields(data, {"expression", "repeat", "label", "visibility", "mapId"}, {"expression"})
        # The endpoint's outer transaction couples the native result and step receipt.
        # A new coordinator only sees the completed step; it never rerolls as a new user.
        value = invoke(who.campaign_id, who.user_id, "dice", "roll", data, uuid5(row.pk, step_id))
    elif kind == "publish":
        value = publish(who, row, step_id, data, definition)
    else:
        raise ModuleFailure("invalid_data")
    row.steps.create(name=step_id, kind=kind, payload=data, result=value, completed=True)
    if kind == "publish":
        from .events import append
        # The journal stores only a reference. Every recipient reprojects the result.
        append(who.campaign_id, "workflows.published", uuid5(row.pk, step_id),
               {"kind": "workflow", "id": str(row.pk), "stepId": step_id}, {},
               Membership.objects.filter(campaign_id=who.campaign_id, user__is_active=True).values_list("user_id", flat=True))
    reserve(row, [data, value])
    advance(row, state="running")
    return {"completed": True, "value": value}


def dispatch(who, module_id, action, payload, request_id):
    if action not in {"accept", "cancel", "respond", "finish", "fail"}:
        return execute(who, module_id, action, payload, request_id)
    execution.fields(payload, {"id", "expectedVersion", "stepId", "value", "lease", "generation", "result"}, {"id"})
    row = read(who, module_id, payload["id"])
    key = str(execution.identifier(str(request_id)))
    identity = {"user": str(who.user_id), "module": module_id, "action": action, "payload": payload}
    previous = row.controls.get(key)
    if previous is not None:
        if not execution.same(previous, identity):
            raise ModuleFailure("conflict")
        if action in {"accept", "finish", "fail"}:
            if action == "accept" and who.role != "gm":
                raise ModuleFailure("permission_denied")
            if action != "accept" and (row.declaration != declared(who.campaign_id, module_id, row.name)
                    or row.declaration["coordinator"] == "gm" and who.role != "gm"
                    or row.declaration["coordinator"] == "owner" and row.owner_id != who.user_id):
                raise ModuleFailure("permission_denied")
        return project(who, row)
    if len(row.controls) >= 256:
        raise ModuleFailure("limit")
    result = execute(who, module_id, action, payload, request_id)
    row.refresh_from_db()
    reserve(row, identity)
    row.controls[key] = identity
    row.save(update_fields=["controls", "stored_bytes"])
    return result


def execute(who, module_id, action, payload, request_id):
    if action == "start":
        return start(who, module_id, payload, request_id)
    if action == "list":
        execution.fields(payload, {"name"})
        rows = Workflow.objects.filter(campaign_id=who.campaign_id, module_id=module_id).exclude(state__in=TERMINAL).filter(deadline__gt=timezone.now())
        if who.role != "gm":
            rows = rows.filter(Q(owner_id=who.user_id) | Q(steps__recipient_id=who.user_id)).distinct()
        if payload.get("name"):
            rows = rows.filter(name=execution.name(payload["name"]))
        return [project(who, row) for row in rows.order_by("created_at")[:100]]
    execution.fields(payload, {"id", "expectedVersion", "stepId", "value", "lease", "generation", "kind", "data", "result"}, {"id"})
    row = read(who, module_id, payload["id"])
    if action == "get":
        return project(who, row)
    if action in ("accept", "cancel", "respond"):
        if type(payload.get("expectedVersion")) is not int:
            raise ModuleFailure("invalid_data")
        if action == "respond":
            execution.name(payload.get("stepId"))
            choice = row.steps.filter(name=payload.get("stepId"), kind="ask", recipient_id=who.user_id).first()
            if choice is None:
                raise ModuleFailure("not_found")
            if choice.completed:
                if not execution.same(choice.result, payload.get("value")):
                    raise ModuleFailure("conflict")
                return project(who, row)
            if row.state in TERMINAL or row.deadline <= timezone.now() or choice.deadline <= timezone.now() or choice.version != payload.get("expectedVersion"):
                raise ModuleFailure("conflict")
            validate(payload.get("value"), row.declaration["steps"][choice.name].get("schema", True))
            reserve(row, payload.get("value"))
            choice.result, choice.completed, choice.version = payload.get("value"), True, choice.version + 1
            choice.save()
            advance(row, state="running")
        else:
            if who.role != "gm" and (action == "accept" or row.owner_id != who.user_id):
                raise ModuleFailure("permission_denied")
            if row.version != payload.get("expectedVersion") or row.state in TERMINAL or row.deadline <= timezone.now():
                raise ModuleFailure("conflict")
            advance(row, **({"approved": True} if action == "accept" else {"state": "cancelled", "lease": None}))
        return project(who, row)
    if action == "claim":
        if (module_id != row.module_id or row.state in TERMINAL or row.deadline <= timezone.now() or not row.approved
                or row.declaration != declared(who.campaign_id, module_id, row.name)):
            raise ModuleFailure("stale_context")
        if (row.declaration["coordinator"] == "gm" and who.role != "gm"
                or row.declaration["coordinator"] == "owner" and row.owner_id != who.user_id):
            raise ModuleFailure("permission_denied")
        lease = execution.identifier(payload.get("lease"))
        if row.lease_until and row.lease_until > timezone.now() and row.lease and (row.lease != lease or row.coordinator_id != who.user_id):
            raise ModuleFailure("conflict")
        if row.lease != lease or row.coordinator_id != who.user_id or not row.lease_until or row.lease_until <= timezone.now():
            row.generation += 1
        advance(row, lease=lease, coordinator_id=who.user_id, lease_until=timezone.now() + timedelta(seconds=LEASE_SECONDS),
                state="running" if row.state == "pending" else row.state)
        return {**project(who, row), "generation": row.generation, "lease": str(lease)}
    coordinating(who, module_id, row, payload)
    if action == "renew":
        row.lease_until = timezone.now() + timedelta(seconds=LEASE_SECONDS)
        row.save(update_fields=["lease_until"])
        return {"generation": row.generation}
    if action == "step":
        return step(who, module_id, row, payload)
    if action == "finish":
        if row.steps.filter(completed=False).exists():
            raise ModuleFailure("conflict")
        execution.bounded(payload.get("result"), 65536)
        reserve(row, payload.get("result"))
        advance(row, state="completed", result=payload.get("result"), lease=None)
        return project(who, row)
    if action == "fail":
        advance(row, state="failed", lease=None)
        return project(who, row)
    raise ModuleFailure("invalid_data")


call = execution.endpoint(dispatch, {"get", "list"})
