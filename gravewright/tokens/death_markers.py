"""The death marker shown over a token: one state, one write path.

The core stores and shows the marker but never decides when somebody dies. The GM,
the campaign's system or a module does, through ``read``, ``mark`` and
``clear`` (``get``, ``set`` and ``clear`` in the public API).
Token.death_marker is the only record: combat derives a token's "defeated" from it.
"""

import json
import math
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from django.db import transaction
from django.templatetags.static import static

from gravewright.campaigns.models import Campaign
from gravewright.campaigns.read_scope import reuse
from gravewright.campaigns.systems import resolve_system_id
from gravewright.journals.services import JournalError, identifier, member, writable
from gravewright.maps import services as maps
from gravewright.maps.models import MapAsset, Receipt

from . import services as tokens, visibility
from .models import DeathMarkerPreference, Token

MAX_TOKENS = 100
MAX_LABEL = 80
SCALE = (0.2, 1)
DEFAULTS = {"icon": None, "scale": 0.6, "grayscale": True, "label": None}
DEFAULT_ICON = "icon:game-icons/sbed/death-skull"
# Marks the GM can choose for a campaign, with their English interface names.
CHOICES = {
    DEFAULT_ICON: "Skull",
    "icon:comigo/Skull": "Hand-drawn skull",
    "icon:phosphor/skull-bold": "Outlined skull",
    "icon:game-icons/lorc/piece-skull": "Narrow skull",
    "icon:game-icons/lorc/skull-crossed-bones": "Skull over crossed bones",
    "icon:game-icons/lorc/bone-gnawer": "Skull biting a bone",
    "icon:game-icons/lorc/broken-skull": "Broken skull",
    "icon:game-icons/lorc/skull-crack": "Cracked skull",
    "icon:game-icons/lorc/crossed-bones": "Crossed bones",
    "icon:game-icons/lorc/tombstone": "Tombstone",
    "icon:game-icons/lorc/cross-mark": "Cross mark",
}
# Interface icons outside the RPG catalog that ship as a static file.
BUNDLED = {"phosphor/skull-bold": "gravewright_tokens/death-markers/skull-bold.svg"}
CATALOG = Path(__file__).parents[1] / "web/static/gravewright_web/vendor/rpg-icons/catalog.json"

_origin = ContextVar("death_marker_origin", default=None)


@contextmanager
def acting_as(kind, module_id=None):
    """Attribute the changes made inside to a system or module instead of the GM."""
    origin = {"type": kind, **({"moduleId": module_id} if module_id else {})}
    token = _origin.set(origin)
    try:
        yield
    finally:
        _origin.reset(token)


@lru_cache(maxsize=1)
def _catalog():
    icons = json.loads(CATALOG.read_text(encoding="utf-8"))["icons"]
    return {**{row["id"]: f"gravewright_web/vendor/rpg-icons/{row['path']}" for row in icons}, **BUNDLED}


def _url(icon):
    kind, _, value = icon.partition(":")
    return f"/game/map-assets/{value}" if kind == "asset" else static(_catalog()[value])


def campaign_icon(campaign_id):
    return reuse(("death-marker-icon", str(campaign_id)), lambda: (
        DeathMarkerPreference.objects.filter(campaign_id=campaign_id).values_list("icon", flat=True).first()
        or DEFAULT_ICON))


def project(marker, campaign_id):
    """Resolve the campaign's icon; the empty label is named by each reader's interface."""
    if marker is None:
        return None
    icon = marker["icon"] or campaign_icon(campaign_id)
    if icon.startswith("icon:") and icon[5:] not in _catalog():
        icon = DEFAULT_ICON  # The saved icon left the catalog in a later release.
    return {"icon": icon, "iconUrl": _url(icon), "scale": marker["scale"],
            "grayscale": marker["grayscale"], "label": marker["label"]}


def _clean(raw, campaign_id):
    """Return the complete state: an omitted or null option means its default."""
    raw = {} if raw is None else raw
    if not isinstance(raw, dict) or set(raw) - DEFAULTS.keys():
        raise maps.MapError("Unknown death marker option.", "invalid_data")
    value = {**DEFAULTS, **{key: option for key, option in raw.items() if option is not None}}
    scale, label, icon = value["scale"], value["label"], value["icon"]
    if type(scale) not in (int, float) or not math.isfinite(scale) or not SCALE[0] <= scale <= SCALE[1]:
        raise maps.MapError("The death marker scale must be between 0.2 and 1.", "invalid_data")
    if type(value["grayscale"]) is not bool:
        raise maps.MapError("The death marker grayscale option must be true or false.", "invalid_data")
    if label is not None:
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= MAX_LABEL or not label.isprintable():
            raise maps.MapError("The death marker label must have 1 to 80 characters.", "invalid_data")
        value["label"] = label.strip()
    if icon is not None:
        value["icon"] = _clean_icon(icon, campaign_id)
    return value


def _clean_icon(icon, campaign_id):
    if isinstance(icon, str):
        kind, _, name = icon.partition(":")
        if kind == "icon" and name in _catalog():
            return icon
        if kind == "asset":
            try:
                asset = identifier(name)
            except JournalError:
                asset = None
            if asset and MapAsset.objects.filter(
                    pk=asset, campaign_id=campaign_id, generated_for__isnull=True).exists():
                return f"asset:{asset}"
    raise maps.MapError("Choose a project icon or an asset from this campaign.", "invalid_data")


def _require_gm(who):
    if who.role != "gm":
        raise maps.MapError("Only the GM can change death markers.", "forbidden")


def _select(who, token_ids, *, scene_id=None, trusted=False):
    """Every requested token this member may read, or a failure for the whole call."""
    if not isinstance(token_ids, (list, tuple)) or not 1 <= len(token_ids) <= MAX_TOKENS:
        raise maps.MapError("Select 1 to 100 tokens.", "invalid_data")
    try:
        ids = [identifier(value) for value in token_ids]
    except JournalError:
        raise maps.MapError("Invalid token selection.", "invalid_data") from None
    if len(set(ids)) != len(ids):
        raise maps.MapError("Invalid token selection.", "invalid_data")
    found = {str(row.pk): row for row in Token.objects.select_related("actor", "scene").filter(
        pk__in=ids, scene__campaign_id=who.campaign_id)}
    rows = [found.get(str(value)) for value in ids]
    if any(row is None or not tokens.variant_visible(row, who)
           or not trusted and not visibility.receives(row, who) for row in rows):
        raise maps.MapError("Token not found.", "not_found")
    if not trusted:
        for scene in {row.scene_id for row in rows}:
            maps.scene(scene, who)
    if scene_id is not None and any(str(row.scene_id) != str(scene_id) for row in rows):
        raise maps.MapError("The scene context changed. Reopen the integration.", "stale_context")
    return rows


def read(campaign_id, user_id, token_ids, *, scene_id=None):
    """Current state of tokens this member can see; ``None`` for an unmarked one."""
    who = member(campaign_id, user_id)
    rows = _select(who, token_ids, scene_id=scene_id)
    return {"markers": {str(row.pk): project(row.death_marker, campaign_id) for row in rows}}


def mark(campaign_id, user_id, token_ids, options=None, *, request_id, system_id=None, scene_id=None):
    """Show the marker with exactly these options; omitted ones return to the default.

    ``system_id`` lets the campaign's active system mark a death caused by any
    writing member. Only trusted server code can pass it: no browser route does.
    """
    return _write(campaign_id, user_id, token_ids, request_id, system_id, scene_id,
                  lambda: _clean(options, campaign_id))


def clear(campaign_id, user_id, token_ids, *, request_id, system_id=None, scene_id=None):
    """Remove the marker and restore the token's normal appearance."""
    return _write(campaign_id, user_id, token_ids, request_id, system_id, scene_id, lambda: None)


@transaction.atomic
def _write(campaign_id, user_id, token_ids, request_id, system_id, scene_id, value):
    # The campaign lock orders the GM, systems and modules: the last call wins.
    Campaign.objects.select_for_update().filter(pk=campaign_id).first()
    who = member(campaign_id, user_id)
    writable(who)
    if system_id is None:
        _require_gm(who)
    elif system_id != resolve_system_id(who.campaign.system):
        raise maps.MapError("This system is not active in the campaign.", "forbidden")
    request_id = identifier(request_id)
    receipt = Receipt.objects.filter(
        campaign_id=campaign_id, user_id=user_id, request_id=request_id).first()
    if receipt:
        if "deathMarkers" not in receipt.result:
            raise maps.MapError("This request ID belongs to another command.", "conflict")
        return receipt.result["deathMarkers"]
    rows = _select(who, token_ids, scene_id=scene_id, trusted=system_id is not None)
    with acting_as("system") if system_id is not None else _unchanged_origin():
        changed = apply(who, rows, value(), request_id)
    result = {"markers": {str(row.pk): project(row.death_marker, campaign_id) for row in rows},
              "changed": changed}
    Receipt.objects.create(campaign_id=campaign_id, user_id=user_id, request_id=request_id,
                           result={"deathMarkers": result})
    return result


@contextmanager
def _unchanged_origin():
    yield


def apply(who, rows, value, request_id):
    """Store one state on already authorized tokens and announce only real changes.

    Combat's own command calls this inside its transaction; everybody else goes
    through ``mark`` and ``clear``.
    """
    rows = [row for row in rows if row.death_marker != value]
    if not rows:
        return []
    for row in rows:
        row.death_marker = value
        row.version += 1
        row.save(update_fields=["death_marker", "version"])
    if value is not None:
        from gravewright.trade.drops import fall
        fall(rows)
    changes = [{"tokenId": str(row.pk), "sceneId": str(row.scene_id),
                "state": project(value, who.campaign_id)} for row in rows]
    from gravewright.realtime.dispatch import changed, send
    changed(who.campaign_id, who.user_id, "tokens", "death-marker", request_id,
            about={"tokens": [row.pk for row in rows]})
    event = {"type": "room.death_marker", "changes": changes, "origin": _origin.get() or {"type": "gm"}}
    transaction.on_commit(lambda: send(who.campaign_id, event), robust=True)
    return [change["tokenId"] for change in changes]


def visible_changes(campaign_id, user_id, event):
    """The part of a change event this member may learn, or ``None``."""
    who = member(campaign_id, user_id)
    changes = []
    for change in event["changes"]:
        try:
            _select(who, [change["tokenId"]])
        except maps.MapError:
            continue
        changes.append(change)
    if not changes:
        return None
    origin = event["origin"] if who.role == "gm" else {"type": event["origin"]["type"]}
    return {"changes": changes, "origin": origin}


def shows_asset(campaign_id, scene_id, asset_id, who):
    """Whether a player's current scene shows this library image as a marker."""
    rows = Token.objects.select_related("actor", "scene").filter(
        scene_id=scene_id, hidden=False, death_marker__icon=f"asset:{asset_id}")
    return any(tokens.variant_visible(row, who) and visibility.receives(row, who) for row in rows)


def preference(campaign_id):
    """The campaign's mark and every mark its GM can choose."""
    icon = campaign_icon(campaign_id)
    return {"icon": icon, "choices": [
        {"icon": value, "name": name, "url": _url(value)} for value, name in CHOICES.items()]}


def valid_preference(icon):
    return isinstance(icon, str) and icon in CHOICES


@transaction.atomic
def choose(campaign_id, user_id, icon, request_id):
    """Save the campaign's mark; tokens that use it are redrawn for everyone."""
    Campaign.objects.select_for_update().filter(pk=campaign_id).first()
    who = member(campaign_id, user_id)
    writable(who)
    _require_gm(who)
    request_id = identifier(request_id)
    if not valid_preference(icon):
        raise maps.MapError("Choose one of the available marks.", "invalid_data")
    if icon != campaign_icon(campaign_id):
        DeathMarkerPreference.objects.update_or_create(campaign_id=campaign_id, defaults={"icon": icon})
        from gravewright.realtime.dispatch import changed
        changed(campaign_id, user_id, "tokens", "death-marker", request_id)
    return {"icon": icon}


def valid_archived(marker):
    """Check an archived marker without looking up its asset, which may not be imported."""
    if marker is None:
        return True
    if not isinstance(marker, dict) or marker.keys() != DEFAULTS.keys():
        return False
    icon = marker["icon"]
    if isinstance(icon, str) and icon.startswith("asset:"):
        try:
            identifier(icon[6:])
        except JournalError:
            return False
        marker = {**marker, "icon": None}
    try:
        _clean(marker, None)
    except maps.MapError:
        return False
    return True


def import_archived(campaign, icon, encounter_ids):
    """Restore the campaign's mark and "defeated" flags saved by older versions."""
    if icon is not None:
        DeathMarkerPreference.objects.update_or_create(campaign=campaign, defaults={"icon": icon})
    from gravewright.combat.models import Encounter
    for encounter in Encounter.objects.filter(pk__in=encounter_ids):
        legacy = [row for row in encounter.combatants if row.get("tokenId") and "defeated" in row]
        if legacy:
            Token.objects.filter(pk__in=[row["tokenId"] for row in legacy if row["defeated"]],
                                 death_marker__isnull=True).update(death_marker=dict(DEFAULTS))
            for row in legacy:
                del row["defeated"]
            encounter.save(update_fields=["combatants"])
