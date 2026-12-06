"""Issue, authenticate and revoke campaign-bound MCP tokens.

A raw token is shown once when issued. The database keeps a keyed digest, like
streamer links, so changing ``DJANGO_SECRET_KEY`` invalidates existing tokens.
Authentication always re-checks the user's live GM membership.
"""

from dataclasses import dataclass
from datetime import timedelta
from secrets import token_urlsafe
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import salted_hmac

from gravewright.campaigns.models import Membership
from gravewright.journals.services import JournalError, member

from .models import McpToken

PREFIX = 'gwmcp_'
MAX_DAYS = 365
DEFAULT_DAYS = 90
# Recording every request would add a write per tool call; minutes are enough.
TOUCH_INTERVAL = timedelta(minutes=1)


class TokenError(Exception):
    """Authentication failure with the HTTP status the endpoint should return."""

    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class Grant:
    """An authenticated request: identifiers only, re-checked by every tool call."""
    token_id: UUID
    campaign_id: UUID
    user_id: UUID
    prefix: str


def digest(raw):
    return salted_hmac('gravewright.mcp', raw, algorithm='sha256').hexdigest()


def is_gm(campaign_id, user_id):
    return Membership.objects.filter(campaign_id=campaign_id, user_id=user_id, role=Membership.Role.GM,
                                     user__is_active=True).exists()


@transaction.atomic
def issue(campaign_id, user_id, *, name='', days=DEFAULT_DAYS):
    """Create a token for a current GM and return ``(row, raw_token)``."""
    if not isinstance(name, str) or len(name.strip()) > 80:
        raise ValueError('Use a token name of up to 80 characters.')
    if type(days) is not int or not 1 <= days <= MAX_DAYS:
        raise ValueError(f'Choose an expiry between 1 and {MAX_DAYS} days.')
    if not is_gm(campaign_id, user_id):
        raise ValueError('Only an active GM of the campaign can receive an MCP token.')
    raw = PREFIX + token_urlsafe(32)
    while raw[len(PREFIX)] == '-':
        # A prefix starting with '-' would read as an option in `mcp_token revoke`.
        raw = PREFIX + token_urlsafe(32)
    row = McpToken.objects.create(
        campaign_id=campaign_id, user_id=user_id, name=name.strip(),
        prefix=raw[len(PREFIX):len(PREFIX) + 8], digest=digest(raw),
        expires_at=timezone.now() + timedelta(days=days))
    return row, raw


def authenticate(raw):
    """Resolve a bearer token to a live GM grant or raise :class:`TokenError`."""
    if not isinstance(raw, str) or not raw.startswith(PREFIX) or len(raw) > 128:
        raise TokenError(401, 'A valid Gravewright MCP token is required.')
    now = timezone.now()
    row = McpToken.objects.filter(digest=digest(raw)).first()
    if row is None or row.revoked_at is not None or row.expires_at <= now:
        raise TokenError(401, 'This MCP token is invalid, expired or revoked.')
    try:
        who = member(row.campaign_id, row.user_id)
    except JournalError:
        raise TokenError(403, 'This token no longer has access to its campaign.') from None
    if who.role != Membership.Role.GM:
        raise TokenError(403, 'Only the campaign GM can use the MCP tools.')
    McpToken.objects.filter(pk=row.pk).filter(
        Q(last_used_at__isnull=True) | Q(last_used_at__lt=now - TOUCH_INTERVAL)).update(last_used_at=now)
    return Grant(row.pk, row.campaign_id, row.user_id, row.prefix)


def revoke(reference):
    """Revoke the single active token with this prefix or ID and return it."""
    rows = McpToken.objects.filter(revoked_at=None)
    try:
        rows = rows.filter(pk=UUID(str(reference)))
    except ValueError:
        rows = rows.filter(prefix=reference)
    rows = list(rows[:2])
    if not rows:
        raise ValueError('No active token has that prefix or ID.')
    if len(rows) > 1:
        raise ValueError('More than one active token has that prefix; revoke it by its ID.')
    row = rows[0]
    row.revoked_at = timezone.now()
    row.save(update_fields=['revoked_at'])
    return row
