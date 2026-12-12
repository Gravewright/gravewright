"""Cellular automaton + flood fill caves, drawn as the contour of a continuous field.

1. Chambers of different sizes (a few great caverns, many grottos) are placed
   apart; each one is a blob whose rim follows polar noise.
2. A minimum spanning tree over their Delaunay graph, plus the requested loops,
   says which chambers a tunnel joins. Tunnels follow an A* route over a noise
   field, so they meander; the route is rounded and stroked with a width that
   drifts along the way.
3. Fractal noise roughens every wall; a cellular automaton pass turns the noise
   into bays, alcoves and rock tongues. Great caverns keep a few rock pillars.
4. Flood fill keeps what the entrance reaches and fills tiny rock specks.
5. The walls are the zero contour of that field (marching squares), rounded
   again by Chaikin corner cutting, so they never follow the grid.

Variants change the palette and lights; volcanic caves have glowing lava pools,
ice caves frozen pools and crystals, fungal caves luminous mushrooms.
"""

import math

from ..fields import Field
from ..capacity import grid
from ..geometry import chaikin
from ..graphs import assign_roles, connect
from ..layout import LAYOUT_ATTEMPTS, PLACEMENT_TRIES, Layout, Search, components
from ..noise import Simplex
from ..organic import distance_to_rock, meander
from ..props import place, prop, scatter
from ..recipe import room_side, unfit
from ..themes import theme

CAVE = 1


def cave(recipe, streams):
    columns, rows, count = recipe["columns"], recipe["rows"], recipe["rooms"]
    look = theme(recipe)
    rng, wander = streams["rooms"], streams["corridors"]
    shape, rough = Simplex(streams["corridors"]), Simplex(streams["lighting"])
    side = room_side(recipe) * look.get("chamberScale", 1)
    for attempt in range(LAYOUT_ATTEMPTS if recipe.get("_reserved") else 0, LAYOUT_ATTEMPTS + 1):
        scale = .96 ** attempt
        chambers = (_reserved_chambers(columns, rows, count, rng) if attempt == LAYOUT_ATTEMPTS
                    else _chambers(columns, rows, count, side * scale, rng))
        if chambers is None:
            continue
        field = Field(columns, rows)
        for chamber in chambers:
            field.disc(chamber["fx"], chamber["fy"], chamber["radius"], shape, chamber["noise"], wobble=.32)
        tree, loops, missing = connect(chambers, recipe["loops"], streams["graph"])
        layout = Layout(columns, rows, "cave")
        search = Search()
        inside = lambda x, y: 1 < x < columns - 2 and 1 < y < rows - 2  # noqa: E731
        routes = []
        for loop_edge, (a, b) in [(False, edge) for edge in tree] + [(True, edge) for edge in loops]:
            path = meander(layout, search, chambers[a]["anchor"], chambers[b]["anchor"], shape, inside,
                           scale=4 + wander.random() * 3, strength=4, diagonal=True)
            if not path:
                break
            routes.append((loop_edge, a, b, path))
        else:
            for loop_edge, a, b, path in routes:
                points = chaikin([(x + .5, y + .5) for x, y in path], 2, False)
                phase = wander.random() * 50
                # Tunnels breathe between a squeeze and a wide gallery.
                widths = [.95 + .75 * (shape.noise(index / 9 + phase, phase) * .5 + .5) for index in range(len(points))]
                field.stroke(points, widths)
                layout.connections.append({"a": a, "b": b, "loop": loop_edge, "sockets": [], "path": path})
            field.add(lambda i, j: .18 * rough.fractal(i / 3.6, j / 3.6, 3) + .06 * rough.noise(i / 1.4 + 31, j / 1.4 - 17))
            _pillars(field, chambers, rng)
            field.seal()
            if not _settle(layout, field, chambers):
                continue
            layout.rooms = chambers
            for number, chamber in enumerate(chambers, 1):
                for x, y in _chamber_cells(layout, chamber):
                    layout.room_of[layout.index(x, y)] = number
            layout.field = field
            layout.smooth, layout.floor_mode, layout.zone_walls = True, "outline", False
            assign_roles(chambers, tree + loops, streams["graph"])
            for chamber in chambers:
                if chamber["role"] not in ("entrance", "goal"):
                    chamber["label"] = "cavern" if chamber["great"] else "grotto"
            _pools(layout, field, chambers, rng, shape, look)
            _rocks(layout, chambers, rng, look, recipe.get("detail", 1))
            if missing:
                layout.warnings.append({"template": "Only {count} of the requested loops fit.",
                                        "params": {"count": recipe["loops"] - missing}})
            return layout
    raise unfit(recipe)


def _reserved_chambers(columns, rows, count, rng):
    chambers = []
    boxes = rng.shuffle(grid(columns, rows, size=5, gap=4, border=3))
    for x, y, width, height in boxes[:count]:
        # Keep the capacity reservation while breaking rows of identical grottos.
        cx = x + width / 2 + (rng.random() - .5) * 1.4
        cy = y + height / 2 + (rng.random() - .5) * 1.4
        radius = 2.1 + rng.random() * .7
        chambers.append({"fx": cx, "fy": cy, "radius": radius, "noise": rng.random() * 50,
                         "cx": cx, "cy": cy, "anchor": (int(cx), int(cy)),
                         "x": x, "y": y, "width": width, "height": height, "great": False})
    return chambers if len(chambers) == count else None


def _chambers(columns, rows, count, side, rng):
    """A few great caverns and many grottos, placed apart."""
    great = max(1, round(count / 4))
    chambers = []
    for index in range(count):
        radius = max(2.1, side * (.62 if index < great else .4) * (.85 + rng.random() * .35))
        margin = radius * 1.3 + 2
        if columns - 2 * margin < 1 or rows - 2 * margin < 1:
            return None
        for _ in range(PLACEMENT_TRIES):
            cx = margin + rng.random() * (columns - 2 * margin)
            cy = margin + rng.random() * (rows - 2 * margin)
            if all(math.hypot(cx - other["fx"], cy - other["fy"]) >= (radius + other["radius"]) * 1.3 + 2.5
                   for other in chambers):
                anchor = (int(cx), int(cy))
                chambers.append({"fx": cx, "fy": cy, "radius": radius, "noise": rng.random() * 50,
                                 "cx": anchor[0] + .5, "cy": anchor[1] + .5, "anchor": anchor,
                                 "x": max(0, math.floor(cx - radius)), "y": max(0, math.floor(cy - radius)),
                                 "width": math.ceil(radius * 2), "height": math.ceil(radius * 2),
                                 "great": index < great})
                break
        else:
            return None
    return chambers


def _pillars(field, chambers, rng):
    """Rock columns left standing in great caverns, away from the chamber's center."""
    for chamber in chambers:
        if not chamber["great"] or chamber["radius"] < 3.6:
            continue
        for _ in range(1 + (chamber["radius"] > 5)):
            angle = rng.random() * math.tau
            distance = chamber["radius"] * (.45 + rng.random() * .15)
            px, py = chamber["fx"] + math.cos(angle) * distance, chamber["fy"] + math.sin(angle) * distance
            size = .9 + rng.random() * .6

            def bump(i, j, px=px, py=py, size=size):
                reach = 1 - math.hypot(i - px, j - py) / size
                return -2.2 * reach if reach > 0 else 0.0

            for i, j in field.corners(px, py, size + 1):
                field.values[j * field.width + i] += bump(i, j)


def _settle(layout, field, chambers):
    """Keep the region the entrance reaches; fill rock specks; mark the floor cells."""
    groups = field.regions()
    anchors = [chamber["anchor"] for chamber in chambers]
    main = next((group for group in groups if anchors[0] in group), None)
    if main is None:
        return False
    members = set(main)
    if any(anchor not in members for anchor in anchors):
        return False
    field.drop([cell for group in groups if group is not main for cell in group], main)
    for x, y in main:
        layout.carve(x, y, zone=CAVE)
    # Rock specks of one or two cells inside the floor become floor.
    for group in components(layout, lambda key: not layout.floor[key]):
        cells = [(key % layout.columns, key // layout.columns) for key in group]
        if len(group) <= 2 and all(0 < x < layout.columns - 1 and 0 < y < layout.rows - 1 for x, y in cells):
            for x, y in cells:
                for i, j in ((x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)):
                    key = j * field.width + i
                    field.values[key] = max(field.values[key], .2)
                layout.carve(x, y, zone=CAVE)
    return True


def _chamber_cells(layout, chamber):
    cx, cy, radius = chamber["fx"], chamber["fy"], chamber["radius"]
    reach = math.ceil(radius)
    return [(x, y) for y in range(math.floor(cy) - reach, math.floor(cy) + reach + 1)
            for x in range(math.floor(cx) - reach, math.floor(cx) + reach + 1)
            if layout.is_floor(x, y) and math.hypot(x + .5 - cx, y + .5 - cy) <= radius]


def _pools(layout, field, chambers, rng, noise, look):
    """Pools of the variant's liquid; lava glows. Pools never block movement.

    Each chamber tries a few spots and sizes until a pool fits on its floor, clear
    of the walls and of the chamber's center, so every cave gets its liquid.
    """
    pools = []
    candidates = [chamber for chamber in chambers if chamber["role"] != "entrance" and chamber["radius"] >= 2.2]
    rng.shuffle(candidates)
    wanted = max(1, round(len(chambers) * look.get("pools", .25)))
    for chamber in candidates:
        if len(pools) >= wanted:
            break
        anchor = chamber["anchor"]
        offset = rng.random() * 40
        start = rng.random() * math.tau
        for attempt in range(12):
            angle = start + attempt * 2.4
            distance = chamber["radius"] * (.45 if attempt % 2 else .3)
            cx, cy = chamber["fx"] + math.cos(angle) * distance, chamber["fy"] + math.sin(angle) * distance
            radius = max(.7, chamber["radius"] * (.3 - attempt * .015))
            outline = []
            for step in range(20):
                theta = math.tau * step / 20
                scale = 1 + .28 * noise.noise(offset + math.cos(theta), offset + math.sin(theta))
                outline.append((round(cx + math.cos(theta) * radius * scale, 4),
                                round(cy + math.sin(theta) * radius * scale, 4)))
            if (all(0 <= x < layout.columns and 0 <= y < layout.rows and layout.is_floor(int(x), int(y))
                    and field.center(int(x), int(y)) > .05 for x, y in outline)
                    and math.hypot(anchor[0] + .5 - cx, anchor[1] + .5 - cy) > radius * 1.3 + .5):
                pools.append(outline)
                if look["liquidGlow"]:
                    layout.glows.append({"x": round(cx, 3), "y": round(cy, 3), "radius": radius * 1.8,
                                         "color": look["liquidGlow"], "animation": "fire", "intensity": .7,
                                         "room": chambers.index(chamber) + 1, "slot": "water"})
                break
    if pools:
        layout.extra_floors.append({"polygons": pools, "paint": look["liquid"], "label": look["liquidLabel"],
                                    "order": "over", "slot": "water", "opacity": look["liquidOpacity"]})


def _rocks(layout, chambers, rng, look, detail=1):
    """Stalagmites, crystals and mushrooms near the walls, webs in the nooks and bones in a few chambers.

    Variants set how many crystals and mushrooms grow; ice crystals and fungal
    mushrooms glow once they have art.
    """
    anchors = {chamber["anchor"] for chamber in chambers}

    def near_wall(distance):
        def accept(px, py):
            x, y = int(px), int(py)
            return (layout.is_floor(x, y) and all(abs(x - ax) > 1 or abs(y - ay) > 1 for ax, ay in anchors)
                    and distance_to_rock(layout, x, y, distance) == distance)
        return accept

    def room_at(px, py):
        return layout.room_of[layout.index(int(px), int(py))] or None

    count = len(chambers)
    for px, py in scatter(layout, rng, 3.0, near_wall(2), round(max(4, count * 2) * detail)):
        size = .7 + rng.random() * .7
        place(layout, prop("rock", px, py, size, rotation=rng.random() * 360, room=room_at(px, py), block=size * .38))
    for slot, spacing, amount, glow in (("crystal", 2.2, look.get("crystals", 0), look.get("crystalGlow")),
                                        ("mushroom", 1.8, look.get("mushrooms", 0), look.get("mushroomGlow"))):
        for px, py in scatter(layout, rng, spacing, near_wall(1), round(count * amount * detail)):
            light = {"color": glow, "radius": 2.2, "animation": "pulse"} if glow and rng.chance(.5) else None
            place(layout, prop(slot, px, py, .6 + rng.random() * .6, rotation=rng.random() * 360, room=room_at(px, py),
                               glow=light))
    for px, py in scatter(layout, rng, 4.0, near_wall(1), round(count * .6 * detail)):
        place(layout, prop("web", px, py, 1.4, rotation=rng.random() * 360, room=room_at(px, py)))
    for chamber in chambers:
        if chamber["role"] == "entrance" or not rng.chance(.4):
            continue
        cells = [cell for cell in _chamber_cells(layout, chamber) if cell != chamber["anchor"]]
        if cells:
            x, y = cells[rng.below(len(cells))]
            place(layout, prop("bones", x + .5, y + .5, .9, rotation=rng.random() * 360,
                               room=layout.room_of[layout.index(x, y)] or None))
