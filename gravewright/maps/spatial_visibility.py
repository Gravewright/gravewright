"""Authorized, deterministic sight between token volumes and overlapping floors.

Only server-owned token positions are queryable. A controlled observer on the
viewed floor may uncover public tokens across explicit openings. Missing,
private, hidden and obstructed unknown targets share the same denial.
"""
import math
from copy import copy

from django.db.models import Q

from gravewright.campaigns.read_scope import reuse, scope
from gravewright.journals.services import identifier, member
from . import fog, levels, spatial_sight
from .models import SceneObject
from .services import MapError

MAX_OBSERVERS = 32
MAX_TARGETS = 256
MAX_TESTS = 500_000


def units(scene):
    from gravewright.tokens.services import geometry
    cell = geometry(scene)[0]
    value = scene.settings.get("measureValue", 1)
    return value / cell, scene.settings.get("measureUnit", "")


def square(token):
    from gravewright.tokens.services import geometry, presentation
    cell, ox, oy, _, _ = geometry(token.scene)
    size = presentation(token)["token"]["size"] * cell
    return ox + token.grid_x * cell, oy + token.grid_y * cell, size


def observer(token):
    x, y, size = square(token)
    return x + size / 2, y + size / 2, token.elevation + token.observer_height


def samples(token):
    """Five footprint samples on up to three planes, without random sampling."""
    x, y, size = square(token)
    positions = [(x + size / 2, y + size / 2)] + [(x + size * dx, y + size * dy)
                 for dx, dy in ((.25, .25), (.75, .25), (.75, .75), (.25, .75))]
    heights = [token.elevation] if not token.body_height else [token.elevation, token.elevation + token.body_height / 2,
                                                            token.elevation + token.body_height]
    return [(px, py, height) for height in heights for px, py in positions]


class Geometry:
    def __init__(self, scene, who):
        self.scene, self.who = scene, who
        self.floors = list(scene.floors.all())
        self.by_id = {floor.pk: floor for floor in self.floors}
        self.order = [None] + [floor.pk for floor in self.floors]
        self.factor, self.unit = units(scene)
        rows = list(scene.elements.filter(kind__in=("surfaces", "walls")))
        self.surfaces = [row for row in rows if row.kind == "surfaces"]
        self.walls = [row for row in rows if row.kind == "walls"]
        self.remaining = MAX_TESTS
        self.covers = {}

    def spend(self):
        self.remaining -= 1
        if self.remaining < 0:
            raise MapError("Scene object limit reached.", "limit")

    def public(self, level_id):
        return level_id is None or level_id in self.by_id and (self.who.role == "gm" or self.by_id[level_id].visibility == "players")

    def cover(self, level_id):
        if level_id not in self.covers:
            scene = levels.at(copy(self.scene), self.by_id.get(level_id))
            self.covers[level_id] = fog.over(scene, self.who)
        return self.covers[level_id]

    def interval(self, level_id):
        floor = self.by_id.get(level_id)
        return (floor.bottom, floor.top) if floor else (-math.inf, self.floors[0].bottom if self.floors else math.inf)

    def open_boundary(self, a, b, floor, channel):
        if abs(b[2] - a[2]) <= spatial_sight.EPSILON:
            return False
        along = (floor.bottom - a[2]) / (b[2] - a[2])
        if not -spatial_sight.EPSILON <= along <= 1 + spatial_sight.EPSILON:
            return False
        point = spatial_sight.point_at(a, b, along)
        for row in self.surfaces:
            self.spend()
            value = row.data
            if (row.level_id == floor.pk and value["kind"] == "floor" and value["enabled"]
                    and value["bottom"] <= floor.bottom <= value["top"]
                    and spatial_sight.inside(point, value["polygon"])):
                if value["channels"][channel] == "pass" or any(spatial_sight.inside(point, hole, strict=True) for hole in value["openings"]):
                    return True
        return False

    def wall(self, row, channel="vision"):
        if self.who.role != "gm" and channel in ("vision", "light"):
            from .objects import player_wall
            return player_wall(row.data)
        return row.data

    def ray(self, a, b, source_level, target_level, channel="vision"):
        if not self.public(source_level) or not self.public(target_level):
            return False
        start, finish = self.order.index(source_level), self.order.index(target_level)
        boundaries = set(range(min(start, finish) + 1, max(start, finish) + 1))
        if abs(a[2] - b[2]) > spatial_sight.EPSILON:
            boundaries.update(index for index, floor in enumerate(self.floors, 1)
                              if min(a[2], b[2]) - spatial_sight.EPSILON <= floor.bottom <= max(a[2], b[2]) + spatial_sight.EPSILON)
        for index in sorted(boundaries):
            floor = self.by_id[self.order[index]]
            if not self.public(floor.pk) or not self.open_boundary(a, b, floor, channel):
                return False
        for row in self.surfaces:
            self.spend()
            if spatial_sight.surface_blocks(a, b, row.data, channel):
                return False
        for row in self.walls:
            self.spend()
            wall = self.wall(row, channel)
            if wall is None:
                continue
            if spatial_sight.wall_blocks(a, b, wall, channel, self.interval(row.level_id)):
                return False
        return True

    def evaluate(self, source, target, channel="vision"):
        origin = observer(source)
        points = samples(target)
        cover = self.cover(target.level_id)
        source_cover = self.cover(source.level_id)
        visible = []
        for point in points:
            if source_cover is not None and not source_cover.point(*origin[:2]):
                continue
            if cover is not None and not cover.point(*point[:2]):
                continue
            distance = math.sqrt(((point[0] - origin[0]) * self.factor) ** 2
                                 + ((point[1] - origin[1]) * self.factor) ** 2 + (point[2] - origin[2]) ** 2)
            maximum = source.vision_range * self.scene.settings.get("measureValue", 1)
            if channel in ("vision", "light") and maximum and distance > maximum:
                continue
            if self.ray(origin, point, source.level_id, target.level_id, channel):
                visible.append(point)
        x, y, size = square(target)
        middle = x + size / 2, y + size / 2, target.elevation + target.body_height / 2
        distance = math.sqrt(((middle[0] - origin[0]) * self.factor) ** 2
                             + ((middle[1] - origin[1]) * self.factor) ** 2 + (middle[2] - origin[2]) ** 2)
        return {"visible": bool(visible), "blocked": not visible, "distance": distance, "unit": self.unit,
                "samples": len(points), "visibleSamples": len(visible), "obstruction": 1 - len(visible) / len(points)}


def active(scene):
    from .building_visibility import family
    related = family(scene)
    if len(related) > 1:
        return reuse(("building-surfaces", scene.pk), lambda: SceneObject.objects.filter(
            scene_id__in=[row.pk for row in related], level__isnull=True, kind="surfaces", data__enabled=True).exists())
    if hasattr(scene, "_has_spatial_surfaces"):
        return scene._has_spatial_surfaces
    return reuse(("spatial-surfaces", scene.pk), lambda: scene.elements.filter(kind="surfaces", data__enabled=True).exists())


def geometry(scene, who):
    from .building_visibility import Geometry as BuildingGeometry, family
    return reuse(("spatial-geometry", levels.key(scene), who.pk, who.role),
                 lambda: (BuildingGeometry if len(family(scene)) > 1 else Geometry)(scene, who))


def observers(scene, who):
    from gravewright.tokens import services, visibility
    return [row for row in visibility.scene_tokens(scene) if not row.hidden and row.vision_enabled and services.control(row, who)][:MAX_OBSERVERS]


def cross_tokens(scene, who):
    """Recipient-filtered tokens; never broaden the current floor's own query."""
    from gravewright.tokens import services, visibility
    def compute():
        if not active(scene):
            return []
        sources = observers(scene, who)
        if not sources:
            return []
        engine = geometry(scene, who)
        selected = getattr(scene, "_level_id", None)
        if getattr(engine, "building", False):
            from gravewright.tokens.models import Token
            query = Token.objects.filter(scene_id__in=[pk for pk in engine.maps if pk != scene.pk and engine.public(pk)],
                                         level__isnull=True, hidden=False).select_related("actor", "scene", "level").prefetch_related("actor__assets")
        else:
            query = scene.tokens.exclude(level_id=selected).filter(hidden=False).select_related("actor", "level").prefetch_related("actor__assets")
            if who.role != "gm":
                query = query.filter(Q(level__isnull=True) | Q(level__visibility="players"))
        candidates = list(query[:MAX_TARGETS + 1])
        if len(candidates) > MAX_TARGETS:
            raise MapError("Scene object limit reached.", "limit")
        result = []
        for row in candidates:
            if not getattr(engine, "building", False):
                row.scene = scene
            if services.variant_visible(row, who) and any(engine.evaluate(source, row)["visible"] for source in sources):
                result.append(row)
        return result
    return reuse(("cross-floor-tokens", levels.key(scene), who.pk),
                 lambda: visibility.guard(scene, who, compute, list, part="floors"))


def cross_projection(scene, who):
    from gravewright.tokens.services import project
    from .building_visibility import token_projection
    found = cross_tokens(scene, who)
    if not found:
        return []
    engine = geometry(scene, who)
    return [token_projection(engine, token, who) if getattr(engine, "building", False)
            else {**project(token, who), "crossLevel": True, "canControl": False} for token in found]


def query(campaign_id, user_id, payload):
    from .services import scene as get_scene
    from gravewright.tokens import services, visibility
    from gravewright.tokens.models import Token
    if (not isinstance(payload, dict) or set(payload) - {"sceneId", "mapId", "observerId", "targetId", "channel"}
            or "sceneId" in payload and "mapId" in payload and str(payload["sceneId"]) != str(payload["mapId"])
            or payload.get("channel", "vision") not in ("vision", "light", "sound", "movement")):
        raise MapError("Invalid scene command.")
    with scope():
        who = member(campaign_id, user_id)
        scene = get_scene(payload.get("sceneId") or payload.get("mapId"), who)
        engine = geometry(scene, who)
        ids = [identifier(payload.get(key)) for key in ("observerId", "targetId")]
        scene_ids = list(engine.maps) if getattr(engine, "building", False) else [scene.pk]
        found = {row.pk: row for row in Token.objects.filter(scene_id__in=scene_ids, pk__in=ids).select_related("actor", "level", "scene")}
        source, target = found.get(ids[0]), found.get(ids[1])
        missing = MapError("Token not found.", "not_found")
        if source is None or target is None:
            raise missing
        if not getattr(engine, "building", False):
            for row in (source, target):
                row.scene = scene
        public_target = engine.public(target.scene_id) if getattr(engine, "building", False) else engine.public(target.level_id)
        if (source.scene_id != scene.pk or source.level_id != getattr(scene, "_level_id", None) or not services.control(source, who)
                or source.hidden and who.role != "gm" or not source.vision_enabled
                or not public_target or target.hidden and who.role != "gm"
                or not services.variant_visible(target, who)):
            raise missing
        if target.scene_id != scene.pk:
            if target.level_id is not None or not any(row.pk == target.pk for row in cross_tokens(scene, who)):
                raise missing
            answer = engine.evaluate(source, target, payload.get("channel", "vision"))
            return {"sceneId": str(scene.pk), "observerId": str(source.pk), "targetId": str(target.pk),
                    "channel": payload.get("channel", "vision"), "algorithm": "volume-samples-v1", **answer}
        known = services.control(target, who)
        if not known and not visibility.receives(target, who):
            raise missing
        answer = engine.evaluate(source, target, payload.get("channel", "vision"))
        return {"sceneId": str(scene.pk), "observerId": str(source.pk), "targetId": str(target.pk),
                "channel": payload.get("channel", "vision"), "algorithm": "volume-samples-v1", **answer}
