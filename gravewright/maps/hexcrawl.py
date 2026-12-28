"""What the GM writes on the cells of a scene: terrain, regions and places.

Regions and places exist on square and hexagonal grids; terrain only on hexagons. Only
the GM receives any of it, except the names shown on explored cells (exploration.py). Cells are (q, r): axial coordinates on hexagons, column and
row on squares. They travel and are stored as runs ``[r, first q,
last q]``, which keeps a painted world of tens of thousands of hexagons small. The
browser uses the same runs (static/gravewright_maps/hexcrawl/model.js).
"""

import math
import uuid

from django.db.models import F

from gravewright.journals import services as journals
from gravewright.journals.services import identifier

from . import exploration, hexgrid, layers
from .models import HexMap, HexPlace, HexRegion, HexTerrain, MapAsset, Scene
from .services import DEFAULTS, MapError, color, manage, title

MAX_HEXES = 50_000
MAX_TERRAINS = 64
MAX_REGIONS = 200
MAX_PLACES = 5_000
MAX_POINTS = 20
MAX_NOTES = 20_000
MAX_COST = 100
COORDINATE = 100_000


def decode(runs, limit=MAX_HEXES):
    """The hexagons of validated runs, as (q, r)."""
    if not isinstance(runs, list):
        raise MapError("Invalid cells.")
    cells = set()
    for run in runs:
        if (not isinstance(run, list) or len(run) != 3
                or any(type(value) is not int or abs(value) > COORDINATE for value in run) or run[1] > run[2]):
            raise MapError("Invalid cells.")
        r, first, last = run
        if len(cells) + last - first + 1 > limit:
            raise MapError(f"Use at most {limit} cells.")
        cells.update((q, r) for q in range(first, last + 1))
    return cells


def encode(cells):
    runs = []
    for r, q in sorted((r, q) for q, r in cells):
        if runs and runs[-1][0] == r and runs[-1][2] == q - 1:
            runs[-1][2] = q
        else:
            runs.append([r, q, q])
    return runs


def grid(scene):
    """The grid type and the map size in cells, both seen from the grid origin."""
    options = {**DEFAULTS, **scene.settings}
    cell = options["gridSize"] * options["imageScale"]
    left, top = (options[key] * options["imageScale"] / cell for key in ("gridOffsetX", "gridOffsetY"))
    return options["gridType"], (-left, -top, scene.width / cell - left, scene.height / cell - top)


def square(scene):
    return grid(scene)[0] not in hexgrid.HEX_TYPES


def inside(scene, cells):
    """Keep the cells that touch the map."""
    kind, (left, top, right, bottom) = grid(scene)
    if kind not in hexgrid.HEX_TYPES:
        return {(q, r) for q, r in cells if left - 1 < q < right and top - 1 < r < bottom}
    # Half the box around a hexagon, across and along its pointed axis.
    wide, tall = (hexgrid.RADIUS, .5) if kind == "hex-horizontal" else (.5, hexgrid.RADIUS)
    kept = set()
    for q, r in cells:
        x, y = hexgrid.center(kind, q, r)
        if left - wide < x < right + wide and top - tall < y < bottom + tall:
            kept.add((q, r))
    return kept


def text(value, limit, message):
    if not isinstance(value, str) or len(value) > limit:
        raise MapError(message)
    return value


def notes(value):
    return text(value, MAX_NOTES, f"Use at most {MAX_NOTES} characters in the notes.")


def shown(p):
    if type(p.get("shown", False)) is not bool:
        raise MapError("Invalid cells.")
    return p.get("shown", False)


def touch(campaign_id):
    """Terrain, a journal or a map used by several maps changed: every one of them is new."""
    HexMap.objects.filter(scene__campaign_id=campaign_id).update(version=F("version") + 1)


# Reading


def view(scene, who):
    manage(who)
    hexes = HexMap.objects.filter(scene=scene).first()
    squares = square(scene)
    places = list(HexPlace.objects.filter(scene=scene, square=squares).order_by("r", "q"))
    regions = list(HexRegion.objects.filter(scene=scene, square=squares))
    known = {str(pk) for pk in Scene.objects.filter(campaign_id=who.campaign_id).values_list("pk", flat=True)}
    labels = _journals(places, who)
    terrains = [_terrain(row) for row in HexTerrain.objects.filter(campaign_id=who.campaign_id)]
    painted = {row["id"] for row in terrains}
    return {
        "sceneId": str(scene.pk),
        "version": hexes.version if hexes else 0,
        "terrains": terrains,
        "terrain": {key: runs for key, runs in (hexes.terrain if hexes and not squares else {}).items() if key in painted},
        "regions": [_region(row) for row in regions],
        "places": [_place(row, known, labels) for row in places],
    }


def _terrain(row):
    return {"id": str(row.pk), "name": row.name, "color": row.color, "cost": row.cost,
            "imageId": str(row.image_id) if row.image_id else None, "version": row.version}


def _region(row):
    return {"id": str(row.pk), "name": row.name, "color": row.color, "notes": row.notes, "cells": row.cells,
            "layerId": str(row.layer_id) if row.layer_id else None, "shown": row.shown, "version": row.version}


def _place(row, known, labels):
    points = []
    for point in row.points:
        label = labels.get((point.get("journalId"), point.get("pageId") or ""))
        points.append({
            "id": point["id"], "name": point["name"],
            "sceneId": point.get("sceneId") if point.get("sceneId") in known else None,
            "journalId": point["journalId"] if label else None,
            "pageId": (point.get("pageId") or "") if label else "",
            "journalLabel": label or "",
            "shown": point.get("shown") is True,
        })
    return {"id": str(row.pk), "q": row.q, "r": row.r, "name": row.name, "notes": row.notes,
            "points": points, "shown": row.shown, "version": row.version}


def _journals(places, who):
    """Titles of the linked journals and pages that still exist."""
    labels, documents = {}, {}
    for point in (point for row in places for point in row.points if point.get("journalId")):
        key = point["journalId"]
        if key not in documents:
            try:
                documents[key] = journals.projection(journals.get(key, who), who)
            except journals.JournalError:
                documents[key] = None
        document, page_id = documents[key], point.get("pageId") or ""
        if document is None:
            continue
        page = next((page for page in document.get("sections", []) if page["id"] == page_id), None)
        if page or not page_id:
            labels[key, page_id] = page["title"] if page else document["title"]
    return labels


# Writing


def apply(scene, who, p):
    """Run one operation; every result names the version the map now has."""
    manage(who)
    operation = OPERATIONS.get(p.get("op")) or exploration.OPERATIONS.get(p.get("op"))
    if operation is None:
        raise MapError("Unknown hexagon command.")
    hexes = HexMap.objects.get_or_create(scene=scene, defaults={"version": 0})[0]
    result = operation(scene, who, hexes, p) or {}
    hexes.version += 1
    hexes.save()
    # Players may read names of explored cells, so every change can reach their board.
    known = {"exploration": True} if exploration.enabled(scene) or p["op"] == "exploration" else {}
    return {**result, **known, "version": hexes.version}


def paint(scene, who, hexes, p):
    """Give hexagons a terrain or, with none, clear them.

    One command may carry several terrains, so undoing a stroke is one command too.
    """
    if square(scene):
        raise MapError("This map does not use hexagons.")
    changes = p.get("changes")
    if not isinstance(changes, list) or not 1 <= len(changes) <= MAX_TERRAINS + 1:
        raise MapError("Invalid terrain.")
    known = {str(pk) for pk in HexTerrain.objects.filter(campaign_id=who.campaign_id).values_list("pk", flat=True)}
    painted = {key: decode(runs) for key, runs in hexes.terrain.items() if key in known}
    for change in changes:
        if not isinstance(change, dict):
            raise MapError("Invalid terrain.")
        cells, terrain = inside(scene, decode(change.get("cells"))), change.get("terrainId")
        if terrain is not None and terrain not in known:
            raise MapError("Terrain not found.", "not_found")
        for row in painted.values():
            row -= cells
        if terrain is not None:
            painted.setdefault(terrain, set()).update(cells)
    if sum(map(len, painted.values())) > MAX_HEXES:
        raise MapError(f"Paint at most {MAX_HEXES} hexagons on one map.")
    hexes.terrain = {key: encode(cells) for key, cells in painted.items() if cells}


def _current(row, p, message):
    if type(p.get("version")) is not int or p["version"] != row.version:
        raise MapError(message, "conflict")


def _get(model, message, **query):
    row = model.objects.filter(**query).first()
    if row is None:
        raise MapError(message, "not_found")
    return row


def terrain_save(scene, who, hexes, p):
    rows = HexTerrain.objects.filter(campaign_id=who.campaign_id)
    if p.get("terrainId"):
        row = _get(rows.model, "Terrain not found.", campaign_id=who.campaign_id, pk=identifier(p["terrainId"]))
        _current(row, p, "This terrain changed. Reopen it and try again.")
        row.version += 1
    else:
        if rows.count() >= MAX_TERRAINS:
            raise MapError(f"Use at most {MAX_TERRAINS} terrains.")
        row = HexTerrain(campaign_id=who.campaign_id)
    row.name, row.color = title(p.get("name"), 60), color(p.get("color"))
    cost = p.get("cost")
    if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost) or not 0 < cost <= MAX_COST):
        raise MapError("Invalid travel cost.")
    row.cost = cost
    row.image = None
    if p.get("imageId"):
        row.image = _get(MapAsset, "Image not found.", campaign_id=who.campaign_id, pk=identifier(p["imageId"]))
    row.save()
    touch(who.campaign_id)
    hexes.refresh_from_db()
    return {"terrain": _terrain(row)}


def terrain_delete(scene, who, hexes, p):
    row = _get(HexTerrain, "Terrain not found.", campaign_id=who.campaign_id, pk=identifier(p.get("terrainId")))
    _current(row, p, "This terrain changed. Reopen it and try again.")
    key = str(row.pk)
    for other in HexMap.objects.filter(scene__campaign_id=who.campaign_id, terrain__has_key=key):
        other.terrain.pop(key)
        other.save(update_fields=["terrain"])
    row.delete()
    touch(who.campaign_id)
    hexes.refresh_from_db()


def _region_row(scene, p):
    return _get(HexRegion, "Region not found.", scene=scene, square=square(scene), pk=identifier(p.get("regionId")))


def region_create(scene, who, hexes, p):
    if scene.hex_regions.count() >= MAX_REGIONS:
        raise MapError(f"Use at most {MAX_REGIONS} regions.")
    cells = inside(scene, decode(p.get("cells")))
    if not cells:
        raise MapError("Choose one or more cells.")
    row = HexRegion(scene=scene, name=title(p.get("name")), color=color(p.get("color")), cells=encode(cells),
                    square=square(scene))
    _take(scene, row, cells)
    row.save()
    return {"region": _region(row)}


def region_update(scene, who, hexes, p):
    row = _region_row(scene, p)
    _current(row, p, "This region changed. Reopen it and try again.")
    if "name" in p:
        row.name = title(p["name"])
    if "color" in p:
        row.color = color(p["color"])
    if "notes" in p:
        row.notes = notes(p["notes"])
    if "shown" in p:
        row.shown = shown(p)
    row.version += 1
    row.save()
    return {"region": _region(row)}


def region_cells(scene, who, hexes, p):
    """Add or remove cells. A cell belongs to one region, so adding takes it from another."""
    row = _region_row(scene, p)
    added, removed = (inside(scene, decode(p.get(key, []))) for key in ("add", "remove"))
    cells = (decode(row.cells) | added) - removed
    if not cells:
        raise MapError("A region needs one or more cells.")
    if len(cells) > MAX_HEXES:
        raise MapError(f"Use at most {MAX_HEXES} cells.")
    _take(scene, row, added)
    row.cells = encode(cells)
    row.save()
    return {"region": _region(row)}


def _take(scene, row, cells):
    for other in scene.hex_regions.filter(square=row.square).exclude(pk=row.pk):
        held = decode(other.cells)
        if held.isdisjoint(cells):
            continue
        held -= cells
        if not held:
            # Its notes and its map would vanish with the last cell.
            raise MapError(f"This would leave the region “{other.name}” without cells.")
        other.cells = encode(held)
        other.save(update_fields=["cells"])


def region_delete(scene, who, hexes, p):
    row = _region_row(scene, p)
    _current(row, p, "This region changed. Reopen it and try again.")
    row.delete()


def _hex(scene, p):
    cell = p.get("q"), p.get("r")
    if any(type(value) is not int or abs(value) > COORDINATE for value in cell) or not inside(scene, {cell}):
        raise MapError("Invalid cells.")
    return cell


def place_save(scene, who, hexes, p):
    """Save what is written on one cell; writing nothing removes it."""
    q, r = _hex(scene, p)
    squares = square(scene)
    row = HexPlace.objects.filter(scene=scene, square=squares, q=q, r=r).first()
    if p.get("version") != (row.version if row else 0):
        raise MapError("This cell changed. Reopen it and try again.", "conflict")
    if row is None:
        if scene.hex_places.count() >= MAX_PLACES:
            raise MapError(f"Use at most {MAX_PLACES} cells with notes.")
        row = HexPlace(scene=scene, square=squares, q=q, r=r, version=0)
    row.name = text(p.get("name", ""), 120, "Use a name with at most 120 characters.").strip()
    row.notes = notes(p.get("notes", ""))
    row.shown = shown(p)
    row.points = [_point(point, who) for point in _points(p.get("points", []))]
    if not (row.name or row.notes.strip() or row.points):
        if row.version:
            row.delete()
        return {"place": None}
    row.version += 1
    row.save()
    known = {point["sceneId"] for point in row.points if "sceneId" in point}
    return {"place": _place(row, known, _journals([row], who))}


def _points(points):
    if (not isinstance(points, list) or len(points) > MAX_POINTS
            or any(not isinstance(point, dict) for point in points)):
        raise MapError(f"Use at most {MAX_POINTS} points of interest.")
    ids = [point.get("id") for point in points if point.get("id")]
    if len(set(map(str, ids))) != len(ids):
        raise MapError("Invalid point of interest.")
    return points


def _point(point, who):
    clean = {"id": str(identifier(point["id"])) if point.get("id") else str(uuid.uuid4()),
             "name": title(point.get("name")), **({"shown": True} if shown(point) else {})}
    if point.get("sceneId"):
        clean["sceneId"] = str(_get(Scene, "Scene not found or access denied.",
                                    campaign_id=who.campaign_id, pk=identifier(point["sceneId"])).pk)
    if point.get("journalId"):
        from .journal_pins import target
        journal, page = target(point, who)
        clean["journalId"], clean["pageId"] = str(journal.pk), page["id"] if page else ""
    return clean


def link(scene, who, hexes, p):
    """Choose the map that a region or a point of interest opens.

    A map that does not belong to another one becomes a layer of this map. One that
    already does stays where it is: two regions may open the same map.
    """
    child = None
    if p.get("sceneId") is not None:
        child = _get(Scene, "Scene not found or access denied.",
                     campaign_id=who.campaign_id, pk=identifier(p["sceneId"]))
        if child.pk == scene.pk:
            raise MapError("A map cannot be a layer of itself.")
    if p.get("regionId"):
        row = _region_row(scene, p)
        row.layer = child
        row.version += 1
        row.save()
    else:
        q, r = _hex(scene, p)
        row = _get(HexPlace, "Point of interest not found.", scene=scene, square=square(scene), q=q, r=r)
        point = next((point for point in row.points if point["id"] == p.get("pointId")), None)
        if point is None:
            raise MapError("Point of interest not found.", "not_found")
        point.pop("sceneId", None)
        if child:
            point["sceneId"] = str(child.pk)
        row.version += 1
        row.save()
    if child and child.parent_id is None and not layers.refusal(child, scene):
        layers.place(child, scene)
        return {"layers": True}


OPERATIONS = {
    "paint": paint, "terrain-save": terrain_save, "terrain-delete": terrain_delete,
    "region-create": region_create, "region-update": region_update, "region-cells": region_cells,
    "region-delete": region_delete, "place-save": place_save, "link": link,
}


# Archives


def validate_record(record):
    """Refuse hexagon records of an archive that this module could not have written."""
    name, fields = record["model"].removeprefix("gravewright_maps."), record["fields"]
    if any(type(fields.get(key, False)) is not bool for key in ("square", "shown")):
        raise MapError("Invalid cells.")
    if name == "hexterrain":
        title(fields["name"], 60)
        color(fields["color"])
        cost = fields["cost"]
        if cost is not None and (type(cost) not in (int, float) or not 0 < cost <= MAX_COST):
            raise MapError("Invalid travel cost.")
    elif name == "hexmap":
        if not isinstance(fields["terrain"], dict) or len(fields["terrain"]) > MAX_TERRAINS:
            raise MapError("Invalid terrain.")
        room = MAX_HEXES
        for runs in fields["terrain"].values():
            room -= len(decode(runs, room))
    elif name == "exploration":
        exploration.validate(fields)
    elif name == "hexregion":
        title(fields["name"])
        color(fields["color"])
        notes(fields["notes"])
        decode(fields["cells"])
    elif name == "hexplace":
        text(fields["name"], 120, "Invalid cells.")
        notes(fields["notes"])
        if any(type(fields[key]) is not int or abs(fields[key]) > COORDINATE for key in ("q", "r")):
            raise MapError("Invalid cells.")
        for point in _points(fields["points"]):
            title(point["name"])
            shown(point)
            if any(not isinstance(point.get(key, ""), str) for key in ("id", "sceneId", "journalId", "pageId")) or not point.get("id"):
                raise MapError("Invalid point of interest.")
