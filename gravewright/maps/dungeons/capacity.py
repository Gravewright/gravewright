"""Cheap room limits backed by reserved slots, also used by placement fallbacks.

The density budget keeps space for terrain and decoration. Each specialized
limit additionally reserves the actual chamber/lot/plaza footprint, including
its margins; no random generator or preview rendering runs for this query.
"""

import math

from .recipe import LIMITS, TYPES, DungeonError, _integer, builder_limit
from .themes import variants


def maze_cell_size(columns, rows):
    """Keep five maze cells across even on the narrowest supported maps."""
    return min(max(2, math.ceil(math.sqrt(columns * rows / 1100))), (min(columns, rows) - 2) // 5)


def slots(columns, rows, *, size=3, gap=3, border=1):
    return max(0, (columns - 2 * border + gap) // (size + gap)) * max(0, (rows - 2 * border + gap) // (size + gap))


def grid(columns, rows, *, size=3, gap=3, border=1):
    """Nonoverlapping boxes in a snake, so consecutive boxes share a clear lane."""
    width = max(0, (columns - border * 2 + gap) // (size + gap))
    height = max(0, (rows - border * 2 + gap) // (size + gap))
    ox = (columns - (width * (size + gap) - gap)) // 2
    oy = (rows - (height * (size + gap) - gap)) // 2
    return [(ox + x * (size + gap), oy + y * (size + gap), size, size)
            for y in range(height) for x in (range(width) if y % 2 == 0 else range(width - 1, -1, -1))]


def maximum(kind, variant, columns, rows):
    """Supported quantity, never larger than the constructive fallback plan."""
    if kind == "world":
        return LIMITS["maxRooms"]  # Internal provinces, not a room control.
    density = max(1, columns * rows // 60)
    if kind == "cave":
        available = slots(columns, rows, size=5, gap=4, border=3)
    elif kind == "forest":
        available = slots(columns, rows, size=7, gap=1, border=1)
    elif kind == "hybrid":
        available = slots(columns, rows, size=7, gap=0, border=1)
    elif kind == "labyrinth":
        cell = maze_cell_size(columns, rows)
        width, height = (columns - 2) // cell, (rows - 2) // cell
        available = min(((width + 1) // 3) * ((height + 1) // 3), width * height // 18)
    elif kind == "ruins":
        module = max(4, round(math.sqrt(columns * rows / 150)))
        available = ((columns - 4) // module) * ((rows - 4) // module)
    elif kind == "city":
        dry_rows = rows - max(4, rows // 6) if variant == "port" else rows
        available = slots(columns, dry_rows, size=3, gap=2, border=1)
    elif kind in ("castle", "temple"):
        available = slots(columns, rows, size=4, gap=0, border=2)
    else:
        available = slots(columns, rows)
    return max(1, min(LIMITS["maxRooms"], density, available))


def describe(raw):
    """Validate the capacity request independently of a seed and saved recipe."""
    if not isinstance(raw, dict) or set(raw) - {"type", "variant", "columns", "rows", "rooms"}:
        raise DungeonError("Invalid dungeon settings.")
    kind = raw.get("type", "dungeon")
    if not isinstance(kind, str) or kind not in TYPES:
        raise DungeonError("Choose a procedural map type.")
    variant = raw.get("variant", variants(kind)[0])
    if not isinstance(variant, str) or variant not in variants(kind):
        raise DungeonError("Choose a variant of this map type.")
    columns = _integer(raw.get("columns"), LIMITS["minColumns"], builder_limit("maxColumns"),
                       "Choose a width between {low} and {high} cells.")
    rows = _integer(raw.get("rows"), LIMITS["minRows"], builder_limit("maxRows"),
                    "Choose a height between {low} and {high} cells.")
    count = _integer(raw.get("rooms", 1), 1, LIMITS["maxRooms"], "Choose between {low} and {high} rooms.")
    limit = maximum(kind, variant, columns, rows)
    count = min(count, limit)
    loops = min(LIMITS["maxLoops"], (count - 2) * (count - 3) // 2) if count >= 3 else 0
    if kind == "labyrinth":
        loops = LIMITS["maxLoops"]
    if kind in ("world", "castle", "temple", "ruins", "city"):
        loops = 0
    return {"rooms": None if kind == "world" else {"min": 1, "max": limit}, "loops": {"min": 0, "max": loops}}
