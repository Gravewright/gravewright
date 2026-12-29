"""Collections of records a module declares in its manifest and keeps at one table.

The identity of a collection is the table, the module and its name; nothing here takes
SQL, a table name or another module's identity. What a member may not read is left out
before records are filtered by the module, sorted, paged or counted, and a record this
member may not read answers exactly as one that does not exist.

Records hold the ids of actors, tokens, items, scenes and journals, never copies of
them. A member who may read the record but not the document receives ``null`` in its place.
"""
import json
import re
import uuid
from hashlib import sha256
from time import time

from django.core import signing
from django.db import transaction
from django.db.models import CharField, F, FloatField, Q
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Substr
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from gravewright.accounts.views import read_json
from gravewright.campaigns.models import Campaign, Membership
from gravewright.campaigns.read_scope import scope as read_scope
from gravewright.campaigns.views import authenticated
from gravewright.journals.services import JournalError, member
from gravewright.maps.services import MapError

from .live import Pace
from .models import ModuleCollection, ModuleRecord, ModuleSet, Package
from .packages import CONTRACT, ModuleFailure, explained

LIMITS = CONTRACT["modules"]["limits"]
DOCUMENTS = ("actor", "token", "item", "scene", "journal")
READERS = ("gm", "owner", "everyone")
SERVER = {"id", "version", "createdAt", "updatedAt", "ownerId"}
COLUMNS = {"id": "pk", "version": "version", "createdAt": "created_at", "updatedAt": "updated_at", "ownerId": "owner_id"}
SAFE = 2 ** 53 - 1
MAX_STRING = 32 * 1024
MAX_IN = 100
# A question travels in the address of a GET request, and so does the page's cursor.
MAX_QUESTION = 7000
MAX_SORTED = 100
MAX_ORDER = 3
OPERATORS = {"$in", "$gt", "$gte", "$lt", "$lte"}
ACTIONS = {
    "insert": {"data", "owner"}, "get": {"id"}, "count": {"filter"},
    "find": {"filter", "orderBy", "limit", "cursor"},
    "update": {"id", "patch", "ifVersion", "owner"}, "remove": {"id", "ifVersion"},
}
pace = Pace(LIMITS["databaseWritesPerSecond"])


# Declarations -----------------------------------------------------------------

def validate_manifest(manifest):
    """Check what the JSON Schema of the manifest cannot say about ``database``."""
    database = manifest.get("database")
    if database is None:
        return
    if "entry" not in manifest:
        raise ValueError("Only a package with an entry declares collections.")
    for collection in database["collections"].values():
        fields = collection["fields"]
        if SERVER & fields.keys():
            raise ValueError("A collection declares a field the server writes.")
        for field in fields.values():
            if field.get("min", -SAFE) > field.get("max", SAFE):
                raise ValueError("A field has no possible value.")
            if (field["type"] != "string" and "maxLength" in field
                    or field["type"] != "number" and field.keys() & {"min", "max"}):
                raise ValueError("A limit does not belong to the field's type.")
        for index in collection.get("indexes", []):
            if any(fields.get(name, {}).get("type") in (None, "object", "array") for name in index["fields"]):
                raise ValueError("An index names a field it cannot use.")


def fits(old, new):
    """Whether records written under ``old`` are all valid under ``new``.

    Only additions fit: new optional fields and wider limits. A collection that would
    start to reach more readers does not, since its records were written for fewer.
    """
    if READERS.index(new.get("read", "gm")) > READERS.index(old.get("read", "gm")):
        return False
    if (old.get("read") == "owner") != (new.get("read") == "owner"):
        return False
    before, after = old["fields"], new["fields"]
    if before.keys() - after.keys() or any(after[name].get("required") for name in after.keys() - before.keys()):
        return False
    for name, field in before.items():
        other = after[name]
        if (field["type"] != other["type"] or other.get("required") and not field.get("required")
                or other.get("maxLength", MAX_STRING) < field.get("maxLength", MAX_STRING)
                or other.get("min", -SAFE) > field.get("min", -SAFE)
                or other.get("max", SAFE) < field.get("max", SAFE)):
            return False
    kept = [set(index["fields"]) for index in old.get("indexes", [])]
    return all(set(index["fields"]) in kept for index in new.get("indexes", []))


def declaration(campaign_id, module_id, name):
    """The collection as the release this table runs declares it, and its schema version."""
    selected = ModuleSet.objects.filter(campaign_id=campaign_id).values_list("modules", flat=True).first() or {}
    manifest = Package.objects.filter(module_id=module_id, version=selected.get(module_id)).values_list("manifest", flat=True).first()
    database = (manifest or {}).get("database", {})
    schema = database.get("collections", {}).get(name)
    if schema is None:
        raise ModuleFailure("not_found", f'The manifest does not declare the collection "{name}".')
    return schema, database["version"]


class Collection:
    """One collection for one member, under the declaration its records follow."""

    def __init__(self, who, module_id, name):
        self.who, self.module_id, self.name = who, module_id, name
        self.schema, self.schema_version = declaration(who.campaign_id, module_id, name)
        self.row = ModuleCollection.objects.filter(
            campaign_id=who.campaign_id, module_id=module_id, name=name).first()
        # Records an incompatible release cannot hold keep their own declaration.
        self.outdated = bool(self.row and self.row.records_count and not fits(self.row.schema, self.schema))
        if self.outdated:
            self.schema = self.row.schema
        self.fields = self.schema["fields"]
        self.owned = self.schema.get("read") == "owner"
        self.documents = Documents(who)

    @property
    def gm(self):
        return self.who.role == "gm"

    def visible(self):
        """The records this member may read, before anything else is asked of them."""
        if self.row is None:
            return ModuleRecord.objects.none()
        rows = self.row.records.all()
        read = self.schema.get("read", "gm")
        if self.gm or read == "everyone":
            return rows
        if read == "owner" and self.who.role == "player":
            return rows.filter(owner_id=str(self.who.user_id))
        return rows.none()

    # What a record looks like outside.

    def project(self, rows):
        references = {name: field["type"] for name, field in self.fields.items() if field["type"] in DOCUMENTS}
        if not self.gm:
            self.documents.load((kind, row.data.get(name)) for row in rows for name, kind in references.items())
        result = []
        for row in rows:
            # Every declared field is there: an empty one and one kept from this member look alike.
            record = {name: row.data.get(name) for name in self.fields}
            if not self.gm:
                for name, kind in references.items():
                    if record[name] is not None and not self.documents.readable(kind, record[name]):
                        record[name] = None
            record.update(id=str(row.pk), version=row.version, createdAt=row.created_at, updatedAt=row.updated_at)
            if self.owned:
                record["ownerId"] = row.owner_id or None
            result.append(record)
        return result

    # Questions.

    def column(self, name, *, order=False):
        """The type of a field a query names, and the expression that reads it."""
        if name in COLUMNS and (name != "ownerId" or self.owned):
            return ("string" if name in ("id", "ownerId") else "number"), F(COLUMNS[name])
        field = self.fields.get(name) if isinstance(name, str) else None
        if field is None or field["type"] in ("object", "array") or order and field["type"] in DOCUMENTS:
            raise ModuleFailure("invalid_data", f'The query cannot use the field "{str(name)[:80]}".')
        # The name is one of the declaration's, and Django quotes it as a path of its own.
        text = KeyTextTransform(name, "data")
        return field["type"], Cast(text, FloatField()) if field["type"] in ("number", "timestamp") else Cast(text, CharField())

    def operand(self, name, kind, value):
        """A value of the field's own type, as the database compares it."""
        if name == "id":
            return reference(value)
        if kind == "boolean" and type(value) is bool:
            return "true" if value else "false"
        if kind in ("number", "timestamp") and type(value) in (int, float) and abs(value) <= SAFE:
            return value
        if kind == "string" and isinstance(value, str) and len(value) <= MAX_STRING:
            return value
        if kind in DOCUMENTS:
            return reference(value)
        raise ModuleFailure("invalid_data", f'The query compares "{name}" with another type.')

    def filtered(self, rows, given):
        if given is None:
            return rows
        if not isinstance(given, dict) or len(given) > 16:
            raise ModuleFailure("invalid_data", "A filter is an object of up to 16 fields.")
        for position, (name, wanted) in enumerate(given.items()):
            kind, expression = self.column(name)
            tests = wanted if isinstance(wanted, dict) else {"$eq": wanted}
            if not tests or isinstance(wanted, dict) and tests.keys() - OPERATORS:
                raise ModuleFailure("invalid_data", "A filter takes a value, $in, $gt, $gte, $lt or $lte.")
            alias = f"filter_{position}"
            rows = rows.alias(**{alias: expression})
            for operator, value in tests.items():
                document = kind in DOCUMENTS
                if operator == "$eq" and value is None:
                    if document and not self.gm:
                        # An answer would tell the empty ones from those kept from this member.
                        raise ModuleFailure("invalid_data", f'Only the GM looks for an empty "{name}".')
                    empty = Q(**{f"{alias}__isnull": True})
                    rows = rows.filter(empty | Q(**{alias: ""}) if name == "ownerId" else empty)
                    continue
                if operator in ("$eq", "$in"):
                    values = value if operator == "$in" else [value]
                    if not isinstance(values, list) or len(values) > MAX_IN:
                        raise ModuleFailure("invalid_data", f"$in takes a list of up to {MAX_IN} values.")
                    values = [self.operand(name, kind, one) for one in values]
                    if document and not self.gm:
                        # A member finds records only through documents they can read.
                        self.documents.load((kind, one) for one in values)
                        values = [one for one in values if self.documents.readable(kind, one)]
                    rows = rows.filter(**{f"{alias}__in": values})
                    continue
                if kind == "boolean" or document or name in ("id", "ownerId"):
                    raise ModuleFailure("invalid_data", f'The query cannot compare the order of "{name}".')
                rows = rows.filter(**{f"{alias}__{operator[1:]}": self.operand(name, kind, value)})
        return rows

    def find(self, data):
        limit = data.get("limit", LIMITS["databasePage"])
        if type(limit) is not int or not 1 <= limit <= LIMITS["databasePageMax"]:
            raise ModuleFailure("invalid_data", f"A page has 1 to {LIMITS['databasePageMax']} records.")
        order = self.order(data.get("orderBy"))
        rows = self.filtered(self.visible(), data.get("filter")).alias(
            **{f"sort_{index}": expression for index, (_, _, expression) in enumerate(order)})
        question = self.question(data)
        if data.get("cursor") is not None:
            rows = rows.filter(self.after(order, self.opened(data["cursor"], question)))
        # Empty fields come last in both directions, and the id settles every tie.
        rows = rows.order_by(*(F(f"sort_{index}").desc(nulls_last=True) if descending else F(f"sort_{index}").asc(nulls_last=True)
                               for index, (_, descending, _) in enumerate(order)), "pk")
        found = list(rows.annotate(**{f"seen_{index}": F(f"sort_{index}") for index in range(len(order))})[:limit + 1])
        page, cursor = found[:limit], None
        if len(found) > limit:
            last = page[-1]
            cursor = signing.dumps([question, [getattr(last, f"seen_{index}") for index in range(len(order))], str(last.pk)],
                                   salt="gravewright.module-database", compress=True)
        return {"items": self.project(page), "nextCursor": cursor}

    def order(self, given):
        if given is None:
            given = [{"field": "createdAt"}]
        if (not isinstance(given, list) or len(given) > MAX_ORDER
                or any(not isinstance(row, dict) or row.keys() - {"field", "direction"} or "field" not in row
                       or row.get("direction", "asc") not in ("asc", "desc") for row in given)):
            raise ModuleFailure("invalid_data", f"orderBy lists up to {MAX_ORDER} {{ field, direction }}.")
        order = []
        for row in given:
            if row["field"] == "id" or any(row["field"] == name for name, _, _ in order):
                raise ModuleFailure("invalid_data", "orderBy names each field once, and never the id.")
            kind, expression = self.column(row["field"], order=True)
            if kind == "string" and row["field"] not in COLUMNS:
                # The cursor carries what the page was ordered by, so it takes only the start of a text.
                expression = Substr(expression, 1, MAX_SORTED)
            order.append((row["field"], row.get("direction") == "desc", expression))
        return order

    def question(self, data):
        """What a cursor belongs to: this member's view of this collection and one query."""
        who = self.who
        text = json.dumps([str(who.campaign_id), self.module_id, self.name, str(who.user_id), who.role, self.schema,
                           data.get("filter"), data.get("orderBy")], sort_keys=True, separators=(",", ":"))
        return sha256(text.encode()).hexdigest()

    @staticmethod
    def opened(cursor, question):
        try:
            asked, values, last = signing.loads(cursor, salt="gravewright.module-database")
        except (signing.BadSignature, TypeError, ValueError, AttributeError):
            asked = None
        if asked != question:
            raise ModuleFailure("invalid_data", "The cursor belongs to another query.")
        return values, last

    @staticmethod
    def after(order, place):
        """The records after ``place`` in this order."""
        values, last = place
        result = Q(pk__gt=last)
        for index in reversed(range(len(order))):
            name, value = f"sort_{index}", values[index]
            if value is None:
                result = Q(**{f"{name}__isnull": True}) & result
            else:
                beyond = Q(**{f"{name}__{'lt' if order[index][1] else 'gt'}": value}) | Q(**{f"{name}__isnull": True})
                result = beyond | Q(**{name: value}) & result
        return result

    # Changes, inside the caller's transaction and lock.

    def write(self, action, data):
        if self.outdated:
            raise ModuleFailure("unavailable", f'The data of "{self.name}" at this table has an older format and is read-only.')
        if self.row is None:
            self.row = ModuleCollection(campaign_id=self.who.campaign_id, module_id=self.module_id, name=self.name)
        row = None
        if action != "insert":
            row = self.visible().filter(pk=reference(data.get("id"))).first() if self.row.pk else None
            if row is None:
                raise ModuleFailure("not_found", "The record no longer exists.")
            if type(data.get("ifVersion")) is not int:
                raise ModuleFailure("invalid_data", "Changing a record takes ifVersion, the version that was read.")
            if data["ifVersion"] != row.version:
                raise ModuleFailure("conflict", "The record changed meanwhile.")
        if action == "remove":
            self.count(-1, -row.size)
            row.delete()
            return None
        values = self.clean(data.get("data" if action == "insert" else "patch"), row.data if row else {})
        now = int(time() * 1000)
        if row is None:
            row = ModuleRecord(created_at=now, version=0, size=0)
        if "owner" in data:
            row.owner_id = self.owner(data["owner"])
        size = len(json.dumps(values, separators=(",", ":")).encode())
        if size > LIMITS["databaseRecordBytes"]:
            raise ModuleFailure("limit", f"A record takes at most {LIMITS['databaseRecordBytes'] // 1024} KB.")
        self.unique(values, row)
        self.count(1 if action == "insert" else 0, size - row.size)
        row.collection, row.data, row.size, row.updated_at = self.row, values, size, now
        row.version += 1
        row.save(force_insert=action == "insert")
        return self.project([row])[0]

    def count(self, records, size):
        """Keep the module's share of this table, and refuse what would exceed it."""
        row = self.row
        row.schema, row.schema_version = self.schema, self.schema_version
        row.records_count += records
        row.bytes_used += size
        if records > 0 and row.records_count > LIMITS["databaseRecords"]:
            raise ModuleFailure("limit", f"A collection takes at most {LIMITS['databaseRecords']} records.")
        if size > 0:
            others = ModuleCollection.objects.filter(campaign_id=row.campaign_id, module_id=row.module_id).exclude(pk=row.pk)
            if sum(others.values_list("bytes_used", flat=True)) + row.bytes_used > LIMITS["databaseTotalBytes"]:
                raise ModuleFailure("limit", "This module's data is full at this table.")
        row.save()

    def owner(self, value):
        if not self.owned:
            raise ModuleFailure("invalid_data", "Only a collection read by its owner takes an owner.")
        if value is None:
            return ""
        if not Membership.objects.filter(campaign_id=self.who.campaign_id, user_id=reference(value)).exists():
            raise ModuleFailure("not_found", "The owner of the record is not at this table.")
        return reference(value)

    def clean(self, given, before):
        """The whole record after ``given``, each value checked against its field."""
        if not isinstance(given, dict):
            raise ModuleFailure("invalid_data", "A record is an object.")
        for name in given:
            if name not in self.fields:
                raise ModuleFailure("invalid_data", f'The collection has no field "{name[:80]}".')
        values = {**before, **{name: value for name, value in given.items()}}
        for name, field in self.fields.items():
            if values.get(name) is None:
                if field.get("required"):
                    raise ModuleFailure("invalid_data", f'The field "{name}" is required.')
                values.pop(name, None)
            elif name in given:
                values[name] = clean_value(name, field, values[name])
                if field["type"] in DOCUMENTS and values[name] != before.get(name) and not self.documents.exists(field["type"], values[name]):
                    raise ModuleFailure("not_found", f'The {field["type"]} in "{name}" does not exist.')
        return values

    def unique(self, values, row):
        for index in self.schema.get("indexes", []):
            names = sorted(index["fields"])
            # As in most databases, a record with an empty field never repeats another.
            if any(values.get(name) is None for name in names) or not self.row.pk:
                continue
            rows = self.row.records.exclude(pk=row.pk)
            for position, name in enumerate(names):
                kind, expression = self.column(name)
                rows = rows.alias(**{f"key_{position}": expression}).filter(
                    **{f"key_{position}": self.operand(name, kind, values[name])})
            if rows.exists():
                raise ModuleFailure("conflict", f"Another record already has this {' and '.join(index['fields'])}.")


def reference(value):
    try:
        if isinstance(value, str) and len(value) == 36:
            return str(uuid.UUID(value))
    except ValueError:
        pass
    raise ModuleFailure("invalid_data", "An id is expected.")


def clean_value(name, field, value):
    kind = field["type"]
    if kind in DOCUMENTS:
        return reference(value)
    if kind == "boolean" and type(value) is bool:
        return value
    if kind == "string" and isinstance(value, str) and "\x00" not in value:
        if len(value) > field.get("maxLength", MAX_STRING):
            raise ModuleFailure("invalid_data", f'The field "{name}" takes up to {field["maxLength"]} characters.')
        return value
    if kind == "timestamp" and type(value) is int and 0 <= value <= SAFE:
        return value
    if kind == "number" and type(value) in (int, float) and abs(value) <= SAFE:
        if not field.get("min", -SAFE) <= value <= field.get("max", SAFE):
            raise ModuleFailure("invalid_data", f'The field "{name}" is out of its limits.')
        return value
    if kind == "object" and isinstance(value, dict) or kind == "array" and isinstance(value, list):
        try:
            json.dumps(value, allow_nan=False)
        except (TypeError, ValueError, RecursionError):
            raise ModuleFailure("invalid_data", f'The field "{name}" must be JSON.') from None
        return value
    raise ModuleFailure("invalid_data", f'The field "{name}" is a {kind}.')


class Documents:
    """Which documents of the table exist and which of them one member may read."""

    def __init__(self, who):
        self.who, self.known = who, {}

    def rows(self, kind, ids):
        from gravewright.actors.models import Actor
        from gravewright.items.models import Item
        from gravewright.journals.models import Journal
        from gravewright.maps.models import Scene
        from gravewright.tokens.models import Token
        model, table = {"actor": (Actor, "campaign_id"), "item": (Item, "campaign_id"), "journal": (Journal, "campaign_id"),
                        "scene": (Scene, "campaign_id"), "token": (Token, "scene__campaign_id")}[kind]
        return model.objects.filter(pk__in=ids, **{table: self.who.campaign_id})

    def exists(self, kind, value):
        return self.rows(kind, [value]).exists()

    def load(self, wanted):
        groups = {}
        for kind, value in wanted:
            if value is not None and (kind, value) not in self.known:
                groups.setdefault(kind, set()).add(value)
        for kind, ids in groups.items():
            self.known.update({(kind, value): False for value in ids})
            for row in self.rows(kind, ids):
                self.known[kind, str(row.pk)] = self.reads(kind, row)

    def readable(self, kind, value):
        return self.known.get((kind, value), False)

    def reads(self, kind, row):
        who = self.who
        try:
            if kind == "actor":
                from gravewright.actors.services import access
                return bool(access(row, who))
            if kind == "item":
                from gravewright.items.services import access
                return bool(access(row, who))
            if kind == "journal":
                from gravewright.journals.services import get
                return bool(get(str(row.pk), who))
            from gravewright.maps.services import scene
            scene(str(row.pk if kind == "scene" else row.scene_id), who)
            if kind == "token":
                from gravewright.tokens.services import variant_visible
                from gravewright.tokens.visibility import receives
                return bool(variant_visible(row, who) and receives(row, who))
            return True
        except (JournalError, MapError):
            return False


# Transport ---------------------------------------------------------------------

@require_http_methods(["GET", "POST"])
@authenticated
@explained
def call(request, table_id, module_id):
    """Answer one question about a collection, or let the GM change one record.

    Questions are GET requests, the only ones a streamer may send; changes are POST.
    """
    from .views import identity
    data = asked(request) if request.method == "GET" else read_json(request)
    action = data.get("action")
    if (not isinstance(action, str) or action not in ACTIONS or not isinstance(data.get("collection"), str)
            or data.keys() - ACTIONS[action] - {"action", "collection", "moduleSetRevision"}):
        raise ModuleFailure("invalid_data")
    writes = action in ("insert", "update", "remove")
    if writes != (request.method == "POST"):
        raise ModuleFailure("invalid_data")
    try:
        if writes:
            # Before the pace, so nobody else uses up the GM's writes.
            writer(table_id, request.user.pk)
            if not pace.take((table_id, module_id)):
                raise ModuleFailure("limit", f"A module writes records up to {pace.rate} times a second.")
        # Questions take no write lock: SQLite would hold it for the whole read.
        with transaction.atomic() if writes else read_scope():
            if writes:
                Campaign.objects.select_for_update().filter(pk=table_id).first()
            identity(request, table_id, module_id, data)
            who = writer(table_id, request.user.pk) if writes else member(table_id, request.user.pk)
            collection = Collection(who, module_id, data["collection"])
            if writes:
                value = collection.write(action, data)
            elif action == "find":
                value = collection.find(data)
            elif action == "count":
                value = collection.filtered(collection.visible(), data.get("filter")).count()
            else:
                row = collection.visible().filter(pk=reference(data.get("id"))).first()
                value = collection.project([row])[0] if row else None
        response = JsonResponse({"value": value})
        response["Cache-Control"] = "no-store"
        return response
    except (JournalError, MapError) as error:
        code = {"not_found": "not_found", "invalid_input": "invalid_data"}.get(error.code, "permission_denied")
        raise ModuleFailure(code, str(error)) from None


def asked(request):
    """The question of a GET request, sent as JSON in one parameter."""
    given = request.GET.get("question", "")
    if len(given) > MAX_QUESTION:
        raise ModuleFailure("limit", "The filter is too long.")
    try:
        data = json.loads(given)
    except (ValueError, RecursionError):
        raise ModuleFailure("invalid_data") from None
    if not isinstance(data, dict):
        raise ModuleFailure("invalid_data")
    return data


def writer(campaign_id, user_id):
    who = member(campaign_id, user_id)
    if who.role != "gm":
        raise ModuleFailure("permission_denied", "Only the GM writes records.")
    return who
