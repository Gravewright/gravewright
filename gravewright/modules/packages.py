"""Install browser packages with immutable release identities.

Packages cannot contain Python or native binaries. JavaScript later
runs in the user's main browser page, without a sandbox; signing keys therefore
identify trusted publishers, not permissions.
See ``docs/en/modules.md`` (``docs/pt-BR/modules.md`` in Portuguese).
"""

from __future__ import annotations

import base64
import hashlib
from functools import cached_property, wraps
import io
import json
import re
import shutil
import stat
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from jsonschema import Draft202012Validator

CONTRACTS = Path(__file__).with_name("contracts")
# One number for the whole module API: the contract the browser API is generated from.
CONTRACT = json.loads((CONTRACTS / "frontend.json").read_text(encoding="utf-8"))
SDK_VERSION = tuple(map(int, CONTRACT["version"].split(".")))
# Areas whose content a module may take over; the GM picks one when several do.
REPLACEABLE = frozenset(area for area, commands in CONTRACT["modules"]["areas"].items() if "replace" in commands)
MAX_ARCHIVE = 64 * 1024 * 1024
MAX_EXPANDED = 256 * 1024 * 1024
MAX_FILES = 4096
MAX_VALUE = 256 * 1024
MAX_NAMESPACE = 4 * 1024 * 1024

from django.db import transaction
from django.http import JsonResponse

from gravewright.accounts.services import AuthError

from .models import ModuleSet, ModuleValue, Package


def package_type(manifest):
    if 'django' in manifest:
        return 'django'  # Installed by an earlier host. It never runs and can only be removed.
    return 'system' if 'system' in manifest else 'module'


def refuse_django(manifest):
    if isinstance(manifest, dict) and 'django' in manifest:
        raise ModuleFailure('django_module', 'Django modules are not accepted.')


class ModuleFailure(AuthError):
    def __init__(self, code, message=None):
        self.message = message if isinstance(message, str) else code
        super().__init__(
            code,
            {
                "permission_denied": 403,
                "not_found": 404,
                "conflict": 409,
                "newer_installed": 409,
                "package_type_changed": 409,
                "system_required": 409,
                "update_in_progress": 409,
                "stale_context": 409,
                "limit": 429,
                "unavailable": 503,
            }.get(code, 400),
        )


def explained(view):
    """Answer a module's request with what went wrong in words too, for who writes the module."""
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except ModuleFailure as error:
            if error.message == error.code:
                raise
            return JsonResponse({"error": error.code, "message": error.message}, status=error.status)
    return wrapped


class MarketplaceConfigurationError(ModuleFailure):
    """A host configuration problem that the owner can diagnose and repair."""

    def __init__(self, code):
        super().__init__(code)
        self.status = 503


def validate_keys(keys):
    """Reject malformed trust stores instead of silently skipping publisher keys."""
    if not isinstance(keys, dict):
        raise MarketplaceConfigurationError("marketplace_keys_invalid")
    for key_id, value in keys.items():
        if not isinstance(key_id, str) or not key_id or not isinstance(value, str):
            raise MarketplaceConfigurationError("marketplace_keys_invalid")
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(value, validate=True))
        except ValueError:
            raise MarketplaceConfigurationError("marketplace_keys_invalid") from None
    return keys


def trusted_keys():
    """Read the current trust store without constructing a package host."""
    from django.conf import settings

    if not settings.GRAVEWRIGHT_MARKETPLACE_KEYS_FILE:
        return {}
    try:
        raw = Path(settings.GRAVEWRIGHT_MARKETPLACE_KEYS_FILE).read_text(encoding="utf-8")
    except OSError:
        raise MarketplaceConfigurationError("marketplace_keys_unreadable") from None
    except (UnicodeError, ValueError):
        raise MarketplaceConfigurationError("marketplace_keys_invalid") from None
    try:
        keys = json.loads(raw)
    except (ValueError, RecursionError):
        raise MarketplaceConfigurationError("marketplace_keys_invalid") from None
    return validate_keys(keys)


def canonical(record: dict) -> bytes:
    """Return the exact ASCII JSON bytes covered by the publisher's signature."""
    # Catalog fields are ASCII strings; no floating point/cross-language number ambiguity.
    return json.dumps(
        {k: v for k, v in record.items() if k != "signature"},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("ascii")


def version_range(value: str):
    """Parse a stable release comparator conjunction; reject unknown range syntax."""
    if not isinstance(value, str) or not value.strip():
        return None
    terms = []
    for term in value.split():
        match = re.fullmatch(
            r"(>=|<=|>|<|=)?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", term
        )
        if not match:
            return None
        operator, *digits = match.groups()
        terms.append((operator or "=", tuple(map(int, digits))))
    return terms


def satisfies(current, value: str) -> bool:
    """Whether a release tuple meets every comparison in ``value``."""
    terms = version_range(value)
    if terms is None:
        return False
    return all({
        ">=": current >= version,
        "<=": current <= version,
        ">": current > version,
        "<": current < version,
        "=": current == version,
    }[operator] for operator, version in terms)


def compatible(value: str) -> bool:
    return satisfies(SDK_VERSION, value)


def release(version):
    """Parse a stable three-component release, or return None."""
    match = (re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version)
             if isinstance(version, str) else None)
    return tuple(map(int, match.groups())) if match else None


def compendium_module(manifest) -> bool:
    """A browser module that supplies compendiums without registering a system."""
    return (isinstance(manifest, dict) and "content" in manifest
            and not {"system", "locales"} & set(manifest))


def safe_path(name: str) -> PurePosixPath:
    """Accept a relative archive path without traversal or URL interpretation."""
    if (
        not isinstance(name, str)
        or not name
        or any(c in name for c in ("\\", "\x00", ":", "%", "?", "#"))
    ):
        raise ModuleFailure("invalid_data", "Invalid package path")
    path = PurePosixPath(name)
    if path.is_absolute() or any(p in ("", ".", "..") for p in name.split("/")):
        raise ModuleFailure("invalid_data", "Invalid package path")
    return path


class Contracts:
    """Load the checked-in schemas and validate their JSON data boundaries."""
    def __init__(self):
        self.validators = {}
        for path in (CONTRACTS / "schemas").glob("*.json"):
            schema = json.loads(path.read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
            self.validators["schemas/" + path.name] = Draft202012Validator(schema)

    def validate(self, path, value):
        try:
            json.dumps(value, allow_nan=False)
            if not self.validators[path].is_valid(value):
                raise ValueError()
        except ValueError, TypeError, RecursionError:
            raise ModuleFailure("invalid_data") from None


class ModulePackages:
    """Manage immutable releases, activation revisions, and module JSON values.

    HTTP views own user/GM authorization. These lower-level methods assume callers
    have established that authority and enforce package and concurrency invariants.
    """
    def __init__(self, directory: Path, keys: dict[str, str] | None = None):
        self.keys = validate_keys(keys if keys is not None else {})
        # Resolve operator-selected storage aliases once (for example macOS
        # /var or Windows short paths). Links inside installed packages remain
        # forbidden by verify_installed; trusted ancestors are not package data.
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)

    @cached_property
    def contracts(self):
        # Reading verified package bytes needs no JSON-schema compiler. Keep
        # validation lazy and local to this host instance for mutation/SDK calls.
        return Contracts()

    def verify(self, record: dict, *, require_compatible=True):
        """Authenticate a catalog record, optionally allowing incompatible releases."""
        fields = {"id", "version", "sdk", "download", "sha256", "keyId", "signature"}
        if not isinstance(record, dict):
            raise ModuleFailure("invalid_data")
        if (
            not fields <= set(record)
            or set(record) - fields - {"status", "name", "description", "type", "tags"}
            or any(not isinstance(v, str) or not v.isascii() for k, v in record.items() if k != "tags")
        ):
            raise ModuleFailure("invalid_data", "Invalid signed record")
        tags = record.get("tags", [])
        if (not isinstance(tags, list) or len(tags) > 24
                or any(not isinstance(tag, str) or not tag.strip() or tag != tag.strip()
                       or len(tag) > 64 or any(ord(c) < 32 for c in tag) for tag in tags)
                or len({tag.casefold() for tag in tags}) != len(tags)):
            raise ModuleFailure("invalid_data", "Invalid package tags")
        if record.get("type", "module") not in {"module", "system"}:
            raise ModuleFailure("invalid_data", "Invalid package type")
        if not re.fullmatch("[a-f0-9]{64}", record["sha256"]):
            raise ModuleFailure("invalid_data")
        try:
            url = urlsplit(record["download"])
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username
                or url.password
                or url.fragment
            ):
                raise ValueError()
            url.port
        except ValueError:
            raise ModuleFailure("invalid_data") from None
        key = self.keys.get(record["keyId"])
        if not key:
            raise ModuleFailure("permission_denied", "Unknown marketplace signing key")
        try:
            Ed25519PublicKey.from_public_bytes(
                base64.b64decode(key, validate=True)
            ).verify(
                base64.b64decode(record["signature"], validate=True), canonical(record)
            )
        except ValueError, InvalidSignature:
            raise ModuleFailure(
                "permission_denied", "Invalid marketplace signature"
            ) from None
        if record.get("status", "active") not in ("active", "revoked"):
            raise ModuleFailure("invalid_data")
        if require_compatible and not compatible(record["sdk"]):
            raise ModuleFailure("unavailable", "Incompatible SDK")

    def revoke(self, record: dict):
        """Apply a signed revocation and invalidate every affected table's revision."""
        self.verify(record, require_compatible=False)
        if record.get("status") != "revoked":
            raise ModuleFailure("invalid_data")
        with transaction.atomic():
            Package.objects.filter(
                module_id=record["id"], version=record["version"]
            ).update(revoked=True, global_enabled=False)
            for row in ModuleSet.objects.select_for_update():
                if row.modules.get(record["id"]) == record["version"]:
                    del row.modules[record["id"]]
                    row.replacements = {
                        k: v for k, v in row.replacements.items() if v != record["id"]
                    }
                    row.revision = uuid.uuid4().hex
                    row.save()

    def install(self, record: dict, archive: bytes):
        """Validate and extract a release without permitting an ID/version overwrite."""
        self.verify(record)
        if record.get("status") == "revoked":
            raise ModuleFailure("permission_denied", "Revoked module version")
        return self._install(record, archive)

    def archive_manifest(self, archive: bytes):
        """Read and schema-check the manifest of an owner-supplied ZIP."""
        if len(archive) > MAX_ARCHIVE:
            raise ModuleFailure("invalid_data", "Archive exceeds the package limit")
        try:
            with zipfile.ZipFile(io.BytesIO(archive)) as package:
                info = package.getinfo("manifest.json")
                if info.file_size > 1024 * 1024:
                    raise ModuleFailure("invalid_data", "Manifest exceeds the package limit")
                manifest = json.loads(package.read(info))
        except (zipfile.BadZipFile, KeyError, ValueError, OSError):
            raise ModuleFailure("invalid_data", "Invalid module archive") from None
        refuse_django(manifest)
        self.contracts.validate("schemas/manifest.json", manifest)
        return manifest

    def install_local(self, archive: bytes, expected_type=None):
        """Install an owner-supplied ZIP without consulting a remote catalog."""
        if expected_type not in {None, "module", "system"}:
            raise ModuleFailure("invalid_data")
        manifest = self.archive_manifest(archive)
        record = {
            "source": "local",
            "id": manifest["id"],
            "version": manifest["version"],
            "sdk": manifest["sdk"]["requires"],
            "sha256": hashlib.sha256(archive).hexdigest(),
            "type": package_type(manifest),
        }
        if expected_type is not None and record["type"] != expected_type:
            raise ModuleFailure("invalid_data", "Package type does not match this library")
        if not compatible(record["sdk"]):
            raise ModuleFailure("unavailable", "Incompatible SDK")
        return self._install(record, archive)

    def _verify_stored_record(self, record):
        if not isinstance(record, dict):
            raise ModuleFailure("invalid_data", "Invalid package record")
        if record.get("source") != "local":
            self.verify(record)
            return
        if (set(record) != {"source", "id", "version", "sdk", "sha256", "type"}
                or record["type"] not in {"module", "system"}
                or any(not isinstance(record.get(field), str)
                       for field in ("id", "version", "sdk", "sha256"))
                or not re.fullmatch("[a-f0-9]{64}", record["sha256"])
                or not compatible(record["sdk"])):
            raise ModuleFailure("invalid_data", "Invalid local package record")

    def _install(self, record: dict, archive: bytes):
        if (
            len(archive) > MAX_ARCHIVE
            or hashlib.sha256(archive).hexdigest() != record["sha256"]
        ):
            raise ModuleFailure("invalid_data", "Archive digest or size mismatch")
        try:
            package = zipfile.ZipFile(io.BytesIO(archive))
            entries = package.infolist()
            if (
                len(entries) > MAX_FILES
                or sum(e.file_size for e in entries) > MAX_EXPANDED
            ):
                raise ModuleFailure("invalid_data", "Package quota exceeded")
            names = set()
            for entry in entries:
                name = entry.filename.rstrip("/") if entry.is_dir() else entry.filename
                safe_path(name)
                mode = entry.external_attr >> 16
                if (
                    stat.S_ISLNK(mode)
                    or (stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR))
                    or entry.flag_bits & 1
                ):
                    raise ModuleFailure("invalid_data", "Unsupported archive entry")
                if name.casefold() in names:
                    raise ModuleFailure("invalid_data", "Duplicate package path")
                names.add(name.casefold())
                if not entry.is_dir() and Path(name).suffix.lower() not in {
                    ".js",
                    ".mjs",
                    ".css",
                    ".json",
                    ".map",
                    ".html",
                    ".txt",
                    ".md",
                    ".svg",
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".webp",
                    ".gif",
                    ".avif",
                    ".ico",
                    ".pdf",
                    ".woff",
                    ".woff2",
                    ".ttf",
                    ".ogg",
                    ".ogv",
                    ".webm",
                    ".mp4",
                    ".mp3",
                    ".wav",
                    ".wasm",
                }:
                    raise ModuleFailure("invalid_data", "File type not allowed")
            manifest = json.loads(package.read("manifest.json"))
            self.contracts.validate("schemas/manifest.json", manifest)
            from gravewright.campaigns.variants import validate_manifest
            try:
                validate_manifest(manifest)
                from .database import validate_manifest as validate_database
                validate_database(manifest)
                from .workflows import validate_manifest as validate_workflows
                validate_workflows(manifest)
            except (ValueError, KeyError, TypeError):
                raise ModuleFailure("invalid_data") from None
            locale_catalogs = {}
            if "locales" in manifest:
                from .localization import validate_catalog
                if "system" in manifest or "en" in manifest["locales"]:
                    raise ModuleFailure("invalid_data")
                for locale_id, info in manifest["locales"].items():
                    path = str(safe_path(info["path"]))
                    if not path.endswith('.json') or package.getinfo(path).file_size > 2 * 1024 * 1024:
                        raise ModuleFailure("invalid_data")
                    messages = json.loads(package.read(path))
                    validate_catalog(messages)
                    locale_catalogs[locale_id] = {"name": info["name"], "messages": messages}
            if "system" in manifest:
                # A package owns its own ruleset identity; it cannot replace the
                # built-in system or declare ambiguous document type IDs.
                from gravewright.campaigns.systems import bundled
                if bundled(manifest["id"]) is not None:
                    raise ModuleFailure("invalid_data")
                for field in ("actorTypes", "itemTypes"):
                    types = manifest["system"].get(field, [])
                    if len({row["id"] for row in types}) != len(types):
                        raise ModuleFailure("invalid_data")
            if "content" in manifest:
                from gravewright.compendiums.content import MAX_COLLECTION_BYTES, requirement, validate_collection
                if "system" in manifest:
                    provider = manifest["id"]
                    definition = manifest['system']
                    actor_types = {row['id'] for row in definition.get('actorTypes', [])}
                    item_types = {row['id'] for row in definition.get('itemTypes', [])}
                else:
                    # The required system may be absent or change version after
                    # installation; activation and reads check its actual types.
                    required = requirement(manifest)
                    provider = required[0] if required else None
                    if required and (required[0] == manifest["id"]
                                     or (required[1] is not None and version_range(required[1]) is None)):
                        raise ModuleFailure("invalid_data", "Invalid required system")
                    actor_types = item_types = None
                for relative in manifest['content']['compendiums']:
                    path = str(safe_path(relative))
                    if not path.endswith('.json') or package.getinfo(path).file_size > MAX_COLLECTION_BYTES:
                        raise ModuleFailure('invalid_data', 'Invalid compendium path or size')
                    try:
                        value = json.loads(package.read(path))
                    except RecursionError:
                        raise ModuleFailure('invalid_data', 'Invalid compendium JSON depth') from None
                    try:
                        validate_collection(value, provider, actor_types, item_types)
                    except ValueError as error:
                        raise ModuleFailure('invalid_data', f'{relative}: {error}') from None
            if "privateFiles" in manifest:
                from .private_files import validate_manifest as validate_private_files
                try:
                    validate_private_files(manifest, package.read)
                except KeyError:
                    raise ModuleFailure("invalid_data", "A private file is missing") from None
                except ValueError as error:
                    raise ModuleFailure("invalid_data", str(error)) from None
            if "mapBuilder" in manifest:
                from gravewright.maps.builder_asset_packs import validate_archive
                validate_archive(package, manifest)
            if (
                manifest["id"] != record["id"]
                or manifest["version"] != record["version"]
                or manifest["sdk"]["requires"] != record["sdk"]
                or not compatible(manifest["sdk"]["requires"])
            ):
                raise ModuleFailure(
                    "invalid_data", "Manifest does not match signed record"
                )
            if "type" in record and record["type"] != package_type(manifest):
                raise ModuleFailure("invalid_data", "Package type does not match signed record")
            if "entry" in manifest or not (compendium_module(manifest) or "mapBuilder" in manifest):
                entry = str(safe_path(manifest["entry"]))
                if Path(entry).suffix not in (".js", ".mjs") or entry not in package.namelist():
                    raise ModuleFailure("invalid_data", "Missing JavaScript entry")
            # Catalog records do not distinguish language packages from browser
            # modules. Reject a kind change before storing the incoming release,
            # so a refused replacement leaves neither a row nor package files.
            for installed in Package.objects.filter(module_id=manifest["id"]).exclude(version=manifest["version"]):
                if (package_type(installed.manifest) != package_type(manifest)
                        or bool(installed.locale_catalogs) != bool(locale_catalogs)):
                    raise ModuleFailure("package_type_changed")
            archives = self.directory / "archives"
            archives.mkdir(exist_ok=True)
            archived = archives / (record["sha256"] + ".zip")
            if not archived.exists():
                staged = archives / (uuid.uuid4().hex + ".tmp")
                staged.write_bytes(archive)
                staged.replace(archived)
            destination = (
                self.directory
                / "packages"
                / manifest["id"]
                / manifest["version"]
                / record["sha256"]
            )
            with transaction.atomic():
                old = (
                    Package.objects.select_for_update()
                    .filter(module_id=manifest["id"], version=manifest["version"])
                    .first()
                )
                if old:
                    if old.digest != record["sha256"] or old.revoked:
                        raise ModuleFailure("conflict")
                    self.verify_installed(old)
                    return manifest
                destination.parent.mkdir(parents=True, exist_ok=True)
                temporary = Path(
                    tempfile.mkdtemp(prefix=".install-", dir=destination.parent)
                )
                try:
                    for file in entries:
                        if file.is_dir():
                            continue
                        target = temporary / file.filename
                        target.parent.mkdir(parents=True, exist_ok=True)
                        content = package.read(file)
                        if content.startswith(
                            (
                                b"MZ",
                                b"\x7fELF",
                                b"\xcf\xfa\xed\xfe",
                                b"\xfe\xed\xfa\xcf",
                            )
                        ):
                            raise ModuleFailure(
                                "invalid_data", "Native executable content rejected"
                            )
                        target.write_bytes(content)
                    if destination.exists():
                        shutil.rmtree(
                            destination
                        )  # orphan from interrupted installation
                    temporary.rename(destination)
                    Package.objects.create(
                        module_id=manifest["id"],
                        version=manifest["version"],
                        digest=record["sha256"],
                        manifest=manifest,
                        record=record,
                        locale_catalogs=locale_catalogs,
                    )
                finally:
                    if temporary.exists():
                        shutil.rmtree(temporary)
            return manifest
        except (zipfile.BadZipFile, KeyError, ValueError, OSError) as error:
            if isinstance(error, ModuleFailure):
                raise
            raise ModuleFailure("invalid_data", "Invalid module archive") from None

    def verify_installed(self, row, asset=None):
        """Recheck trust and extracted bytes; return verified bytes for one asset."""
        record = row.record
        self._verify_stored_record(record)
        archive = self.directory / "archives" / (row.digest + ".zip")
        try:
            if archive.stat().st_size > MAX_ARCHIVE:
                raise ModuleFailure("invalid_data", "Installed archive changed")
            raw = archive.read_bytes()
            if hashlib.sha256(raw).hexdigest() != record["sha256"]:
                raise ModuleFailure("invalid_data", "Installed archive changed")
            root = (
                self.directory / "packages" / row.module_id / row.version / row.digest
            )
            with zipfile.ZipFile(io.BytesIO(raw)) as package:
                names = {
                    entry.filename for entry in package.infolist() if not entry.is_dir()
                }
                if asset is not None and asset not in names:
                    raise ModuleFailure("not_found")
                if (
                    asset is None
                    and {
                        p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()
                    }
                    != names
                ):
                    raise ModuleFailure("invalid_data", "Installed package changed")
                for name in [asset] if asset is not None else names:
                    path = root / name
                    if any(
                        p.is_symlink() for p in (path, *path.parents)
                    ):
                        raise ModuleFailure("invalid_data", "Installed package changed")
                    if path.stat().st_size != package.getinfo(name).file_size:
                        raise ModuleFailure("invalid_data", "Installed package changed")
                    extracted = path.read_bytes()
                    if extracted != package.read(name):
                        raise ModuleFailure("invalid_data", "Installed package changed")
                    if asset is not None:
                        return extracted
        except OSError, zipfile.BadZipFile, KeyError:
            raise ModuleFailure(
                "invalid_data", "Installed package unavailable"
            ) from None

    def state(self, table_id):
        """Describe the selected, non-revoked releases and their authenticated URLs."""
        row = ModuleSet.objects.filter(campaign_id=table_id).first()
        modules, revision, replacements = (
            (row.modules, row.revision, row.replacements) if row else ({}, "0", {})
        )
        descriptors = []
        for module_id, version in modules.items():
            installed = Package.objects.filter(
                module_id=module_id, version=version, revoked=False
            ).first()
            if installed and "django" not in installed.manifest:
                # Declarative compendium/image modules may have no browser code, and a language package
                # only translates the table; both stay in the selection without mounting.
                language = bool(installed.locale_catalogs)
                requires = installed.manifest["sdk"]["requires"]
                if not compatible(requires):
                    # Written for another module API: listed for the GM, never started.
                    descriptors.append({"id": module_id, "version": version, "incompatible": requires,
                                        **({"language": True} if language else {})})
                    continue
                descriptors.append(
                    {
                        "id": module_id,
                        "version": version,
                        **({"language": True} if language else {}),
                        **({"entry": installed.manifest["entry"]}
                           if "entry" in installed.manifest and not language else {}),
                        "baseUrl": f"/api/module-packages/{module_id}/{version}/{installed.digest}/",
                    }
                )
        return {
            "tableId": str(table_id),
            "moduleSetRevision": revision,
            "modules": descriptors,
            # Choices saved for areas an earlier module API had are left out.
            "replacements": {area: chosen for area, chosen in replacements.items() if area in REPLACEABLE},
        }

    @transaction.atomic
    def configure(self, table_id, modules, replacements, expected_revision):
        """Atomically replace exact release selections if the caller's revision matches."""
        if (
            not isinstance(modules, dict)
            or not isinstance(replacements, dict)
            or len(modules) > 64
            or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in modules.items()
            )
            or any(k not in REPLACEABLE or v not in modules for k, v in replacements.items())
        ):
            raise ModuleFailure("invalid_data")
        from gravewright.campaigns.models import Campaign

        campaign = Campaign.objects.select_for_update().get(pk=table_id)
        row, _ = ModuleSet.objects.get_or_create(campaign_id=table_id)
        if row.revision != expected_revision:
            raise ModuleFailure("conflict")
        for module_id, version in modules.items():
            installed = Package.objects.filter(
                module_id=module_id, version=version, revoked=False
            ).first()
            if not installed:
                raise ModuleFailure("not_found")
            if "django" in installed.manifest:
                raise ModuleFailure("django_module", "Django modules are not accepted.")
            if not compatible(installed.manifest["sdk"]["requires"]):
                # One selected before the module API changed stays, so the GM can turn it off
                # or change something else; it does not start (see state).
                if row.modules.get(module_id) != version:
                    raise ModuleFailure("unavailable", "Incompatible SDK")
                continue
            self.verify_installed(installed)
            # Already selected releases stay selectable, so an unrelated change
            # never fails because their required system later changed; reads
            # then hide their packs until the GM repairs the selection.
            if compendium_module(installed.manifest) and row.modules.get(module_id) != version:
                self.check_requirement(campaign, installed, modules)
        row.modules, row.replacements, row.revision = (
            modules,
            replacements,
            uuid.uuid4().hex,
        )
        row.save()
        return self.state(table_id)

    def check_requirement(self, campaign, installed, modules):
        """Reject a compendium module whose required system this table cannot supply."""
        from gravewright.campaigns.systems import resolve_system_id
        from gravewright.compendiums.catalog import system_types
        from gravewright.compendiums.content import requirement, validate_collection
        required = requirement(installed.manifest)
        name = installed.manifest["name"]
        if required is None:
            actor_types = item_types = frozenset()
        else:
            system_id, versions = required
            if resolve_system_id(campaign.system) != system_id:
                raise ModuleFailure("system_required", f"{name} requires a table using the system {system_id}.")
            provider = system_types(campaign, modules, versions)
            if provider is None:
                raise ModuleFailure(
                    "system_required",
                    f"{name} requires the system {system_id}"
                    + (f" {versions}" if versions else "") + " active in this table.",
                )
            actor_types, item_types = provider[1], provider[2]
            variant = installed.manifest['content'].get('variant')
            if variant:
                variants = provider[3].manifest.get('system', {}).get('variants', {}) if provider[3] else {}
                if variant not in variants.get('values', []):
                    raise ModuleFailure('incompatible_content')
        root = self.directory / "packages" / installed.module_id / installed.version / installed.digest
        for relative in installed.manifest["content"]["compendiums"]:
            try:
                value = json.loads((root / str(safe_path(relative))).read_bytes())
                validate_collection(value, required[0] if required else None, actor_types, item_types)
            except (OSError, ValueError, RecursionError) as error:
                raise ModuleFailure("incompatible_content", f"{relative}: {error}") from None

    def check(self, table_id, module_id, revision):
        """Reject a module handle from an inactive or superseded activation set."""
        state = self.state(table_id)
        if state["moduleSetRevision"] != revision or not any(
            m["id"] == module_id and "entry" in m for m in state["modules"]
        ):
            raise ModuleFailure("stale_context")

    def storage(
        self,
        table_id,
        module_id,
        user_id,
        revision,
        action,
        key="",
        value=None,
        expected_revision=None,
    ):
        """Read or compare-and-swap JSON in one module/table/user namespace.

        An empty user ID selects shared table storage; views enforce GM-only writes.
        Missing values have no revision, so creation expects ``None``. Updates and
        deletes require the opaque revision returned by the preceding read/write.

        Reads (``get``, ``list``) take no write transaction: SQLite's IMMEDIATE
        transactions would hold the table's write lock for the whole read, and
        modules poll their storage. Each read still checks the activation
        revision, and a value is returned together with the revision a write
        must name, so a read that races a write is caught by that write's check.
        """
        if not isinstance(key, str) or len(key) > 240 or "\x00" in key:
            raise ModuleFailure("invalid_data")
        if action in ("get", "list"):
            self.check(table_id, module_id, revision)
            namespace = ModuleValue.objects.filter(
                campaign_id=table_id, module_id=module_id, user_key=str(user_id)
            )
            if action == "list":
                return list(
                    namespace.filter(key__startswith=key)
                    .order_by("key")
                    .values("key", "revision")
                )
            row = namespace.filter(key=key).first()
            return {"value": row.value, "revision": row.revision} if row else None
        with transaction.atomic():
            return self.write_storage(
                table_id, module_id, user_id, revision, action, key, value, expected_revision
            )

    def write_storage(
        self, table_id, module_id, user_id, revision, action, key, value, expected_revision
    ):
        """The compare-and-swap of ``storage``, inside its caller's transaction."""
        ModuleSet.objects.select_for_update().filter(campaign_id=table_id).first()
        self.check(table_id, module_id, revision)
        namespace = ModuleValue.objects.filter(
            campaign_id=table_id, module_id=module_id, user_key=str(user_id)
        )
        row = namespace.filter(key=key).first()
        if action not in ("set", "delete") or not key:
            raise ModuleFailure("invalid_data")
        if expected_revision is not None and not isinstance(expected_revision, str):
            raise ModuleFailure("invalid_data")
        if action == "delete" and not isinstance(expected_revision, str):
            raise ModuleFailure("invalid_data")
        if (row.revision if row else None) != expected_revision:
            raise ModuleFailure("conflict")
        from gravewright.campaigns.variants import storage_change, notify_storage_change
        variant = storage_change(table_id, module_id, user_id, key, action, value)
        if action == "delete":
            row.delete()
            notify_storage_change(table_id, variant, action, value)
            return None
        try:
            size = len(
                json.dumps(value, allow_nan=False, separators=(",", ":")).encode()
            )
            used = sum(
                len(json.dumps(v, separators=(",", ":")).encode())
                for v in namespace.exclude(key=key).values_list("value", flat=True)
            )
        except TypeError, ValueError, RecursionError:
            raise ModuleFailure("invalid_data") from None
        if size > MAX_VALUE or used + size > MAX_NAMESPACE:
            raise ModuleFailure("invalid_data")
        revision = uuid.uuid4().hex
        ModuleValue.objects.update_or_create(
            campaign_id=table_id,
            module_id=module_id,
            user_key=str(user_id),
            key=key,
            defaults={"value": value, "revision": revision},
        )
        notify_storage_change(table_id, variant, action, value)
        return {"value": value, "revision": revision}


def host(*, require_trust=False):
    """Build the package host from current settings and configured publisher keys."""
    from django.conf import settings

    directory = settings.GRAVEWRIGHT_MODULES_ROOT or Path(settings.MEDIA_ROOT) / "modules"
    try:
        keys = trusted_keys()
    except MarketplaceConfigurationError:
        if require_trust:
            raise
        keys = {}
    return ModulePackages(Path(directory), keys)
