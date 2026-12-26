"""Per-socket scheduling of the tiles around each socket's own viewport.

A viewport stays between its socket and the server: where the GM looks says what is
being prepared, so nothing derived from it reaches another member.

Tiles remain authenticated HTTP resources. WebSocket batches schedule their loading,
not a second copy of the raster or of the scene's private object layers.
"""

import asyncio
import functools
import json
import logging
import math
from contextlib import suppress
from time import monotonic, time

from django.conf import settings

from gravewright.journals.services import JournalError
from gravewright.maps import services as maps
from gravewright.maps.render_priority import RenderPriority
from gravewright.maps.render_scheduler import RenderPriorityScheduler, SchedulerBudget

from . import access
from .metrics import database_sync_to_async as db


def scene_for(campaign_id, user_id, map_id):
    """``(scene, member)`` when this member may see the scene; raises otherwise."""
    who = maps.member(campaign_id, user_id)
    return maps.scene(map_id, who), who


def viewport(row, payload):
    """Validate a viewport on ``row``: ``(region, columns, rows)``. No database access."""
    fields = ("lod", "firstColumn", "firstRow", "lastColumn", "lastRow", "generation")
    if any(type(payload.get(k)) is not int or payload[k] < 0 for k in fields):
        raise maps.MapError("Invalid viewport.")
    lod, x0, y0, x1, y1, generation = (payload[k] for k in fields)
    if lod > row.max_lod or generation > 2**53 - 1:
        raise maps.MapError("Invalid viewport.")
    columns = math.ceil(math.ceil(row.width / 2**lod) / row.tile_size)
    rows = math.ceil(math.ceil(row.height / 2**lod) / row.tile_size)
    if not (x0 <= x1 < columns and y0 <= y1 < rows):
        raise maps.MapError("Viewport outside scene.")
    if x1 - x0 + 1 > settings.SCENE_VIEWPORT_MAX_WIDTH_CHUNKS or y1 - y0 + 1 > settings.SCENE_VIEWPORT_MAX_HEIGHT_CHUNKS or (x1 - x0 + 1) * (y1 - y0 + 1) > settings.SCENE_VIEWPORT_MAX_AREA_CHUNKS:
        raise maps.MapError("Viewport too large.")
    return {k: payload[k] for k in fields} | {"mapId": str(row.pk)}, columns, rows


logger = logging.getLogger(__name__)


class SceneStreamMixin:
    # Scene answers reused by samples (see scene_answer). TableConsumer sets the TTL
    # to its authorization TTL: both follow the same rule.
    scene_answer_ttl = 2.0
    scene_answer_limit = 32

    def forget_scenes(self):
        """Drop every reused scene answer; a read still running will not be stored."""
        self.scene_generation = getattr(self, "scene_generation", 0) + 1
        self.scene_answers = {}

    async def scene_answer(self, key, read):
        """``read()`` on the database thread, or a recent answer for ``key``.

        Cursor and tile samples arrive many times per second and each one
        resolved the member and scene again. An answer is reused for at most
        ``scene_answer_ttl`` seconds, while this process's access epoch is unchanged
        and until the socket receives its next server event (TableConsumer.__call__
        calls forget_scenes): changes are announced after commit, so an answer read
        before an announcement is never stored after it. A refused read drops every
        answer. The socket's own viewport always reads (see scene_viewport).
        """
        answers = getattr(self, "scene_answers", None)
        if answers is None:
            answers = self.scene_answers = {}
        try:
            entry = answers.get(key)
        except TypeError:  # an unhashable identifier from a client is never reused
            return await db(read)()
        epoch, generation, now = access.epoch(), getattr(self, "scene_generation", 0), monotonic()
        if entry is not None and entry[0] == epoch and now < entry[1]:
            return entry[2]
        try:
            value = await db(read)()
        except (maps.MapError, JournalError):
            self.forget_scenes()
            raise
        self.remember_scene_answer(key, value, epoch, generation, now)
        return value

    def remember_scene_answer(self, key, value, epoch, generation, read_at):
        """Store an answer whose read began at ``read_at`` under ``epoch``/``generation``."""
        if epoch != access.epoch() or generation != getattr(self, "scene_generation", 0):
            return
        answers = getattr(self, "scene_answers", None)
        if answers is None:
            answers = self.scene_answers = {}
        if key not in answers and len(answers) >= self.scene_answer_limit:
            answers.clear()
        answers[key] = (epoch, read_at + self.scene_answer_ttl, value)

    def visible_scene(self, user_id, map_id):
        """Awaitable ``(scene, member)`` for a member who may see ``map_id``."""
        return self.scene_answer(("scene", str(user_id), map_id),
                                 functools.partial(scene_for, self.campaign_id, user_id, map_id))

    def init_stream(self):
        self.scene_generation, self.scene_answers = 0, {}
        self.render_scheduler = RenderPriorityScheduler()
        self.stream_region = None
        self.stream_task = None

    async def stop_stream(self, wait=True):
        self.stream_region = None
        if hasattr(self, "render_scheduler"):
            self.render_scheduler.clear()
        task = getattr(self, "stream_task", None)
        if task:
            task.cancel()
            if wait:
                with suppress(asyncio.CancelledError):
                    await task
            else:
                # A cancelled synchronous call still runs to completion; consume its outcome.
                task.add_done_callback(lambda done: done.cancelled() or done.exception())
            self.stream_task = None

    async def scene_viewport(self, payload):
        # The socket's own viewport always reads the database, so a change of access
        # shows here at once; its answer refreshes the one samples reuse.
        epoch, generation, read_at = access.epoch(), getattr(self, "scene_generation", 0), monotonic()
        try:
            try:
                row, who = await db(scene_for)(self.campaign_id, self.user_id, payload.get("mapId"))
            except (maps.MapError, JournalError):
                self.forget_scenes()
                raise
            self.remember_scene_answer(("scene", str(self.user_id), str(row.pk)),
                                       (row, who), epoch, generation, read_at)
            region, columns, rows = viewport(row, payload)
            previous = self.stream_region
            if previous and region["generation"] < previous["generation"]:
                return
            if (
                previous
                and region["generation"] == previous["generation"]
                and previous != region
            ):
                raise maps.MapError("Viewport generation must advance.")
            if monotonic() - getattr(self, "last_viewport", 0) < 0.2:
                return
            self.last_viewport = monotonic()
            self.stream_seen = monotonic()
            self.stream_region = region
            self.stream_version = row.version
            if previous != region:
                self.render_scheduler.clear()
                now = int(time() * 1000)
                cx, cy = (
                    (region["firstColumn"] + region["lastColumn"]) / 2,
                    (region["firstRow"] + region["lastRow"]) / 2,
                )
                for y in range(
                    max(0, region["firstRow"] - 1), min(rows, region["lastRow"] + 2)
                ):
                    for x in range(
                        max(0, region["firstColumn"] - 1),
                        min(columns, region["lastColumn"] + 2),
                    ):
                        visible = (
                            region["firstColumn"] <= x <= region["lastColumn"]
                            and region["firstRow"] <= y <= region["lastRow"]
                        )
                        distance = math.hypot(x - cx, y - cy)
                        priority = (
                            (
                                RenderPriority.HIGH
                                if distance <= 1
                                else RenderPriority.NORMAL
                            )
                            if visible
                            else RenderPriority.LOW
                        )
                        value = {
                            "key": f"{row.pk}:{region['lod']}:{x}:{y}",
                            "priority": int(priority),
                            "order": distance,
                        }
                        self.render_scheduler.enqueue(
                            key=value["key"],
                            payload=value,
                            priority=priority,
                            now_ms=now,
                            scene_id=str(row.pk),
                            scene_epoch=row.version,
                            viewport_generation=region["generation"],
                            kind="tile",
                            byte_size=len(json.dumps(value)),
                            order=round(distance * 1000),
                            expires_at_ms=now + 10_000,
                        )
                self.start_stream_drain()
        except (maps.MapError, JournalError, ValueError, TypeError) as error:
            await self.emit(
                "scene.viewport.error",
                {"code": getattr(error, "code", "invalid_input")},
            )

    def start_stream_drain(self):
        if not self.stream_task or self.stream_task.done():
            self.stream_task = asyncio.create_task(self.drain_stream())

    async def drain_stream(self):
        try:
            while self.render_scheduler and self.stream_region:
                region = self.stream_region.copy()
                if not await self.authorized():
                    self.render_scheduler.clear()
                    return
                try:
                    row, _ = await self.visible_scene(self.user_id, region["mapId"])
                    viewport(row, region)
                except maps.MapError, JournalError, ValueError, TypeError:
                    self.render_scheduler.clear()
                    return
                if region != self.stream_region:
                    continue
                now = int(time() * 1000)
                batch = self.render_scheduler.drain(
                    now_ms=now,
                    budget=SchedulerBudget(
                        max_items=64,
                        max_payload_bytes=16_384,
                        max_cost=64,
                        max_elapsed_ms=4,
                    ),
                )
                tiles = []
                for item in batch:
                    if (
                        item.scene_epoch != row.version
                        or item.viewport_generation != region["generation"]
                    ):
                        continue
                    tiles.append(item.payload)
                if tiles:
                    await self.emit(
                        "scene.viewport.ready", {"region": region, "tiles": tiles}
                    )
                await asyncio.sleep(0.01)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - close the socket on a background task failure
            # A failed stream must not silently leave a live socket without scheduling.
            logger.exception("Scene stream failed for campaign %s", self.campaign_id)
            await self.close(code=1011)
