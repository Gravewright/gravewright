"""Puzzle dungeons: a graph grammar rewrites the room graph; a constraint solver places the keys.

The base is a traditional dungeon whose corridors never touch, so the room
graph is exactly what players walk. Grammar rules then rewrite it:

* Lock → locked door + pressure plate: a door on the main route is locked and a
  plate somewhere before it opens it once.
* Crossing loop → one-way shortcut: a loop that would bypass a lock is locked
  from the near side and opens from a plate on its far side.
* Other loops → secret door: optional routes are hidden until discovered.
* Traps are added afterwards as message + roll regions on corridors.

The solver assigns plates to rooms by backtracking with forward checking: every
plate must be reachable before its lock, plates use different rooms and never
the entrance or the goal; preferences pick dead ends just before each lock.
"""

from collections import deque

from ..mechanisms import inner_cell
from ..props import prop
from ..themes import theme
from .corridors import traditional

MAX_LOCKS = 3


def _tree(layout):
    adjacency = {index: [] for index in range(len(layout.rooms))}
    for number, connection in enumerate(layout.connections):
        if not connection["loop"]:
            adjacency[connection["a"]].append((connection["b"], number))
            adjacency[connection["b"]].append((connection["a"], number))
    return adjacency


def _route(adjacency, start, goal):
    """Connection indices along the tree from start to goal."""
    came, queue = {start: None}, deque([start])
    while queue:
        room = queue.popleft()
        for other, number in sorted(adjacency[room]):
            if other not in came:
                came[other] = (room, number)
                queue.append(other)
    path, room = [], goal
    while came[room]:
        room, number = came[room]
        path.append(number)
    return path[::-1], came


def _stages(adjacency, entrance, locks):
    """How many locks lie between the entrance and each room."""
    stage, queue = {entrance: 0}, deque([entrance])
    while queue:
        room = queue.popleft()
        for other, number in sorted(adjacency[room]):
            if other not in stage:
                stage[other] = stage[room] + (number in locks)
                queue.append(other)
    return stage


def solve(variables, domains, score):
    """Backtracking with forward checking under an all-different constraint."""
    order = [sorted(domain, key=lambda value, index=index: (-score(index, value), value))
             for index, domain in enumerate(domains)]
    assignment = []

    def search(index, used):
        if index == len(variables):
            return True
        for value in order[index]:
            if value in used:
                continue
            taken = used | {value}
            # Forward check: every later variable keeps at least one free value.
            if all(any(other not in taken for other in order[later]) for later in range(index + 1, len(variables))):
                assignment.append(value)
                if search(index + 1, taken):
                    return True
                assignment.pop()
        return False

    return list(assignment) if search(0, frozenset()) else None


def puzzle(recipe, streams):
    look = theme(recipe)
    layout = traditional({**recipe, "doors": True}, streams, separate=True)
    if len(layout.rooms) < 2 or not recipe["doors"] or not recipe["mechanisms"]:
        return layout
    rng = streams["graph"]
    rooms = layout.rooms
    door_of = {door["connection"]: index for index, door in enumerate(layout.doors)}
    entrance = next(index for index, room in enumerate(rooms) if room["role"] == "entrance")
    goal = next(index for index, room in enumerate(rooms) if room["role"] == "goal")
    adjacency = _tree(layout)
    main, _ = _route(adjacency, entrance, goal)
    on_main = {entrance, goal} | {room for number in main for room in (layout.connections[number]["a"],
                                                                        layout.connections[number]["b"])}
    most = look.get("locks", MAX_LOCKS)
    wanted = min(most, max(1, (len(rooms) - 1) // (4 if most <= MAX_LOCKS else 3)), len(main))
    plates = None
    while wanted and plates is None:
        # Rule: Lock — spread the locked doors along the main route, never on its first step.
        positions = sorted({min(len(main) - 1, max(1, round(step * len(main) / (wanted + 1))))
                            for step in range(1, wanted + 1)})
        locks = [main[position] for position in positions]
        stage = _stages(adjacency, entrance, set(locks))
        domains = [[room for room in range(len(rooms)) if room not in (entrance, goal) and stage[room] <= index]
                   for index in range(len(locks))]
        jitter = {room: rng.random() for room in range(len(rooms))}

        def score(index, room):
            return ((4 if stage[room] == index else 0) + (3 if len(adjacency[room]) == 1 else 0)
                    + (2 if room not in on_main else 0) + rooms[room]["depth"] * .1 + jitter[room] * .5)

        plates = solve(locks, domains, score)
        if plates is None:
            wanted -= 1
    if not wanted:
        locks, plates, stage = [], [], _stages(adjacency, entrance, set())
    for lock, plate in zip(locks, plates):
        door = door_of[lock]
        layout.doors[door]["locked"] = True
        rooms[plate]["role"] = "key"
        room = rooms[plate]
        cell = tuple(room["anchor"]) if "anchor" in room else (room["x"] + room["width"] // 2, room["y"] + room["height"] // 2)
        layout.mechanisms.append({"label": "plate", "door": door, "cell": cell, "room": plate + 1})
        # A visible plate when the GM chose its art; otherwise the region alone is the plate.
        layout.props = [item for item in layout.props if (int(item["x"]), int(item["y"])) != tuple(cell)]
        layout.prop_cells.add(tuple(cell))
        layout.props.append(prop("plate", cell[0] + .5, cell[1] + .5, .9, room=plate + 1))
        connection = layout.connections[lock]
        layout.walkthrough.append((plate + 1, connection["a"] + 1, connection["b"] + 1))
    loops = [number for number, connection in enumerate(layout.connections) if connection["loop"]]
    quiet = []
    for number in loops:
        connection = layout.connections[number]
        near, far = sorted((connection["a"], connection["b"]), key=lambda room: (stage[room], room))
        if stage[near] == stage[far]:
            quiet.append(number)
            continue
        # Rule: a loop that bypasses a lock becomes a one-way shortcut opened from its far side.
        door = door_of[number]
        layout.doors[door]["locked"] = True
        socket = next(item for item in connection["sockets"] if item["room"] == far + 1)
        layout.mechanisms.append({"label": "shortcut", "door": door, "cell": inner_cell(layout, socket), "room": far + 1})
    # Rule: half of the remaining loops (all of them in arcane vaults) hide behind secret doors.
    for number in rng.shuffle(quiet)[:round(len(quiet) * look.get("secrets", .5) + .01)]:
        layout.doors[door_of[number]]["secret"] = True
    layout.trap_scale = look.get("trapScale", 1)
    return layout
