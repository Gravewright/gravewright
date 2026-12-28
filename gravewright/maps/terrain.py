"""Which terrain each cell of a scene has, read from its Map Builder project.

The floor on top of the middle of a cell gives its terrain. Every image, and every plain
color, is one terrain of the campaign: the GM gives it a travel cost once, for all maps.
"""
import math

import numpy

from . import hexcrawl, hexgrid
from .models import HexMap, HexTerrain, MapAsset, MapBuilderProject
from .services import MapError

# A floor fainter than this only tints the one below it.
SOLID = .5
# What a terrain can be. They are the biomes of generated worlds, and what the system of a
# campaign gives its travel costs for.
KINDS = ("water", "beach", "plains", "woods", "desert", "swamp", "hills", "mountains", "snow")


def kind(value):
    if value not in ("", *KINDS):
        raise MapError("Choose a type of terrain.")
    return value


def palette():
    """The kind of every color that generated worlds are painted with."""
    from .dungeons.generators.outdoors import BIOMES, _lighter
    from .dungeons.themes import VARIANTS
    seas = {look["sea"] for look in VARIANTS["world"].values()}
    return {paint: kind for kind, paint in BIOMES.values()} | dict.fromkeys(
        seas | {_lighter(sea) for sea in seas} | {"#3a6ea5"}, "water")


def materials(doc):
    """The kind of the images that a project uses for the terrain of its worlds."""
    themes = [(doc.get("procedural") or {}).get("recipe", {}), doc.get("terrain") or {}]
    result = {}
    for slot, choice in [item for theme in themes for item in theme.get("theme", {}).items()]:
        if slot in KINDS and choice:
            assets = [choice["assetId"]] if "assetId" in choice else [
                asset["assetId"] for asset in doc.get("assets", []) if asset.get("family") == choice["family"]]
            result.update(dict.fromkeys(assets, slot))
    return result


def middles(scene, cells):
    """The middles of cells in map pixels, as an array."""
    from gravewright.tokens.services import geometry
    kind = hexcrawl.grid(scene)[0]
    cell, x, y, _, _ = geometry(scene)
    points = [(q + .5, r + .5) if kind == "square" else hexgrid.center(kind, q, r) for q, r in cells]
    return numpy.array(points, dtype=float).reshape(-1, 2) * cell + (x, y)


def _inside(ring, points):
    """Even-odd test of points against one closed ring."""
    ring = numpy.asarray(ring, dtype=float)
    result = numpy.zeros(len(points), dtype=bool)
    x, y = points.T
    for (ax, ay), (bx, by) in zip(ring, numpy.roll(ring, -1, axis=0), strict=True):
        if ay != by:
            result ^= ((ay > y) != (by > y)) & (x < ax + (y - ay) * (bx - ax) / (by - ay))
    return result


def _under(floor, points):
    """Which points, all of them in the floor's box, the floor covers."""
    local = (points - (floor["x"], floor["y"])) / (floor["width"], floor["height"])
    covered = numpy.ones(len(points), dtype=bool)
    if "shape" in floor:
        covered[:] = False
        for ring in floor["shape"]["contours"]:
            covered |= _inside(ring, local)
        for ring in floor["shape"].get("cuts", []):
            covered &= ~_inside(ring, local)
    if "brush" in floor:
        radius, touched = floor["brush"]["radius"], numpy.zeros(len(points), dtype=bool)
        if min(radius) > 0:
            for u, v, intensity in floor["brush"]["points"]:
                if intensity >= SOLID:
                    touched |= (((local - (u, v)) / radius) ** 2).sum(axis=1) < 1
        covered &= touched
    return covered


def tops(doc, points):
    """The index of the floor on top of each point, given in the document's cells; -1 for none."""
    top, near = numpy.full(len(points), -1), {}
    for index, (x, y) in enumerate(numpy.floor(points).astype(int).tolist()):
        near.setdefault((x, y), []).append(index)
    layers = [layer["id"] for layer in doc.get("layers") or [{"id": None}]]
    for layer in layers:
        own = numpy.full(len(points), -1)
        for number, floor in enumerate(doc["floors"]):
            if floor.get("layerId", layers[0]) != layer or floor.get("paint", {}).get("opacity", 1) < SOLID:
                continue
            left, top_edge, right, bottom = floor["x"], floor["y"], floor["x"] + floor["width"], floor["y"] + floor["height"]
            if floor["width"] * floor["height"] < 64:
                found = [index for x in range(math.floor(left), math.floor(right) + 1)
                         for y in range(math.floor(top_edge), math.floor(bottom) + 1) for index in near.get((x, y), ())]
                found = numpy.array(found, dtype=int)
            else:
                found = numpy.arange(len(points))
            x, y = points[found].T
            found = found[(x >= left) & (x < right) & (y >= top_edge) & (y < bottom)]
            if len(found):
                found = found[_under(floor, points[found])]
                own[found] = -1 if floor.get("brush", {}).get("operation") == "erase" else number
        top = numpy.where(own >= 0, own, top)
    return top


def refresh(scene, *, regrid=False):
    """Read the terrain again. Without a project what is known stays, unless the grid changed."""
    project = MapBuilderProject.objects.filter(scene=scene).first()
    doc = (project.generation or {}).get("sourceDocument") if project else None
    hexes = HexMap.objects.get_or_create(scene=scene, defaults={"version": 0})[0]
    if not doc:
        if regrid and hexes.terrain:
            hexes.terrain = {}
            hexes.save(update_fields=["terrain"])
        return
    from .exploration import everything
    cells, kinds = sorted(everything(scene)), {}
    found = tops(doc, middles(scene, cells) / doc["cellSize"]) if cells else []
    for cell, number in zip(cells, map(int, found), strict=True):
        if number >= 0:
            floor = doc["floors"][number]
            kinds.setdefault((floor["assetId"], None if floor["assetId"] else _color(floor)), []).append(cell)
    # The largest ones matter most if the campaign has no room for all of them.
    held, images, colors = {}, materials(doc), palette()
    for (asset, color), group in sorted(kinds.items(), key=lambda item: -len(item[1])):
        row = _terrain(scene.campaign_id, asset, color, images.get(asset) if asset else colors.get(color))
        if row:
            held[str(row.pk)] = hexcrawl.encode(group)
    hexes.terrain = held
    hexes.save(update_fields=["terrain"])


def _color(floor):
    return floor.get("paint", {}).get("color") or "#49473f"  # What the Map Builder paints without one.


def _terrain(campaign_id, asset_id, color, kind):
    rows = HexTerrain.objects.filter(campaign_id=campaign_id)
    row = (rows.filter(image_id=asset_id) if asset_id else rows.filter(image=None, color=color)).first()
    if row and kind and not row.kind:
        row.kind = kind
        row.save(update_fields=["kind"])
    if row or rows.count() >= hexcrawl.MAX_TERRAINS:
        return row
    asset = MapAsset.objects.filter(campaign_id=campaign_id, pk=asset_id).first() if asset_id else None
    if asset_id and asset is None:
        return None
    return HexTerrain.objects.create(campaign_id=campaign_id, image=asset, color=color or "#8a8f98",
                                     name=asset.name[:60] if asset else color, kind=kind or "")
