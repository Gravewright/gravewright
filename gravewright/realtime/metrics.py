"""Payload-free measurements spanning asynchronous realtime handler work."""

from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import wraps
import asyncio
import json
import logging
from time import monotonic
from uuid import UUID, uuid4

from channels.db import database_sync_to_async as channels_database_sync_to_async
from channels.exceptions import StopConsumer
from django.conf import settings
from django.db import connections
from gravewright.administration.configuration import runtime


logger = logging.getLogger(__name__)
action_logger = logging.getLogger('gravewright.actions')
_current = ContextVar('realtime_metrics', default=None)
_KINDS = frozenset({'command', 'delivery', 'ephemeral', 'presence', 'heartbeat',
                    'connect', 'disconnect', 'http'})
_RESOURCES = frozenset({'items', 'combat', 'cards', 'audio', 'compendiums', 'clocks', 'clues', 'mindmaps', 'trade'})
# Unknown client values never become log text. The message type still identifies
# commands with a more specialized action than these common native verbs.
_ACTIONS = frozenset({'create', 'update', 'delete', 'move', 'place', 'remove', 'duplicate',
                     'configure', 'hidden', 'vision', 'activate', 'navigate', 'objects',
                     'advance', 'reset', 'reveal', 'hide', 'play', 'pause', 'stop',
                     'draw', 'shuffle', 'read', 'import', 'export', 'node',
                     'condition-add', 'condition-remove', 'roll-initiative-batch',
                     'actor.create', 'actor.update', 'actor.delete', 'actor.permissions',
                     'sheet.save', 'folder.create', 'folder.update', 'folder.delete',
                     'folder-create', 'folder-update', 'folder-delete', 'asset.delete'})


@dataclass
class Measurement:
    kind: str
    name: str = '-'
    queue_ms: float = 0
    handler_ms: float = 0
    sql_count: int = 0
    sql_ms: float = 0
    frames: int = 0
    bytes: int = 0
    lock_errors: int = 0
    trace_id: str | None = None
    started_at: str | None = None
    details: dict = field(default_factory=dict)
    outcome: str = 'completed'

    def execute(self, execute, sql, params, many, context):
        started = monotonic()
        try:
            return execute(sql, params, many, context)
        finally:
            self.sql_count += 1
            self.sql_ms += (monotonic() - started) * 1000


@contextmanager
def handler(kind, arrived_at=None, name=None, *, owner=None):
    """Measure one lane operation, including time spent waiting in its queue.

    ``name`` must come from the caller's allowlist of message types; client-supplied
    strings are never logged directly.
    """
    started = monotonic()
    measurement = Measurement(kind if kind in _KINDS else 'handler',
                              queue_ms=max(0, (started - arrived_at) * 1000)
                              if arrived_at is not None else 0)
    if name is not None:
        measurement.name = name
    if getattr(runtime, 'GRAVEWRIGHT_ACTION_LOG_ENABLED', False):
        measurement.trace_id = uuid4().hex
        measurement.started_at = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
    token = _current.set(measurement)
    try:
        if owner is not None:
            identity(table_id=getattr(owner, 'campaign_id', None),
                     user_id=getattr(owner, 'user_id', None),
                     connection_id=getattr(owner, 'connection_id', None))
        yield measurement
    except StopConsumer:
        # Channels ends a normal WebSocket disconnect with this control signal.
        raise
    except asyncio.CancelledError:
        measurement.outcome = 'cancelled'
        raise
    except BaseException as error:
        measurement.outcome = 'failed'
        if measurement.trace_id:
            measurement.details['error_type'] = type(error).__name__
        raise
    finally:
        _current.reset(token)
        measurement.handler_ms = (monotonic() - started) * 1000
        threshold = getattr(runtime, 'GRAVEWRIGHT_REALTIME_SLOW_MS', 500)
        if kind != 'http' and threshold and measurement.queue_ms + measurement.handler_ms >= threshold:
            logger.warning(
                'Slow realtime handler kind=%s name=%s queue_ms=%.2f handler_ms=%.2f '
                'sql_count=%d sql_ms=%.2f frames=%d bytes=%d lock_errors=%d',
                measurement.kind, measurement.name, measurement.queue_ms,
                measurement.handler_ms, measurement.sql_count, measurement.sql_ms,
                measurement.frames, measurement.bytes, measurement.lock_errors)
        # Recheck at completion so switching diagnostics off stops in-flight work
        # from emitting details. Existing slow warnings remain independent.
        if measurement.trace_id and getattr(runtime, 'GRAVEWRIGHT_ACTION_LOG_ENABLED', False):
            action_logger.info('Action %s', json.dumps({
                'trace_id': measurement.trace_id, 'started_at': measurement.started_at,
                'kind': measurement.kind, 'name': measurement.name, 'outcome': measurement.outcome,
                'queue_ms': round(measurement.queue_ms, 2), 'handler_ms': round(measurement.handler_ms, 2),
                'sql_count': measurement.sql_count, 'sql_ms': round(measurement.sql_ms, 2),
                'frames': measurement.frames, 'bytes': measurement.bytes,
                'lock_errors': measurement.lock_errors, **measurement.details,
            }, separators=(',', ':'), ensure_ascii=True))


def detailed():
    measurement = _current.get()
    return measurement if measurement is not None and measurement.trace_id else None


def identity(**values):
    """Only canonical UUIDs; never session keys, names or arbitrary request IDs."""
    if (measurement := detailed()) is None:
        return
    for key in ('table_id', 'user_id', 'connection_id', 'request_id', 'scene_id'):
        value = values.get(key)
        if isinstance(value, (str, UUID)):
            try:
                measurement.details[key] = str(UUID(str(value)))
            except ValueError:
                pass


def command_details(payload):
    if (measurement := detailed()) is None:
        return
    identity(request_id=payload.get('requestId'), scene_id=payload.get('sceneId') or payload.get('mapId'))
    for key, allowed in (('module', _RESOURCES), ('action', _ACTIONS)):
        value = payload.get(key)
        if isinstance(value, str):
            measurement.details[key] = value if value in allowed else 'unknown'


def delivery_details(event):
    if (measurement := detailed()) is None:
        return
    from .dispatch import PROJECTIONS
    refresh = event.get('refresh')
    if isinstance(refresh, (list, tuple)):
        measurement.details['refresh'] = [name for name in PROJECTIONS if name in refresh]
    module = event.get('module')
    if isinstance(module, str) and module in _RESOURCES:
        measurement.details['module'] = module
    revision = event.get('revision')
    if type(revision) is int:
        measurement.details['revision'] = revision


def trace_suffix():
    measurement = detailed()
    return f' trace_id={measurement.trace_id}' if measurement else ''


def outcome(value):
    if (measurement := detailed()) is not None:
        measurement.outcome = value


@contextmanager
def phase(name):
    """Time a server-named phase, including asynchronous waits, only when enabled."""
    measurement = detailed()
    if measurement is None:
        yield
        return
    started = monotonic()
    try:
        yield
    finally:
        measurement.details[name + '_ms'] = round((monotonic() - started) * 1000, 2)


def dice_summary(result, *, replay=False):
    """Summarize trusted engine output, omitting expressions, faces and totals."""
    if (measurement := detailed()) is None:
        return
    results = result if isinstance(result, list) else [result]
    groups = {}
    draws = 0
    for value in results:
        for roll in value.get('rolls', []):
            spec = roll['plan']['initial']
            sides = spec['sides'] if spec['kind'] == 'standard-pool' else 'F'
            count = spec['count'] if spec['kind'] == 'standard-pool' else len(spec['definition']['dice'])
            groups[str(sides)] = groups.get(str(sides), 0) + count
            draws += len(roll['facts'])
    measurement.details.update(dice=groups, dice_draws=draws, repeat=len(results), replay=replay)


def label(name):
    """Name the current measurement after its message type (callers pass allowlisted names)."""
    measurement = _current.get()
    if measurement is not None:
        measurement.name = name


def operation():
    """``kind/name`` of the measured operation running in this context, or None.

    Database diagnostics (config.db_sqlite3) name the realtime operation that held
    or waited for the SQLite write lock; names come from the same allowlists.
    """
    measurement = _current.get()
    return None if measurement is None else f'{measurement.kind}/{measurement.name}'


def frame(encoded):
    """Count an emitted wire frame without retaining or logging its content."""
    measurement = _current.get()
    if measurement is not None:
        measurement.frames += 1
        measurement.bytes += len(encoded.encode('utf-8') if isinstance(encoded, str) else encoded)


def database_busy():
    """Report a recognized lock error without SQL, parameters or exception text."""
    measurement = _current.get()
    if measurement is not None:
        measurement.lock_errors += 1
        measurement.outcome = 'busy'
    logger.warning('Realtime database busy kind=%s name=%s',
                   measurement.kind if measurement else 'handler',
                   measurement.name if measurement else '-')


def http_statement(elapsed_ms):
    """Count HTTP SQL on its owning connection, including ASGI worker threads."""
    measurement = detailed()
    if measurement is not None and measurement.kind == 'http':
        measurement.sql_count += 1
        measurement.sql_ms += elapsed_ms


def database_sync_to_async(func=None, **kwargs):
    """Drop-in Channels adapter that measures queries on their owning thread."""
    if func is None:
        return lambda decorated: database_sync_to_async(decorated, **kwargs)

    @wraps(func)
    def measured(*args, **call_kwargs):
        measurement = _current.get()
        if measurement is None or measurement.kind == 'http':
            return func(*args, **call_kwargs)
        with ExitStack() as stack:
            for connection in connections.all():
                stack.enter_context(connection.execute_wrapper(measurement.execute))
            return func(*args, **call_kwargs)

    return channels_database_sync_to_async(measured, **kwargs)
