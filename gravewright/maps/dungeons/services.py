"""GM-only, read-only preview of a procedural dungeon as a Map Builder document."""

import hashlib
import json
import math

from gravewright.journals.services import identifier

from .. import services
from gravewright.administration.configuration import runtime

from ..builder_services import LIMITS as BUILDER_LIMITS
from ..services import MapError
from . import access, geometry, mechanisms, options, props, verify
from .generators import caves, city, corridors, labyrinth, outdoors, puzzles, ruins, structures
from .recipe import GENERATOR, RANDOM_VERSION, SLOT_ROLES, DungeonError, clean_recipe
from .rng import stream
from .themes import theme

MAX_PREVIEW_BYTES = 131_072
WORLD_SEA = "#2b4c6f"
GENERATORS = {
    "dungeon": corridors.traditional, "cave": caves.cave, "hybrid": corridors.hybrid,
    "castle": structures.castle, "temple": structures.temple, "catacombs": corridors.catacombs,
    "labyrinth": labyrinth.labyrinth, "ruins": ruins.ruins, "forest": outdoors.forest, "city": city.city,
    "world": outdoors.world, "puzzle": puzzles.puzzle,
}
# Organic outlines as (Chaikin iterations, simplification), best-looking first. A
# failed proof or an outline over the object limit moves to the next entry.
SMOOTHING = ((3, .12), (3, .2), (2, .3), (1, .45), (0, .65), (0, 0))
# Share of optional detail tried in turn when a map would exceed the object limit.
DETAIL = (1.0, .6, .35, .15, 0.0)
DETAIL_AREA = 9_000
LABELS = {
    "room": "Room {n}", "entrance": "Entrance", "goal": "Goal", "cave": "Cave", "passages": "Passages",
    "maze": "Maze", "ruins": "Ruins",
    "layerFloors": "Floors", "layerWalls": "Walls and doors", "layerObjects": "Objects", "layerLights": "Lights",
    "layerMechanisms": "Mechanisms",
    # Rooms named after their purpose.
    "approach": "Approach", "gatehouse": "Gatehouse", "courtyard": "Courtyard", "tower": "Tower", "hall": "Hall",
    "building": "Building", "porch": "Porch", "narthex": "Narthex", "nave": "Nave", "sanctum": "Sanctum",
    "chapel": "Chapel", "vestry": "Vestry", "treasury": "Treasury", "clearing": "Clearing", "province": "Province",
    "plaza": "Plaza", "cavern": "Cavern", "grotto": "Grotto", "greatHall": "Great hall", "throne": "Throne room",
    "barracks": "Barracks", "stables": "Stables", "smithy": "Smithy", "kitchen": "Kitchen", "storehouse": "Storehouse",
    "tavern": "Tavern", "inn": "Inn", "guildhall": "Guildhall", "manor": "Manor", "warehouse": "Warehouse",
    "shrine": "Shrine", "marketHall": "Market hall", "bakery": "Bakery", "tannery": "Tannery", "library": "Library",
    # Painted areas.
    "forest": "Forest", "thicket": "Thicket", "streets": "Streets", "rubble": "Rubble", "land": "Land",
    "river": "River", "beach": "Beach", "plains": "Plains", "woods": "Woods", "desert": "Desert", "swamp": "Swamp",
    "hills": "Hills", "mountains": "Mountains", "snow": "Snow", "water": "Water", "lava": "Lava", "ice": "Ice",
    "sewage": "Sewage", "overgrowth": "Overgrowth", "sand": "Sand",
    "access": "Entrance approach", "bridge": "Bridge {n}", "ford": "Shallow crossing {n}",
    "bank": "Bank", "deepWater": "Deep water", "cover": "Ground cover", "moss": "Moss", "high": "High ground", "shallows": "Shallows", "dock": "Docks", "ground": "Ground", "path": "Trail",
    # Mechanisms; region names receive their number.
    "plate": "Pressure plate {n}", "shortcut": "Shortcut {n}", "trap": "Trap {n}",
    "plateMessage": "Somewhere, a heavy door grinds open.", "shortcutMessage": "A latch clicks open nearby.",
    "trapMessage": "Click! You triggered a trap.", "trapRoll": "Avoid the trap",
}
NUMBERED = ("room", "plate", "shortcut", "trap", "bridge", "ford")
CONTENT_KINDS = ("layers", "floors", "walls", "doors", "decorations", "lights", "regions")


def clean_labels(raw):
    """Localized element and layer names supplied by the editor."""
    if raw is None:
        return dict(LABELS)
    if not isinstance(raw, dict) or set(raw) - set(LABELS):
        raise MapError("Invalid dungeon labels.")
    result = dict(LABELS)
    for key, value in raw.items():
        if not isinstance(value, str) or not value.strip() or len(value) > 80 or "\x00" in value:
            raise MapError("Invalid dungeon labels.")
        result[key] = value.strip()
    for key in NUMBERED:
        if "{n}" not in result[key]:
            result[key] += " {n}"
    return result


def _collection(item):
    value = item.get("collection", "")
    return value.strip() if isinstance(value, str) else None


def materials(recipe, assets, dimensions):
    """Resolve each slot to its default, one image or a family's members.

    Returns ``material(slot, path)`` for floor, wall and door slots and
    ``decor(slot, path)`` for object slots, which also gives the image's aspect ratio.
    """
    from ..builder_services import clean_asset_default_size
    sizes = {item["assetId"]: clean_asset_default_size(item["defaultSize"])
             for item in assets if "defaultSize" in item and "assetId" in item}
    collection = recipe.get("collection")
    selected_assets = [item for item in assets if collection is None or _collection(item) == collection]
    if collection is not None and not selected_assets:
        raise DungeonError("Choose a collection from this project's library.")
    by_slot = {}
    for slot, choice in recipe["theme"].items():
        role = SLOT_ROLES[slot]
        if choice is None:
            by_slot[slot] = [None]
        elif "assetId" in choice:
            entry = next((item for item in selected_assets if item.get("assetId") == choice["assetId"]), None)
            if entry is None or entry.get("role") != role:
                if collection is not None and any(item.get("assetId") == choice["assetId"] for item in assets):
                    raise DungeonError("Choose each material from the selected collection.")
                raise DungeonError("Choose each material from this project's library.")
            by_slot[slot] = [choice["assetId"]]
        else:
            members = sorted(item["assetId"] for item in selected_assets
                             if item.get("family") == choice["family"] and item.get("role") == role)
            if not members:
                raise DungeonError("A chosen asset family has no images of that type in this project.")
            by_slot[slot] = members
        if role == "decoration" and any(asset is not None and asset not in dimensions for asset in by_slot[slot]):
            raise DungeonError("Choose each material from this project's library.")
    pick = stream(RANDOM_VERSION, recipe["seed"], "materials")
    cache = {}

    def material(slot, path):
        options = by_slot.get(slot, [None])
        if len(options) == 1:
            return options[0]
        if path not in cache:
            cache[path] = pick.choice(options)
        return cache[path]

    def decor(slot, path):
        asset = material(slot, path)
        if asset is None:
            return None
        width, height = dimensions[asset]
        aspect = max(.05, min(20, width / max(1, height)))
        return (asset, width / height, sizes[asset]) if asset in sizes else (asset, aspect)

    return material, decor


def digest(document):
    content = {kind: document.get(kind, []) for kind in CONTENT_KINDS}
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build(recipe, project_id, assets, labels, dimensions=None):
    """Run the deterministic pipeline; returns document parts and the report.

    ``dimensions`` maps object images to their pixel size, so placed objects keep
    their aspect ratio.
    """
    version = RANDOM_VERSION
    look = theme(recipe)
    material, decor = materials(recipe, assets, dimensions or {})
    # Large maps lose optional detail (trees, niches, rubble...) until they fit the object limit.
    # Very large maps start from less detail; the ladder below still trims further when needed.
    area = recipe["columns"] * recipe["rows"]
    smoothing_options = ((3, .04), *SMOOTHING) if recipe["type"] == "cave" else SMOOTHING
    for detail in [value for value in DETAIL if value <= max(DETAIL_AREA / area, DETAIL[-1])] or DETAIL[-1:]:
        streams = {name: stream(version, recipe["seed"], name) for name in ("rooms", "graph", "corridors", "lighting")}
        layout = GENERATORS[recipe["type"]]({**recipe, "detail": detail}, streams)
        layout.light = {"color": look["light"], "animation": look["animation"]}
        if layout.floor_paint is None and look["floor"]:
            layout.floor_paint = look["floor"]
        if recipe["dryRoutes"] and "water" not in recipe["omit"]:
            probe = geometry.emit(layout, recipe, project_id, labels, smoothing_options[0], material,
                                  stream(version, recipe["seed"], "lighting"))
            access.reserve(layout, access.room_routes(layout, probe["walls"]))
        water_percent = options.coverage(layout, recipe, look, stream(version, recipe["seed"], "water"))
        if recipe.get("backgroundColor"):
            # Full-map sea/ground layers can otherwise hide the chosen background.
            # A deliberately selected material keeps its own artwork.
            for extra in layout.extra_floors:
                if (extra.get("box") == (0, 0, recipe["columns"], recipe["rows"])
                        and extra.get("order", "under") == "under"
                        and recipe["theme"].get(extra.get("slot")) is None):
                    extra["paint"] = recipe["backgroundColor"]
        mechanisms.realize(layout, labels, stream(version, recipe["seed"], "mechanisms"), recipe["traps"])
        props.omit(layout, recipe["omit"])
        props.settle(layout)
        verified = None
        for smoothing in smoothing_options if layout.smooth else ((0, 0),):
            parts = geometry.emit(layout, recipe, project_id, labels, smoothing, material,
                                  stream(version, recipe["seed"], "lighting"), decor)
            entry = options.entrance(parts, layout, recipe, project_id, labels)
            access.approach(parts, layout, recipe, entry, project_id, labels, material)
            crossing_count = access.crossings(parts, layout, recipe, project_id, labels, material)
            if layout.verify and verify.unreachable_rooms(layout, parts["walls"]):
                continue
            if layout.dry_cells:
                try:
                    access.room_routes(layout, parts["walls"], allowed=layout.dry_cells)
                except DungeonError:
                    continue
            verified = parts
            if _fits(parts, recipe):
                break
        if verified is None:
            # A sampled organic outline can pinch off a route even though its
            # cells were connected. Retry the reserved placement once; never
            # offer a seed-dependent room count or silently drop a chamber.
            if not recipe.get("_reserved"):
                return build({**recipe, "_reserved": True}, project_id, assets, labels, dimensions)
            raise DungeonError("The generated layout could not be verified. Try another seed.")
        parts = verified
        if _fits(parts, recipe):
            break
    if getattr(layout, "emitted_water_area", None) is not None:
        water_percent = round(100 * layout.emitted_water_area / area, 2)
        for warning in layout.warnings:
            if warning["template"] == "Water is limited to {percent}% by the available terrain.":
                warning["params"]["percent"] = water_percent
    walkthrough = []
    if layout.mechanisms:
        if verify.puzzle_solution(layout, parts["walls"], parts["doors"]) is None:
            raise DungeonError("The generated layout could not be verified. Try another seed.")
        rooms = layout.rooms
        walkthrough = [{"plate": rooms[plate - 1]["name"], "opens": [rooms[a - 1]["name"], rooms[b - 1]["name"]]}
                       for plate, a, b in layout.walkthrough]
    count = _count(parts)
    if count > max_objects():
        raise DungeonError("The dungeon needs {count} objects; the limit is {limit}. Use a smaller map or fewer rooms.",
                           count=count, limit=max_objects())
    if not _paintable(parts, recipe):
        raise DungeonError("The generated map is too detailed. Use a smaller map or another seed.")
    report = {
        "type": recipe["type"], "variant": recipe["variant"], "seed": recipe["seed"], "columns": recipe["columns"],
        "rows": recipe["rows"], "waterPercent": water_percent, "entrance": entry, "crossings": crossing_count,
        "dryRouteCells": len(layout.dry_cells),
        "rooms": len(layout.rooms), "connections": len(layout.connections),
        "loops": sum(1 for item in layout.connections if item["loop"]),
        "doors": len(parts["doors"]), "lights": len(parts["lights"]), "objects": count,
        "decorations": len(parts["decorations"]),
        "locks": sum(1 for door in parts["doors"] if door["state"] == "locked"),
        "secrets": sum(1 for door in parts["doors"] if door.get("presentation") == "secret"),
        "traps": sum(1 for region in layout.regions if region["label"] == "trap"),
        "warnings": layout.warnings, "walkthrough": walkthrough,
        "roomList": [{"name": room["name"], "role": room["role"]} for room in parts["rooms"]],
    }
    return parts, report


def max_objects():
    """Objects one procedural map may hold (Settings → Map Builder)."""
    return runtime.PROCEDURAL_MAX_OBJECTS


def paint_budget():
    """The builder's bound on painted pixels, with room left for the GM's own edits."""
    return .8 * BUILDER_LIMITS["maxPaintPixels"]


def _fits(parts, recipe):
    """Whether the document stays within the object limit and the builder's paint budget."""
    return _count(parts) <= max_objects() and _paintable(parts, recipe)


def _paintable(parts, recipe):
    """Whether the builder accepts the painted area and the number of outline points."""
    points = sum(len(ring) for row in parts["floors"] for kind in ("contours", "cuts") for ring in row.get("shape", {}).get(kind, []))
    return paint_cost(parts, recipe["cellSize"]) <= paint_budget() and points <= BUILDER_LIMITS["maxFloorDocumentPoints"]


def paint_cost(parts, cell):
    """The painted pixels the builder counts: floor and wall boxes plus the box of every floor ring."""
    total = 0.0
    for row in parts["floors"]:
        total += row["width"] * row["height"] * cell * cell
        for ring in row.get("shape", {}).get("contours", []) + row.get("shape", {}).get("cuts", []):
            xs = [(row["x"] + x * row["width"]) * cell for x, _ in ring]
            ys = [(row["y"] + y * row["height"]) * cell for _, y in ring]
            total += max(1, math.ceil(max(xs)) - math.floor(min(xs))) * max(1, math.ceil(max(ys)) - math.floor(min(ys)))
    for row in parts["walls"]:
        if row.get("artwork") is not False:
            total += ((abs(row["x2"] - row["x1"]) + row["thickness"]) * (abs(row["y2"] - row["y1"]) + row["thickness"])
                      * cell * cell)
    return total


def _count(parts):
    return sum(len(parts[kind]) for kind in ("floors", "walls", "doors", "decorations", "lights", "regions"))


def decoration_sizes(campaign_id, recipe, assets):
    """Pixel sizes of this campaign's images that the recipe's object slots may use."""
    from ..models import MapAsset
    wanted = set()
    for slot, choice in recipe["theme"].items():
        if SLOT_ROLES[slot] != "decoration" or choice is None:
            continue
        wanted.update(item.get("assetId") for item in assets
                      if (recipe.get("collection") is None or _collection(item) == recipe["collection"])
                      and item.get("role") == "decoration" and (item.get("assetId") == choice.get("assetId")
                                                               or choice.get("family") and item.get("family") == choice["family"]))
    wanted = {value for value in wanted if isinstance(value, str)}
    if not wanted:
        return {}
    try:
        ids = [str(identifier(value)) for value in wanted]
    except Exception:
        raise MapError("Invalid map assets.") from None
    return {str(pk): (width, height) for pk, width, height in MapAsset.objects.filter(
        campaign_id=campaign_id, generated_for__isnull=True, pk__in=ids).values_list("pk", "width", "height")
        if width and height}


def preview(campaign_id, user_id, payload):
    """Return ``{document, report}`` for a recipe; nothing is written."""
    from ..builder_services import authority, clean_document, fields
    fields(payload, ("projectId", "recipe", "name", "background", "assets", "labels"), "dungeon preview")
    who = authority(campaign_id, user_id)
    project_id = str(identifier(payload.get("projectId")))
    recipe = clean_recipe(payload.get("recipe"))
    assets = payload.get("assets", [])
    if not isinstance(assets, list):
        raise MapError("Invalid map assets.")
    labels = clean_labels(payload.get("labels"))
    assets = [item for item in assets if isinstance(item, dict)]
    parts, report = build(recipe, project_id, assets, labels, decoration_sizes(who.campaign_id, recipe, assets))
    background = services.color(payload.get("background", "#253038")).lower()
    look = theme(recipe)
    document = {
        "schemaVersion": 3, "name": services.title(payload.get("name")),
        "columns": recipe["columns"], "rows": recipe["rows"], "cellSize": recipe["cellSize"],
        # The sea of a world map, the rock around a variant's caves and open ground are its background.
        "background": (recipe.get("backgroundColor") or look.get("sea") or look["background"]
                       or look.get("ground") or background),
        "assets": assets, "layers": parts["layers"], "floors": parts["floors"], "walls": parts["walls"],
        "doors": parts["doors"], "decorations": parts["decorations"], "lights": parts["lights"], "particles": [],
        "shaders": [],
        "regions": parts["regions"], "editingMode": "tiles",
        **({"gridType": recipe["gridType"]} if "gridType" in recipe else {}),
    }
    document = clean_document(document, who)
    document["procedural"] = {"generator": dict(GENERATOR), "recipe": recipe, "rooms": parts["rooms"],
                              "elements": parts["elements"], "contentDigest": digest(document)}
    return {"document": clean_document(document, who), "report": report}


def terrain(campaign_id, user_id, payload):
    """The terrain a world map would have on each cell, for the editor to paint a part of it."""
    from ..builder_services import authority, fields
    from ..hexcrawl import encode
    fields(payload, ("recipe",), "dungeon preview")
    authority(campaign_id, user_id)
    raw = payload.get("recipe")
    recipe = clean_recipe({**raw, "type": "world"} if isinstance(raw, dict) else raw)
    streams = {name: stream(RANDOM_VERSION, recipe["seed"], name) for name in ("rooms", "graph", "corridors")}
    from .themes import theme
    colors = {"water": theme(recipe)["sea"], **{kind: paint for kind, paint in outdoors.BIOMES.values()}}
    return {"terrain": {kind: encode(cells) for kind, cells in sorted(outdoors.terrain(recipe, streams).items())},
            "colors": colors}
