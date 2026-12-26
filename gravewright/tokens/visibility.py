"""The single rule for which tokens a member's board may receive.

A scene with dynamic light and some darkness limits players to what their tokens
see, plus what shared vision lights uncover:

* in total darkness a token must be inside an observer's range;
* in partial darkness walls alone decide, because a token in line of sight beyond
  that range still appears dimmed;
* without darkness, or without dynamic light, walls hide nothing.

Members always receive the tokens they control. Tokens the GM hid never get here.
"""
import math
import threading
from collections import OrderedDict

from django.conf import settings
from django.db import connection

from gravewright.maps import sight
from gravewright.maps.models import SceneState

_lock = threading.Lock()
_occluders = OrderedDict()
_polygons = OrderedDict()
SCENES, POLYGONS = 32, 128


def _remember(cache, key, limit, compute):
    with _lock:
        if key in cache:
            cache.move_to_end(key)
            return cache[key]
    value = compute()
    # A row version read inside a transaction may be rolled back and used again.
    if not connection.in_atomic_block:
        with _lock:
            cache[key] = value
            while len(cache) > limit:
                cache.popitem(last=False)
    return value


def darkness(scene):
    """The darkness a player's board paints, from 0 to 1."""
    lighting = SceneState.objects.filter(scene=scene).values_list("lighting", flat=True).first() or {}
    if not settings.DYNAMIC_LIGHTING_ENABLED or lighting.get("mode", "none") != "dynamic" \
            or not lighting.get("lights_out", True):
        return 0
    return max(0, min(1, lighting.get("darkness", 1)))


def _walls(scene):
    from gravewright.maps.objects import player_wall
    key = (scene.pk, tuple(scene.elements.filter(kind="walls").values_list("pk", "version")))

    def load():
        rows = [player_wall({**row.data, "id": str(row.pk), "version": row.version})
                for row in scene.elements.filter(kind="walls")]
        rows = [row for row in rows if row is not None]
        return sight.Occluders.for_sight(rows), sight.Occluders.for_light(rows)
    return key, _remember(_occluders, key, SCENES, load)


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


def seen(scene, who, tokens):
    """IDs of ``tokens`` this member may receive; ``None`` means no restriction."""
    from . import services
    if who.role == "gm":
        return None
    shade = darkness(scene)
    if shade == 0:
        return None
    cell, ox, oy, width, height = services.geometry(scene)
    own, others, squares, observers = set(), [], [], []
    for token in tokens:
        if token.hidden:
            continue
        size = services.presentation(token)["token"]["size"]
        x, y = ox + (token.grid_x + size / 2) * cell, oy + (token.grid_y + size / 2) * cell
        if services.control(token, who):
            own.add(token.pk)
            if token.vision_enabled:
                observers.append(({"x": x, "y": y, "elevation": token.elevation},
                                  token.vision_range * cell if shade == 1 else 0))
        else:
            others.append(token.pk)
            squares.append((x, y, size * cell / 2))
    if not others:
        return own
    lights = shared_lights(scene.elements.filter(kind__in=("lights", "shaders")).values_list("kind", "data"),
                           cell, width, height)
    if not observers and not lights:
        return own
    key, (walls, light_walls) = _walls(scene)
    unlimited = math.hypot(width, height) * 2
    sources = [(source, reach or unlimited, walls, "sight") for source, reach in observers]
    sources += [(source, reach, light_walls, "light") for source, reach in lights]
    missing = list(range(len(others)))
    for source, reach, occluders, channel in sources:
        points = _remember(_polygons, (key, channel, reach, *source.values()), POLYGONS,
                           lambda: sight.polygon(source, reach, occluders))
        found = sight.reveals(source, points, [squares[index] for index in missing])
        own.update(others[index] for index, visible in zip(missing, found, strict=True) if visible)
        missing = [index for index, visible in zip(missing, found, strict=True) if not visible]
        if not missing:
            break
    return own
