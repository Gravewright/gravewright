"""At-least-once native notifications with restart-safe, bounded delivery attempts.

The mutation and intent commit together. Transport delivery never holds that
transaction open. Socket handlers reauthorize and project current state; a retry
keeps its delivery UUID, campaign revision or message identity.
"""
from copy import deepcopy
from contextlib import nullcontext
from datetime import timedelta
import logging
from time import monotonic

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import NotificationOutbox

logger = logging.getLogger(__name__)
RETENTION = timedelta(days=7)
LEASE = timedelta(seconds=30)
MAX_PENDING = 10000
MAX_ATTEMPTS = 20
_recovered = {}
_warned = {}


def enqueue(campaign_id, kind, payload):
    """Called by native dispatch while its domain transaction is still open."""
    if kind not in {'changes', 'message', 'handout'}:
        raise ValueError('Unsupported durable notification kind.')
    with nullcontext() if transaction.get_connection().in_atomic_block else transaction.atomic():
        rows = NotificationOutbox.objects.filter(campaign_id=campaign_id)
        if rows.filter(delivered_at__isnull=True).count() >= MAX_PENDING:
            from gravewright.modules.packages import ModuleFailure
            logger.error('Notification outbox capacity reached for campaign %s; pending intents were retained', campaign_id)
            raise ModuleFailure('limit')
        row = rows.create(campaign_id=campaign_id, kind=kind, payload=deepcopy(payload))
        transaction.on_commit(lambda: deliver(row.pk), robust=True)
    return row.pk


def envelope(row):
    """Resolve only safe native references after commit, with current audiences."""
    from . import dispatch
    if row.kind == 'message':
        from gravewright.chat.models import Message
        from gravewright.chat.services import public_message
        message = Message.objects.filter(pk=row.payload['id'], campaign_id=row.campaign_id, deleted=False).first()
        if message is None:
            return None
        value = public_message(message)
        return {'type': 'room.message', 'message': value, 'audience': value['audience']}
    if row.kind == 'handout':
        # This payload contains resource, issuer and target references only. The
        # recipient resolves its ticket under current access before showing it.
        return {'type': 'room.handout', **row.payload}
    event = deepcopy(row.payload)
    names = set(event['refresh'])
    if 'resources:mindmaps' not in names and dispatch.linked_mindmaps(row.campaign_id, event['resource'], event['action']):
        names.add('resources:mindmaps')
    if dispatch.moves_live(row.campaign_id, event['resource'], names):
        names.add('live')
    event['refresh'] = [name for name in dispatch.PROJECTIONS if name in names]
    return event


def deliver(identifier, *, force=False):
    now = timezone.now()
    with transaction.atomic():
        row = NotificationOutbox.objects.select_for_update().filter(pk=identifier, delivered_at__isnull=True).first()
        if row is None or row.lease_until and row.lease_until > now:
            return False
        if not force and (row.available_at > now or row.attempts >= MAX_ATTEMPTS or row.created_at < now - RETENTION):
            return False
        row.attempts += 1
        row.lease_until = now + LEASE
        row.available_at = now + timedelta(seconds=min(300, 2 ** min(row.attempts, 9)))
        row.save(update_fields=['attempts', 'lease_until', 'available_at'])
    try:
        event = envelope(row)
        if event is not None:
            from .dispatch import send
            send(row.campaign_id, {**event, 'delivery_id': str(row.pk)})
    except Exception:
        # The committed domain operation already succeeded. Keep the intent and
        # report transport failure without returning a false mutation failure.
        NotificationOutbox.objects.filter(pk=row.pk, lease_until=row.lease_until).update(lease_until=None)
        logger.exception('Notification delivery failed for %s in campaign %s', row.pk, row.campaign_id)
        if row.attempts >= MAX_ATTEMPTS:
            logger.error('Notification %s exhausted automatic attempts; its intent remains available for explicit recovery', row.pk)
        return False
    NotificationOutbox.objects.filter(pk=row.pk, lease_until=row.lease_until).update(
        delivered_at=timezone.now(), lease_until=None)
    return True


def refreshes_since(campaign_id, after, through, *, limit=100):
    """Recover recipient wakeups without discarding their native privacy hints.

    Both sent and pending intents matter: accepting a channel-layer write is not
    an acknowledgement from every browser. No mutation or receipt is replayed.
    """
    rows = NotificationOutbox.objects.filter(campaign_id=campaign_id, kind='changes',
        payload__revision__gt=after, payload__revision__lte=through).order_by('payload__revision', 'created_at', 'id')
    return [{**envelope(row), 'delivery_id': str(row.pk), 'recovery': True} for row in rows[:limit]]


def recover(campaign_id=None, *, limit=50, force=False, throttle=False):
    """Run after reconnect/heartbeat or through the internal maintenance command.

    Delivered history expires after seven days. Pending intents never expire
    silently: old or exhausted intents require explicit recovery with force and
    remain within the campaign's 10,000-pending-intent limit.
    """
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('A recovery pass accepts between 1 and 100 intents.')
    key, now = str(campaign_id), timezone.now()
    if throttle:
        stamp = monotonic()
        if stamp - _recovered.get(key, float('-inf')) < 15:
            return 0
        if len(_recovered) >= 1024:
            _recovered.clear()
        _recovered[key] = stamp
    rows = NotificationOutbox.objects.all()
    if campaign_id is not None:
        rows = rows.filter(campaign_id=campaign_id)
    expired = rows.filter(delivered_at__lt=now - RETENTION)
    if expired.exists():
        expired.delete()
    pending = rows.filter(delivered_at__isnull=True).filter(Q(lease_until__isnull=True) | Q(lease_until__lte=now))
    if monotonic() - _warned.get(key, float('-inf')) >= 3600 and pending.filter(
            Q(attempts__gte=MAX_ATTEMPTS) | Q(created_at__lt=now - RETENTION)).exists():
        if len(_warned) >= 1024:
            _warned.clear()
        _warned[key] = monotonic()
        logger.warning('Campaign %s retains old or exhausted notification intents requiring explicit recovery', campaign_id)
    if not force:
        pending = pending.filter(available_at__lte=now, attempts__lt=MAX_ATTEMPTS, created_at__gte=now - RETENTION)
    ids = list(pending.order_by('created_at', 'id').values_list('pk', flat=True)[:limit])
    return sum(deliver(identifier, force=force) for identifier in ids)
