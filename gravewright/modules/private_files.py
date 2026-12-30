"""Package files that only members of a table running the module receive.

A file listed in ``privateFiles`` of the manifest leaves the package's public addresses.
With ``pack`` it follows that compendium pack: who may not read the pack, or uses an
edition that hides it, is not told that the file exists.
"""
import json
import mimetypes
from hashlib import sha256
from pathlib import PurePosixPath

from django.http import HttpResponse, JsonResponse
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_GET

from gravewright.campaigns.read_scope import scope as read_scope
from gravewright.campaigns.views import authenticated
from gravewright.journals.services import JournalError, member

from .packages import ModuleFailure, explained, host, safe_path


def declared(manifest):
    """The declarations of a manifest by path."""
    return {row["path"]: row for row in manifest.get("privateFiles", [])}


def validate_manifest(manifest, read):
    """Check the declared files. ``read(path)`` answers the bytes of a file, or raises KeyError."""
    rows = manifest.get("privateFiles", [])
    if len({row["path"].casefold() for row in rows}) != len(rows):
        raise ValueError("A private file is declared twice.")
    collections = manifest.get("content", {}).get("compendiums", [])
    # The page imports the entry by its public address, and collections have their own readers.
    public = {"manifest.json", manifest.get("entry"), *collections}
    packs = {}
    for row in rows:
        if str(safe_path(row["path"])) != row["path"] or row["path"] in public:
            raise ValueError("A private file is another file of the package, by its path.")
        read(row["path"])
        if "pack" not in row:
            continue
        collection = row["pack"]["compendium"]
        if collection not in collections:
            raise ValueError("The pack of a private file is in one of the declared compendiums.")
        if collection not in packs:
            packs[collection] = {pack["id"] for pack in json.loads(read(collection))["packs"]}
        if row["pack"]["id"] not in packs[collection]:
            raise ValueError("The pack of a private file does not exist.")


def readable(who, module_id, row):
    from gravewright.compendiums import catalog
    pack = row.get("pack")
    if pack is None:
        return True
    source = {"_module_id": module_id, "_module_path": pack["compendium"]}
    return any(True for _ in catalog.available(who, catalog._pack_id(None, source, pack)))


def package(table_id, module_id):
    from .models import ModuleSet, Package
    selected = ModuleSet.objects.filter(campaign_id=table_id).values_list("modules", flat=True).first() or {}
    row = Package.objects.filter(module_id=module_id, version=selected.get(module_id), revoked=False).first()
    if row is None:
        raise ModuleFailure("not_found")
    return row


@require_GET
@authenticated
@explained
def call(request, table_id, module_id, name=None):
    """The private files this member may read or, with ``name``, the bytes of one."""
    try:
        with read_scope():
            who, row = member(table_id, request.user.pk), package(table_id, module_id)
            rows = declared(row.manifest)
            if name is None:
                response = JsonResponse({"value": [path for path, found in rows.items() if readable(who, module_id, found)]})
                response["Cache-Control"] = "private, no-store"
                return response
            name = str(safe_path(name))
            if name not in rows or not readable(who, module_id, rows[name]):
                raise ModuleFailure("not_found")
    except JournalError as error:
        raise ModuleFailure("permission_denied", str(error)) from None
    # The browser may keep the file, but asks again before each use, so losing access takes effect.
    tag = f'"{sha256(f"{row.digest}/{name}".encode()).hexdigest()}"'
    if request.headers.get("If-None-Match") == tag:
        response = HttpResponse(status=304)
    else:
        response = HttpResponse(host().verify_installed(row, name), content_type=mimetypes.guess_type(name)[0] or "application/octet-stream")
        response["Content-Disposition"] = content_disposition_header(False, PurePosixPath(name).name)
        response["X-Content-Type-Options"] = "nosniff"
    response["ETag"] = tag
    response["Cache-Control"] = "private, no-cache"
    return response
