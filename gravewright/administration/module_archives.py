"""What modules keep at a table, in campaign archives.

It travels in ``modules.json``, beside the campaign's own records: the shared storage
(``api.storage.table``) and the collections with their declarations and records. The
declarations tell which fields hold ids, so an import points them at the new documents.
Personal storage and live values stay out.
"""
import json
import re
import uuid

from gravewright.accounts.services import AuthError
from gravewright.modules import database
from gravewright.modules.models import ModuleCollection, ModuleRecord, ModuleValue
from gravewright.modules.packages import MAX_NAMESPACE, MAX_VALUE, Contracts, ModuleFailure

ENTRY = "modules.json"
MAX_BYTES = 128 * 1024 * 1024
MODULE_ID = re.compile(r"[a-z][a-z0-9]*(?:[.-][a-z0-9]+)+")
MODELS = {"actor": "gravewright_actors.actor", "token": "gravewright_tokens.token", "item": "gravewright_items.item",
          "scene": "gravewright_maps.scene", "journal": "gravewright_journals.journal"}


def count(campaign):
    """How many values and records a copy takes."""
    return (ModuleValue.objects.filter(campaign=campaign, user_key="").count()
            + sum(ModuleCollection.objects.filter(campaign=campaign).values_list("records_count", flat=True)))


def export(campaign, *, snapshot=False):
    values = [{"module": row.module_id, "key": row.key, "value": row.value}
              for row in ModuleValue.objects.filter(campaign=campaign, user_key="").order_by("module_id", "key")]
    collections = []
    for row in ModuleCollection.objects.filter(campaign=campaign).order_by("module_id", "name"):
        collections.append({
            "module": row.module_id, "name": row.name, "schemaVersion": row.schema_version, "schema": row.schema,
            "records": [{"id": str(record.pk), "data": record.data, "version": record.version,
                         "createdAt": record.created_at, "updatedAt": record.updated_at,
                         **({"ownerId": record.owner_id} if snapshot and record.owner_id else {})}
                        for record in row.records.order_by("pk")]})
    raw = json.dumps({"storage": values, "collections": collections}, separators=(",", ":")).encode()
    if len(raw) > MAX_BYTES:
        raise AuthError("archive_too_large", 413)
    return raw


def read(raw):
    """Check an untrusted ``modules.json`` whole, before anything of the archive is kept."""
    try:
        if len(raw) > MAX_BYTES:
            raise ValueError()
        content = json.loads(raw)
        if content.keys() != {"storage", "collections"} or any(not isinstance(rows, list) for rows in content.values()):
            raise ValueError()
        _storage(content["storage"])
        _collections(content["collections"])
        return content
    except (ModuleFailure, AttributeError, KeyError, TypeError, ValueError, RecursionError):
        raise AuthError("invalid_archive") from None


def _storage(rows):
    seen, used = set(), {}
    for row in rows:
        key, module = row["key"], row["module"]
        size = len(json.dumps(row["value"], allow_nan=False, separators=(",", ":")).encode())
        used[module] = used.get(module, 0) + size
        if (row.keys() != {"module", "key", "value"} or not _module(module) or not isinstance(key, str)
                or not 0 < len(key) <= 240 or "\x00" in key or (module, key) in seen
                or size > MAX_VALUE or used[module] > MAX_NAMESPACE):
            raise ValueError()
        seen.add((module, key))


def _module(value):
    return isinstance(value, str) and len(value) <= 120 and MODULE_ID.fullmatch(value)


def _collections(rows):
    declared, contracts, identifiers = {}, Contracts(), set()
    for row in rows:
        module = row["module"]
        if (row.keys() != {"module", "name", "schemaVersion", "schema", "records"} or not _module(module)
                or row["name"] in declared.setdefault(module, {})
                or not isinstance(row["records"], list) or len(row["records"]) > database.LIMITS["databaseRecords"]):
            raise ValueError()
        declared[module][row["name"]] = row["schema"]
        # The same checks a package passes when it is installed.
        manifest = {"id": module, "name": module, "version": "1.0.0", "description": "", "author": "-", "license": "-", "entry": "main.js",
                    "sdk": {"requires": ">=1.0.0", "tested": "1.0.0"},
                    "database": {"version": row["schemaVersion"], "collections": {row["name"]: row["schema"]}}}
        contracts.validate("schemas/manifest.json", manifest)
        database.validate_manifest(manifest)
        for record in row["records"]:
            if (record.keys() - {"ownerId"} != {"id", "data", "version", "createdAt", "updatedAt"}
                    or any(type(record[name]) is not int or not 0 < record[name] <= database.SAFE for name in ("version", "createdAt", "updatedAt"))
                    or record["version"] > 2 ** 31 - 1 or database.reference(record["id"]) in identifiers
                    or "ownerId" in record and (row["schema"].get("read") != "owner" or not database.reference(record["ownerId"]))):
                raise ValueError()
            identifiers.add(record["id"])
            _values(row["schema"], record["data"])
    # Each collection was checked alone; together they still have the limit of a manifest.
    if any(len(names) > database.LIMITS["databaseCollections"] for names in declared.values()):
        raise ValueError()


def _values(schema, data):
    fields = schema["fields"]
    if (not isinstance(data, dict) or data.keys() - fields.keys()
            or any(field.get("required") and data.get(name) is None for name, field in fields.items())
            or len(json.dumps(data, separators=(",", ":")).encode()) > database.LIMITS["databaseRecordBytes"]):
        raise ValueError()
    for name, value in data.items():
        database.clean_value(name, fields[name], value)


def restore(campaign, content, model_ids, inert, identifiers, *, snapshot):
    """Write what ``read`` accepted. A snapshot replaces what the table has and keeps every id."""
    from .archives import rewrite
    if snapshot:
        ModuleCollection.objects.filter(campaign=campaign).delete()
        ModuleValue.objects.filter(campaign=campaign, user_key="").delete()
    ids = {} if snapshot else {record["id"]: str(uuid.uuid4()) for row in content["collections"] for record in row["records"]}
    known = {**identifiers, **ids}

    def document(kind, value):
        """The copy of a document; one the archive left out stays an id nobody has."""
        if snapshot:
            return value
        key = (MODELS[kind], value)
        if model_ids.get(key) is not None:
            return str(model_ids[key])
        return inert.setdefault(key, str(uuid.uuid4()))

    def moved(field, value):
        if field["type"] in database.DOCUMENTS:
            return document(field["type"], value)
        if field["type"] in ("object", "array"):
            return rewrite(value, known, {})
        # A text may name another record; any other text is what somebody wrote.
        return ids.get(value, value) if field["type"] == "string" else value

    ModuleValue.objects.bulk_create([ModuleValue(
        campaign=campaign, module_id=row["module"], key=rewrite(row["key"], known, {})[:240],
        value=row["value"] if snapshot else rewrite(row["value"], known, {}), revision=uuid.uuid4().hex) for row in content["storage"]])
    for row in content["collections"]:
        collection = ModuleCollection(campaign=campaign, module_id=row["module"], name=row["name"],
                                      schema=row["schema"], schema_version=row["schemaVersion"])
        records = []
        for record in row["records"]:
            data = {name: moved(row["schema"]["fields"][name], value) for name, value in record["data"].items() if value is not None}
            records.append(ModuleRecord(
                id=ids.get(record["id"], record["id"]), collection=collection, data=data, version=record["version"],
                owner_id=record.get("ownerId", "") if snapshot else "", size=len(json.dumps(data, separators=(",", ":")).encode()),
                created_at=record["createdAt"], updated_at=record["updatedAt"]))
        collection.records_count, collection.bytes_used = len(records), sum(record.size for record in records)
        collection.save()
        ModuleRecord.objects.bulk_create(records, batch_size=500)
    used = {}
    for row in ModuleCollection.objects.filter(campaign=campaign):
        used[row.module_id] = used.get(row.module_id, 0) + row.bytes_used
    if any(size > database.LIMITS["databaseTotalBytes"] for size in used.values()):
        raise AuthError("invalid_archive")
