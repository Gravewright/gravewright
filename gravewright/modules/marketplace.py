"""Shared bounded transport and verified Marketplace catalog discovery."""

import json
import re
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.conf import settings

from .packages import MarketplaceConfigurationError, ModuleFailure


class HTTPSRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).scheme != "https":
            raise ModuleFailure("permission_denied")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, limit, progress=None):
    """Fetch a bounded catalog/archive while keeping redirects on HTTPS."""
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
        ):
            raise ValueError()
        parsed.port  # Validate an explicitly configured port before opening a socket.
    except ValueError:
        raise ModuleFailure("invalid_data") from None
    try:
        with build_opener(HTTPSRedirects()).open(
            Request(url, headers={"User-Agent": "Gravewright-Marketplace/1"}),
            timeout=30,
        ) as response:
            length = response.headers.get('Content-Length', '')
            total = int(length) if length.isdecimal() and int(length) <= limit else None
            chunks, received = [], 0
            while chunk := response.read(min(64 * 1024, limit + 1 - received)):
                chunks.append(chunk)
                received += len(chunk)
                if progress:
                    progress(received, total)
                if received > limit:
                    break
            raw = b''.join(chunks)
        if len(raw) > limit:
            raise ModuleFailure("invalid_data")
        return raw
    except ModuleFailure:
        raise
    except Exception:
        raise ModuleFailure("unavailable") from None


def catalog_url():
    """Validate local configuration without contacting the publisher."""
    url = settings.GRAVEWRIGHT_MARKETPLACE_URL
    if not url:
        raise MarketplaceConfigurationError("marketplace_catalog_missing")
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
        ):
            raise ValueError()
        parsed.port
    except ValueError:
        raise MarketplaceConfigurationError("marketplace_catalog_invalid") from None
    return url


def missing_keys_code():
    return (
        "marketplace_keys_empty"
        if settings.GRAVEWRIGHT_MARKETPLACE_KEYS_FILE
        else "marketplace_keys_missing"
    )


def catalog(engine, *, fetcher=None):
    """Validate the configured publisher catalog and apply its signed revocations."""
    fetcher = fetcher or download
    url = catalog_url()
    if not engine.keys:
        raise MarketplaceConfigurationError(missing_keys_code())
    try:
        rows = json.loads(fetcher(url, 2 * 1024 * 1024))
    except (ValueError, RecursionError):
        raise ModuleFailure("invalid_data") from None
    if not isinstance(rows, list) or len(rows) > 5000:
        raise ModuleFailure("invalid_data")
    # An older catalog may still list Django packages, which are not accepted.
    rows = [row for row in rows if not (isinstance(row, dict) and row.get("type") == "django")]
    seen = set()
    for record in rows:
        engine.verify(record, require_compatible=False)
        identity = (record["id"], record["version"])
        if identity in seen:
            raise ModuleFailure("invalid_data")
        seen.add(identity)
    for record in rows:
        if record.get("status") == "revoked":
            engine.revoke(record)
    return rows


def package_version(value):
    """Order the stable numeric versions supported by the package contract."""
    if not isinstance(value, str) or not re.fullmatch(
        r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", value
    ):
        raise ModuleFailure("invalid_data")
    try:
        return tuple(map(int, value.split(".")))
    except ValueError:
        raise ModuleFailure("invalid_data") from None

