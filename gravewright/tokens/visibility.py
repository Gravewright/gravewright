"""The single rule for which tokens a member's board may receive.

A scene with dynamic light and some darkness limits players to what their tokens
see, plus what shared vision lights uncover:

* in total darkness a token must be inside an observer's range;
* in partial darkness walls alone decide, because a token in line of sight beyond
  that range still appears dimmed;
* without darkness, or without dynamic light, walls hide nothing.

Members always receive the tokens they control. A member who controls none in the
scene, such as a streamer, also receives the players' characters in partial
darkness. Tokens the GM hid never get here.

When the calculation fails, a member receives only their own tokens and the GM is
warned. The owner can switch the whole rule off in Settings; the GM is warned then
as well, because every token reaches every browser again.
"""
import logging
import math
import threading
from collections import OrderedDict

from django.conf import settings
from django.db import DatabaseError, connection, transaction

from gravewright.administration.configuration import runtime
from gravewright.campaigns.read_scope import reuse
from gravewright.maps import sight
from gravewright.maps.objects import environment

logger = logging.getLogger(__name__)


class SightCache:
    """Walls and sight polygons per scene, within one memory budget.

    An entry answers only for the wall revisions it was built from, and a polygon's
    key holds everything else it depends on. The least used scenes leave first.
    """
    BUDGET = 32 * 1024 * 1024
    POLYGONS = 128
    OVERHEAD = 1024

    def __init__(self):
        self.lock = threading.Lock()
        self.scenes = OrderedDict()
        self.bytes = 0

    def clear(self):
        with self.lock:
            self.scenes.clear()
            self.bytes = 0

    def walls(self, scene_id, key, load):
        with self.lock:
            entry = self.scenes.get(scene_id)
            if entry and entry["key"] == key:
                self.scenes.move_to_end(scene_id)
                return entry
        key, walls = load()
        entry = {"key": key, "walls": walls, "polygons": OrderedDict(),
                 "bytes": self.OVERHEAD + sum(part.rows.nbytes for part in walls.values())}
        # A revision read inside a transaction may be rolled back and used again.
        if not connection.in_atomic_block:
            with self.lock:
                self.bytes -= self.scenes.pop(scene_id, {"bytes": 0})["bytes"]
                self.scenes[scene_id] = entry
                self.bytes += entry["bytes"]
                self._trim()
        return entry

    def polygon(self, scene_id, entry, channel, source, reach):
        key = (channel, reach, tuple(sorted(source.items())))
        with self.lock:
            if key in entry["polygons"]:
                entry["polygons"].move_to_end(key)
                return entry["polygons"][key]
        points = sight.polygon(source, reach, entry["walls"][channel])
        with self.lock:
            if self.scenes.get(scene_id) is entry and key not in entry["polygons"]:
                entry["polygons"][key] = points
                self._grow(entry, points.nbytes + self.OVERHEAD)
                if len(entry["polygons"]) > self.POLYGONS:
                    self._forget(entry)
                self._trim()
        return points

    def _grow(self, entry, size):
        entry["bytes"] += size
        self.bytes += size

    def _forget(self, entry):
        _, points = entry["polygons"].popitem(last=False)
        self._grow(entry, -points.nbytes - self.OVERHEAD)

    def _trim(self):
        while self.bytes > self.BUDGET and len(self.scenes) > 1:
            self.bytes -= self.scenes.popitem(last=False)[1]["bytes"]
        for entry in self.scenes.values():
            while self.bytes > self.BUDGET and len(entry["polygons"]) > 1:
                self._forget(entry)


cache = SightCache()
_failed = {}


def lighting(scene):
    state = environment(scene)
    return (state.lighting if state else None) or {}


def dynamic(scene):
    """Whether this scene can restrict what players see at all."""
    return settings.DYNAMIC_LIGHTING_ENABLED and lighting(scene).get("mode") == "dynamic"


def darkness(scene):
    """The darkness a player's board paints, from 0 to 1."""
    if not dynamic(scene) or not lighting(scene).get("lights_out", True):
        return 0
    return max(0, min(1, lighting(scene).get("darkness", 1)))


def scene_tokens(scene):
    """The scene's tokens, read once per delivery."""
    return reuse(("scene-tokens", scene.pk), lambda: list(
        scene.tokens.select_related("actor").prefetch_related("actor__assets")))


def player_ids(who):
    from gravewright.campaigns.models import Membership
    return reuse(("player-ids", who.campaign_id), lambda: {str(value) for value in Membership.objects.filter(
        campaign_id=who.campaign_id, role="player").values_list("user_id", flat=True)})


def player_character(actor, who):
    """Whether a player, rather than the GM, controls this character."""
    default = actor.permissions.get("default", "none")
    return any(actor.permissions.get(value, default) == "owner" for value in player_ids(who))


def _walls(scene):
    from gravewright.maps.objects import player_wall

    def load():
        rows = list(scene.elements.filter(kind="walls"))
        walls = [player_wall({**row.data, "id": str(row.pk), "version": row.version}) for row in rows]
        walls = [wall for wall in walls if wall is not None]
        return (tuple((row.pk, row.version) for row in rows),
                {"sight": sight.Occluders.for_sight(walls), "light": sight.Occluders.for_light(walls)})
    revisions = tuple(scene.elements.filter(kind="walls").values_list("pk", "version"))
    return cache.walls(scene.pk, revisions, load)


def shared_lights(rows, cell, width, height):
    """Lights and shader glows that grant vision to everyone, as the board derives them."""
    result = []
    for kind, data in rows:
        if data.get("provides_vision") is not True or not data.get("enabled", True):
            continue
        source = {"x": data["x"], "y": data["y"]}
        if kind == "lights":
            if data["intensity"] <= 0:
                continue
            reach = (math.hypot(width, height) * 2 if data["dim_radius"] == 0
                     else max(data["dim_radius"], data["bright_radius"]) * cell)
            source.update(elevation=data.get("elevation") or 0, angle=data.get("angle", 360),
                          rotation=data.get("rotation") or 0)
        else:
            if (data.get("light_emission") or 0) <= 0:
                continue
            reach = data["radius"] * cell if data["radius"] > 0 else math.hypot(width, height)
        if reach > 0:
            result.append((source, reach))
    return result


class _View:
    """What one member uncovers in one scene, asked for any set of squares."""

    def __init__(self, scene, who, shade, tokens):
        from . import services
        self.scene, self.services = scene, services
        self.geometry = services.geometry(scene)
        cell, _, _, width, height = self.geometry
        self.own, self.others, observers = set(), [], []
        for token in tokens:
            if token.hidden:
                continue
            if not services.control(token, who):
                self.others.append(token)
                continue
            self.own.add(token.pk)
            if token.vision_enabled:
                x, y, _ = self.square(token)
                observers.append(({"x": x, "y": y, "elevation": token.elevation},
                                  token.vision_range * cell if shade == 1 else 0))
        # Given to members without a token of their own; nobody else, and never in the dark.
        self.free = set() if self.own or shade == 1 else {
            token.pk for token in self.others if player_character(token.actor, who)}
        unlimited = math.hypot(width, height) * 2
        self.sources = [("sight", source, reach or unlimited) for source, reach in observers]
        self.sources += [("light", source, reach) for source, reach in shared_lights(
            scene.elements.filter(kind__in=("lights", "shaders")).values_list("kind", "data"), cell, width, height)]

    def square(self, token, x=None, y=None):
        cell, ox, oy, _, _ = self.geometry
        size = self.services.presentation(token)["token"]["size"]
        x, y = token.grid_x if x is None else x, token.grid_y if y is None else y
        return ox + (x + size / 2) * cell, oy + (y + size / 2) * cell, size * cell / 2

    def uncovers(self, squares):
        """One answer per square, in order."""
        result = [False] * len(squares)
        missing = list(range(len(squares)))
        if not missing or not self.sources:
            return result
        entry = _walls(self.scene)
        for channel, source, reach in self.sources:
            points = cache.polygon(self.scene.pk, entry, channel, source, reach)
            found = sight.reveals(source, points, [squares[index] for index in missing])
            for index, visible in zip(missing, found, strict=True):
                result[index] = bool(visible)
            missing = [index for index in missing if not result[index]]
            if not missing:
                break
        return result


def seen(scene, who, tokens):
    """IDs of ``tokens`` this member may receive; ``None`` means no restriction."""
    if who.role == "gm" or not runtime.TOKEN_SIGHT_ENABLED:
        return None
    shade = darkness(scene)
    if shade == 0:
        return None
    view = _View(scene, who, shade, tokens)
    uncovered = view.uncovers([view.square(token) for token in view.others])
    return view.own | view.free | {token.pk for token, shown in zip(view.others, uncovered, strict=True) if shown}


def _own(scene, who, tokens):
    from . import services
    return {token.pk for token in tokens if not token.hidden and services.control(token, who)}


def _guard(scene, who, compute, fallback):
    """Never send a token because its visibility could not be calculated."""
    try:
        result = compute()
    except DatabaseError:
        raise
    except Exception:
        logger.exception("Could not calculate token sight in scene %s", scene.pk)
        _report(scene, who, failed=True)
        return fallback()
    _report(scene, who, failed=False)
    return result


def _report(scene, who, *, failed):
    """Warn the GM once per scene, until every member's calculation works again."""
    members = _failed.get(scene.pk, frozenset())
    if failed == (who.user_id in members):
        return
    remaining = members | {who.user_id} if failed else members - {who.user_id}
    if remaining:
        _failed[scene.pk] = remaining
    else:
        _failed.pop(scene.pk, None)
    if bool(members) == bool(remaining):
        return
    from gravewright.realtime.dispatch import send
    transaction.on_commit(lambda: send(scene.campaign_id, {
        "type": "room.token_sight", "scene_id": str(scene.pk)}), robust=True)


def allowed(scene, who):
    """``seen`` for the whole scene, calculated once per delivery and never failing open."""
    if who.role == "gm":
        return None
    return reuse(("token-sight", scene.pk, who.user_id), lambda: _guard(
        scene, who, lambda: seen(scene, who, scene_tokens(scene)), lambda: _own(scene, who, scene_tokens(scene))))


def followed(scene, who, positions):
    """The dragged ``positions`` this member may watch: own tokens, and others while
    both their saved and their dragged places are uncovered."""
    if who.role == "gm" or not runtime.TOKEN_SIGHT_ENABLED or not (shade := darkness(scene)):
        return positions
    tokens = scene_tokens(scene)

    def compute():
        view = _View(scene, who, shade, tokens)
        others = {str(token.pk): token for token in view.others}
        accepted = {str(value) for value in view.own | view.free}
        moved = [p for p in positions if p["id"] in others and p["id"] not in accepted]
        shown = view.uncovers([view.square(others[p["id"]]) for p in moved]
                              + [view.square(others[p["id"]], p["gridX"], p["gridY"]) for p in moved])
        return accepted | {p["id"] for p, saved, dragged in
                           zip(moved, shown[:len(moved)], shown[len(moved):], strict=True) if saved and dragged}
    accepted = _guard(scene, who, compute, lambda: {str(value) for value in _own(scene, who, tokens)})
    return [p for p in positions if p["id"] in accepted]


def receives(token, who):
    """Whether this member's board holds the token right now."""
    from . import services
    if who.role == "gm":
        return True
    if token.hidden:
        return False
    if services.control(token, who):
        return True
    visible = allowed(token.scene, who)
    return visible is None or token.pk in visible


def depicted(actor, scene_id, who):
    """Whether this member's board or combat tracker shows the actor's picture."""
    from gravewright.combat.services import lists
    rows = actor.tokens.select_related("actor", "scene").filter(scene_id=scene_id, hidden=False)
    return any(receives(token, who) or lists(token, who) for token in rows)


def status(scene):
    """What the GM must know about this scene: ``active``, ``off`` or ``failed``."""
    if not runtime.TOKEN_SIGHT_ENABLED:
        return "off" if darkness(scene) else "active"
    return "failed" if scene.pk in _failed else "active"
