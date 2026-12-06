"""Mechanism regions built from existing blueprint nodes.

Pressure plates open a door once, traps show a message and request a roll, and
one-way shortcuts open from their far side only. Graphs name their door by its
index in ``layout.doors``; geometry replaces it with the door's element ID.
"""

from collections import Counter

from ..blueprints import default_blueprint

TRAP_COOLDOWN = 30
MAX_TRAPS = 12


def _node(identifier, kind, position, **fields):
    return {"id": identifier, "type": kind, "x": position * 220, "y": 0, **fields}


def _run(origin, target, output="next"):
    return {"from": origin, "to": target, "output": output, "kind": "execution"}


def _data(origin, output, target, port):
    return {"from": origin, "to": target, "output": output, "input": port, "kind": "data"}


def _blueprint(nodes, edges):
    blueprint = default_blueprint("region")
    blueprint["graphs"] = {"presence:enter": {"nodes": nodes, "edges": edges}}
    return blueprint


def opener(door_index, message):
    """Entering the region opens the door once and tells the triggering player."""
    return _blueprint(
        [_node("enter", "event", 0, event="presence:enter"), _node("first", "once", 1),
         _node("door", "reference", 1, targetId=door_index), _node("open", "state", 2, targetState="open"),
         _node("notice", "showMessage", 3, text=message, audience={"scope": "trigger"})],
        [_run("enter", "first"), _run("first", "open", "true"), _data("door", "door", "open", "target"),
         _run("open", "notice")])


def trap(message, label):
    """A trap warns the triggering player and asks for a roll; the GM decides the outcome."""
    return _blueprint(
        [_node("enter", "event", 0, event="presence:enter"), _node("rearm", "cooldown", 1, seconds=TRAP_COOLDOWN),
         _node("warning", "showMessage", 2, text=message, audience={"scope": "trigger"}),
         _node("roll", "requestRoll", 3, expression="1d20", label=label[:48], visibility="public",
               audience={"scope": "trigger"})],
        [_run("enter", "rearm"), _run("rearm", "warning", "true"), _run("warning", "roll")])


def region(label, number, cell, blueprint, room=None):
    return {"label": label, "number": number, "x": cell[0], "y": cell[1], "width": 1, "height": 1,
            "blueprint": blueprint, "room": room}


def inner_cell(layout, socket):
    """The room cell just inside a door socket."""
    room = layout.rooms[socket["room"] - 1]
    position = socket["position"]
    return {"N": (position, room["y"]), "S": (position, room["y"] + room["height"] - 1),
            "W": (room["x"], position), "E": (room["x"] + room["width"] - 1, position)}[socket["side"]]


def add_traps(layout, labels, rng, count=None, avoid=()):
    """Traps on corridor cells away from doors, or inside rooms when there are no corridors."""
    count = min(MAX_TRAPS, count if count is not None else max(1, len(layout.rooms) // 3))
    near_door = set(avoid)
    for door in layout.doors:
        x1, y1, x2, y2 = door["edge"]
        for x in range(min(x1, x2) - 1, max(x1, x2) + 1):
            for y in range(min(y1, y2) - 1, max(y1, y2) + 1):
                near_door.add((x, y))
    anchors = {tuple(room["anchor"]) for room in layout.rooms if "anchor" in room}
    candidates = []
    for connection in layout.connections:
        path = connection["path"]
        if len(path) >= 5:
            candidates.append(path[len(path) // 2])
    if len(candidates) < count:
        for number, room in enumerate(layout.rooms, 1):
            if room["role"] == "entrance":
                continue
            cells = [(x, y) for y in range(room["y"] + 1, room["y"] + room["height"] - 1)
                     for x in range(room["x"] + 1, room["x"] + room["width"] - 1)
                     if layout.is_floor(x, y) and layout.room_of[layout.index(x, y)] == number]
            if cells:
                candidates.append(cells[rng.below(len(cells))])
    candidates = [cell for cell in dict.fromkeys(candidates) if cell not in near_door and cell not in anchors]
    rng.shuffle(candidates)
    for number, cell in enumerate(sorted(candidates[:count], key=lambda cell: (cell[1], cell[0])), 1):
        room = layout.room_of[layout.index(*cell)] or None
        layout.regions.append(region("trap", number, cell, trap(labels["trapMessage"], labels["trapRoll"]), room))


def realize(layout, labels, rng, traps):
    """Turn the layout's planned openers into regions, then scatter traps when asked."""
    numbers = Counter()
    for item in layout.mechanisms:
        numbers[item["label"]] += 1
        message = labels["plateMessage"] if item["label"] == "plate" else labels["shortcutMessage"]
        layout.regions.append(region(item["label"], numbers[item["label"]], item["cell"],
                                     opener(item["door"], message), item.get("room")))
    if traps:
        count = round(max(1, len(layout.rooms) // 3) * layout.trap_scale)
        add_traps(layout, labels, rng, count=count, avoid=[item["cell"] for item in layout.mechanisms])
