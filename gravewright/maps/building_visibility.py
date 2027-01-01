"""Bounded, recipient-specific sight in the common frame of ordinary floor maps."""
import math
from copy import deepcopy
from types import SimpleNamespace

from gravewright.campaigns.read_scope import reuse
from . import fog, levels, scene_floors, spatial_sight
from .models import SceneLevel, SceneObject
from .services import DEFAULTS, MapError

MAX_GEOMETRY = 2048


def family(scene):
    if getattr(scene, "_level_id", None) is not None:
        return [scene]
    def read():
        rows = list(scene_floors.siblings(scene))
        # Never bypass existing geometry while a family still uses legacy levels.
        # The explicit conversion preserves those objects before enabling shared sight.
        if len(rows) > 1 and SceneLevel.objects.filter(scene_id__in=[row.pk for row in rows]).exists():
            return [scene]
        return rows
    return reuse(("building-family", scene.pk), read)


class Geometry:
    """All XY geometry is transformed once into the currently viewed map's pixels."""
    building = True

    def __init__(self, scene, who):
        from .spatial_visibility import MAX_TESTS, units
        from gravewright.table.ownership import resource_allows
        self.scene, self.who = scene, who
        self.maps = {row.pk: levels.at(row, None) for row in family(scene)}
        root_id = scene_floors.building_id(scene)
        self.base = self.maps[root_id]
        self.factor, self.unit = units(scene)
        base_factor = self.base.settings.get("measureValue", DEFAULTS["measureValue"]) / self.base.settings.get("gridSize", DEFAULTS["gridSize"])
        viewed = scene_floors.placement(scene)
        self.transforms, self.access = {}, {}
        self.floors = []
        for row in self.maps.values():
            placement = scene_floors.placement(row)
            factor, unit = units(row)
            same_unit = unit == self.unit == self.base.settings.get("measureUnit", DEFAULTS["measureUnit"])
            self.transforms[row.pk] = (factor / self.factor,
                (placement["offsetX"] - viewed["offsetX"]) * base_factor / self.factor,
                (placement["offsetY"] - viewed["offsetY"]) * base_factor / self.factor)
            self.access[row.pk] = same_unit and (who.role == "gm" or row.visibility == "players"
                and resource_allows(who, "scenes", row, default="read"))
            self.floors.append(SimpleNamespace(pk=row.pk, bottom=placement["bottom"], top=placement["top"],
                                               version=row.version, visibility=row.visibility))
        self.floors.sort(key=lambda row: (row.bottom, row.pk != root_id, str(row.pk)))
        self.by_id = {row.pk: row for row in self.floors}
        self.order = [row.pk for row in self.floors]
        self.surfaces, self.walls, self.covers = [], [], {}
        stored = list(SceneObject.objects.filter(scene_id__in=self.maps, level__isnull=True,
                                                 kind__in=("surfaces", "walls"))[:MAX_GEOMETRY + 1])
        if len(stored) > MAX_GEOMETRY:
            raise MapError("Scene object limit reached.", "limit")
        self.stored = stored
        for row in stored:
            if not self.public(row.scene_id):
                continue
            data = deepcopy(row.data)
            if row.kind == "surfaces":
                data["polygon"] = [self.point(row.scene_id, *point) for point in data["polygon"]]
                data["openings"] = [[self.point(row.scene_id, *point) for point in hole] for hole in data["openings"]]
            else:
                for index in (1, 2):
                    data["x" + str(index)], data["y" + str(index)] = self.point(row.scene_id, data["x" + str(index)], data["y" + str(index)])
            projected = SimpleNamespace(pk=row.pk, scene_id=row.scene_id, level_id=row.scene_id, data=data, version=row.version)
            (self.surfaces if row.kind == "surfaces" else self.walls).append(projected)
        self.remaining = MAX_TESTS

    def public(self, scene_id):
        return self.access.get(scene_id, False)

    def point(self, scene_id, x, y):
        scale, dx, dy = self.transforms[scene_id]
        return x * scale + dx, y * scale + dy

    def local(self, scene_id, x, y):
        scale, dx, dy = self.transforms[scene_id]
        return (x - dx) / scale, (y - dy) / scale

    def cover(self, scene_id):
        if scene_id not in self.covers:
            self.covers[scene_id] = fog.over(self.maps[scene_id], self.who)
        return self.covers[scene_id]

    def uncovered(self, scene_id, x, y):
        cover = self.cover(scene_id)
        return cover is None or cover.point(*self.local(scene_id, x, y))

    def interval(self, scene_id):
        floor = self.by_id[scene_id]
        if floor.top is not None:
            return floor.bottom, floor.top
        upper = [row.bottom for row in self.floors if row.bottom > 0]
        return 0 if any(row.bottom < 0 for row in self.floors) else -math.inf, min(upper, default=math.inf)

    def spend(self):
        self.remaining -= 1
        if self.remaining < 0:
            raise MapError("Scene object limit reached.", "limit")

    def wall(self, row, channel="vision"):
        from .spatial_visibility import Geometry as LegacyGeometry
        return LegacyGeometry.wall(self, row, channel)

    def open_boundary(self, a, b, scene_id, channel):
        height = self.by_id[scene_id].bottom
        if abs(b[2] - a[2]) <= spatial_sight.EPSILON:
            return False
        along = (height - a[2]) / (b[2] - a[2])
        if not -spatial_sight.EPSILON <= along <= 1 + spatial_sight.EPSILON:
            return False
        point = spatial_sight.point_at(a, b, along)
        for row in self.surfaces:
            self.spend()
            value = row.data
            if (row.scene_id == scene_id and value["kind"] == "floor" and value["enabled"]
                    and value["bottom"] <= height <= value["top"] and spatial_sight.inside(point, value["polygon"])
                    and (value["channels"][channel] == "pass"
                         or any(spatial_sight.inside(point, hole, strict=True) for hole in value["openings"]))):
                return True
        return False

    def ray(self, a, b, source_level, target_level, channel="vision"):
        if not self.public(source_level) or not self.public(target_level):
            return False
        start, finish = self.order.index(source_level), self.order.index(target_level)
        boundaries = set(self.order[min(start, finish) + 1:max(start, finish) + 1])
        if abs(a[2] - b[2]) > spatial_sight.EPSILON:
            boundaries.update(row.pk for row in self.floors[1:]
                              if min(a[2], b[2]) - spatial_sight.EPSILON <= row.bottom <= max(a[2], b[2]) + spatial_sight.EPSILON)
        for boundary in boundaries:
            if not self.public(boundary) or not self.open_boundary(a, b, boundary, channel):
                return False
        for row in self.surfaces:
            self.spend()
            if spatial_sight.surface_blocks(a, b, row.data, channel):
                return False
        for row in self.walls:
            self.spend()
            wall = self.wall(row, channel)
            if wall is not None and spatial_sight.wall_blocks(a, b, wall, channel, self.interval(row.scene_id)):
                return False
        return True

    def origin(self, token):
        from .spatial_visibility import observer
        x, y, z = observer(token)
        return (*self.point(token.scene_id, x, y), z)

    def evaluate(self, source, target, channel="vision"):
        from .spatial_visibility import samples, square
        origin = self.origin(source)
        points = [(*self.point(target.scene_id, x, y), z) for x, y, z in samples(target)]
        visible = []
        maximum = source.vision_range * source.scene.settings.get("measureValue", DEFAULTS["measureValue"])
        for point in points:
            if not self.uncovered(source.scene_id, *origin[:2]) or not self.uncovered(target.scene_id, *point[:2]):
                continue
            distance = math.sqrt(((point[0] - origin[0]) * self.factor) ** 2
                                 + ((point[1] - origin[1]) * self.factor) ** 2 + (point[2] - origin[2]) ** 2)
            if channel in ("vision", "light") and maximum and distance > maximum:
                continue
            if self.ray(origin, point, source.scene_id, target.scene_id, channel):
                visible.append(point)
        x, y, size = square(target)
        middle = (*self.point(target.scene_id, x + size / 2, y + size / 2), target.elevation + target.body_height / 2)
        distance = math.sqrt(((middle[0] - origin[0]) * self.factor) ** 2
                             + ((middle[1] - origin[1]) * self.factor) ** 2 + (middle[2] - origin[2]) ** 2)
        return {"visible": bool(visible), "blocked": not visible, "distance": distance, "unit": self.unit,
                "samples": len(points), "visibleSamples": len(visible), "obstruction": 1 - len(visible) / len(points)}

    def ground(self, scene_id, point):
        """An authored hole contains no destination floor artwork to paint."""
        height = self.by_id[scene_id].bottom
        for row in self.surfaces:
            value = row.data
            if (row.scene_id == scene_id and value["enabled"] and value["kind"] == "floor"
                    and value["bottom"] <= height <= value["top"] and spatial_sight.inside(point, value["polygon"])
                    and (value["channels"]["vision"] == "pass"
                         or any(spatial_sight.inside(point, hole, strict=True) for hole in value["openings"]))):
                return False
        return True


def token_projection(engine, token, who):
    from gravewright.tokens.services import geometry, project
    from .spatial_visibility import square
    result = project(token, who)
    cell, ox, oy, _, _ = geometry(engine.scene)
    x, y, size = square(token)
    px, py = engine.point(token.scene_id, x, y)
    cells = size * engine.transforms[token.scene_id][0] / cell
    result.update(mapId=str(engine.scene.pk), originSceneId=str(token.scene_id),
                  gridX=(px - ox) / cell, gridY=(py - oy) / cell, cells=cells, heightCells=cells,
                  crossLevel=True, canControl=False)
    result.pop("loot", None)
    return result
