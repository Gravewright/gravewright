"""Optional terrain coverage and exterior openings shared by procedural generators."""

from collections import deque
import math

from .geometry import area
from . import access, hexes, shore
from .noise import Simplex
from .recipe import DungeonError
from .rng import element_id


def _contains(points, x, y):
    inside = False
    for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
    return inside


def water_cells(layout, *, overlays_only=False):
    """Rasterize the union of liquid surfaces, including polygon holes, at cell centers."""
    found = set()
    for extra in layout.extra_floors:
        if extra.get("slot") != "water" or overlays_only and extra.get("order") != "over":
            continue
        if "cells" in extra:
            found.update(extra["cells"])
        elif "box" in extra:
            x, y, width, height = extra["box"]
            found.update(yy * layout.columns + xx for yy in range(max(0, math.ceil(y - .5)), min(layout.rows, math.ceil(y + height - .5)))
                         for xx in range(max(0, math.ceil(x - .5)), min(layout.columns, math.ceil(x + width - .5))))
        else:
            # Scan only the polygon's bounding box; overlapping surfaces count once.
            polygons = extra.get("polygons", [])
            if not polygons:
                continue
            points = [point for polygon in polygons for point in polygon]
            for y in range(max(0, math.floor(min(p[1] for p in points))), min(layout.rows, math.ceil(max(p[1] for p in points)))):
                for x in range(max(0, math.floor(min(p[0] for p in points))), min(layout.columns, math.ceil(max(p[0] for p in points)))):
                    if sum((1 if area(polygon) > 0 else -1) for polygon in polygons if _contains(polygon, x + .5, y + .5)) > 0:
                        found.add(y * layout.columns + x)
    return found


def coverage(layout, recipe, look, rng):
    """Grow/shrink liquid from its original beds to a bounded fraction of the whole map.

    Water remains a visual terrain surface. Enclosed maps only flood their floor;
    cities keep buildings dry. The report exposes this capacity instead of
    silently claiming the requested percentage was reached.
    """
    total = layout.columns * layout.rows
    if "water" in recipe["omit"] or recipe.get("waterPercent") == 0:
        layout.extra_floors = [extra for extra in layout.extra_floors if extra.get("slot") != "water"]
        layout.glows = [item for item in layout.glows if item.get("slot") != "water"]
        return 0.0
    if layout.hexes:
        return hexes.surfaces(layout, recipe, look)
    if layout.kind == "world":
        wet = {key for key in range(total) if not layout.floor[key]}
        if recipe["waterPercent"] is None:
            wet.update(water_cells(layout, overlays_only=True))
        target = total * recipe["waterPercent"] / 100 if recipe["waterPercent"] is not None else len(wet)
        allowed = set(range(total))
        # A dry base under every biome lets a shared smooth coastline hide the
        # old cell boundary without exposing blue gaps between land polygons.
        layout.extra_floors = [extra for extra in layout.extra_floors if extra.get("slot") not in ("water", "ground")]
        layout.extra_floors.insert(0, {"box": (0, 0, layout.columns, layout.rows), "slot": "ground",
                                       "paint": "#698453", "order": "under"})
        ranked = sorted(allowed, key=lambda key: (layout.elevation[key], key))
        selected, polygons, size = shore.measured(layout, ranked, target, allowed)
        shore.surfaces(layout, recipe, look, selected, polygons, allowed)
        layout.water_cells = selected
        return round(100 * size / total, 2)
    if not look.get("liquid") or "water" not in recipe["theme"]:
        return None
    original = water_cells(layout)
    original -= layout.water_exclusions
    requested = recipe.get("waterPercent")
    if requested is None:
        requested = 100 * len(original) / total
    allowed = {key for key in range(total) if layout.floor[key]}
    if layout.kind in ("forest", "castle", "ruins"):
        allowed = set(range(total))
    elif layout.kind == "city":
        allowed = {key for key in range(total) if layout.zone_slot.get(layout.zone[key]) != "roof"}
    allowed -= layout.dry_cells | layout.water_exclusions
    target = min(len(allowed), round(total * requested / 100))
    if target < round(total * requested / 100):
        layout.warnings.append({"template": "Water is limited to {percent}% by the available terrain.",
                                "params": {"percent": round(100 * len(allowed) / total, 1)}})
    # Distance from the original beds keeps rivers and pools recognizable. A
    # smooth noise field breaks ties without depending on decoration RNG streams.
    noise = Simplex(rng)
    seeds = sorted(original & allowed)
    if not seeds and allowed:
        seeds = [min(allowed, key=lambda key: (noise.noise(key % layout.columns / 9, key // layout.columns / 9), key))]
    distance = {key: 0 for key in seeds}
    queue = deque(seeds)
    while queue:
        key = queue.popleft()
        x, y = key % layout.columns, key // layout.columns
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            other = ny * layout.columns + nx
            if layout.inside(nx, ny) and other not in distance:
                distance[other] = distance[key] + 1
                queue.append(other)
    ranked = sorted(allowed, key=lambda key: (
        distance.get(key, total) + noise.noise(key % layout.columns / 7, key // layout.columns / 7) * 2, key))
    selected, polygons, size = shore.measured(layout, ranked, target, allowed)
    layout.water_cells = selected
    layout.extra_floors = [extra for extra in layout.extra_floors if extra.get("slot") != "water"]
    shore.surfaces(layout, recipe, look, selected, polygons, allowed)
    layout.props = [item for item in layout.props
                    if item["slot"] == "reed" or (int(item["y"]) * layout.columns + int(item["x"]) in selected)
                    == (item["slot"] == "ship")]
    layout.glows = [item for item in layout.glows if item.get("slot") != "water" or
                    int(item["y"]) * layout.columns + int(item["x"]) in selected]
    return round(100 * size / total, 2)


def entrance(parts, layout, recipe, project_id, labels):
    """Cut a two-cell exterior opening without altering internal doors or locks.

    Candidate walls face the map exterior, not an enclosed hole. Prefer the
    designated entrance room; require its zone in puzzle maps to avoid bypassing
    a lock. Segment splitting preserves the wall's artwork and behavior.
    """
    side = recipe.get("entrance", "none")
    if side == "none" or "wall" in recipe["omit"]:
        return None
    def outside(x, y):
        return not layout.is_floor(x, y) or layout.zone[layout.index(x, y)] in layout.outer_zones

    exterior, queue = set(), deque()
    for y in range(layout.rows):
        for x in range(layout.columns):
            if (x in (0, layout.columns - 1) or y in (0, layout.rows - 1)) and outside(x, y):
                exterior.add((x, y)); queue.append((x, y))
    while queue:
        x, y = queue.popleft()
        for cell in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if layout.inside(*cell) and cell not in exterior and outside(*cell):
                exterior.add(cell); queue.append(cell)
    # Keep approaches clear of artwork as well as movement-blocking outlines.
    for item in parts["decorations"]:
        angle = math.radians(item.get("rotation", 0))
        half_x = (abs(math.cos(angle)) * item["width"] + abs(math.sin(angle)) * item["height"]) / 2
        half_y = (abs(math.sin(angle)) * item["width"] + abs(math.cos(angle)) * item["height"]) / 2
        cx, cy = item["x"] + item["width"] / 2, item["y"] + item["height"] / 2
        left, top = math.floor(cx - half_x), math.floor(cy - half_y)
        right, bottom = math.ceil(cx + half_x), math.ceil(cy + half_y)
        exterior.difference_update((x, y) for y in range(max(0, top), min(layout.rows, bottom))
                                   for x in range(max(0, left), min(layout.columns, right)))
    routes = {name: access.exterior_paths(layout, exterior, parts["walls"], name)
              for name in (("north", "south", "east", "west") if side == "auto" else (side,))}
    room_index, room = next(((i, room) for i, room in enumerate(layout.rooms, 1) if room["role"] == "entrance"),
                           (1, layout.rooms[0]))
    directions = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}
    candidates, exterior_walls = [], set()
    for wall in parts["walls"]:
        if wall.get("artwork") is False:
            continue
        ax, ay, bx, by = (wall[key] for key in ("x1", "y1", "x2", "y2"))
        length = math.hypot(bx - ax, by - ay)
        for step in range(max(1, math.ceil(length * 2))):
            t = (step + .5) / max(1, math.ceil(length * 2))
            x, y = ax + (bx - ax) * t, ay + (by - ay) * t
            for name, (dx, dy) in directions.items():
                if side != "auto" and side != name:
                    continue
                outer = (math.floor(x + dx * .8), math.floor(y + dy * .8))
                inner = (math.floor(x - dx * .8), math.floor(y - dy * .8))
                if not layout.is_floor(*inner) or inner in exterior or layout.inside(*outer) and outer not in exterior:
                    continue
                if outer not in routes[name]:
                    continue
                own_room = layout.room_of[layout.index(*inner)] == room_index
                if layout.kind == "puzzle" and not own_room:
                    continue
                exterior_walls.add(wall["id"])
                score = (not own_room, abs(x - room["cx"]) + abs(y - room["cy"]), y, x)
                candidates.append((score, x, y, name, inner, outer))
    if not candidates:
        raise DungeonError("No exterior entrance fits on this side. Choose Automatic or another seed.")
    _, x, y, side, inner, outer = min(candidates)
    radius = 1.05
    walls = []
    for wall in parts["walls"]:
        if wall["id"] not in exterior_walls:
            walls.append(wall); continue
        ax, ay, bx, by = (wall[key] for key in ("x1", "y1", "x2", "y2"))
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        t = ((x - ax) * dx + (y - ay) * dy) / length2
        distance2 = (ax + t * dx - x) ** 2 + (ay + t * dy - y) ** 2
        if distance2 >= radius * radius:
            walls.append(wall); continue
        reach = math.sqrt((radius * radius - distance2) / length2)
        low, high = max(0, t - reach), min(1, t + reach)
        if low >= high:
            walls.append(wall); continue
        source = parts["elements"].pop(wall["id"])
        for index, (start, end) in enumerate(((0, low), (high, 1))):
            if (end - start) * math.sqrt(length2) < .1:
                continue
            piece = {**wall, "id": element_id(project_id, f"entrance/{wall['id']}/{index}"),
                     "x1": round(ax + dx * start, 4), "y1": round(ay + dy * start, 4),
                     "x2": round(ax + dx * end, 4), "y2": round(ay + dy * end, 4)}
            walls.append(piece); parts["elements"][piece["id"]] = dict(source)
    parts["walls"] = walls
    points = [(inner[0] + .5, inner[1] + .5), (x, y)]
    cell = outer
    while cell is not None:
        points.append((cell[0] + .5, cell[1] + .5))
        cell = routes[side][cell]
    bx, by = points[-1]
    points.append({'north': (bx, 0), 'south': (bx, layout.rows),
                   'east': (layout.columns, by), 'west': (0, by)}[side])
    return {"side": side, "x": round(x, 3), "y": round(y, 3), "style": recipe["entranceStyle"], "path": points}
