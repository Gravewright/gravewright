"""Campaign WebSocket transport for commands, subscriptions and recipient projections.

Synchronous domain work runs through database_sync_to_async on a thread owned by
each connection, so one slow player cannot stall the table or another socket's
cleanup. Server deliveries use a second per-connection thread, so commands never
wait behind them; samples (cursor, viewport, drag, and the GM camera samples that
guide prefetch) use a third, and pongs renew presence on a pool thread. Commits arrive as
one refresh envelope; each socket sends only projections that changed for it. Each
connection keeps subscription and preview state, while durable mutations remain in
domain services."""

import asyncio
import contextvars
import functools
import hashlib
import json
import logging
import re
import uuid
from contextlib import suppress
from time import monotonic, time

from asgiref.sync import SyncToAsync, ThreadSensitiveContext
from channels.exceptions import StopConsumer
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.layers import get_channel_layer
from django.conf import settings
from django.db import OperationalError
from django.utils import timezone

from gravewright.accounts.services import AuthError
from gravewright.actors import services as actors
from gravewright.campaigns import read_scope
from gravewright.chat import services as chat
from gravewright.dice import services as dice
from gravewright.dice.engine import RollError, evaluate
from gravewright.journals import services as journals
from gravewright.maps import services as maps
from gravewright.modules import live
from gravewright.tokens import death_markers, services as tokens, visibility

from . import access, dispatch, metrics, projection_reads, projections, services
from .errors import database_busy
from .scene_stream import SceneStreamMixin
from gravewright.administration.configuration import runtime

try:  # Daphne's WebSocket transport
    from autobahn.exception import Disconnected as TransportClosed
except ImportError:  # other servers report a closed socket through websocket.disconnect only
    TransportClosed = ()

logger = logging.getLogger(__name__)

# Same behavior as Channels' adapter; it also counts SQL inside a measured handler.
db = metrics.database_sync_to_async

# Daphne kills a closed socket's application after 10 seconds; finish before that.
DEPART_TIMEOUT = 5

# Client message types this consumer understands. Only these names reach the logs.
CLIENT_TYPES = frozenset({
    'session.pong', 'api.watch', 'resources.sync', 'resources.command', 'lobby.sync',
    'lobby.update', 'table.search', 'chat.say', 'actors.sync', 'tokens.sync',
    'actors.command', 'tokens.command', 'token.drag', 'scene.viewport',
    'scene.viewport.stop', 'maps.ping', 'maps.cursor', 'maps.layers', 'maps.sync',
    'maps.command', 'journals.sync', 'journals.command', 'dice.roll', 'chat.delete',
    'chat.clear', 'chat.sync',
})
# Commands answer SQLite contention on their own error channel with code `busy`;
# the browser retries them silently with the same request ID.
BUSY_REPLIES = {
    'resources.command': 'resources.error', 'actors.command': 'actors.error',
    'tokens.command': 'tokens.error', 'maps.command': 'maps.error',
    'journals.command': 'journals.error', 'dice.roll': 'dice.error', 'chat.say': 'error',
    'chat.delete': 'error', 'chat.clear': 'error',
}
# Reads and idempotent state updates without a client retry are replayed on the
# next heartbeat upkeep instead; samples that a newer one replaces are dropped.
DEFERRED_ON_BUSY = frozenset({
    'resources.sync', 'lobby.sync', 'lobby.update', 'table.search', 'actors.sync',
    'tokens.sync', 'maps.layers', 'maps.sync', 'journals.sync', 'chat.sync',
})
BUSY_MESSAGE = 'The table is busy. Retrying.'
# Client frames over a limit close the socket with TOO_LARGE. Commands that carry
# documents may use up to WS_MAX_MESSAGE_BYTES; every other frame is bounded by
# SMALL_FRAME_BYTES. table.joined announces both (see message_limits), so the
# browser refuses such a command itself instead of sending it. WebSocket servers
# only accept 1000 and 3000-4999 from the application, so 1009 cannot be used.
LARGE_FRAME_TYPES = frozenset({'journals.command', 'maps.command', 'actors.command',
                               'tokens.command', 'token.drag'})
SMALL_FRAME_BYTES = 16_384
TOO_LARGE = 4413
INVALID_FRAME = 4400

# Samples where only the newest value matters use their own lane and synchronous
# thread, so they never wait behind commands. A newer sample replaces an unprocessed
# one with the same key; drag streams have one key each, so an end or cancel is never
# replaced by another stream's update. Slots run in order of their latest arrival.
EPHEMERAL_TYPES = frozenset({'maps.cursor', 'scene.viewport', 'scene.viewport.stop', 'token.drag'})
PEER_EPHEMERAL_EVENTS = frozenset({'room.map_cursor', 'room.token_drag'})
EPHEMERAL_SLOTS = 8
PEER_SLOTS = 512
# Ordered frames waiting for the command lane; a client beyond this is closed (4429).
INBOX_LIMIT = 256
# Payload-free "read this again" events: one queued copy already reads the newest state
# when it runs, so further copies are dropped until it is dequeued.
COALESCED_EVENTS = frozenset({'room.presence', 'room.lobby'})

# Daphne refuses messages over its websocket_max_message_size, 1 MiB by default and the
# same bound for what clients send. A larger message travels as ordered `frame.part`
# frames that the browser joins before handling it (realtime-state.js
# createFrameAssembler). Messages are ASCII, because json.dumps escapes other text, so a
# part's slice at most doubles when it is escaped again inside its part.
MAX_FRAME_BYTES = 512 * 1024
FRAME_PART_CHARS = 256 * 1024
# A larger message is not sent; a resource projection is reported unavailable instead.
MAX_MESSAGE_BYTES = 16 * 1024 * 1024
# Resource projections the browser keeps between visits (realtime-state.js
# createResourceCache), because they are large and change rarely. Their copy is keyed by
# module alone, so a cached resource must not depend on the subscribed scene.
CACHED_RESOURCES = frozenset({'compendiums'})
DIGEST = re.compile(r'[0-9a-f]{64}')

# A socket may reuse its last successful authorization for this many seconds (approved
# by the project owner on 2026-11-09), never beyond the session or streamer-link expiry
# and never after an access change (access.revoke). Write commands are still authorized
# by their services.
AUTHORIZATION_TTL = 2.0

# Expired-lease cleanup runs from heartbeat upkeep at most once per half presence TTL
# in each process, instead of on every pong of every socket.
_last_lease_cleanup = 0.0


def abandoned(task):
    """Report failures of a handler whose client disconnected before it finished."""
    if not task.cancelled() and task.exception() is not None:
        logger.error("Handler failed after its socket closed", exc_info=task.exception())


def message_limits():
    """Client frame limits in UTF-8 bytes, announced in table.joined."""
    return {"messageBytes": settings.WS_MAX_MESSAGE_BYTES,
            "smallFrameBytes": min(SMALL_FRAME_BYTES, settings.WS_MAX_MESSAGE_BYTES),
            "largeFrameTypes": sorted(LARGE_FRAME_TYPES)}


def wire_frames(text):
    """The WebSocket frames that carry one serialized message, in order."""
    if len(text) <= MAX_FRAME_BYTES:
        yield text
        return
    message_id, count = uuid.uuid4().hex, -(-len(text) // FRAME_PART_CHARS)
    for index in range(count):
        data = text[index * FRAME_PART_CHARS:(index + 1) * FRAME_PART_CHARS]
        yield json.dumps({"type": "frame.part",
                          "payload": {"id": message_id, "index": index, "count": count, "data": data}})


class TableConsumer(SceneStreamMixin, AsyncWebsocketConsumer):
    """A socket is bound to one authenticated campaign for its entire lifetime."""

    # Samples reuse a scene answer under the same rule as an authorization.
    scene_answer_ttl = AUTHORIZATION_TTL

    async def __call__(self, scope, receive, send):
        """Give the socket its own synchronous thread, as Django does per HTTP request.

        Tasks started by this consumer inherit the context and the same thread,
        so its own commands stay ordered while other sockets keep running.

        This replaces Channels' dispatch loop, which reads the next client or
        channel-layer message only after the current handler returns. The client
        reader admits frames by their arrival time into this ordered command queue
        and notices a disconnect immediately. The channel reader queues server
        events for the delivery lane, which has a thread of its own, so commands
        never wait behind deliveries (see delivery_lane). Both readers move samples
        and pongs to their own lanes (see EPHEMERAL_TYPES and presence_lane). While
        deliveries wait, the channel reader folds repeated invalidations into the
        copy that is already queued (see COALESCED_EVENTS and merge_changes). Every
        other server event drops the scene answers that samples reuse as soon as it
        arrives (see SceneStreamMixin.scene_answer).
        """
        self.scope = scope
        self.channel_layer = get_channel_layer(self.channel_layer_alias)
        if self.channel_layer is not None:
            self.channel_name = await self.channel_layer.new_channel()
            self.channel_receive = functools.partial(self.channel_layer.receive, self.channel_name)
        self.base_send = send
        self.socket_closed = asyncio.Event()
        self.inbox = inbox = asyncio.Queue()
        self.queued_frames = 0
        # Server events wait here until connect finishes and the delivery lane starts.
        self.deliveries = asyncio.Queue()
        self.slots = {}
        self.slots_ready = asyncio.Event()
        self.presence_due = asyncio.Event()
        # The most recently queued delivery while it is still waiting, and the
        # coalesced event types with a copy waiting.
        self.last_queued = None
        self.pending_reads = set()
        # Commands and deliveries both read and refresh projections: each projection is
        # computed and sent under its own lock (see projection).
        self.projection_locks = {}

        async def read_client():
            while True:
                message = await receive()
                # Arrival time lets the handler measure how long the frame waited.
                message["_gw_arrived"] = arrived = monotonic()
                if message["type"] == "websocket.receive":
                    # Any client frame proves liveness, even while handlers queue up.
                    self.last_pong = arrived
                    admitted = await self.admit(message.get("text"), message.get("bytes"), arrived)
                    if admitted is None or await self.divert(message.get("text"), admitted):
                        continue
                    if self.queued_frames >= INBOX_LIMIT:
                        await self.close(code=4429)
                        continue
                    message["_gw_admitted"] = admitted
                    self.queued_frames += 1
                if message["type"] == "websocket.disconnect":
                    self.socket_closed.set()
                await inbox.put(message)
                if message["type"] == "websocket.disconnect":
                    return

        async def read_channel():
            while True:
                event = await self.channel_receive()
                kind = event.get("type")
                if kind not in PEER_EPHEMERAL_EVENTS and kind not in COALESCED_EVENTS:
                    # Any other event may announce a scene or access change: samples
                    # read their scene again (see SceneStreamMixin.scene_answer).
                    self.forget_scenes()
                if kind in PEER_EPHEMERAL_EVENTS:
                    self.queue_peer_sample(event)
                elif kind in COALESCED_EVENTS and kind in self.pending_reads:
                    continue
                elif kind == "room.changes" and self.merge_changes(event):
                    continue
                else:
                    if kind in COALESCED_EVENTS:
                        self.pending_reads.add(kind)
                    await self.enqueue_delivery(event)

        async def guarded(reader):
            # A failing reader (for example a lost Redis connection) still ends the
            # consumer with that error, as Channels' own loop would.
            try:
                await reader()
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 - re-raised by the dispatch loop
                await inbox.put({"type": "_gw.reader_failed", "error": error})

        async with ThreadSensitiveContext():
            readers = [asyncio.ensure_future(guarded(read_client))]
            if self.channel_layer is not None:
                readers.append(asyncio.ensure_future(guarded(read_channel)))
            try:
                while True:
                    message = await inbox.get()
                    if message["type"] == "_gw.reader_failed":
                        raise message["error"]
                    if message["type"] == "websocket.receive":
                        self.queued_frames -= 1
                    await self.dispatch(message)
            except StopConsumer:
                pass
            except Exception:
                # Daphne logs the error and closes the socket; release what a
                # disconnect would, so no lane, group or presence lease outlives it.
                await self.clean_up_after_failure()
                raise
            finally:
                for reader in readers:
                    reader.cancel()
                    with suppress(asyncio.CancelledError):
                        await reader

    async def clean_up_after_failure(self):
        """Run disconnect cleanup after an unexpected handler failure."""
        self.socket_closed.set()
        try:
            await self.dispatch({"type": "websocket.disconnect", "code": 1011})
        except StopConsumer:
            pass
        except Exception:
            logger.exception("Cleanup after a failed handler failed for campaign %s",
                             getattr(self, "campaign_id", None))

    async def dispatch(self, message):
        """Stop waiting for a handler once its client is gone, then skip the backlog.

        asgiref cannot interrupt a running synchronous call: a cancelled handler
        still waits for it. The abandoned handler therefore finishes in the
        background (its database work commits or rolls back normally) while
        disconnect cleanup runs before Daphne's close timeout.
        """
        if message.get("type") == "websocket.disconnect":
            # This socket's thread may still be busy with an abandoned call, and
            # Channels runs close_old_connections on it; clean up from the shared one.
            context = contextvars.copy_context()
            context.run(SyncToAsync.thread_sensitive_context.set, None)
            return await asyncio.get_running_loop().create_task(self.handle(message), context=context)
        if self.socket_closed.is_set():
            return
        if message.get("type") in PEER_EPHEMERAL_EVENTS and hasattr(self, "slots"):
            # Another socket's cursor or drag sample: only its newest value matters.
            self.queue_peer_sample(message)
            return
        task = asyncio.ensure_future(self.handle(message))
        closed = asyncio.ensure_future(self.socket_closed.wait())
        try:
            await asyncio.wait({task, closed}, return_when=asyncio.FIRST_COMPLETED)
        except asyncio.CancelledError:
            task.cancel()
            raise
        finally:
            closed.cancel()
        if task.done():
            return task.result()
        task.cancel()
        task.add_done_callback(abandoned)

    async def handle(self, message):
        """Run one Channels handler with payload-free measurements.

        A delivery that meets SQLite contention keeps the socket open and is queued
        again on the next heartbeat upkeep; other database faults still fail loudly.
        """
        kind = message.get("type", "")
        lane = {"websocket.receive": "command", "websocket.connect": "connect",
                "websocket.disconnect": "disconnect"}.get(kind, "delivery")
        # Channel-layer event types are server-generated, so they are safe to log.
        with metrics.handler(lane, message.get("_gw_arrived"),
                             kind if lane == "delivery" else None, owner=self):
            if lane == 'delivery':
                metrics.delivery_details(message)
            elif lane == 'disconnect' and metrics.detailed() is not None:
                metrics.detailed().details['close_code'] = message.get('code')
            try:
                return await super().dispatch(message)
            except OperationalError as error:
                if lane != "delivery" or not database_busy(error):
                    raise
                metrics.database_busy()
                self.deferred_after_busy()[(kind, message.get("module"))] = message

    async def admit(self, text_data, bytes_data, now):
        """Check size, parse and rate-limit a frame by its arrival time.

        Returns ``(message, now)``, or None when the frame is dropped or the socket
        closes. Limits use the arrival time, so frames that waited behind a slow
        command are not mistaken for a burst when they are finally handled.
        """
        if bytes_data is not None or text_data is None:
            await self.close(code=INVALID_FRAME)
            return None
        if len(text_data.encode("utf-8")) > settings.WS_MAX_MESSAGE_BYTES:
            await self.close(code=TOO_LARGE)
            return None
        try:
            message = json.loads(text_data)
        except ValueError, RecursionError:
            message = None
        if isinstance(message, dict) and message.get('type') == 'maps.cursor':
            if len(text_data.encode('utf-8')) > 512:
                await self.close(code=TOO_LARGE)
                return None
            payload = message.get('payload')
            hiding = isinstance(payload, dict) and payload.get('position') is None
            # A pending sample has not set cursor_packet yet; its hide must still run.
            showing = getattr(self, 'cursor_packet', None) or ('own', 'cursor') in getattr(self, 'slots', {})
            if hiding and not showing:
                return None
            if not hiding and now - getattr(self, 'last_cursor_input', 0) < .075:
                return None
            self.last_cursor_input = now
        else:
            self.command_tokens = min(float(runtime.WS_BURST_COMMANDS),
                self.command_tokens + (now - self.command_sample) * runtime.WS_COMMANDS_PER_SECOND)
            self.command_sample = now
            if self.command_tokens < 1:
                await self.close(code=4429)
                return None
            self.command_tokens -= 1
        return message, now

    async def divert(self, text_data, admitted):
        """Move a pong to the presence lane or a sample to its slot; True when moved."""
        message = admitted[0]
        if not isinstance(message, dict) or not isinstance(message.get("payload", {}), dict):
            return False
        kind, payload = message.get("type"), message.get("payload", {})
        if kind == "session.pong":
            self.presence_due.set()
            return True
        if kind not in EPHEMERAL_TYPES:
            return False
        if kind == "token.drag":
            key = ("own", "drag", str(payload.get("stream"))[:64])
        else:
            key = ("own", "cursor") if kind == "maps.cursor" else ("own", "viewport")
        if key not in self.slots and sum(slot[0] == "own" for slot in self.slots) >= EPHEMERAL_SLOTS:
            await self.close(code=4429)
            return True
        self.slots.pop(key, None)
        self.slots[key] = (text_data, admitted)
        self.slots_ready.set()
        return True

    async def enqueue_delivery(self, event):
        self.last_queued = event
        await self.deliveries.put(event)

    def projection(self, name):
        """The lock under which this socket computes and sends one projection.

        Commands (subscriptions) and the delivery lane both refresh projections. Holding
        the lock from the read to the send keeps sends of one projection in the order
        of their reads, so a slower, older read never follows a newer one or becomes
        the base of a delta; a subscription change made under it cannot interleave
        with a refresh of the previous subscription. Different projections still
        proceed in parallel.
        """
        if not hasattr(self, "projection_locks"):
            self.projection_locks = {}
        lock = self.projection_locks.get(name)
        if lock is None:
            lock = self.projection_locks[name] = asyncio.Lock()
        return lock

    async def read_projection(self, read, *args):
        """Admit an expensive read while its caller keeps the projection lock.

        A wait must not extend cached transport authorization. The second check
        also prevents sending a projection after access was revoked during its read.
        """
        async def allowed():
            closed = getattr(self, "socket_closed", None)
            return not (closed and closed.is_set()) and await self.authorized()

        value = await projection_reads.read(functools.partial(db(read), *args), allowed)
        if value is projection_reads.DENIED or not await allowed():
            return projection_reads.DENIED
        return value

    async def delivery_lane(self):
        """Handle server events in order on a synchronous thread of their own.

        The task starts in an empty context, so this ThreadSensitiveContext gets a
        thread of its own: deliveries no longer hold up the commands behind them.
        """
        try:
            async with ThreadSensitiveContext():
                while not self.socket_closed.is_set():
                    event = await self.deliveries.get()
                    # Nothing awaits between taking an event and these updates, so the
                    # reader never folds an event into one that is already running.
                    if event is self.last_queued:
                        self.last_queued = None
                    self.pending_reads.discard(event.get("type"))
                    await self.dispatch(event)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Delivery lane failed for campaign %s", self.campaign_id)
            await self.close(code=1011)

    def merge_changes(self, event):
        """Fold a commit envelope into the queued one right before it; True when folded.

        Only consecutive revisions with no other server event queued between them are
        folded, so a lost envelope still shows as a gap. The merged envelope
        refreshes the union of projections in delivery order and records its first
        revision for gap detection (see room_changes). Envelopes carrying teleports
        stay separate: their markers belong to one movement.
        """
        queued = self.last_queued
        if (queued is None or queued.get("type") != "room.changes"
                or queued.get("teleports") or event.get("teleports")
                or type(queued.get("revision")) is not int or type(event.get("revision")) is not int
                or event["revision"] != queued["revision"] + 1):
            return False
        names = [*queued.get("refresh", ()), *event.get("refresh", ())]
        order = {name: index for index, name in enumerate(dispatch.PROJECTIONS)}
        queued["refresh"] = sorted(dict.fromkeys(names), key=lambda name: order.get(name, len(order)))
        queued.setdefault("first_revision", queued["revision"])
        queued["revision"] = event["revision"]
        abouts = [value.get("about") for value in (queued, event)]
        if all(value.get("state_only") or about is not None
               for value, about in zip((queued, event), abouts, strict=True)):
            if any(about is not None for about in abouts):
                queued["about"] = {kind: sorted({entry for about in abouts if about for entry in about.get(kind, ())})
                                   for kind in ("tokens", "actors")}
        else:
            queued.pop("about", None)
        if not event.get("state_only"):
            queued.pop("state_only", None)
        return True

    def queue_peer_sample(self, event):
        payload = event.get("payload") or {}
        stream = payload.get("stream") if event["type"] == "room.token_drag" else None
        # GM camera samples name their GM instead of a sending channel: one slot per GM.
        key = ("peer", event["type"], event.get("sender") or event.get("user_id"), stream)
        self.slots.pop(key, None)
        peers = [slot for slot in self.slots if slot[0] == "peer"]
        if len(peers) >= PEER_SLOTS:
            self.slots.pop(peers[0])
        self.slots[key] = event
        self.slots_ready.set()

    async def ephemeral_lane(self):
        """Run the newest samples on this socket's second synchronous thread.

        The task starts in an empty context, so this ThreadSensitiveContext gets a
        thread of its own instead of reusing the command thread.
        """
        try:
            async with ThreadSensitiveContext():
                while True:
                    await self.slots_ready.wait()
                    self.slots_ready.clear()
                    while self.slots and not self.socket_closed.is_set():
                        key = next(iter(self.slots))
                        await self.run_sample(key, self.slots.pop(key))
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Sample lane failed for campaign %s", self.campaign_id)
            await self.close(code=1011)

    async def run_sample(self, key, item):
        if key[0] == "own":
            text_data, admitted = item
            with metrics.handler("ephemeral", admitted[1], owner=self):
                await self.receive(text_data=text_data, admitted=admitted)
            return
        with metrics.handler("ephemeral", None, item["type"], owner=self):
            try:
                await super().dispatch(item)
            except OperationalError as error:
                if not database_busy(error):
                    raise
                # A newer sample replaces this one; it is not replayed.
                metrics.database_busy()

    def renew_lease(self, revalidate=True, renew=True):
        member, valid_until = (services.authorization(self.session_key, self.campaign_id, self.user_id)
                               if revalidate else (self.member, None))
        if member is None:
            return None, None, False
        return member, valid_until, services.renew(self.connection_id, member.pk) if renew else False

    async def presence_lane(self):
        """Renew the lease after pongs on a pool thread, never behind commands or samples."""
        try:
            while True:
                await self.presence_due.wait()
                self.presence_due.clear()
                cached = self.authorization_cached()
                started = monotonic()
                renew = started >= getattr(self, "lease_renew_after", 0)
                if cached and not renew:
                    continue  # Fresh lease and authorization: a pong costs no query.
                # A lease expires TTL after its renewal began, so the next renewal is due
                # half a TTL after that moment, however long this one waits for SQLite.
                with metrics.handler("presence", owner=self):
                    epoch = access.epoch()
                    try:
                        member, valid_until, expired = await db(
                            self.renew_lease, thread_sensitive=False)(revalidate=not cached, renew=renew)
                    except OperationalError as error:
                        if not database_busy(error):
                            raise
                        metrics.database_busy()
                        continue
                if member is None:
                    await self.close(code=4403)
                    return
                if not cached:
                    self.remember_authorization(member, valid_until, epoch)
                # Authorization has a shorter lifetime than the presence lease.
                # Rechecking it must neither write nor postpone the next renewal.
                if renew:
                    self.lease_renew_after = started + settings.GRAVEWRIGHT_PRESENCE_TTL / 2
                if expired:
                    await self.publish_presence()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Presence lane failed for campaign %s", self.campaign_id)
            await self.close(code=1011)

    def start_lanes(self):
        if not hasattr(self, "slots"):
            return
        loop = asyncio.get_running_loop()
        self.lanes = [
            loop.create_task(self.ephemeral_lane(), name="gravewright-ephemeral",
                             context=contextvars.Context()),
            loop.create_task(self.presence_lane(), name="gravewright-presence"),
            # Started after connect: events that arrived meanwhile wait in order.
            loop.create_task(self.delivery_lane(), name="gravewright-delivery",
                             context=contextvars.Context()),
        ]

    async def websocket_receive(self, message):
        admitted = message.get("_gw_admitted")
        if admitted is None:
            return await super().websocket_receive(message)
        await self.receive(text_data=message.get("text"), admitted=admitted)

    def deferred_after_busy(self):
        if not hasattr(self, "deferred"):
            self.deferred = {}
        return self.deferred

    async def replay_deferred(self):
        """Queue work that met SQLite contention behind the frames already waiting."""
        deferred, self.deferred = self.deferred_after_busy(), {}
        for (kind, _), message in deferred.items():
            if kind == "frame":
                inbox = getattr(self, "inbox", None)
                if inbox is not None:
                    self.queued_frames += 1
                    await inbox.put({"type": "websocket.receive", "text": message,
                                     "_gw_arrived": monotonic()})
            else:
                await self.channel_layer.send(self.channel_name, message)

    async def connect(self):
        self.init_stream()
        self.connection_id = None
        self.heartbeat_task = None
        self.joined_group = False
        self.campaign_id = self.scope["url_route"]["kwargs"]["campaign_id"]
        self.group = f"table.{self.campaign_id.hex}"
        self.session_key = self.scope["session"].session_key
        epoch = access.epoch()
        self.member, valid_until = await db(services.authorization)(self.session_key, self.campaign_id)
        if self.member is None:
            await self.close(code=4403)
            return
        self.user_id = self.member.user_id
        self.remember_authorization(self.member, valid_until, epoch)
        # Envelopes after this number reach this socket; a gap means one was lost.
        self.revision = await db(dispatch.revision)(self.campaign_id)
        self.command_tokens = float(runtime.WS_BURST_COMMANDS)
        self.command_sample = monotonic()
        self.last_pong = monotonic()
        await self.channel_layer.group_add(self.group, self.channel_name)
        # Access changes reach every socket of this user, in any process.
        await self.channel_layer.group_add(access.user_group(self.user_id), self.channel_name)
        self.joined_group = True
        arriving = monotonic()
        self.connection_id = await db(services.arrive)(self.member)
        metrics.identity(table_id=self.campaign_id, user_id=self.user_id, connection_id=self.connection_id)
        # Leases are renewed during the second half of their lifetime only, counted from
        # when the lease was requested rather than from when SQLite granted it.
        self.lease_renew_after = arriving + settings.GRAVEWRIGHT_PRESENCE_TTL / 2
        await self.accept()
        await self.emit(
            "table.joined", {"tableId": str(self.campaign_id), "role": self.member.role,
                             "limits": message_limits(), "serverTime": int(time() * 1000)}
        )
        await self.emit_projection(
            "chat.history", None,
            {
                "tableId": str(self.campaign_id),
                "messages": await db(chat.history)(self.campaign_id, self.user_id),
            },
        )
        await self.publish_presence()
        from .outbox import recover
        await db(recover)(self.campaign_id, throttle=True)
        self.heartbeat_task = asyncio.create_task(self.heartbeat())
        self.start_lanes()

    async def emit(self, kind, payload):
        """Send one message, split into parts when needed; False when it is too large.

        See MAX_FRAME_BYTES. A refused message is logged by type and size only.
        """
        if kind == 'error' or kind.endswith(('.error', '.tool_error')):
            metrics.outcome('rejected')
        text = json.dumps({"type": kind, "payload": payload})
        if len(text) > MAX_MESSAGE_BYTES:
            metrics.outcome('too_large')
            logger.warning("Did not send %s to a socket of campaign %s: %d bytes exceed the %d byte limit",
                           kind, getattr(self, "campaign_id", None), len(text), MAX_MESSAGE_BYTES)
            return False
        try:
            for frame in wire_frames(text):
                metrics.frame(frame)
                await self.send(text_data=frame)
        except TransportClosed:
            # Daphne refuses sends between the closing handshake and the disconnect
            # event that follows it. The socket is gone: drop the frame, not the lane.
            metrics.outcome('transport_closed')
        return True

    async def emit_projection(self, kind, key, payload):
        """Send only what this socket does not have yet; False when it was too large.

        Answers projections.UNCHANGED, which is true, when there was nothing to send.

        An identical projection sends nothing. Tokens, map layers and audio send
        deltas computed from the recipient's own complete projection; the first
        projection after a subscription, scene change or resync is sent whole.
        A cached resource (CACHED_RESOURCES) carries the digest of its projection;
        when the browser already holds the copy with that digest, from an earlier
        visit or frame, a short ``unchanged`` frame replaces the projection.
        """
        if not hasattr(self, "sent_projections"):
            self.sent_projections = {}
        previous = self.sent_projections.get((kind, key))
        copy = None
        if kind == 'resources.state' and payload.get('module') in CACHED_RESOURCES:
            text = projections.canonical(payload)
            self.sent_projections[(kind, key)] = text
            module, digest = payload['module'], hashlib.sha256(text.encode()).hexdigest()
            if text == previous:
                frame = None
            elif self.client_copies().get(module) == digest:
                frame = {'module': module, 'sceneId': payload.get('sceneId'), 'unchanged': True, 'digest': digest}
            else:
                frame, copy = {**payload, 'digest': digest}, (module, digest)
        elif kind == 'resources.state' and payload.get('module') == 'audio':
            # Keep clocks and playback current without resending stable catalogs.
            # The browser merges the nested state before native or SDK delivery.
            state = payload['state']
            fields = {field: projections.canonical(value) for field, value in state.items()}
            self.sent_projections[(kind, key)] = (state, fields)
            frame = payload
            if previous is not None:
                old_state, old_fields = previous
                changes = projections.delta(kind, old_state, state, identity='sceneId',
                                            previous_fields=old_fields, current_fields=fields)
                frame = {**payload, 'state': changes} if changes else None
                if (frame and getattr(getattr(self, 'member', None), 'role', None) not in (None, 'gm')
                        and projections.without_clocks(old_state) == projections.without_clocks(state)):
                    # The clock alone would tell a player that something unseen happened.
                    # Keep the state this browser has, so the next frame carries the time.
                    self.sent_projections[(kind, key)] = previous
                    frame = None
        elif kind in projections.DELTA_KEYS:
            # Deltas compare field by field, so they keep the projection itself.
            self.sent_projections[(kind, key)] = payload
            frame = payload if previous is None else projections.delta(kind, previous, payload)
        else:
            # Whole projections keep only their canonical text: the previous one is
            # never serialized again.
            text = projections.canonical(payload)
            self.sent_projections[(kind, key)] = text
            frame = None if text == previous else payload
        if frame is None:
            return projections.UNCHANGED
        if not await self.emit(kind, frame):
            # Nothing reached the browser, which keeps what it had: send the next one whole.
            self.sent_projections.pop((kind, key), None)
            return False
        if copy is not None:
            self.client_copies()[copy[0]] = copy[1]
        return True

    def client_copies(self):
        """Digests of the cached resource copies this socket's browser holds, by module."""
        if not hasattr(self, "resource_copies"):
            self.resource_copies = {}
        return self.resource_copies

    def forget_projections(self, kind, key=None, match=None):
        """The client asked for a complete projection: send the next one whole.

        ``key`` forgets one projection and ``match`` every key it accepts; with
        neither, every projection of ``kind`` is forgotten.
        """
        for sent in [sent for sent in getattr(self, "sent_projections", {})
                     if sent[0] == kind and (key is None or sent[1] == key)
                     and (match is None or match(sent[1]))]:
            del self.sent_projections[sent]

    async def close(self, code=None, reason=None):
        if getattr(self, "closing", False):
            return
        self.closing = True
        if (measurement := metrics.detailed()) is not None:
            measurement.details['close_code'] = code
            if code is not None and code >= 4000:
                metrics.outcome('rejected')
        await super().close(code=code, reason=reason)

    def remember_authorization(self, member, valid_until, epoch):
        self.member = member
        self.authorization = (monotonic() + AUTHORIZATION_TTL, epoch, valid_until)

    def authorization_cached(self):
        cached = getattr(self, "authorization", None)
        return bool(cached and monotonic() < cached[0] and access.epoch() == cached[1]
                    and cached[2] is not None and timezone.now() < cached[2])

    async def authorized(self):
        if getattr(self, "closing", False):
            return False
        if self.authorization_cached():
            return True
        # Read the epoch first: a change committed during the check advances it again.
        epoch = access.epoch()
        member, valid_until = await db(services.authorization)(
            self.session_key, self.campaign_id, self.user_id
        )
        if member is None:
            self.authorization = None
            await self.close(code=4403)
            return False
        self.remember_authorization(member, valid_until, epoch)
        return True

    async def room_access(self, event):
        """Another process changed access: revalidate now instead of at the next frame."""
        self.authorization = None
        await self.authorized()

    async def receive(self, text_data=None, bytes_data=None, admitted=None):
        # The reader admits live frames on arrival; direct calls and replays are
        # admitted here with the same checks.
        if admitted is None:
            admitted = await self.admit(text_data, bytes_data, monotonic())
            if admitted is None:
                return
        message, now = admitted
        if not isinstance(message, dict) or not isinstance(
            message.get("payload", {}), dict
        ):
            await self.emit("error", {"code": "invalid_input"})
            return
        kind, payload = message.get("type"), message.get("payload", {})
        metrics.label(kind if kind in CLIENT_TYPES else "unknown")
        metrics.command_details(payload)
        try:
            await self.route(kind, payload, text_data, now)
        except OperationalError as error:
            if not database_busy(error):
                raise
            await self.recover_busy(kind, payload, text_data)

    async def recover_busy(self, kind, payload, text_data):
        """Keep the socket open when SQLite contention interrupts a client frame."""
        metrics.database_busy()
        if kind in BUSY_REPLIES:
            request_id = payload.get("requestId")
            reply = {"requestId": request_id if isinstance(request_id, str) else None,
                     "code": "busy", "message": BUSY_MESSAGE}
            if kind == "resources.command":
                reply["module"] = payload.get("module")
            await self.emit(BUSY_REPLIES[kind], reply)
        elif kind in DEFERRED_ON_BUSY:
            # One replay per subscription: resources.sync arrives once per module.
            module = payload.get("module")
            self.deferred_after_busy()[("frame", (kind, module if isinstance(module, str) else ""))] = text_data

    async def route(self, kind, payload, text_data, now):
        if not await self.authorized():
            return
        if self.member.role == 'streamer' and kind not in {
            'session.pong','api.watch','resources.sync','lobby.sync','table.search','actors.sync','tokens.sync',
            'scene.viewport','scene.viewport.stop','maps.layers','maps.sync','journals.sync','chat.sync'
        }:
            await self.emit('error', {'code':'read_only','message':'Streamers have read-only access.'})
            return
        if kind not in LARGE_FRAME_TYPES and len(text_data.encode("utf-8")) > SMALL_FRAME_BYTES:
            await self.close(code=TOO_LARGE)
            return
        if payload.get("tableId", str(self.campaign_id)) != str(self.campaign_id):
            await self.emit("error", {"code": "not_a_member"})
            return
        if kind == "session.pong":
            self.last_pong = now
            if await db(services.renew)(self.connection_id, self.member.pk):
                await self.publish_presence()
        elif kind == 'api.watch':
            self.api_watching = True
            # The page forgot what an earlier connection received: send it whole.
            self.forget_projections("live.state")
            await self.deliver_live()
        elif kind in ('resources.sync','resources.command'):
            from gravewright.table import domain
            area=payload.get('module')
            request_id=payload.get('requestId')
            try:
                domain.module(area)
                if kind=='resources.sync':
                    # A subscription changes under the projection's lock, so a delivery
                    # of the previous subscription never interleaves with it.
                    async with self.projection('resources:'+area):
                        # Only this module asked for complete state; the others keep theirs.
                        # All of its scenes are dropped, so scenes the socket left are freed.
                        self.forget_projections('resources.state', match=lambda key: key[0] == area)
                        if area in CACHED_RESOURCES:
                            # The browser names the copy it kept; without one it needs it whole.
                            cached = payload.get('cached')
                            if isinstance(cached, str) and DIGEST.fullmatch(cached):
                                self.client_copies()[area] = cached
                            else:
                                self.client_copies().pop(area, None)
                        if not hasattr(self,'table_modules'):self.table_modules={}
                        self.table_modules[area]=payload.get('sceneId')
                        if area=='audio':self.audio_preview_token=payload.get('previewTokenId')
                    await self.room_resources({'module':area})
                else:
                    result=await db(domain.command)(self.campaign_id,self.user_id,area,payload.get('action'),payload.get('data'),request_id)
                    await self.emit('resources.ack',{'requestId':request_id,'result':result})
            except (maps.MapError,journals.JournalError,RollError,AuthError) as error:
                await self.emit('resources.error',{'requestId':request_id,'module':area,'message':str(error),'code':getattr(error,'code','invalid_input')})
        elif kind in ('lobby.sync', 'lobby.update', 'table.search'):
            from gravewright.table import services as table_services
            try:
                if kind == 'table.search':
                    results = await db(table_services.search)(self.campaign_id, self.user_id, payload.get('query', ''), kind=payload.get('kind',''), recent=payload.get('recent'))
                    await self.emit('table.search', {'requestId': payload.get('requestId'), 'results': results})
                elif kind == 'lobby.update':
                    await db(table_services.update_lobby)(self.campaign_id, self.user_id, payload)
                else:
                    self.lobby_subscribed = True
                    await self.room_lobby({})  # Takes the lobby projection lock.
            except (journals.JournalError, maps.MapError) as error:
                await self.emit('table.tool_error', {'requestId': payload.get('requestId'), 'tool': kind, 'code': error.code, 'message': str(error)})
        elif kind == "chat.say":
            request_id = payload.get("requestId")
            try:
                entry, created = await db(chat.say)(
                    self.member.pk, payload.get("text"), request_id, payload.get("mapId")
                )
            except AuthError as error:
                await self.emit(
                    "error",
                    {
                        "code": error.code,
                        "requestId": request_id
                        if isinstance(request_id, str)
                        else None,
                    },
                )
                return
            async with self.projection("maps"):  # Ordered with chat history (live_message).
                await self.live_message("chat.ack", {"requestId": request_id, "message": entry})
        elif kind == "actors.sync":
            async with self.projection("actors"):
                self.forget_projections("actors.state")
                self.actors_subscribed = True
            await self.room_actors({})
        elif kind == "tokens.sync":
            async with self.projection("tokens"):
                self.forget_projections("tokens.state")
                await self.end_drag("cancel")
                self.token_map_id = payload.get("mapId")
                self.seen_drag = {}
            # Audio and combat do not depend on the token subscription: recomputing
            # them here only repeated work (their own resources.sync delivers them).
            await self.room_tokens({"refresh_audio": False, "refresh_combat": False})
            await self.api_changed("audio")
            await self.api_changed("combat")
        elif kind in ("actors.command", "tokens.command"):
            await self.resource_command(kind.split(".")[0], payload)
        elif kind == "token.drag":
            await self.token_drag(payload)
        elif kind == "scene.viewport":
            await self.scene_viewport(payload)
        elif kind == "scene.viewport.stop":
            await self.stop_stream()
        elif kind == "maps.ping":
            if monotonic() - getattr(self, "last_map_ping", 0) < 0.25:
                return
            self.last_map_ping = monotonic()
            try:
                value = await db(maps.ping)(self.campaign_id, self.user_id, payload)
                await self.channel_layer.group_send(
                    self.group, {"type": "room.map_ping", "payload": value}
                )
            except maps.MapError, journals.JournalError:
                pass
        elif kind == 'maps.cursor':
            await self.map_cursor(payload)
        elif kind == "maps.layers":
            async with self.projection("maps.layers"):
                self.forget_projections("maps.layers")
                if payload.get('mapId') != getattr(self, 'map_layer_id', None):
                    await self.hide_cursor()
                self.map_layer_id = payload.get("mapId")
            await self.room_map_layers({"refresh_audio": False})
            await self.api_changed("audio")
        elif kind == "maps.sync":
            async with self.projection("maps"):
                self.forget_projections("maps.state")
                self.maps_subscribed = True
            await self.room_maps({})
        elif kind == "maps.command":
            await self.map_command(payload)
        elif kind == "journals.sync":
            async with self.projection("journals"):
                self.forget_projections("journals.state")
                self.journals_subscribed = True
            await self.room_journals({})
        elif kind == "journals.command":
            await self.journal_command(payload)
        elif kind == "dice.roll":
            await self.roll(payload)
        elif kind in ("chat.delete", "chat.clear"):
            try:
                if kind == 'chat.delete' and payload.get('messageId') is None:
                    raise AuthError('invalid_input')
                result = await db(chat.remove)(self.campaign_id, self.user_id,
                    payload.get('messageId') if kind == 'chat.delete' else None)
                await self.emit('chat.moderated', result)
            except AuthError as error:
                await self.emit('error', {'code': error.code})
        elif kind == "chat.sync":
            # Chat history follows the scene list (see deliver_maps) and shares its lock.
            async with self.projection("maps"):
                # The client asked for complete history, as other subscriptions do.
                self.forget_projections("chat.history")
                self.chat_map_id = payload.get("mapId")
                await self.chat_history()
        else:
            await self.emit("error", {"code": "unknown_command"})

    async def chat_history(self):
        """Send the visible history unless this socket already shows exactly it.

        The browser adds live messages to the last history it received (chat.message,
        chat.ack), so the remembered history stands for the browser's list only until
        this socket sends one of those (see live_message).
        """
        try:
            await self.emit_projection(
                "chat.history", None,
                {
                    "tableId": str(self.campaign_id),
                    "messages": await db(chat.history)(self.campaign_id, self.user_id, getattr(self, "chat_map_id", None)),
                },
            )
        except AuthError as error:
            self.forget_projections("chat.history")
            await self.emit("chat.history", {"tableId": str(self.campaign_id), "messages": []})

    async def live_message(self, kind, payload):
        """Send chat.message or chat.ack; the next history is then sent whole.

        Callers hold the chat history's lock ("maps"): a history read before this
        message committed must not reach the browser after it, or the browser would
        replace its list without the message.
        """
        self.forget_projections("chat.history")
        await self.emit(kind, payload)

    async def resource_command(self, area, payload):
        request_id = payload.get("requestId")
        try:
            service = actors if area == "actors" else tokens
            result = await db(service.command)(
                self.campaign_id,
                self.user_id,
                payload.get("action"),
                payload.get("data"),
                request_id,
            )
            if not await self.authorized():
                return
            await self.emit(area + ".ack", {"requestId": request_id, "result": result})
        except (
            maps.MapError,
            journals.JournalError,
            ValueError,
            TypeError,
            KeyError,
        ) as error:
            await self.emit(
                area + ".error",
                {
                    "requestId": request_id if isinstance(request_id, str) else None,
                    "code": getattr(error, "code", "invalid_input"),
                    "message": str(error)
                    if isinstance(error, (maps.MapError, journals.JournalError))
                    else "Invalid command.",
                },
            )

    async def notify_api(self, domain, scene_id=None, sent=None, state_only=False):
        # No documents cross this invalidation boundary. ``scene_id`` names the scene
        # whose projection this socket was just brought up to date with, so the page can
        # share what it already holds. Without it, the browser reads a fresh projection
        # using its own authorized API context.
        # ``state_only`` lets a module that already has that projection skip the notice.
        # ``sent`` is what emit_projection answered, or None for a projection this page
        # does not follow. Envelope deliveries authorize before calling this.
        if getattr(self, 'api_watching', False):
            await self.emit('api.changed', {'domain': domain, **({'sceneId': scene_id} if scene_id else {}),
                                            **({'stateOnly': True} if scene_id and state_only else {})})

    def notice(self, event):
        """How one envelope notifies modules, without revealing what a player cannot see.

        A commit that brought a player nothing new is not announced: the notice alone
        would tell that something unseen changed. It still is when the commit touched a
        token or actor this player can read, whose sheet travels apart from the
        projections. The GM sees every change.
        """
        state_only, about = bool(event.get('state_only')), event.get('about')
        if self.member.role == 'gm' or not state_only and about is None:
            return functools.partial(self.notify_api, state_only=state_only)
        concerned = None

        async def notify(domain, scene_id=None, sent=None):
            nonlocal concerned
            if sent == projections.UNCHANGED and state_only:
                return
            if sent in (None, projections.UNCHANGED) and about is not None:
                if concerned is None:
                    concerned = (getattr(self, 'api_watching', False)
                                 and await db(tokens.concerns)(self.campaign_id, self.user_id, about))
                if not concerned:
                    return
            await self.notify_api(domain, scene_id, state_only=state_only)
        return notify

    async def api_changed(self, domain, scene_id=None, sent=None):
        # Single-event deliveries recheck access before each notification.
        if getattr(self, 'api_watching', False) and await self.authorized():
            await self.notify_api(domain, scene_id)

    async def room_dice_preferences(self, event):
        if await self.authorized():
            await self.emit('dice.preferences.changed', {})

    async def room_modules(self, event):
        if await self.authorized():
            await self.emit("modules.updated", event["state"])
            # An open page also leaves the previous release's compendiums and types.
            await self.deliver_changes(dispatch.PACKAGE_PROJECTIONS, {})

    async def room_changes(self, event):
        # Heartbeat recovery and channel delivery can race. Serialize the whole
        # envelope, including its revision check, not only individual projections.
        if not hasattr(self, 'changes_lock'):
            self.changes_lock = asyncio.Lock()
        async with self.changes_lock:
            await self.deliver_change_envelope(event)

    async def deliver_change_envelope(self, event):
        """Deliver one commit's projections once each, in dispatch.PROJECTIONS order.

        Authorization is checked once for the board and directories, and again
        before dependent resources, so a revocation during delivery stops them.
        """
        refresh = [name for name in event.get("refresh", ()) if isinstance(name, str)]
        revision, last = event.get("revision"), getattr(self, "revision", None)
        # A folded envelope covers first_revision..revision (see merge_changes).
        first = event.get("first_revision", revision)
        if type(revision) is int and last is not None:
            if revision <= last:
                return  # Late or repeated: a newer envelope already delivered current state.
            if type(first) is not int or first > last + 1:
                # The channel layer dropped an envelope: refresh every projection.
                # Unchanged projections send nothing (see emit_projection).
                refresh = list(dispatch.PROJECTIONS)
                if event.get('recovery'):
                    # A recovery with missing history may compare projections,
                    # but must not announce hidden activity to bare API watchers.
                    event = {**event, 'state_only': True, 'about': {}}
                else:
                    event = {**event, "state_only": False, "about": None}  # Nor is it known what changed.
        if not refresh or not await self.authorized():
            return
        await self.deliver_changes(refresh, event)
        if type(revision) is int:
            # Advance only after delivery, so a replay after `busy` is not skipped.
            self.revision = max(revision, last or 0)

    async def deliver_changes(self, refresh, event):
        # One member's projections after one commit: membership and scene access are
        # resolved once for all of them (read_scope), instead of once per projection.
        with read_scope.scope():
            await self.deliver_projections(refresh, event)

    def with_sight(self, map_id, read):
        """``read``, also noting this member's sight in the same visit to the database.

        A door, wall, light or movement changes what each player sees, which no
        envelope can list: the answer is personal. Asking for it separately would
        wait for a second turn among all recipients' reads on a busy table.
        """
        def noted(*args):
            with read_scope.scope():
                result = read(*args)
                who = maps.member(self.campaign_id, self.user_id)
                scene = maps.scene(map_id, who)
                if who.role == "gm":
                    self.sight_status = (map_id, visibility.status(scene))
                    # The turn order marks who is under the fog.
                    visible = visibility.marked(scene, who) or None
                else:
                    visible = visibility.allowed(scene, who)
                from gravewright.maps import spatial_visibility
                if spatial_visibility.active(scene):
                    visible = (visible, frozenset(token.pk for token in spatial_visibility.cross_tokens(scene, who)))
                previous = getattr(self, "sight", None)
                if visible != (previous[1] if previous and previous[0] == map_id else None):
                    self.sight_moved = True
                self.sight = (map_id, visible)
                return result
        return noted

    async def sight_changed(self):
        """Whether the last read found other tokens in sight than the one before it.

        Tokens and combat follow the answer. The GM sees every token and learns which
        ones the manual fog covers and whether the protection is working.
        """
        await self.token_sight_status()
        moved, self.sight_moved = getattr(self, "sight_moved", False), False
        return moved

    async def deliver_projections(self, refresh, event):
        notify = self.notice(event)
        checked = False
        names = set(refresh)
        for name in dispatch.PROJECTIONS:
            if name not in names:
                continue
            if name.startswith("resources:"):
                if not checked:
                    if not await self.authorized():
                        return
                    checked = True
                async with self.projection(name):
                    await self.deliver_resource(name.split(":", 1)[1], notify)
            elif name == "maps.layers":
                async with self.projection(name):
                    await self.deliver_map_layers(notify)
                if await self.sight_changed():
                    names |= {"tokens", "resources:combat"}
            elif name == "maps.hexes":
                await self.deliver_hexes()
            elif name == "live":
                await self.deliver_live()
            elif name == "tokens":
                async with self.projection(name):
                    await self.deliver_tokens(event, notify)
                if await self.sight_changed():
                    names.add("resources:combat")
            elif name == "actors":
                async with self.projection(name):
                    await self.deliver_actors(notify)
            elif name == "journals":
                async with self.projection(name):
                    await self.deliver_journals(notify)
            elif name == "maps":
                async with self.projection("maps"):
                    await self.deliver_maps(chat="chat.history" in refresh, notify=notify)
            elif name == "chat.history" and "maps" not in refresh:
                async with self.projection("maps"):
                    await self.chat_history()

    async def deliver_live(self):
        """Send what modules share with this member; nothing when that did not change."""
        if not getattr(self, "api_watching", False):
            return
        async with self.projection("live"):
            try:
                state = await db(live.state)(self.campaign_id, self.user_id)
            except (maps.MapError, journals.JournalError):
                state = {"tableId": str(self.campaign_id), "entries": []}
            await self.emit_projection("live.state", None, state)

    async def room_actors(self, event):
        async with self.projection("actors"):
            await self.deliver_actors(self.api_changed, recheck=True)

    async def deliver_actors(self, notify=None, recheck=False):
        sent = None
        if getattr(self, "actors_subscribed", False) and (not recheck or await self.authorized()):
            try:
                sent = await self.emit_projection(
                    "actors.state", None,
                    await db(actors.state)(self.campaign_id, self.user_id),
                )
            except journals.JournalError:
                pass
        await (notify or self.notify_api)('actors', sent=sent)

    async def room_tokens(self, event):
        # Board updates must not wait for spatial audio or combat projections.
        # Dependent refreshes still perform their own live authorization check.
        if not await self.authorized():
            return
        async with self.projection("tokens"):
            await self.deliver_tokens(event, self.api_changed)
        await self.sight_changed()
        if event.get('refresh_audio', True):
            await self.room_resources({'module':'audio'})
        if event.get('refresh_combat', True):
            await self.room_resources({'module':'combat'})

    async def deliver_tokens(self, event, notify=None):
        held = sent = None  # The scene whose projection the page now holds.
        if getattr(self, "token_map_id", None):
            try:
                projection = await self.read_projection(
                    self.with_sight(self.token_map_id, tokens.state), self.campaign_id, self.user_id, self.token_map_id
                )
                if projection is projection_reads.DENIED:
                    return
                if event.get("mapId") == projection["mapId"]:
                    projection.update(tokens.teleport_metadata(projection["tokens"], event.get("teleports")))
                sent = await self.emit_projection("tokens.state", projection["mapId"], projection)
                if sent:
                    held = projection["mapId"]
            except maps.MapError, journals.JournalError:
                if not await self.authorized():
                    return
                self.forget_projections("tokens.state")
                await self.emit("tokens.state", {"mapId": self.token_map_id, "tokens": []})
                self.token_map_id = None
                sent = True
        await (notify or self.notify_api)('tokens', held, sent)

    async def end_drag(self, phase):
        packet = getattr(self, "drag_packet", None)
        if packet:
            await self.channel_layer.group_send(
                self.group,
                {
                    "type": "room.token_drag",
                    "payload": {**packet, "phase": phase, "positions": []},
                    "sender": self.channel_name,
                },
            )
        self.drag_packet = None
        self.drag_positions = {}

    async def token_drag(self, payload):
        try:
            stream = str(journals.identifier(payload.get("stream")))
            if payload.get("mapId") != getattr(self, "token_map_id", None):
                return
            if payload.get("phase") in ("end", "cancel"):
                if (
                    getattr(self, "drag_packet", None)
                    and self.drag_packet["stream"] == stream
                ):
                    await self.end_drag(payload["phase"])
                return
            if (
                payload.get("phase") != "update"
                or monotonic() - getattr(self, "last_drag", 0) < 0.075
            ):
                return
            self.last_drag = monotonic()
            if (
                getattr(self, "drag_packet", None)
                and self.drag_packet["stream"] != stream
            ):
                await self.end_drag("cancel")
            positions = await db(tokens.preview)(
                self.campaign_id,
                self.user_id,
                self.token_map_id,
                payload.get("positions"),
                getattr(self, "drag_positions", {}),
            )
            if payload.get("mapId") != getattr(self, "token_map_id", None):
                # tokens.sync on the command lane moved to another map meanwhile.
                return
            self.drag_positions = {p["id"]: (p["gridX"], p["gridY"]) for p in positions}
            self.drag_packet = {
                "scene_id": self.token_map_id,
                "connection": str(self.connection_id),
                "stream": stream,
                "phase": "update",
                "positions": positions,
            }
            await self.channel_layer.group_send(
                self.group,
                {
                    "type": "room.token_drag",
                    "payload": self.drag_packet,
                    "sender": self.channel_name,
                },
            )
        except maps.MapError, journals.JournalError, ValueError, TypeError, KeyError:
            await self.end_drag("cancel")

    async def room_token_drag(self, event):
        p = event["payload"]
        if (
            event["sender"] == self.channel_name
            or p["scene_id"] != getattr(self, "token_map_id", None)
            or not await self.authorized()
        ):
            return
        key = (p["connection"], p["stream"])
        seen = {
            key: expires
            for key, expires in getattr(self, "seen_drag", {}).items()
            if expires > monotonic()
        }
        self.seen_drag = seen
        if p["phase"] == "update":
            try:
                positions = await db(tokens.motion_for)(
                    self.campaign_id, self.user_id, self.token_map_id, p["positions"]
                )
                if not positions:
                    return
                seen[key] = monotonic() + 2
                self.seen_drag = seen
                await self.emit("token.drag", {**p, "positions": positions})
            except maps.MapError, journals.JournalError:
                return
        elif key in seen:
            seen.pop(key, None)
            await self.emit("token.drag", p)

    async def hide_cursor(self):
        packet = getattr(self, 'cursor_packet', None)
        self.cursor_packet = None
        if packet and getattr(self, 'joined_group', False):
            await self.channel_layer.group_send(self.group, {'type': 'room.map_cursor',
                'sender': self.channel_name, 'payload': {**packet, 'position': None}})

    async def map_cursor(self, payload):
        if payload.get('position') is None:
            await self.hide_cursor()
            return
        if payload.get('mapId') != getattr(self, 'map_layer_id', None):
            return
        from gravewright.maps import cursors
        map_id = payload.get('mapId')
        try:
            identity = await self.scene_answer(
                ('cursor', map_id), functools.partial(cursors.identity, self.member, map_id))
            packet = cursors.place(identity, payload.get('position'))
        except maps.MapError, journals.JournalError:
            await self.hide_cursor()
            return
        if payload.get('mapId') != getattr(self, 'map_layer_id', None):
            # The command lane switched layers while this sample was projected.
            return
        packet['connectionId'] = str(self.connection_id)
        self.cursor_packet = packet
        gm = self.member.role == 'gm'
        await self.channel_layer.group_send(self.group, {'type': 'room.map_cursor',
            'sender': self.channel_name, 'gm': gm, 'covered': gm and await self.under_fog(packet), 'payload': packet})

    async def under_fog(self, packet):
        """Whether the manual fog hides a pointer's place, read at most once per scene answer."""
        from gravewright.maps import cursors
        cover = await self.scene_answer(('cursor-fog', packet['mapId']),
            functools.partial(cursors.cover, self.member, packet['mapId']))
        return cover is not None and not cover.point(packet['position']['x'], packet['position']['y'])

    async def cover_pointers(self):
        """Take away a GM pointer that new fog covered while it stood still."""
        for packet in list(self.__dict__.get('shown_pointers', {}).values()):
            if packet and packet['mapId'] == getattr(self, 'map_layer_id', None) and await self.under_fog(packet):
                self.shown_pointers.pop(packet['connectionId'], None)
                await self.emit('maps.cursor', {**packet, 'position': None})

    async def room_map_cursor(self, event):
        packet = event['payload']
        if event['sender'] == self.channel_name or packet['mapId'] != getattr(self, 'map_layer_id', None):
            return
        if not await self.authorized():
            return
        try:
            scene, _ = await self.visible_scene(self.user_id, packet['mapId'])
            if packet.get('levelId') != (str(scene._level_id) if scene._level_id else None):
                return
        except maps.MapError, journals.JournalError:
            return
        # The GM's pointer over the manual fog would show players where to look.
        if event.get('covered') and self.member.role != 'gm':
            packet = {**packet, 'position': None}
        pointers = self.__dict__.setdefault('shown_pointers', {})
        if packet['position'] is not None:
            pointers[packet['connectionId']] = packet if event.get('gm') else None
        elif packet['connectionId'] in pointers:
            del pointers[packet['connectionId']]
        else:
            return
        await self.emit('maps.cursor', packet)

    async def room_map_ping(self, event):
        if not await self.authorized():
            return
        try:
            who = await db(maps.member)(self.campaign_id, self.user_id)
            scene = await db(maps.scene)(event["payload"]["mapId"], who)
            if event['payload'].get('levelId') != (str(scene._level_id) if scene._level_id else None):
                return
        except maps.MapError, journals.JournalError:
            return
        await self.emit("maps.ping", event["payload"])

    async def room_automation_presentation(self, event):
        if str(self.user_id) not in event.get("recipients", []) or not await self.authorized():
            return
        from gravewright.maps.blueprint_world import presentation_for
        payload = await db(presentation_for)(self.campaign_id, self.user_id, event["payload"])
        if payload is not None:
            await self.emit("automation.presentation", payload)

    async def map_command(self, payload):
        request_id = payload.get("requestId")
        try:
            result = await db(maps.command)(
                self.campaign_id,
                self.user_id,
                payload.get("action"),
                payload.get("data"),
                request_id,
            )
            if not await self.authorized():
                return
            await self.emit("maps.ack", {"requestId": request_id, "result": result})
        except (maps.MapError, journals.JournalError) as error:
            await self.emit(
                "maps.error",
                {
                    "requestId": request_id if isinstance(request_id, str) else None,
                    "code": error.code,
                    "message": str(error),
                },
            )

    async def room_map_layers(self, event):
        # Deliver committed scene changes before dependent resource refreshes.
        if not await self.authorized():
            return
        async with self.projection("maps.layers"):
            await self.deliver_map_layers(self.api_changed)
        if await self.sight_changed():
            await self.room_tokens({'refresh_audio': False})
        if event.get('refresh_audio', True):
            await self.room_resources({'module':'audio'})

    async def deliver_map_layers(self, notify=None):
        def read():
            from gravewright.maps.objects import layer_state

            who = maps.member(self.campaign_id, self.user_id)
            scene = maps.scene(self.map_layer_id, who)
            return layer_state(scene, who)

        held = sent = None
        if getattr(self, "map_layer_id", None):
            try:
                state = await self.read_projection(self.with_sight(self.map_layer_id, read))
                if state is projection_reads.DENIED:
                    return
                sent = await self.emit_projection("maps.layers", state["sceneId"], state)
                if sent:
                    held = state["sceneId"]
                if self.member.role != 'gm':
                    await self.cover_pointers()
            except maps.MapError, journals.JournalError:
                self.forget_projections("maps.layers")
                self.map_layer_id = None
        await (notify or self.notify_api)('maps.layers', held, sent)

    async def deliver_hexes(self):
        """Tell the GM which version of the map's hexagons to read; nobody else learns of them."""
        if self.member.role != "gm" or not getattr(self, "map_layer_id", None):
            return
        from gravewright.maps.models import HexMap
        version = await db(HexMap.objects.filter(
            scene_id=self.map_layer_id, scene__campaign_id=self.campaign_id
        ).values_list("version", flat=True).first)()
        await self.emit("maps.hexes", {"mapId": str(self.map_layer_id), "version": version or 0})

    async def room_maps(self, event):
        if await self.authorized():
            async with self.projection("maps"):
                await self.deliver_maps(chat=True, notify=self.api_changed, recheck=True)

    async def deliver_maps(self, chat, notify=None, recheck=False):
        # Scene access may have changed: drop a pointer or tile stream that the
        # member can no longer see before delivering the new scene list.
        who = self.member
        for kind, value in (('cursor', getattr(self, 'cursor_packet', None)),
                            ('stream', getattr(self, 'stream_region', None))):
            if not value:
                continue
            try:
                scene = await db(maps.scene)(value['mapId'], who)
                if kind == 'cursor' and value.get('levelId') != (str(scene._level_id) if scene._level_id else None):
                    await self.hide_cursor()
            except maps.MapError, journals.JournalError:
                await (self.hide_cursor() if kind == 'cursor' else self.stop_stream())
        await (notify or self.notify_api)('maps')
        if recheck and not await self.authorized():
            return
        if chat:
            await self.chat_history()
        if getattr(self, "maps_subscribed", False) and (not recheck or await self.authorized()):
            try:
                await self.emit_projection(
                    "maps.state", None, await db(maps.state)(self.campaign_id, self.user_id)
                )
            except maps.MapError, journals.JournalError:
                await self.close(code=4403)

    async def journal_command(self, payload):
        request_id = payload.get("requestId")
        try:
            result = await db(journals.command)(
                self.campaign_id,
                self.user_id,
                payload.get("action"),
                payload.get("data"),
                request_id,
            )
            if not await self.authorized():
                return
            await self.emit("journals.ack", {"requestId": request_id, "result": result})
        except journals.JournalError as error:
            await self.emit(
                "journals.error",
                {
                    "requestId": request_id if isinstance(request_id, str) else None,
                    "code": error.code,
                    "message": str(error),
                },
            )

    async def room_handout(self, event):
        if not await self.authorized(): return
        value = event['payload']
        if value.get('issuer') == str(self.user_id): return
        if value.get('targets') is not None and str(self.user_id) not in value['targets']: return
        if value['target'] and value['target'] != str(self.user_id): return
        if value.get('resource_type') in ('actor', 'item', 'clock', 'clue', 'mindmap'):
            from gravewright.table.presentations import ticket, resolve
        else:
            from gravewright.journals.presentations import ticket, resolve
        issued = ticket(value, self.user_id)
        try:
            await db(resolve)(issued, self.user_id, self.campaign_id)
        except journals.JournalError:
            return
        await self.emit('handout.presented', {'ticket': issued, 'requestId': event['request_id'], 'resource_type': value.get('resource_type', 'journal')})

    async def room_journals(self, event):
        async with self.projection("journals"):
            await self.deliver_journals(self.api_changed, recheck=True)

    async def deliver_journals(self, notify=None, recheck=False):
        await (notify or self.notify_api)('journals')
        if getattr(self, "journals_subscribed", False) and (not recheck or await self.authorized()):
            try:
                await self.emit_projection(
                    "journals.state", None,
                    await db(journals.state)(self.campaign_id, self.user_id),
                )
            except journals.JournalError:
                await self.close(code=4403)

    async def roll(self, payload):
        reservation = None
        request_id = payload.get("requestId")
        try:
            data = dice.validate(payload)
            with metrics.phase('claim'):
                reservation, previous = await db(dice.claim)(self.member.pk, data)
            if previous:
                entry, audience = previous
                if metrics.detailed() is not None:
                    roll = entry['roll']
                    metrics.dice_summary([row['result'] for row in roll['batch']] if roll.get('batch') else roll['result'],
                                         replay=True)
            else:
                # Engine work is isolated from both the event loop and the DB executor.
                with metrics.phase('evaluate'):
                    result = await asyncio.to_thread(
                        evaluate, data["expression"], data["repeat"]
                    )
                metrics.dice_summary(result)
                try:
                    with metrics.phase('persist'):
                        entry, audience = await db(dice.complete)(
                            reservation,
                            data,
                            result,
                            self.session_key,
                            self.campaign_id,
                            self.user_id,
                        )
                except OperationalError as error:
                    if database_busy(error):
                        # The rolled-back result never left the server. Releasing the
                        # claim lets the `busy` retry roll again; if the release also
                        # meets the lock, the claim simply expires.
                        try:
                            await db(dice.release)(reservation)
                        except OperationalError as release_error:
                            if not database_busy(release_error):
                                raise
                    raise
            if not await self.authorized():
                return
            # A replay can recover delivery after a worker lost its transport.
            if previous:
                await self.channel_layer.group_send(self.group, {'type':'room.message','message':entry,'audience':audience})
            await self.emit("dice.ack", {"requestId": request_id, "message": entry})
        except (RollError, AuthError) as error:
            if reservation:
                await db(dice.fail)(reservation, error)
            if not await self.authorized():
                return
            await self.emit(
                "dice.error",
                {
                    "requestId": request_id if isinstance(request_id, str) else None,
                    "code": error.code
                    if isinstance(error, AuthError)
                    else "invalid_roll",
                    "message": str(error)
                    if isinstance(error, RollError)
                    else {
                        "too_many_messages": "Too many rolls. Please wait a moment.",
                        "roll_in_progress": "Rolling…",
                    }.get(error.code, "Could not roll dice."),
                },
            )

    async def publish_presence(self):
        await self.channel_layer.group_send(self.group, {"type": "room.presence"})
        await self.channel_layer.group_send(self.group, {"type": "room.lobby"})

    async def room_resources(self,event):
        async with self.projection('resources:%s' % event.get('module')):
            await self.deliver_resource(event.get('module'), self.api_changed, recheck=True)

    async def deliver_resource(self, area, notify=None, recheck=False):
        # The notice follows the projection, so a module reads what the page received.
        held, sent = await self.send_resource(area, recheck) or (None, None)
        await (notify or self.notify_api)(area, held, sent)

    async def send_resource(self, area, recheck):
        """Send one subscribed resource.

        Answers the scene of a combat state the page now holds and what emit_projection
        answered, or None when this page does not follow the resource.
        """
        from gravewright.table import domain
        if area not in getattr(self,'table_modules',{}) or (recheck and not await self.authorized()):return
        scene_id=self.table_modules[area]
        try:
            args=(self.campaign_id,self.user_id,area,scene_id,getattr(self,'audio_preview_token',None))
            value=(await self.read_projection(domain.state,*args) if area in ('audio','combat')
                   else await db(domain.state)(*args))
            if value is projection_reads.DENIED:
                return
            sent=await self.emit_projection('resources.state',(area,scene_id),{'module':area,'sceneId':scene_id,'state':value})
            if not sent:
                await self.emit('resources.state',{'module':area,'sceneId':scene_id,'state':{},'unavailable':True,'code':'too_large'})
                return None, True
            else:
                return (scene_id if area=='combat' else None), sent
        except (maps.MapError,journals.JournalError):
            if area in ('audio','combat') and not await self.authorized():
                return
            self.forget_projections('resources.state',(area,scene_id))
            await self.emit('resources.state',{'module':area,'sceneId':scene_id,'state':{},'unavailable':True})
            return None, True

    async def room_lobby(self, event):
        if getattr(self, 'lobby_subscribed', False) and settings.LOBBY_READY_CHECK_ENABLED and await self.authorized():
            from gravewright.table.services import lobby
            async with self.projection('lobby'):
                await self.emit('lobby.state', await db(lobby)(self.campaign_id, self.user_id))

    async def room_automation(self, event):
        # Blueprint runs are GM diagnostics; other roles never learn that one ran.
        if await self.authorized() and self.member.role == "gm":
            await self.emit("maps.automation", {"sceneId": event["sceneId"]})

    async def room_zone(self,event):
        if not await self.authorized():return
        def visible():
            from gravewright.maps.models import SceneObject
            from gravewright.maps.zones import visible as zone_visible
            obj=SceneObject.objects.select_related('scene').filter(pk=event['zoneId'],scene__campaign_id=self.campaign_id).first()
            if not obj or not zone_visible(obj.data,self.member):return False
            from gravewright.maps.concealment import shows_object
            if not shows_object(obj.scene,self.member,obj):return False
            try:
                maps.scene(obj.scene_id,self.member)
                return any(t['id']==event['tokenId'] for t in tokens.rows(obj.scene,self.member))
            except maps.MapError:return False
        if await db(visible)():
            await self.emit(event['event'],{k:v for k,v in event.items() if k not in ('type','event')})

    async def token_sight_status(self):
        """Tell the GM when players' sight is off or failing in the open scene."""
        current = getattr(self, "sight_status", None)
        previous = getattr(self, "sight_told", None)
        if self.member.role != "gm" or not current or current == previous:
            return
        self.sight_told = current
        if current[1] != "active" or previous and previous[0] == current[0]:
            await self.emit("tokens.sight", {"mapId": current[0], "status": current[1]})

    async def room_token_sight(self, event):
        map_id = getattr(self, "token_map_id", None)
        if event["scene_id"] == map_id and self.member.role == "gm" and await self.authorized():
            try:
                self.sight_status = (map_id, await db(lambda: visibility.status(maps.scene(map_id, self.member)))())
            except (maps.MapError, journals.JournalError):
                return
            await self.token_sight_status()

    async def room_death_marker(self, event):
        # Each member learns only about tokens they can read at delivery time.
        if await self.authorized():
            try:
                payload = await db(death_markers.visible_changes)(self.campaign_id, self.user_id, event)
            except (maps.MapError, journals.JournalError):
                return
            if payload:
                await self.emit('tokens.deathMarker.changed', payload)

    async def room_presence(self, event):
        if await self.authorized():
            await self.emit(
                "table.presence", await db(services.roster)(self.campaign_id)
            )

    async def room_message(self, event):
        if await self.authorized():
            from gravewright.chat.context import scene_for
            from gravewright.chat.models import Message
            def current():
                row = Message.objects.filter(pk=event['message']['id'], campaign_id=self.campaign_id, deleted=False).first()
                return chat.public_message(row) if row else None
            entry = await db(current)()
            if entry is None:
                return
            audience = entry.get('audience')
            if audience is not None and str(self.user_id) not in audience:
                return
            async with self.projection("maps"):  # chat.sync changes the scope under it
                if entry.get('sceneId'):
                    try:
                        selected = await db(scene_for)(self.member, getattr(self, 'chat_map_id', None))
                    except AuthError:
                        return
                    if selected is None or str(selected.pk) != entry['sceneId']:
                        return
                await self.live_message("chat.message", entry)

    async def room_chat_refresh(self, event):
        if await self.authorized():
            async with self.projection("maps"):
                await self.chat_history()

    async def heartbeat(self):
        """Ping on a fixed cadence; database upkeep never delays the ping.

        The browser drops a socket after 20 seconds without frames, so a slow
        query must not hold back pings. Upkeep starts again only after the
        previous pass finished.
        """
        upkeep = None
        try:
            while True:
                await asyncio.sleep(settings.GRAVEWRIGHT_HEARTBEAT_SECONDS)
                if monotonic() - self.last_pong > settings.GRAVEWRIGHT_PRESENCE_TTL:
                    await self.close(code=4000)
                    return
                await self.emit("session.ping", {})
                if upkeep is not None:
                    if not upkeep.done():
                        continue
                    if not upkeep.result():
                        return
                upkeep = asyncio.ensure_future(self.heartbeat_upkeep())
        except asyncio.CancelledError:
            if upkeep is not None and not upkeep.done():
                upkeep.cancel()
                upkeep.add_done_callback(abandoned)
            raise
        except Exception:
            logger.exception("Table heartbeat failed for %s", self.campaign_id)
            await self.close(code=1011)

    async def heartbeat_upkeep(self):
        with metrics.handler("heartbeat", owner=self):
            try:
                if not await self.authorized():
                    return False
                # Keep Redis group membership alive beyond its default expiry.
                await self.channel_layer.group_add(self.group, self.channel_name)
                await self.channel_layer.group_add(access.user_group(self.user_id), self.channel_name)
                await self.remove_expired_leases()
                from .outbox import recover, refreshes_since
                await db(recover)(self.campaign_id, throttle=True)
                current_revision = await db(dispatch.revision)(self.campaign_id)
                if current_revision > (getattr(self, 'revision', None) or 0):
                    # Repair even the final dropped group message; waiting for a
                    # later mutation would leave a quiet table stale forever.
                    # Retain each native envelope's authorized resource hints:
                    # a broad unsolicited API notice would leak hidden activity.
                    missing = await db(refreshes_since)(self.campaign_id, getattr(self, 'revision', None) or 0,
                                                       current_revision)
                    for event in missing:
                        await self.room_changes(event)
                    if current_revision > (getattr(self, 'revision', None) or 0):
                        await self.room_changes({'type': 'room.changes', 'resource': 'recovery',
                                                 'action': 'refresh', 'refresh': list(dispatch.PROJECTIONS),
                                                 'revision': current_revision, 'recovery': True,
                                                 'state_only': True, 'about': {}})
                # Refresh names/roles after other sockets come and go.
                await self.emit("table.presence", await db(services.roster)(self.campaign_id))
            except OperationalError as error:
                if not database_busy(error):
                    raise
                # Contention must not close the socket; the next beat tries again.
                metrics.database_busy()
                return True
            await self.replay_deferred()
            return True

    async def remove_expired_leases(self):
        """Remove leases of crashed workers, at most once per half TTL per process."""
        global _last_lease_cleanup
        now = monotonic()
        if now - _last_lease_cleanup < settings.GRAVEWRIGHT_PRESENCE_TTL / 2:
            return
        _last_lease_cleanup = now
        if await db(services.remove_expired, thread_sensitive=False)():
            await self.publish_presence()

    async def disconnect(self, code):
        # A failure inside this cleanup must not run it again (see clean_up_after_failure).
        if getattr(self, "departed", False):
            return
        self.departed = True
        await self.hide_cursor()
        # Background tasks may be waiting on this socket's thread; do not wait for them.
        await self.stop_stream(wait=False)
        await self.end_drag("cancel")
        if self.heartbeat_task:
            self.heartbeat_task.cancel()
            self.heartbeat_task.add_done_callback(abandoned)
        for lane in getattr(self, "lanes", ()):
            # A lane may be inside a synchronous call; it finishes in the background.
            lane.cancel()
            lane.add_done_callback(abandoned)
        if self.joined_group:
            await self.channel_layer.group_discard(self.group, self.channel_name)
            await self.channel_layer.group_discard(access.user_group(self.user_id), self.channel_name)
        if self.connection_id:
            # The socket's own thread may still be finishing an abandoned command.
            try:
                await asyncio.wait_for(db(services.depart, thread_sensitive=False)(self.connection_id),
                                       DEPART_TIMEOUT)
            except TimeoutError:
                logger.warning("Presence cleanup for %s timed out; the lease will expire.", self.connection_id)
            await self.publish_presence()
