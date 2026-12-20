"""Small owner-only update summaries for installed Marketplace packages."""

import hashlib
import json

from django.conf import settings
from django.core.cache import cache

from .marketplace import catalog, catalog_url, package_version
from .models import Package
from .packages import SDK_VERSION, ModuleFailure, compatible, host, package_type

CACHE_SECONDS = 5 * 60


def notification():
    """Return version summaries after the caller has authorized the host owner."""
    installed = list(Package.objects.only("module_id", "version", "manifest"))
    if not installed:
        return {"status": "current", "updates": []}
    if not settings.GRAVEWRIGHT_MARKETPLACE_URL:
        return {"status": "unconfigured", "updates": []}
    try:
        url = catalog_url()
        engine = host(require_trust=True)
        if not engine.keys:
            return {"status": "unconfigured", "updates": []}
        identity = json.dumps([url, str(engine.directory), engine.keys, SDK_VERSION], sort_keys=True)
        key = "package-update-notification:" + hashlib.sha256(identity.encode()).hexdigest()
        result = cache.get(key)
        if result is None:
            # Shared cache backends also coalesce requests across processes.
            if not cache.add(key + ":checking", True, CACHE_SECONDS):
                return {"status": "checking", "updates": []}
            try:
                records = catalog(engine)
                latest = {}
                for record in records:
                    if record.get("status") == "revoked" or not compatible(record["sdk"]):
                        continue
                    version = package_version(record["version"])
                    current = latest.get(record["id"])
                    if current is None or version > package_version(current["version"]):
                        latest[record["id"]] = {field: record[field] for field in ("id", "version", "type") if field in record}
                result = {"status": "current", "records": latest}
            except (ModuleFailure, OSError):
                result = {"status": "failed", "records": {}}
            finally:
                # Publish both success and failure before releasing the lease.
                if result is not None:
                    cache.set(key, result, CACHE_SECONDS)
                cache.delete(key + ":checking")
        if result["status"] == "failed":
            return {"status": "failed", "updates": []}
        # Recompare the current installation even while the catalog is cached.
        # Installing/removing a package therefore clears its alert immediately.
        current = {}
        for row in installed:
            previous = current.get(row.module_id)
            if previous is None or package_version(row.version) > package_version(previous.version):
                current[row.module_id] = row
        updates = []
        for row in current.values():
            record = result["records"].get(row.module_id)
            kind = package_type(row.manifest)
            if (record is None or record.get("type", "module") != kind
                    or package_version(record["version"]) <= package_version(row.version)):
                continue
            updates.append({
                "id": row.module_id,
                "name": row.manifest.get("name") or row.module_id,
                "type": kind,
                "currentVersion": row.version,
                "availableVersion": record["version"],
            })
        updates.sort(key=lambda item: (item["name"].casefold(), item["id"]))
        return {"status": "available" if updates else "current", "updates": updates}
    except (ModuleFailure, OSError):
        return {"status": "failed", "updates": []}
