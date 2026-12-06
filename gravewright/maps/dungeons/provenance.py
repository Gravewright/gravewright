"""Validation of the optional ``procedural`` provenance field of a project document."""

import math
import re

from gravewright.journals.services import identifier

from ..services import MapError
from .recipe import GENERATOR, clean_recipe

ROLES = ("entrance", "goal", "hub", "ordinary", "key", "secret", "reward")
SOCKETS = ("floor", "corridor", "wall", "door", "decoration", "light", "region", "mechanism")
MAX_ROOMS = 32
MAX_ELEMENTS = 5000
DIGEST = re.compile(r"[0-9a-f]{64}")


def _number(value, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise MapError("Invalid procedural provenance.")
    return value


def clean_procedural(raw, ids, columns, rows):
    """Keep provenance bounded; elements the GM deleted are pruned, never rejected."""
    if not isinstance(raw, dict) or set(raw) != {"generator", "recipe", "rooms", "elements", "contentDigest"}:
        raise MapError("Invalid procedural provenance.")
    generator = raw["generator"]
    if (not isinstance(generator, dict) or set(generator) != {"id", "version"} or generator["id"] != GENERATOR["id"]
            or type(generator["version"]) is not int or not 1 <= generator["version"] <= 1000):
        raise MapError("Invalid procedural provenance.")
    rooms, room_ids = [], set()
    if not isinstance(raw["rooms"], list) or len(raw["rooms"]) > MAX_ROOMS:
        raise MapError("Invalid procedural provenance.")
    for room in raw["rooms"]:
        if not isinstance(room, dict) or set(room) != {"id", "name", "role", "x", "y", "width", "height"}:
            raise MapError("Invalid procedural provenance.")
        room_id = str(identifier(room["id"]))
        name = room["name"]
        if (room_id in room_ids or room["role"] not in ROLES or not isinstance(name, str)
                or not name.strip() or len(name) > 120 or "\x00" in name):
            raise MapError("Invalid procedural provenance.")
        room_ids.add(room_id)
        rooms.append({"id": room_id, "name": name, "role": room["role"],
                      "x": _number(room["x"], 0, columns), "y": _number(room["y"], 0, rows),
                      "width": _number(room["width"], 0, columns), "height": _number(room["height"], 0, rows)})
    elements = raw["elements"]
    if not isinstance(elements, dict) or len(elements) > MAX_ELEMENTS:
        raise MapError("Invalid procedural provenance.")
    kept = {}
    for key, value in elements.items():
        element = str(identifier(key))
        if (not isinstance(value, dict) or set(value) != {"room", "socket"} or value["socket"] not in SOCKETS
                or value["room"] is not None and str(identifier(value["room"])) not in room_ids):
            raise MapError("Invalid procedural provenance.")
        if element in ids:
            kept[element] = {"room": None if value["room"] is None else str(identifier(value["room"])),
                             "socket": value["socket"]}
    if not isinstance(raw["contentDigest"], str) or not DIGEST.fullmatch(raw["contentDigest"]):
        raise MapError("Invalid procedural provenance.")
    return {"generator": dict(generator), "recipe": clean_recipe(raw["recipe"], stored=True), "rooms": rooms,
            "elements": kept, "contentDigest": raw["contentDigest"]}
