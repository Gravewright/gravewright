"""Declarative, campaign-selected Map Builder image packs; never execute code.

Paths in pack JSON are relative to the package root, not the JSON file. Reads
authenticate the installed archive and extracted files before returning paths.
This module neither installs assets into campaigns nor writes database rows.
"""

import io
import json
import logging
import re
import warnings
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from PIL import Image

from gravewright.modules.packages import ModuleFailure, safe_path
from .services import MapError, manage, member

MAX_PACK_BYTES = 1024 * 1024
MAX_IMAGE_BYTES = 16 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
MAX_PACK_PIXELS = 256_000_000
MAX_ASSETS = 512
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9._-]{0,119}\Z")
FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}
ROLES = {"floor", "wall", "door", "decoration"}
logger = logging.getLogger(__name__)


def _invalid(message):
    raise ModuleFailure("invalid_data", message)


def _text(value, limit):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any(ord(char) < 32 for char in value)):
        _invalid("Invalid Map Builder pack text or credits.")
    return value


def _identifier(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        _invalid("Invalid Map Builder pack or asset ID.")
    return value


def _url(value):
    _text(value, 2048)
    try:
        parsed = urlsplit(value)
        valid = (parsed.scheme in {"http", "https"} and parsed.hostname
                 and not parsed.username and not parsed.password
                 and not any(char.isspace() for char in value))
        parsed.port  # Reject malformed or out-of-range ports, even without a request.
        URLValidator(schemes=["http", "https"])(value)
    except (ValueError, ValidationError):
        valid = False
    if not valid:
        _invalid("Map Builder credit URLs must use HTTP or HTTPS.")
    return value


def validate_pack(value):
    """Validate a JSON catalog and return a fresh, bounded declarative value."""
    required = {"id", "name", "author", "license", "perspective", "assets"}
    if (not isinstance(value, dict) or not required <= value.keys()
            or value.keys() - required - {"source", "licenseUrl"}
            or value.get("perspective") != "top-down"):
        _invalid("Map Builder packs must declare credits, assets and top-down perspective.")
    result = {"id": _identifier(value["id"]), "perspective": "top-down"}
    for field, limit in (("name", 160), ("author", 240), ("license", 240)):
        result[field] = _text(value[field], limit)
    for field in ("source", "licenseUrl"):
        if field in value:
            result[field] = _url(value[field])
    rows = value["assets"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ASSETS:
        _invalid("Map Builder packs must contain 1 to 512 images.")
    assets, identifiers, files, families = [], set(), set(), {}
    for row in rows:
        required_asset = {"id", "name", "file", "role"}
        if (not isinstance(row, dict) or not required_asset <= row.keys()
                or row.keys() - required_asset - {"collection", "family"}
                or not isinstance(row.get("role"), str) or row["role"] not in ROLES):
            _invalid("Invalid Map Builder image metadata or role.")
        asset_id = _identifier(row["id"])
        relative = str(safe_path(_text(row["file"], 240)))
        if Path(relative).suffix.lower() not in FORMATS:
            _invalid("Map Builder images must be PNG, JPEG or WebP files.")
        if asset_id in identifiers or relative.casefold() in files:
            _invalid("Duplicate Map Builder image ID or path.")
        identifiers.add(asset_id)
        files.add(relative.casefold())
        asset = {"id": asset_id, "name": _text(row["name"], 160),
                 "file": relative, "role": row["role"]}
        for field in ("collection", "family"):
            if field in row:
                asset[field] = _text(row[field], 80).strip()
        if "family" in asset and families.setdefault(asset["family"], asset["role"]) != asset["role"]:
            _invalid("A Map Builder image family must contain only one asset type.")
        assets.append(asset)
    return {**result, "assets": assets}


def _json(raw):
    if len(raw) > MAX_PACK_BYTES:
        _invalid("Map Builder pack JSON exceeds 1 MiB.")
    try:
        return validate_pack(json.loads(raw))
    except (ValueError, RecursionError):
        _invalid("Invalid Map Builder pack JSON.")


def validate_image(raw, relative):
    """Fully decode one static image, checking format and dimensions first."""
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        _invalid("Map Builder images must be smaller than 16 MiB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                width, height = image.size
                if (image.format != FORMATS.get(Path(relative).suffix.lower())
                        or not 0 < width * height <= MAX_IMAGE_PIXELS
                        or getattr(image, "n_frames", 1) != 1):
                    _invalid("Map Builder images must be static PNG, JPEG or WebP with at most 16 million pixels.")
                image.verify()
            with Image.open(io.BytesIO(raw)) as image:
                image.load()
                return {"width": width, "height": height}
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError,
            Image.DecompressionBombWarning):
        _invalid("A Map Builder image could not be decoded.")


def _paths(manifest):
    value = manifest.get("mapBuilder")
    if (not isinstance(value, dict) or set(value) != {"packs"}
            or not isinstance(value["packs"], list) or not 1 <= len(value["packs"]) <= 16):
        _invalid("A Map Builder module must declare 1 to 16 pack JSON files.")
    paths = [str(safe_path(_text(path, 240))) for path in value["packs"]]
    if (len(set(path.casefold() for path in paths)) != len(paths)
            or any(Path(path).suffix.lower() != ".json" for path in paths)):
        _invalid("Map Builder pack paths must be unique JSON files.")
    return paths


def validate_archive(package, manifest):
    """Validate pack JSON and original artwork before package extraction."""
    identifiers, images = set(), {}
    for relative in _paths(manifest):
        if package.getinfo(relative).file_size > MAX_PACK_BYTES:
            _invalid("Map Builder pack JSON exceeds 1 MiB.")
        pack = _json(package.read(relative))
        if pack["id"] in identifiers:
            _invalid("Duplicate Map Builder pack ID.")
        identifiers.add(pack["id"])
        pixels = 0
        for asset in pack["assets"]:
            path = asset["file"]
            if package.getinfo(path).file_size > MAX_IMAGE_BYTES:
                _invalid("Map Builder images must be smaller than 16 MiB.")
            if path not in images:
                images[path] = validate_image(package.read(path), path)
            size = images[path]
            pixels += size["width"] * size["height"]
            if pixels > MAX_PACK_PIXELS:
                _invalid("Map Builder pack images exceed 256 million pixels in total.")


def _selected(campaign_id, user_id):
    from gravewright.modules.models import ModuleSet, Package
    who = member(campaign_id, user_id)
    manage(who)
    selected = ModuleSet.objects.filter(campaign_id=who.campaign_id).values_list("modules", flat=True).first() or {}
    if not isinstance(selected, dict):
        return []
    return [row for row in Package.objects.filter(module_id__in=list(selected), revoked=False).order_by("module_id")
            if selected.get(row.module_id) == row.version and isinstance(row.manifest, dict)
            and "mapBuilder" in row.manifest]


def _read(manager, row, pack_id=None):
    """Verify a release once, then read its validated metadata and images."""
    from gravewright.modules.packages import compatible
    base = manager.directory / "packages" / str(safe_path(row.module_id)) / str(safe_path(row.version)) / str(safe_path(row.digest))
    manager.verify_installed(row)
    manifest = json.loads((base / "manifest.json").read_bytes())
    manager.contracts.validate("schemas/manifest.json", manifest)
    if (manifest != row.manifest or manifest["id"] != row.module_id
            or manifest["version"] != row.version or row.digest != row.record.get("sha256")
            or not compatible(manifest["sdk"]["requires"])):
        _invalid("The installed Map Builder module metadata changed.")
    seen, packs = set(), []
    for relative in _paths(manifest):
        catalog_path = base / relative
        if catalog_path.stat().st_size > MAX_PACK_BYTES:
            _invalid("Map Builder pack JSON exceeds 1 MiB.")
        pack = _json(catalog_path.read_bytes())
        if pack["id"] in seen:
            _invalid("Duplicate Map Builder pack ID.")
        seen.add(pack["id"])
        metadata = {key: value for key, value in pack.items() if key != "assets"}
        metadata.update(moduleId=row.module_id, version=row.version, digest=row.digest,
                        assetCount=len(pack["assets"]))
        if pack_id is None:
            packs.append(metadata)
            continue
        if pack["id"] != pack_id:
            continue
        assets, pixels = [], 0
        for asset in pack["assets"]:
            path = base / asset["file"]
            if (not path.resolve().is_relative_to(base.resolve())
                    or any(part.is_symlink() for part in (path, *path.parents))
                    or path.stat().st_size > MAX_IMAGE_BYTES):
                _invalid("The installed Map Builder image path or size changed.")
            dimensions = validate_image(path.read_bytes(), asset["file"])
            pixels += dimensions["width"] * dimensions["height"]
            if pixels > MAX_PACK_PIXELS:
                _invalid("Map Builder pack images exceed 256 million pixels in total.")
            assets.append({**asset, **dimensions, "path": path.resolve()})
        packs.append({**metadata, "assets": assets})
    return packs


def _read_error(error):
    # Diagnostics stay explicit; one corrupted pack must not look like a valid,
    # empty library. The builder's HTTP adapter already handles MapError.
    detail = getattr(error, "message", None) or str(error)
    logger.warning("Installed Map Builder asset pack unavailable: %s", detail)
    return MapError("The installed Map Builder asset pack is unavailable. Reinstall the module.", "invalid_data")


def catalog(campaign_id, user_id):
    """Metadata for exact, non-revoked modules selected by this campaign's GM."""
    from gravewright.modules.packages import host
    selected = _selected(campaign_id, user_id)
    if not selected:
        return []
    manager, result = host(), []
    try:
        for row in selected:
            result.extend(_read(manager, row))
    except (ModuleFailure, OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        raise _read_error(error) from None
    return result


def read_pack(campaign_id, user_id, module_id, pack_id):
    """Return pack metadata, digest and validated absolute image Paths/sizes.

    The caller may copy these images into campaign storage. The selection and
    permissions are checked on every invocation; this function makes no writes.
    """
    from gravewright.modules.packages import host
    selected = _selected(campaign_id, user_id)
    row = next((row for row in selected if row.module_id == module_id), None)
    if row is None:
        raise MapError("Activate this asset module in the campaign before importing its packs.", "not_found")
    try:
        packs = _read(host(), row, _identifier(pack_id))
    except (ModuleFailure, OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        raise _read_error(error) from None
    if not packs:
        raise MapError("Map Builder asset pack not found.", "not_found")
    return packs[0]
