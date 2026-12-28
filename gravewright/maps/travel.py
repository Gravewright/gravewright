"""The party's journey over a map: routes, their cost and time, and the log.

One token stands for the party on each map that uses travel (the scene setting
``travel``). A player draws a route and the GM decides: the token then walks it, for one
travel turn or to its end, and the campaign's clock and log record it. The clock is the
same on every map, so a day in the forest is a day on the continent. What the party meets
on the way (encounters.py) reaches the GM alone.

Crossing a cell costs what its region says, or its terrain (terrain.py), or one. A route
costs the sum of the cells it enters; divided by the pace of the map, that is its length in
travel turns. Costs are plain numbers: what they mean belongs to the game's rules. A system
package may declare its own for each kind of terrain (rules), and its interface acts through
the same commands and writes what its rules did in the log (note).

Players receive costs of cells they know only: what a sighted cell shows is its terrain, and
an explored one tells all. A route through unknown cells is accepted without a word about
them, and only the GM sees what is in the way.
"""
import math
import uuid
from itertools import pairwise

from django.db.models import F

from gravewright.journals.services import identifier

from . import encounters, exploration, fog, hexcrawl, hexgrid, terrain
from .models import HexMap, HexRegion, HexTerrain, Travel, TravelClock, TravelEntry
from .services import MapError, manage

MAX_ROUTE = 500
MAX_ENTRIES = 500
LOG = 50
MAX_TURNS = 24
MAX_DAY = 1_000_000
MAX_NOTES = 8
SLACK = 1e-6


def enabled(scene):
    return scene.settings.get("travel") is True


def rules(campaign_id):
    """What the campaign's system declares about travel: ``pace``, ``turns`` and ``costs`` by kind."""
    from gravewright.campaigns.catalog import get_ruleset
    from gravewright.campaigns.models import Campaign
    system = Campaign.objects.filter(pk=campaign_id).values_list("system", flat=True).first()
    return (get_ruleset(system, campaign_id=campaign_id) or {}).get("travel", {})


def _record(scene):
    row = Travel.objects.filter(scene=scene).first() or Travel(scene=scene)
    row.scene = scene
    return row


def _clock(campaign_id):
    return TravelClock.objects.filter(campaign_id=campaign_id).first() or TravelClock(campaign_id=campaign_id)


def party(scene):
    """The ID of the token that stands for the party, if the scene uses travel."""
    return Travel.objects.filter(scene=scene).values_list("token", flat=True).first() if enabled(scene) else None


def _token(scene, row):
    return scene.tokens.select_related("actor", "scene").filter(pk=row.token).first() if row.token else None


# --- cells

def _size(token):
    from gravewright.tokens.services import presentation
    return presentation(token)["token"]["size"]


def _cell(scene, token):
    """The cell under the middle of a token."""
    kind, half = hexcrawl.grid(scene)[0], _size(token) / 2
    x, y = token.grid_x + half, token.grid_y + half
    return (math.floor(x), math.floor(y)) if kind == "square" else hexgrid.at(kind, x, y)


def _stand(scene, size, cell):
    """The top left corner of a token in the middle of a cell, kept inside the map."""
    from gravewright.tokens.services import room
    kind = hexcrawl.grid(scene)[0]
    x, y = (cell[0] + .5, cell[1] + .5) if kind == "square" else hexgrid.center(kind, *cell)
    width, height = room(scene)
    left, top = (min(max(0, limit - size), max(0, round(value - size / 2, 6))) for value, limit in ((x, width), (y, height)))
    middle = left + size / 2, top + size / 2
    if ((math.floor(middle[0]), math.floor(middle[1])) if kind == "square" else hexgrid.at(kind, *middle)) != cell:
        raise MapError("The party does not fit in this cell.")
    return left, top


def costs(scene):
    """What entering each cell takes, by terrain and with the regions; other cells take one."""
    hexes = HexMap.objects.filter(scene=scene).first()
    held = hexes.terrain if hexes else {}
    usual = rules(scene.campaign_id).get("costs", {}) if held else {}
    worth = {pk: usual.get(kind, 1) if cost is None else cost for pk, kind, cost in
             HexTerrain.objects.filter(campaign_id=scene.campaign_id).values_list("pk", "kind", "cost")}
    ground = {}
    for key, runs in held.items():
        value = worth.get(uuid.UUID(key), 1)
        if value != 1:
            ground.update(dict.fromkeys(hexcrawl.decode(runs, exploration.MAX_CELLS), value))
    whole = dict(ground)
    for region in HexRegion.objects.filter(scene=scene, square=hexcrawl.square(scene), cost__isnull=False):
        whole.update(dict.fromkeys(hexcrawl.decode(region.cells), region.cost))
    return ground, whole


def known(scene):
    """The cells players know, as (explored, sighted); ``None`` when nothing is covered."""
    if not fog.active(scene):
        return None
    if exploration.enabled(scene):
        explored, sighted = (hexcrawl.decode(runs, exploration.MAX_CELLS) for runs in exploration.runs(scene))
    else:
        explored, sighted = exploration.everything(scene), set()
    manual = fog.manual(scene)
    if manual:
        explored, sighted = ({cell for cell, (x, y) in zip(cells, terrain.middles(scene, cells).tolist(), strict=True)
                              if manual.point(x, y)} for cells in (list(explored), list(sighted)))
    return explored, sighted


def _read(scene, who):
    """The costs this member may read, and the cells they know (``None`` for all)."""
    ground, whole = costs(scene)
    cells = None if who.role == "gm" else known(scene)
    if cells is None:
        return whole, None
    explored, sighted = cells
    return ({cell: value for cell, value in ground.items() if cell in sighted}
            | {cell: value for cell, value in whole.items() if cell in explored}), explored | sighted


# --- reading

def summary(scene, who):
    """The part that travels with the board: what changes when there is something to read."""
    if not enabled(scene):
        return {"enabled": False}
    row, clock = _record(scene), _clock(scene.campaign_id)
    return {"enabled": True, "propose": who.role == "player", "version": f"{row.version}.{clock.version}",
            "cell": _shown_cell(scene, who, row)}


def _shown_cell(scene, who, row):
    from gravewright.tokens.visibility import receives
    token = _token(scene, row)
    return _cell(scene, token) if token and receives(token, who) else None


def view(scene, who):
    if not enabled(scene):
        return {"enabled": False}
    row, clock = _record(scene), _clock(scene.campaign_id)
    cell = _shown_cell(scene, who, row)
    prices, seen = _read(scene, who)
    groups = {}
    for at, value in prices.items():
        groups.setdefault(value, set()).add(at)
    day, turn = _date(clock, clock.elapsed)
    result = {
        "enabled": True, "sceneId": str(scene.pk), "version": f"{row.version}.{clock.version}",
        "pace": row.pace, "turns": clock.turns, "day": day, "turn": turn, "cell": cell,
        "spent": round(max(0, clock.elapsed * clock.turns + SLACK) % 1, 5),  # Of the current turn.
        "costs": [{"cost": value, "cells": hexcrawl.encode(cells)} for value, cells in sorted(groups.items())],
        "known": None if seen is None else hexcrawl.encode(seen),
        "route": _route(scene, who, row, cell), "log": _log(scene, who, clock, seen),
    }
    if who.role == "gm":
        result["tokenId"] = str(row.token) if row.token else None
        result["tokens"] = [{"id": str(token.pk), "name": token.actor.name}
                            for token in scene.tokens.select_related("actor").order_by("actor__name", "pk")]
        tables = encounters.tables(scene.campaign_id)
        result["terrains"] = _terrains(scene, tables)
        result.update(tables=encounters.listed(tables), table=str(row.table) if row.table in tables else None,
                      chance=row.chance, checks=row.checks, stops=row.stops)
    return result


def _date(clock, elapsed):
    """Day and travel turn, both from one."""
    turns = math.floor(elapsed * clock.turns + SLACK)
    return turns // clock.turns + 1, turns % clock.turns + 1


def _route(scene, who, row, cell):
    """The waiting route. One the GM started is the GM's, and one the party left is void."""
    held = row.route
    if (not held or cell is None or tuple(held["cells"][0]) != tuple(cell) or held["square"] != hexcrawl.square(scene)
            or who.role != "gm" and not held["player"]):
        return None
    from gravewright.accounts.models import User
    name = User.objects.filter(pk=held["userId"]).values_list("name", flat=True).first()
    return {"cells": held["cells"], "by": name or "", "player": held["player"], "mine": held["userId"] == str(who.user_id)}


def _terrains(scene, tables):
    hexes = HexMap.objects.filter(scene=scene).first()
    held = hexes.terrain if hexes else {}
    count = {key: sum(last - first + 1 for _, first, last in runs) for key, runs in held.items()}
    usual = rules(scene.campaign_id).get("costs", {})
    rows = [{"id": str(row.pk), "name": row.name, "color": row.color, "kind": row.kind, "cost": row.cost,
             "usual": usual.get(row.kind, 1),
             "imageId": str(row.image_id) if row.image_id else None, "cells": count[str(row.pk)],
             "table": str(row.table) if row.table in tables else None, "chance": row.chance}
            for row in HexTerrain.objects.filter(campaign_id=scene.campaign_id, pk__in=held)]
    return sorted(rows, key=lambda row: (-row["cells"], row["name"]))


def _log(scene, who, clock, seen):
    squares, gm = hexcrawl.square(scene), who.role == "gm"
    names = _places(scene, who, seen)
    result = []
    for row in TravelEntry.objects.filter(campaign_id=scene.campaign_id).select_related("scene")[:LOG]:
        day, turn = _date(clock, row.start)
        here = row.scene_id == scene.pk and row.square == squares
        cells = [tuple(cell) for cell in row.cells]
        entry = {"id": str(row.pk), "day": day, "turn": turn, "days": row.days, "cost": row.cost,
                 "steps": max(0, len(cells) - 1),
                 # A place that was covered again is not told by the way that led there.
                 "cells": cells if here and (seen is None or seen.issuperset(cells)) else [],
                 "place": names.get(cells[-1], "") if here and cells else "",
                 "notes": [{key: note[key] for key in ("key", "text", "shown")} for note in row.notes if gm or note["shown"]]}
        entry["terrains"] = row.terrains if gm or entry["cells"] else {}
        if gm:
            entry["map"] = row.scene.name if row.scene else ""
            entry["encounters"] = [{key: met[key] for key in ("table", "name", "result")} for met in row.encounters]
        result.append(entry)
    return result


def _places(scene, who, seen):
    """The names this member may read of the places a stretch ended at."""
    if who.role != "gm" and not exploration.enabled(scene):
        return {}
    if who.role != "gm":
        shown = exploration.view(scene, who)
        regions = [(row["name"], row["cells"]) for row in shown["regions"]]
        places = [((row["q"], row["r"]), row["name"] or row["points"][0]) for row in shown["places"]]
    else:
        squares = hexcrawl.square(scene)
        regions = [(row.name, row.cells) for row in scene.hex_regions.filter(square=squares)]
        places = [((row.q, row.r), row.name or (row.points[0]["name"] if row.points else ""))
                  for row in scene.hex_places.filter(square=squares)]
    names = {}
    for name, cells in regions:
        names.update(dict.fromkeys(hexcrawl.decode(cells), name))
    names.update({cell: name for cell, name in places if name})
    return names if seen is None else {cell: name for cell, name in names.items() if cell in seen}


# --- commands

def apply(scene, who, p):
    """Run one operation. Players may only draw a route for the GM and take theirs back."""
    operation = OPERATIONS.get(p.get("op"))
    if operation is None:
        raise MapError("Unknown travel command.")
    if who.role != "gm" and (who.role != "player" or p["op"] not in ("propose", "cancel")):
        manage(who)
    if p["op"] != "configure" and not enabled(scene):
        raise MapError("This map does not use travel.")
    row = _record(scene)
    result = operation(scene, who, row, p) or {}
    row.version = F("version") + 1 if not row._state.adding else 1
    row.save()
    return result


def _number(value, low, high, message):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise MapError(message)
    return value


def _whole(value, low, high, message):
    if type(value) is not int or not low <= value <= high:
        raise MapError(message)
    return value


def configure(scene, who, row, p):
    if row._state.adding:
        row.pace = rules(who.campaign_id).get("pace", row.pace)
    if "pace" in p:
        row.pace = _number(p["pace"], .1, 1000, "Invalid movement per turn.")
    if "tokenId" in p:
        row.token = None
        if p["tokenId"] is not None:
            token = scene.tokens.filter(pk=identifier(p["tokenId"])).first()
            if token is None:
                raise MapError("Token is not in this scene.", "not_found")
            row.token = token.pk
        row.route = {}
    encounters.assign(row, who.campaign_id, p, none=False)
    if "checks" in p:
        if p["checks"] not in encounters.CHECKS:
            raise MapError("Invalid encounter settings.")
        row.checks = p["checks"]
    if "stops" in p:
        if type(p["stops"]) is not bool:
            raise MapError("Invalid encounter settings.")
        row.stops = p["stops"]
    if "enabled" in p:
        if type(p["enabled"]) is not bool:
            raise MapError("Invalid travel settings.")
        scene.settings = {**scene.settings, "travel": p["enabled"]}
        scene.save(update_fields=["settings"])
        if p["enabled"]:
            terrain.refresh(scene)
            clock = _clock(who.campaign_id)
            if clock._state.adding:
                clock.turns = rules(who.campaign_id).get("turns", clock.turns)
                clock.save()
            if _token(scene, row) is None:
                row.token = _hero(scene)


def _hero(scene):
    """The first token of a player's character."""
    from gravewright.tokens.visibility import player_character
    for token in scene.tokens.filter(hidden=False).select_related("actor").order_by("actor__name", "pk"):
        if player_character(token.actor, scene):
            return token.pk


def price(scene, who, row, p):
    """Give a terrain its cost and its encounters on every map of the campaign."""
    target = HexTerrain.objects.filter(campaign_id=who.campaign_id, pk=identifier(p.get("terrainId"))).first()
    if target is None:
        raise MapError("Terrain not found.", "not_found")
    if "cost" in p:
        target.cost = hexcrawl.cost(p["cost"], none=True)
    if "kind" in p:
        target.kind = terrain.kind(p["kind"])
    encounters.assign(target, who.campaign_id, p)
    target.save(update_fields=["kind", "cost", "table", "chance"])
    _tick(who.campaign_id)


def _tick(campaign_id, **changes):
    clock = _clock(campaign_id)
    for key, value in changes.items():
        setattr(clock, key, value)
    clock.version += 1
    clock.save()


def adjust(scene, who, row, p):
    """Set the date by hand, or how many travel turns make a day."""
    clock = _clock(who.campaign_id)
    day, turn = _date(clock, clock.elapsed)
    turns = _whole(p.get("turns", clock.turns), 1, MAX_TURNS, "Invalid turns per day.")
    day = _whole(p.get("day", day), 1, MAX_DAY, "Invalid day.")
    turn = _whole(p.get("turn", min(turn, turns)), 1, turns, "Invalid turn.")
    _tick(who.campaign_id, turns=turns, elapsed=round(day - 1 + (turn - 1) / turns, 9))


def _cells(scene, start, value, prices):
    """A drawn route: it leaves from the party and goes from cell to neighbouring cell."""
    if not isinstance(value, list) or not 2 <= len(value) <= MAX_ROUTE + 1:
        raise MapError(f"Draw a route of 1 to {MAX_ROUTE} cells.")
    if any(not isinstance(cell, list) or len(cell) != 2 or any(type(part) is not int or abs(part) > hexcrawl.COORDINATE
                                                              for part in cell) for cell in value):
        raise MapError("Invalid route.")
    cells = [tuple(cell) for cell in value]
    if start is None or cells[0] != start:
        raise MapError("The party moved. Draw the route again.", "conflict")
    kind = hexcrawl.grid(scene)[0]
    if (any(a == b or b not in exploration.around(kind, {a}, 1) for a, b in pairwise(cells))
            or len(hexcrawl.inside(scene, cells)) != len(set(cells))):
        raise MapError("Invalid route.")
    if any(prices.get(cell, 1) == 0 for cell in cells[1:]):
        raise MapError("This route crosses terrain that cannot be crossed.")
    return cells


def _keep(scene, row, cells, user_id, player):
    row.route = {"cells": [list(cell) for cell in cells], "square": hexcrawl.square(scene),
                 "userId": str(user_id), "player": player}


def propose(scene, who, row, p):
    cells = _cells(scene, _shown_cell(scene, who, row), p.get("cells"), _read(scene, who)[0])
    size = _size(_token(scene, row))
    for cell in cells[1:]:
        _stand(scene, size, cell)
    _keep(scene, row, cells, who.user_id, who.role == "player")


def cancel(scene, who, row, p):
    if who.role != "gm" and row.route and row.route["userId"] != str(who.user_id):
        raise MapError("Only who drew this route can withdraw it.", "forbidden")
    row.route = {}


def go(scene, who, row, p):
    """Walk the given route, or the waiting one, for one travel turn or to its end."""
    until = p.get("until")
    if until not in ("turn", "end"):
        raise MapError("Invalid travel command.")
    token = _token(scene, row)
    if token is None:
        raise MapError("Choose the party's token.")
    waiting, prices = row.route, costs(scene)[1]
    if "cells" in p:
        author, player = who.user_id, False
        given = p["cells"]
    elif waiting and waiting["square"] == hexcrawl.square(scene):
        author, player, given = waiting["userId"], waiting["player"], waiting["cells"]
    else:
        raise MapError("Draw a route first.")
    cells = _cells(scene, _cell(scene, token), given, prices)
    clock = _clock(who.campaign_id)
    steps, spent = [cells[0]], 0
    turn = clock.elapsed * clock.turns
    room = (math.floor(turn + SLACK) + 1 - turn) * row.pace
    checks = encounters.Checks(scene, who, row)
    for cell in cells[1:]:
        cost = prices.get(cell, 1)
        # One cell may take more than a whole turn; the party still gets there.
        if until == "turn" and len(steps) > 1 and spent + cost > room + SLACK:
            break
        before = math.floor(turn + spent / row.pace + SLACK)
        steps.append(cell)
        spent += cost
        if checks.happen(cell, 1 if row.checks == "cell" else math.floor(turn + spent / row.pace + SLACK) - before):
            break
    size = _size(token)
    places = [_stand(scene, size, cell) for cell in steps[1:]]
    _walk(scene, who, token, places)
    days = spent / row.pace / clock.turns
    _write(scene, who, clock, days, steps, spent, checks.found)
    left = cells[len(steps) - 1:]
    token = _token(scene, row)
    row.route = {}
    # Something on the way may have taken the party elsewhere.
    if len(left) > 1 and token and _cell(scene, token) == left[0]:
        _keep(scene, row, left, author, player)
    return {"steps": len(steps) - 1, "encounters": checks.told}


def _walk(scene, who, token, places):
    """Move the token as if it were dragged, so exploration, regions and automations follow."""
    from gravewright.tokens.services import _write_command
    *path, end = places
    _write_command(who.campaign_id, who.user_id, "move", {
        "mapId": str(scene.pk), "id": str(token.pk), "gridX": end[0], "gridY": end[1],
        "path": [list(place) for place in path], "version": token.version}, uuid.uuid4())
    scene.refresh_from_db()


def _write(scene, who, clock, days, cells=(), cost=0, found=()):
    TravelEntry.objects.create(campaign_id=who.campaign_id, scene=scene, start=clock.elapsed, days=days, cost=cost,
                               cells=[list(cell) for cell in cells], square=hexcrawl.square(scene),
                               encounters=list(found), terrains=_ground(scene, cells[1:]))
    old = TravelEntry.objects.filter(campaign_id=who.campaign_id).values_list("pk", flat=True)[MAX_ENTRIES:]
    TravelEntry.objects.filter(pk__in=list(old)).delete()
    _tick(who.campaign_id, elapsed=round(clock.elapsed + days, 9))


def _ground(scene, cells):
    """How many of these cells there are of each kind of terrain."""
    hexes, count = HexMap.objects.filter(scene=scene).first() if cells else None, {}
    kinds = dict(HexTerrain.objects.filter(campaign_id=scene.campaign_id).exclude(kind="").values_list("pk", "kind")) if hexes else {}
    for key, runs in (hexes.terrain if hexes else {}).items():
        kind = kinds.get(uuid.UUID(key))
        if kind:
            inside = hexcrawl.decode(runs, exploration.MAX_CELLS)
            found = sum(cell in inside for cell in cells)
            if found:
                count[kind] = count.get(kind, 0) + found
    return count


def rest(scene, who, row, p):
    """Let time pass without moving, to the next travel turn or the next day."""
    clock = _clock(who.campaign_id)
    if p.get("until") not in ("turn", "day"):
        raise MapError("Invalid travel command.")
    turn = math.floor(clock.elapsed * clock.turns + SLACK) + 1
    last = turn if p["until"] == "turn" else (math.floor(clock.elapsed + SLACK) + 1) * clock.turns
    checks, token = encounters.Checks(scene, who, row), _token(scene, row)
    while not (token and checks.happen(_cell(scene, token), int(row.checks == "turn"))) and turn < last:
        turn += 1
    _write(scene, who, clock, turn / clock.turns - clock.elapsed, found=checks.found)
    return {"encounters": checks.told}


def meet(scene, who, row, p):
    """Roll the encounters of the cell where the party stands, whatever its chance."""
    token = _token(scene, row)
    if token is None:
        raise MapError("Choose the party's token.")
    return {"encounters": [encounters.Checks(scene, who, row).roll(_cell(scene, token))]}


def note(scene, who, row, p):
    """Write what a package's rules did about a stretch, once for each key.

    Two GMs may have the same package open. The second one is refused, so what goes with the
    note, such as spending provisions, happens once.
    """
    entry = TravelEntry.objects.select_for_update().filter(
        campaign_id=who.campaign_id, pk=identifier(p.get("entryId"))).first()
    if entry is None:
        raise MapError("This stretch is no longer in the log.", "not_found")
    added = {"key": p.get("key"), "text": p.get("text", ""), "shown": p.get("shown", False)}
    if not _note(added):
        raise MapError("Invalid travel note.")
    if any(held["key"] == added["key"] for held in entry.notes):
        raise MapError("This note was already written.", "conflict")
    if len(entry.notes) >= MAX_NOTES:
        raise MapError("This stretch has too many notes.")
    entry.notes = [*entry.notes, added]
    entry.save(update_fields=["notes"])


def _note(value):
    return (isinstance(value, dict) and value.keys() == {"key", "text", "shown"} and type(value["shown"]) is bool
            and all(isinstance(value[key], str) and "\x00" not in value[key] for key in ("key", "text"))
            and 0 < len(value["key"]) <= 120 and len(value["text"]) <= 500)


def forget(scene, who, row, p):
    """Remove a line of the log; the date stays."""
    if not TravelEntry.objects.filter(campaign_id=who.campaign_id, pk=identifier(p.get("entryId"))).delete()[0]:
        raise MapError("This stretch is no longer in the log.", "not_found")
    _tick(who.campaign_id)


OPERATIONS = {"configure": configure, "terrain": price, "clock": adjust, "propose": propose, "cancel": cancel,
              "go": go, "rest": rest, "encounter": meet, "note": note, "forget": forget}


# --- archives

def validate(record):
    """Refuse travel records of an archive that this module could not have written."""
    name, fields = record["model"].removeprefix("gravewright_maps."), record["fields"]
    if name == "travel":
        _number(fields["pace"], .1, 1000, "Invalid movement per turn.")
        if fields["token"] is not None:
            identifier(fields["token"])
        encounters.validate(fields)
        if fields["checks"] not in encounters.CHECKS or type(fields["stops"]) is not bool:
            raise MapError("Invalid encounter settings.")
        route = fields["route"]
        if route and (not isinstance(route, dict) or route.keys() != {"cells", "square", "userId", "player"}
                      or type(route["square"]) is not bool or type(route["player"]) is not bool
                      or not isinstance(route["userId"], str) or not _pairs(route["cells"])):
            raise MapError("Invalid route.")
    elif name == "travelclock":
        _number(fields["elapsed"], 0, MAX_DAY * 2, "Invalid day.")
        _whole(fields["turns"], 1, MAX_TURNS, "Invalid turns per day.")
    else:
        for key in ("start", "days", "cost"):
            _number(fields[key], 0, 1e9, "Invalid travel log.")
        if (type(fields["square"]) is not bool or fields["cells"] and not _pairs(fields["cells"])
                or not encounters.recorded(fields["encounters"])
                or not isinstance(fields.get("notes", []), list) or len(fields.get("notes", [])) > MAX_NOTES
                or not all(map(_note, fields.get("notes", [])))
                or not isinstance(fields.get("terrains", {}), dict)
                or any(kind not in terrain.KINDS or type(count) is not int or not 0 < count <= MAX_ROUTE
                       for kind, count in fields.get("terrains", {}).items())):
            raise MapError("Invalid travel log.")


def _pairs(cells):
    return (isinstance(cells, list) and 1 < len(cells) <= MAX_ROUTE + 1
            and all(isinstance(cell, list) and len(cell) == 2
                    and all(type(part) is int and abs(part) <= hexcrawl.COORDINATE for part in cell) for cell in cells))
