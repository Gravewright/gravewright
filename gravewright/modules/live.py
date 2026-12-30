"""Values and lists a module writes once and everyone entitled to them sees at once.

Only a GM writes. The server decides who receives an entry: a member outside its
audience gets neither the entry nor a sign that it exists. The state travels on the
table's socket as ``live.state`` (gravewright/realtime/consumers.py), so a page that
reloads or reconnects receives what is current rather than a log of changes.
"""
import json
import re
import threading
import uuid
from collections import OrderedDict
from datetime import timedelta
from time import monotonic

from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from gravewright.accounts.views import read_json
from gravewright.campaigns.models import Campaign, Membership
from gravewright.campaigns.read_scope import scope as read_scope
from gravewright.campaigns.views import authenticated
from gravewright.journals.services import JournalError, identifier, member
from gravewright.maps.services import MapError

from .models import LiveEntry, ModuleSet, Package
from .packages import CONTRACT, ModuleFailure, compatible, explained

LIMITS = CONTRACT["modules"]["limits"]
MAX_LIFETIME = timedelta(days=30)
ENDING = timedelta(seconds=2)
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", re.ASCII)
IMAGE_URL = re.compile(r"/api/tables/[0-9a-f-]{36}/live-images/[0-9a-f-]{36}/([0-9a-f-]{36})")
FIELDS = {
    "read": set(), "set": {"value", "audience", "expires", "expectedRevision"},
    "add": {"value", "audience", "expires"},
    "update": {"id", "value", "audience", "expires", "expectedRevision"},
    "remove": {"id"}, "clear": set(),
}


class Pace:
    """Writes per second of one module at one table, kept by this process alone."""

    def __init__(self, rate, tables=1024):
        self.rate, self.tables = rate, tables
        self.lock, self.buckets = threading.Lock(), OrderedDict()

    def take(self, key):
        now = monotonic()
        with self.lock:
            left, since = self.buckets.pop(key, (self.rate, now))
            left = min(self.rate, left + (now - since) * self.rate)
            allowed = left >= 1
            self.buckets[key] = (left - 1 if allowed else left, now)
            while len(self.buckets) > self.tables:
                self.buckets.popitem(last=False)
        return allowed


pace = Pace(LIMITS["liveWritesPerSecond"])


def running(campaign_id):
    """The modules this table has on that can run here."""
    selected = ModuleSet.objects.filter(campaign_id=campaign_id).values_list("modules", flat=True).first() or {}
    return {row.module_id for row in Package.objects.filter(module_id__in=selected, revoked=False)
            if selected[row.module_id] == row.version and compatible(row.manifest["sdk"]["requires"])}


def current(campaign_id):
    return LiveEntry.objects.filter(campaign_id=campaign_id).filter(
        Q(expires_at=None) | Q(expires_at__gt=timezone.now()))


def follows_board(campaign_id):
    """Whether a change on the map may change who receives an entry."""
    from . import presentations
    return current(campaign_id).filter(positional=True).exists() or presentations.follows_board(campaign_id)


class Reader:
    """Answers which entries one member receives, resolving the board only when asked."""

    def __init__(self, who):
        self.who = who
        self.board = None

    def place(self):
        """The scene this member has open and the tokens their board holds there."""
        if self.board is None:
            from gravewright.maps.audience import destination
            from gravewright.maps.services import scene as readable
            from gravewright.tokens.services import variant_visible
            from gravewright.tokens.visibility import allowed, scene_tokens
            row, held = destination(self.who), set()
            if row is not None and row.visibility == "players":
                row = readable(row.pk, self.who)
                visible = allowed(row, self.who)
                held = {str(token.pk) for token in scene_tokens(row)
                        if not token.hidden and variant_visible(token, self.who)
                        and (visible is None or token.pk in visible)}
            else:
                row = None
            self.board = (str(row.pk) if row else None, held)
        return self.board

    def receives(self, audience):
        if self.who.role == "gm" or audience.get("kind") == "everyone":
            return True
        kind, value = audience.get("kind"), audience.get("id")
        if kind == "players":
            return self.who.role == "player" and str(self.who.user_id) in audience["ids"]
        if kind == "scene":
            return self.place()[0] == value
        if kind == "token":
            return value in self.place()[1]
        return False


def image_url(entry, image_id):
    return f"/api/tables/{entry.campaign_id}/live-images/{entry.key}/{image_id}"


def shown(value, entry):
    """The stored value with each picture as an address only its audience can open."""
    if isinstance(value, dict):
        if set(value) == {"$image"}:
            return image_url(entry, value["$image"])
        return {key: shown(child, entry) for key, child in value.items()}
    if isinstance(value, list):
        return [shown(child, entry) for child in value]
    return value


def project(entry, who):
    result = {"id": str(entry.key), "module": entry.module_id, "name": entry.name, "list": entry.listed,
              "value": shown(entry.value, entry), "revision": entry.revision,
              "expiresAt": int(entry.expires_at.timestamp() * 1000) if entry.expires_at else None}
    if who.role == "gm":
        # Only the GM learns who else is reading.
        result["audience"] = public_audience(entry.audience)
    return result


@read_scope()
def state(campaign_id, user_id):
    """Everything this member receives now, oldest first."""
    who = member(campaign_id, user_id)
    rows = list(current(campaign_id).order_by("pk"))
    if rows:
        gone = set(orphans(rows))
        rows = [row for row in rows if row.pk not in gone]
        active, reader = running(campaign_id), Reader(who)
        rows = [row for row in rows if row.module_id in active and reader.receives(row.audience)]
    from . import presentations
    result = {"tableId": str(campaign_id), "entries": [project(row, who) for row in rows]}
    shared = presentations.state(who)
    if shared:
        result.update(presentations=shared, serverTime=int(timezone.now().timestamp() * 1000))
    return result


def clean_audience(value, campaign_id):
    """Check a ``live`` audience and store it in one shape. Nothing given means the GM."""
    if value is None or value == "gm":
        return {"kind": "gm"}
    if value == "everyone":
        return {"kind": "everyone"}
    if not isinstance(value, dict) or len(value) != 1:
        raise ModuleFailure("invalid_data", "Unknown live audience.")
    (kind, target), = value.items()
    if kind == "players" and isinstance(target, list) and 0 < len(target) <= 100:
        ids = {str(identifier(entry)) for entry in target}
        known = {str(pk) for pk in Membership.objects.filter(
            campaign_id=campaign_id, user_id__in=ids).values_list("user_id", flat=True)}
        if ids - known:
            raise ModuleFailure("not_found", "A player of the live audience is not at this table.")
        return {"kind": "players", "ids": sorted(ids)}
    if kind == "scene":
        from gravewright.maps.models import Scene
        if not Scene.objects.filter(pk=identifier(target), campaign_id=campaign_id).exists():
            raise ModuleFailure("not_found", "The scene of the live audience does not exist.")
        return {"kind": "scene", "id": str(identifier(target))}
    if kind == "seesToken":
        from gravewright.tokens.models import Token
        if not Token.objects.filter(pk=identifier(target), scene__campaign_id=campaign_id).exists():
            raise ModuleFailure("not_found", "The token of the live audience does not exist.")
        return {"kind": "token", "id": str(identifier(target))}
    raise ModuleFailure("invalid_data", "Unknown live audience.")


def public_audience(value):
    kind = value.get("kind", "gm")
    return {"players": lambda: {"players": value["ids"]}, "scene": lambda: {"scene": value["id"]},
            "token": lambda: {"seesToken": value["id"]}}.get(kind, lambda: kind)()


def clean_value(value, campaign_id, previous):
    """Check a value's size and turn its pictures into references this entry owns.

    A module marks a picture with ``{"$image": {"actor": id}}``. The addresses that
    replace it when the value is read are recognized when it is written back.
    """
    from gravewright.actors.models import Actor
    from gravewright.tokens.models import Token
    images = {}

    def visit(child):
        if isinstance(child, str):
            match = IMAGE_URL.fullmatch(child)
            if match and match[1] in previous:
                images[match[1]] = previous[match[1]]
                return {"$image": match[1]}
            return child
        if isinstance(child, list):
            return [visit(row) for row in child]
        if not isinstance(child, dict):
            return child
        if "$image" not in child:
            return {key: visit(row) for key, row in child.items()}
        source = child["$image"]
        if len(child) != 1 or not isinstance(source, dict) or len(source) != 1 or set(source) - {"actor", "token"}:
            raise ModuleFailure("invalid_data", "Unknown live image.")
        (kind, target), = source.items()
        target = identifier(target)
        rows = (Actor.objects.filter(pk=target, campaign_id=campaign_id) if kind == "actor"
                else Token.objects.filter(pk=target, scene__campaign_id=campaign_id))
        if not rows.exists():
            raise ModuleFailure("not_found", f"The {kind} of the live image does not exist.")
        image_id = str(uuid.uuid4())
        images[image_id] = {kind: str(target)}
        return {"$image": image_id}

    try:
        size = len(json.dumps(value, allow_nan=False, separators=(",", ":")).encode())
        if size > LIMITS["liveValueBytes"]:
            raise ModuleFailure("limit", f"A live value takes at most {LIMITS['liveValueBytes'] // 1024} KB.")
        return visit(value), images
    except (TypeError, ValueError, RecursionError):
        raise ModuleFailure("invalid_data", "A live value must be JSON.") from None


def clean_expiry(value):
    if value is None:
        return None
    if type(value) not in (int, float) or not 0 < value <= MAX_LIFETIME.total_seconds() * 1000:
        raise ModuleFailure("invalid_data", "The live entry's duration must be up to 30 days, in milliseconds.")
    return timezone.now() + timedelta(milliseconds=value)


def orphans(rows):
    """Entries that followed a token or a scene that was removed."""
    from gravewright.maps.models import Scene
    from gravewright.tokens.models import Token
    for kind, model in (("token", Token), ("scene", Scene)):
        wanted = {row.pk: row.audience["id"] for row in rows if row.audience["kind"] == kind}
        if wanted:
            kept = {str(pk) for pk in model.objects.filter(pk__in=set(wanted.values())).values_list("pk", flat=True)}
            yield from (pk for pk, target in wanted.items() if target not in kept)


def prune(campaign_id):
    """Forget what nobody receives any more: expired entries and those of a removed token."""
    LiveEntry.objects.filter(campaign_id=campaign_id, expires_at__lte=timezone.now()).delete()
    gone = list(orphans(LiveEntry.objects.filter(campaign_id=campaign_id, positional=True).only("pk", "audience")))
    if gone:
        LiveEntry.objects.filter(pk__in=gone).delete()


def size_of(value):
    return len(json.dumps(value, separators=(",", ":")).encode())


def fit(entry):
    """Refuse what would exceed the module's share of this table."""
    others = LiveEntry.objects.filter(campaign_id=entry.campaign_id, module_id=entry.module_id).exclude(pk=entry.pk)
    if entry.listed and entry.pk is None and others.filter(
            name=entry.name, listed=True).count() >= LIMITS["liveItems"]:
        raise ModuleFailure("limit", f"A live list takes at most {LIMITS['liveItems']} items.")
    if sum(map(size_of, others.values_list("value", flat=True))) + size_of(entry.value) > LIMITS["liveTotalBytes"]:
        raise ModuleFailure("limit", "This module's live data is full at this table.")


def writer(campaign_id, user_id):
    who = member(campaign_id, user_id)
    if who.role != "gm":
        raise ModuleFailure("permission_denied", "Only the GM writes live data.")
    return who


def write(who, module_id, data):
    """Apply one command inside the caller's transaction; answers what changed."""
    campaign_id, action = who.campaign_id, data["action"]
    prune(campaign_id)
    listed = data["list"]
    rows = LiveEntry.objects.filter(campaign_id=campaign_id, module_id=module_id, name=data["name"], listed=listed)
    if action in ("clear", "remove"):
        if action == "remove":
            rows = rows.filter(key=identifier(data.get("id")))
        return None, bool(rows.delete()[0])
    if (action == "set") is listed:
        raise ModuleFailure("invalid_data", "A live list takes add and update; a live value takes set.")
    entry = None
    if action == "set":
        entry = rows.first()
        # Pages count an entry's end by their own clock, so a value about to end may
        # already be over for whoever writes it.
        if (entry and entry.expires_at and data.get("expectedRevision") is None
                and entry.expires_at <= timezone.now() + ENDING):
            entry.delete()
            entry = None
    elif action == "update":
        entry = rows.filter(key=identifier(data.get("id"))).first()
        if entry is None:
            raise ModuleFailure("not_found", "The live item no longer exists.")
    if action != "add" and data.get("expectedRevision") != (entry.revision if entry else None):
        raise ModuleFailure("conflict", "The live data changed meanwhile.")
    value, images = clean_value(data.get("value"), campaign_id, entry.images if entry else {})
    if entry is None:
        entry = LiveEntry(campaign_id=campaign_id, module_id=module_id, name=data["name"], listed=listed)
        entry.audience = clean_audience(data.get("audience"), campaign_id)
        entry.expires_at = clean_expiry(data.get("expires"))
    else:
        entry.revision += 1
        if "audience" in data:
            entry.audience = clean_audience(data["audience"], campaign_id)
        if "expires" in data:
            entry.expires_at = clean_expiry(data["expires"])
    entry.value, entry.images = value, images
    entry.positional = entry.audience["kind"] in ("scene", "token")
    fit(entry)
    entry.save()
    return entry, True


@require_POST
@authenticated
@explained
def call(request, table_id, module_id):
    """Write one live value or list item, or read the ones this member receives."""
    from .views import identity
    data = read_json(request)
    action = data.get("action") if isinstance(data, dict) else None
    if (not isinstance(action, str) or action not in FIELDS
            or set(data) - FIELDS[action] - {"action", "name", "list", "moduleSetRevision"}
            or not isinstance(data.get("name"), str) or not NAME.fullmatch(data["name"])
            or type(data.get("list")) is not bool):
        raise ModuleFailure("invalid_data")
    try:
        if action == "read":
            identity(request, table_id, module_id, data)
            rows = state(table_id, request.user.pk)["entries"]
            return JsonResponse({"value": [row for row in rows if row["module"] == module_id
                                           and row["name"] == data["name"] and row["list"] == data["list"]]})
        # Before the pace, so nobody else uses up the GM's writes.
        writer(table_id, request.user.pk)
        if not pace.take((table_id, module_id)):
            raise ModuleFailure("limit", f"A module writes live data up to {pace.rate} times a second.")
        with transaction.atomic():
            Campaign.objects.select_for_update().filter(pk=table_id).first()
            identity(request, table_id, module_id, data)
            who = writer(table_id, request.user.pk)
            entry, changed = write(who, module_id, data)
            if changed:
                from gravewright.realtime.dispatch import live_changed
                live_changed(table_id)
        return JsonResponse({"value": project(entry, who) if entry else None})
    except (JournalError, MapError) as error:
        code = {"not_found": "not_found", "invalid_input": "invalid_data"}.get(error.code, "permission_denied")
        raise ModuleFailure(code, str(error)) from None


def picture(source):
    """The portrait of an actor, or the image of a token, whoever may read its sheet."""
    from gravewright.actors.models import Asset
    from gravewright.campaigns.systems import asset_content_type
    if "token" in source:
        assets, preferred = Asset.objects.filter(actor__tokens=source["token"]), "token"
    else:
        assets, preferred = Asset.objects.filter(actor=source["actor"]), "portrait"
    found = sorted(assets.filter(kind__in=("token", "portrait")), key=lambda row: row.kind != preferred)
    if not found:
        raise Http404
    try:
        response = FileResponse(found[0].file.open("rb"), content_type=asset_content_type(found[0].kind))
    except FileNotFoundError:
        raise Http404 from None
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_GET
@read_scope()
def image(request, table_id, entry_id, image_id):
    """Serve one picture of a live entry to its audience, and only while the entry exists."""
    if not request.user.is_authenticated:
        raise Http404
    try:
        who = member(table_id, request.user.pk)
        entry = current(table_id).filter(key=entry_id).first()
        source = entry.images.get(str(image_id)) if entry else None
        if source is None or entry.module_id not in running(table_id) or not Reader(who).receives(entry.audience):
            raise Http404
    except (JournalError, MapError):
        raise Http404 from None
    return picture(source)
