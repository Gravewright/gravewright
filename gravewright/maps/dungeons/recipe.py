"""Recipe validation, normalization and limits for procedural dungeons."""

import json
import math
import re

from django.conf import settings

from ..hexgrid import GRID_TYPES
from ..services import MapError

# Version 5 adds shaped rooms, smoother terrain and an optional background color.
# Older recipes remain valid provenance; preserve their layout RNG streams.
GENERATOR = {"id": "gravewright.dungeon", "version": 5}
RANDOM_VERSION = 2
TYPES = ("dungeon", "cave", "hybrid", "castle", "temple", "catacombs", "labyrinth", "ruins", "forest", "city", "world",
         "puzzle")
# Doorways that never get doors, and maps whose mechanisms always include traps.
DOORLESS = ("cave", "labyrinth", "ruins", "forest", "world")
CLOSED_TYPES = frozenset(TYPES) - {"forest", "city", "world", "ruins"}
ENTRANCES = ("none", "auto", "north", "south", "east", "west")
NO_TRAPS = ("forest", "city", "world")
ALGORITHMS = ("prim", "kruskal")
LIGHTING = ("none", "dark", "sparse", "lit")
# Material slots and the builder asset role each one draws from. Floor slots tile a
# texture over an area the map would otherwise paint; decoration slots place objects.
SLOT_ROLES = {
    "floor": "floor", "wall": "wall", "door": "door",
    "ground": "floor", "cover": "floor", "path": "floor", "clearing": "floor", "thicket": "floor", "water": "floor",
    "courtyard": "floor", "street": "floor", "plaza": "floor", "roof": "floor", "rubble": "floor",
    "beach": "floor", "plains": "floor", "woods": "floor", "desert": "floor", "swamp": "floor", "hills": "floor",
    "mountains": "floor", "snow": "floor",
    # Objects. "props" belongs to version 2 recipes written before the specific objects below.
    "tree": "decoration", "bush": "decoration", "rock": "decoration", "slope": "decoration",
    "column": "decoration", "altar": "decoration", "statue": "decoration", "tomb": "decoration",
    "bones": "decoration", "props": "decoration", "fountain": "decoration", "plate": "decoration",
    "settlement": "decoration", "peak": "decoration",
    "barrel": "decoration", "crate": "decoration", "chest": "decoration", "table": "decoration",
    "brazier": "decoration", "web": "decoration", "log": "decoration", "stump": "decoration",
    "flower": "decoration", "mushroom": "decoration", "reed": "decoration", "crystal": "decoration",
    "stall": "decoration", "cart": "decoration", "bench": "decoration", "lamp": "decoration",
    "pew": "decoration", "candle": "decoration", "coffin": "decoration", "hay": "decoration",
    "town": "decoration", "ship": "decoration",
}
SLOTS = tuple(SLOT_ROLES)
# The slots each map type offers, in the order the editor lists them.
TYPE_SLOTS = {
    "dungeon": ("floor", "wall", "door", "water", "column", "barrel", "crate", "chest", "table", "brazier", "bones",
                "web"),
    "cave": ("floor", "wall", "water", "rock", "crystal", "mushroom", "bones", "web"),
    "hybrid": ("floor", "wall", "door", "water", "rock", "barrel", "crate", "cart", "mushroom", "bones", "web"),
    "castle": ("floor", "wall", "door", "ground", "courtyard", "water", "tree", "fountain", "barrel", "crate", "cart",
               "hay", "table", "brazier"),
    "temple": ("floor", "wall", "door", "cover", "column", "altar", "statue", "pew", "brazier", "candle"),
    "catacombs": ("floor", "wall", "door", "water", "tomb", "coffin", "bones", "candle", "web"),
    "labyrinth": ("floor", "wall", "statue", "fountain", "bench", "flower"),
    "ruins": ("ground", "floor", "wall", "rubble", "cover", "water", "column", "statue", "rock", "tree", "bush", "log", "flower"),
    "forest": ("ground", "hills", "path", "clearing", "thicket", "water", "tree", "bush", "rock", "slope", "log", "stump",
               "flower", "mushroom", "reed"),
    "city": ("ground", "street", "plaza", "roof", "wall", "door", "water", "tree", "fountain", "stall", "cart",
             "barrel", "crate", "bench", "lamp", "ship"),
    "world": ("ground", "wall", "beach", "plains", "woods", "desert", "swamp", "hills", "mountains", "snow", "water", "settlement",
              "town", "peak", "tree", "ship"),
    "puzzle": ("floor", "wall", "door", "plate", "column", "chest", "barrel", "crate", "brazier", "web"),
}
# Only the base surface is required; every other material is optional.
BASE_SLOTS = {kind: "ground" if kind in ("forest", "city", "world", "ruins") else "floor" for kind in TYPES}
OPTIONAL = frozenset(SLOTS)
FIELDS = ("seed", "type", "variant", "columns", "rows", "cellSize", "rooms", "loops", "doors", "lighting", "theme",
          "algorithm", "traps", "omit", "entrance", "waterPercent", "mechanisms", "entranceStyle", "waterBanks",
          "waterDepth", "dryRoutes", "waterCrossings", "backgroundColor", "collection", "gridType")
MAX_RECIPE_BYTES = 16_384
LIMITS = {
    "minRooms": 1, "maxRooms": 32, "maxLoops": 8,
    "minColumns": 12, "minRows": 12,
    "minCellSize": 16, "maxCellSize": 256, "maxSeed": 64,
}


class DungeonError(MapError):
    """A diagnostic whose template the editor translates with its parameters."""

    def __init__(self, template, **params):
        super().__init__(template.format(**params))
        self.template, self.params = template, params


def _integer(value, low, high, template):
    if type(value) is not int or not low <= value <= high:
        raise DungeonError(template, low=low, high=high)
    return value


def builder_limit(name):
    """A size limit shared with the Map Builder (Settings → Map Builder)."""
    from ..builder_services import LIMITS as BUILDER_LIMITS
    return BUILDER_LIMITS[name]


def clean_slot(value):
    """A material slot: the builder default, one project image or one family."""
    if value is None:
        return None
    if isinstance(value, dict) and set(value) == {"assetId"}:
        from gravewright.journals.services import JournalError, identifier
        try:
            return {"assetId": str(identifier(value["assetId"]))}
        except JournalError:
            raise MapError("Invalid dungeon material.") from None
    if isinstance(value, dict) and set(value) == {"family"}:
        family = value["family"]
        if isinstance(family, str) and family.strip() and len(family) <= 80 and "\x00" not in family:
            return {"family": family.strip()}
    raise MapError("Invalid dungeon material.")


def clean_recipe(raw, *, stored=False):
    """Return a normalized recipe, rejecting anything outside the bounds.

    A ``stored`` recipe is provenance of a document that already passed its own
    limits, so installation limits that change later do not invalidate it.
    """
    if not isinstance(raw, dict) or set(raw) - set(FIELDS):
        raise MapError("Invalid dungeon settings.")
    try:
        if len(json.dumps(raw, allow_nan=False)) > MAX_RECIPE_BYTES:
            raise MapError("The dungeon settings are too large.")
    except (TypeError, ValueError, RecursionError):
        raise MapError("Invalid dungeon settings.") from None
    seed = raw.get("seed")
    if not isinstance(seed, str) or not seed.strip() or len(seed) > LIMITS["maxSeed"] or "\x00" in seed:
        raise MapError("Use a seed with 1 to 64 characters.")
    kind = raw.get("type", "dungeon")
    if not isinstance(kind, str) or kind not in TYPES:
        raise MapError("Choose a procedural map type.")
    from .themes import variants
    # Version 1 recipes predate variants and use the type's first one.
    variant = raw.get("variant", variants(kind)[0])
    if not isinstance(variant, str) or variant not in variants(kind):
        raise MapError("Choose a variant of this map type.")
    grid = raw.get("gridType", "square")
    if not isinstance(grid, str) or grid not in GRID_TYPES or grid != "square" and kind != "world":
        raise MapError("Only world maps can use hexagons.")
    background = raw.get("backgroundColor")
    collection = raw.get("collection")
    if collection is not None:
        if not isinstance(collection, str) or not collection.strip() or len(collection) > 80 or "\x00" in collection:
            raise DungeonError("Choose a valid asset collection.")
        collection = collection.strip()
    if background is not None:
        if not isinstance(background, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", background):
            raise DungeonError("Choose a background color in #RRGGBB format.")
        background = background.lower()
    algorithm = raw.get("algorithm", "prim")
    if algorithm not in ALGORITHMS:
        raise MapError("Choose the Prim or Kruskal maze algorithm.")
    traps = raw.get("traps", False)
    if type(traps) is not bool:
        raise MapError("Invalid dungeon traps setting.")
    lighting = raw.get("lighting", "sparse")
    if lighting not in LIGHTING:
        raise MapError("Invalid dungeon lighting.")
    doors = raw.get("doors", True)
    if type(doors) is not bool:
        raise MapError("Invalid dungeon doors setting.")
    mechanisms = raw.get("mechanisms", True)
    if type(mechanisms) is not bool:
        raise MapError("Invalid dungeon mechanisms setting.")
    entrance = raw.get("entrance", "none")
    if entrance not in ENTRANCES or entrance != "none" and kind not in CLOSED_TYPES:
        raise MapError("Choose an entrance for an enclosed map.")
    entrance_style = raw.get("entranceStyle", "path")
    crossings = raw.get("waterCrossings", "none")
    if entrance_style not in ("path", "stairs", "bridge") or crossings not in ("none", "bridge", "ford"):
        raise MapError("Choose a valid entrance or crossing style.")
    terrain = {name: raw.get(name, default) for name, default in
               (("waterBanks", True), ("waterDepth", True), ("dryRoutes", False))}
    if any(type(value) is not bool for value in terrain.values()):
        raise MapError("Invalid water terrain setting.")
    if kind == "world" and (terrain["dryRoutes"] or crossings != "none"):
        raise MapError("Room routes and crossings are unavailable on world maps.")
    water = raw.get("waterPercent")
    if water is not None:
        _integer(water, 0, 100, "Choose water coverage between {low}% and {high}%.")
        if "water" not in TYPE_SLOTS[kind]:
            raise MapError("This map type has no water terrain.")
    theme = raw.get("theme", {})
    # Stored provenance keeps the slots of the generator version that wrote it.
    if not isinstance(theme, dict) or set(theme) - set(SLOTS if stored else TYPE_SLOTS[kind]):
        raise MapError("Invalid dungeon materials.")
    # Optional features the GM left out; leaving one out never moves anything else.
    omit = raw.get("omit", [])
    if (not isinstance(omit, list) or len(omit) > len(SLOTS) or not all(isinstance(slot, str) for slot in omit)
            or set(omit) - (set(SLOTS) if stored else set(TYPE_SLOTS[kind]) - {BASE_SLOTS[kind]})):
        raise MapError("Invalid dungeon materials.")
    recipe = {
        "seed": seed.strip(), "type": kind, "variant": variant, "omit": sorted(set(omit)),
        "backgroundColor": background,
        "collection": collection,
        "entrance": entrance, "entranceStyle": entrance_style, "waterCrossings": crossings, **terrain,
        "waterPercent": water, "mechanisms": mechanisms and "wall" not in omit,
        "columns": _integer(raw.get("columns"), LIMITS["minColumns"], builder_limit("maxColumns"),
                            "Choose a width between {low} and {high} cells."),
        "rows": _integer(raw.get("rows"), LIMITS["minRows"], builder_limit("maxRows"),
                         "Choose a height between {low} and {high} cells."),
        "cellSize": _integer(raw.get("cellSize"), LIMITS["minCellSize"], LIMITS["maxCellSize"],
                             "Choose a cell size between {low} and {high} pixels."),
        # World provinces are internal landmarks, not a user-facing room count.
        # Older recipes may retain their explicit province count for provenance.
        "rooms": _integer(raw.get("rooms", 7 if kind == "world" else None), LIMITS["minRooms"], LIMITS["maxRooms"],
                          "Choose between {low} and {high} rooms."),
        "loops": _integer(raw.get("loops", 0), 0, LIMITS["maxLoops"],
                          "Choose between {low} and {high} loops."),
        # Door materials and the door switch both control actual door creation.
        "doors": doors and kind not in DOORLESS and "door" not in omit,
        "lighting": lighting,
        "theme": {slot: clean_slot(theme.get(slot)) for slot in dict.fromkeys((*TYPE_SLOTS[kind], *theme))},
        "algorithm": algorithm,
        "traps": traps and kind not in NO_TRAPS,
        # Square maps keep the recipe they had before hexagonal ones.
        **({"gridType": grid} if grid != "square" else {}),
    }
    if stored:
        return recipe
    pixels = recipe["columns"] * recipe["rows"] * recipe["cellSize"] ** 2
    if pixels > builder_limit("maxPixels"):
        raise MapError("The map exceeds the builder image pixel limit. Use fewer cells or a smaller cell size.")
    # Reject impossible densities before any layout work begins.
    from .capacity import maximum
    if kind != "world" and recipe["rooms"] > maximum(kind, variant, recipe["columns"], recipe["rows"]):
        raise unfit(recipe)
    return recipe


def clean_terrain(raw):
    """The settings of a project's automatic terrain: those of a world map that say what is where."""
    if not isinstance(raw, dict) or set(raw) != {"seed", "variant", "waterPercent", "theme"}:
        raise MapError("Invalid terrain settings.")
    recipe = clean_recipe({**raw, "type": "world", "columns": 12, "rows": 12, "cellSize": 70}, stored=True)
    from ..terrain import KINDS
    if set(raw["theme"]) - set(KINDS):
        raise MapError("Invalid terrain settings.")
    return {**{key: recipe[key] for key in ("seed", "variant", "waterPercent")},
            "theme": {kind: recipe["theme"][kind] for kind in KINDS if recipe["theme"].get(kind)}}


def unfit(recipe):
    return DungeonError("{rooms} rooms do not fit in a {columns} × {rows} map. Use fewer rooms or a larger map.",
                        rooms=recipe["rooms"], columns=recipe["columns"], rows=recipe["rows"])


def room_side(recipe):
    """The typical room side for the map's area and room count."""
    area = recipe["columns"] * recipe["rows"] * .28 / recipe["rooms"]
    return max(3, min(12, int(math.sqrt(area))))
