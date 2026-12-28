"""What the party meets while it travels (travel.py): journal roll tables, for the GM alone.

A cell uses the table and the chance of its region, then of its terrain, then of the map,
each on its own: a safe valley only needs a chance of zero. The map says when to check, on
every cell entered or at the end of every travel turn. A draw is the table's own roll, so it
respects weights and entries that were already drawn, but its result reaches the GM's chat
and log only, even from a table whose results are public.
"""
import secrets
import uuid

from gravewright.journals import services as journals
from gravewright.journals.models import Journal
from gravewright.journals.services import JournalError, identifier

from . import exploration, hexcrawl
from .models import HexMap, HexRegion, HexTerrain
from .services import MapError

CHECKS = ("cell", "turn")
# A walk that encounters do not interrupt ends at this many.
MAX_FOUND = 10
MAX_RESULT = 2_000


def tables(campaign_id):
    """The titles of the campaign's roll tables."""
    return dict(Journal.objects.filter(campaign_id=campaign_id, type="roll_table").values_list("pk", "title"))


def listed(titles):
    return [{"id": str(pk), "title": title} for pk, title in sorted(titles.items(), key=lambda row: (row[1].casefold(), str(row[0])))]


def assign(row, campaign_id, p, *, none=True):
    """Give a region, a terrain or a map its table and its chance."""
    if "table" in p:
        row.table = None
        if p["table"] is not None:
            row.table = identifier(p["table"])
            if row.table not in tables(campaign_id):
                raise MapError("Roll table not found.", "not_found")
    if "chance" in p:
        row.chance = _chance(p["chance"], none)


def _chance(value, none):
    if value is None and none:
        return None
    if type(value) is not int or not 0 <= value <= 100:
        raise MapError("Invalid encounter chance.")
    return value


class Checks:
    """The checks of one walk or rest. ``found`` is stored and ``told`` answers the GM."""

    def __init__(self, scene, who, row):
        self.scene, self.who, self.row = scene, who, row
        self.found, self.told = [], []
        self.titles = tables(who.campaign_id)
        self.ground, self.regions = {}, {}
        if not self.titles:
            return
        hexes = HexMap.objects.filter(scene=scene).first()
        kinds = {str(kind.pk): kind for kind in HexTerrain.objects.filter(campaign_id=who.campaign_id)
                 if kind.table or kind.chance is not None}
        for key, runs in (hexes.terrain if hexes and kinds else {}).items():
            if key in kinds:
                self.ground.update(dict.fromkeys(hexcrawl.decode(runs, exploration.MAX_CELLS), kinds[key]))
        for region in HexRegion.objects.filter(scene=scene, square=hexcrawl.square(scene)):
            if region.table or region.chance is not None:
                self.regions.update(dict.fromkeys(hexcrawl.decode(region.cells), region))

    def at(self, cell):
        """The table, if any, and the chance of a cell."""
        sources = [source for source in (self.regions.get(cell), self.ground.get(cell), self.row) if source]
        return (next((source.table for source in sources if source.table in self.titles), None),
                next(source.chance for source in sources if source.chance is not None))

    def happen(self, cell, times):
        """Check a cell so many times; whether the journey stops there."""
        table, chance = self.at(cell) if times and self.titles else (None, 0)
        if table is None:
            return False
        for _ in range(times):
            if secrets.randbelow(100) >= chance:
                continue
            try:
                self.roll(cell)
            except JournalError as error:
                if error.code not in ("empty", "not_found"):
                    raise
                return False  # Everything in this table was already met, or this edition hides it.
            if self.row.stops or len(self.found) >= MAX_FOUND:
                return True
        return False

    def roll(self, cell):
        table = self.at(cell)[0]
        if table is None:
            raise MapError("This place has no encounter table.")
        result = journals.command(self.who.campaign_id, self.who.user_id, "roll", {
            "journal_id": str(table), "mapId": str(self.scene.pk), "private": True}, uuid.uuid4())
        met = {"table": self.titles[table], "name": result["entry"]["name"], "result": result["entry"]["result"][:MAX_RESULT]}
        self.found.append({"cell": list(cell), **met})
        self.told.append(met)
        return met


# --- archives

def validate(fields):
    """Refuse the table or the chance of an archive that this module could not have written."""
    if fields.get("table") is not None:
        identifier(fields["table"])
    _chance(fields.get("chance"), True)


def recorded(found):
    return (isinstance(found, list) and len(found) <= MAX_FOUND
            and all(isinstance(met, dict) and met.keys() == {"cell", "table", "name", "result"}
                    and all(isinstance(met[key], str) and len(met[key]) <= MAX_RESULT for key in ("table", "name", "result"))
                    and isinstance(met["cell"], list) for met in found))
