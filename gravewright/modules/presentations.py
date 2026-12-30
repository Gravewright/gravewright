"""Audience-filtered, receipt-backed audiovisual descriptions and shared transport.

No application code, engine objects or per-frame positions cross this contract.
The deadline is evaluated from persisted acknowledgments; it never needs a worker
or a participant's browser to change an authoritative playback decision.
"""
from copy import deepcopy
from datetime import timedelta
import json
import math
import re
from urllib.parse import quote

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from gravewright.accounts.views import read_json
from gravewright.campaigns.models import Campaign, Membership
from gravewright.campaigns.views import authenticated
from gravewright.campaigns.read_scope import scope
from . import execution
from .models import ModuleSet, Package, Presentation, PresentationReceipt
from .packages import CONTRACT, ModuleFailure, explained, safe_path

MAX_DURATION = 600000
MAX_BYTES = 65536
MAX_OBJECTS = 64
MAX_SOUNDS = 8
MAX_PREPARATION = 10000
RETENTION = timedelta(days=1)
CURVES = {"linear", "easeIn", "easeOut", "easeInOut", "easeInCubic", "easeOutCubic", "easeInOutCubic", "step"}
MOVES = {"x", "y", "rotation", "scale", "scaleX", "scaleY", "opacity"}
KINDS = {"rect", "circle", "ellipse", "polygon", "line", "text", "sprite", "video", "animatedSprite"}
COLORS = re.compile(r"#(?:[a-fA-F0-9]{3}|[a-fA-F0-9]{6}|[a-fA-F0-9]{8})\Z")


def milliseconds():
    return int(timezone.now().timestamp() * 1000)


def number(value, low=0, high=MAX_DURATION):
    if type(value) not in (float, int) or not math.isfinite(value) or not low <= value <= high:
        raise ModuleFailure("invalid_data")
    return value


def points(value, minimum=3):
    if not isinstance(value, list) or not minimum <= len(value) <= 256:
        raise ModuleFailure("invalid_data")
    for point in value:
        execution.fields(point, {"x", "y"}, {"x", "y"})
        number(point["x"], -1e6, 1e6); number(point["y"], -1e6, 1e6)


def color(value, nullable=True):
    if not (nullable and value is None) and (not isinstance(value, str) or not COLORS.fullmatch(value)):
        raise ModuleFailure("invalid_data")


def visual_options(kind, value):
    common = MOVES | {"visible"}
    fields = {
        "circle": {"radius", "fill", "stroke", "strokeWidth"},
        "ellipse": {"width", "height", "fill", "stroke", "strokeWidth"},
        "rect": {"width", "height", "anchor", "fill", "stroke", "strokeWidth"},
        "polygon": {"points", "fill", "stroke", "strokeWidth"},
        "line": {"points", "stroke", "strokeWidth"},
        "text": {"text", "font", "size", "bold", "color", "align", "maxWidth", "anchor", "stroke", "strokeWidth"},
        "sprite": {"width", "height", "anchor"},
        "video": {"width", "height", "anchor", "loop"},
        "animatedSprite": {"width", "height", "anchor", "loop", "clip"},
    }
    execution.fields(value, common | fields[kind])
    required = {"circle": {"radius"}, "ellipse": {"width", "height"}, "rect": {"width", "height"},
                "polygon": {"points"}, "line": {"points", "stroke"}, "text": {"text"}}
    if required.get(kind, set()) - value.keys():
        raise ModuleFailure("invalid_data")
    if kind in ("circle", "ellipse", "rect", "polygon") and not (value.get("fill") or value.get("stroke")):
        raise ModuleFailure("invalid_data")
    for key, item in value.items():
        if key in ("x", "y", "rotation"):
            number(item, -1e6, 1e6)
        elif key in ("scale", "scaleX", "scaleY"):
            number(item, 0, 100)
        elif key == "opacity":
            number(item, 0, 1)
        elif key in ("visible", "bold", "loop"):
            if type(item) is not bool: raise ModuleFailure("invalid_data")
        elif key in ("fill", "stroke", "color"):
            color(item)
        elif key == "points":
            points(item, 2 if kind == "line" else 3)
        elif key == "anchor":
            if isinstance(item, dict):
                execution.fields(item, {"x", "y"}, {"x", "y"})
                number(item["x"], 0, 1); number(item["y"], 0, 1)
            else: number(item, 0, 1)
        elif key in ("text", "font", "clip"):
            if not isinstance(item, str) or len(item) > (2000 if key == "text" else 200):
                raise ModuleFailure("invalid_data")
            if key == "font" and (not item or not all(ch.isalnum() or ch in ' _,\'"-' for ch in item)):
                raise ModuleFailure("invalid_data")
        elif key == "align":
            if item not in ("left", "center", "right"): raise ModuleFailure("invalid_data")
        else:
            number(item, 1 if key == "size" else 0, 1024 if key == "size" else 1000 if key == "strokeWidth" else 1e6)


def effects(value):
    mask = value.get("mask")
    if mask is not None:
        if not isinstance(mask, dict) or mask.get("shape") not in ("rect", "circle", "polygon"):
            raise ModuleFailure("invalid_data")
        shape = mask["shape"]
        required = {"rect": {"width", "height"}, "circle": {"radius"}, "polygon": {"points"}}[shape]
        execution.fields(mask, {"shape"} | required | ({"x", "y"} if shape != "polygon" else set()), {"shape"} | required)
        for key, item in mask.items():
            if key == "points": points(item)
            elif key != "shape": number(item, -1e6 if key in ("x", "y") else 0, 1e6)
    filters = value.get("filters", [])
    if not isinstance(filters, list) or len(filters) > 4: raise ModuleFailure("invalid_data")
    for entry in filters:
        if not isinstance(entry, dict): raise ModuleFailure("invalid_data")
        kind = entry.get("type")
        if kind == "tint":
            execution.fields(entry, {"type", "color"}, {"type", "color"})
            if not isinstance(entry["color"], str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", entry["color"]): raise ModuleFailure("invalid_data")
        else:
            limits = {"brightness": (0, 4), "contrast": (0, 4), "saturation": (0, 4), "hue": (-180, 180), "blur": (0, 16)}
            if not isinstance(kind, str) or kind not in limits: raise ModuleFailure("invalid_data")
            execution.fields(entry, {"type", "value"}, {"type", "value"}); number(entry["value"], *limits[kind])


def source(value, kind, package):
    execution.fields(value, {"path", "frames", "clips", "fps"}, {"path"})
    if not isinstance(value["path"], str) or len(value["path"]) > 500:
        raise ModuleFailure("invalid_data")
    path = str(safe_path(value["path"]))
    protected = [*package.manifest.get("content", {}).get("compendiums", []),
                 *(entry["path"] for entry in package.manifest.get("privateFiles", []))]
    if path.casefold() in {entry.casefold() for entry in protected}:
        raise ModuleFailure("not_found")
    suffix = path.rsplit(".", 1)[-1].lower()
    if suffix not in ({"webm", "mp4", "ogv"} if kind == "video" else {"png", "jpg", "jpeg", "webp", "gif", "avif", "svg"}):
        raise ModuleFailure("invalid_data")
    if kind != "animatedSprite" and set(value) != {"path"}:
        raise ModuleFailure("invalid_data")
    if kind == "animatedSprite":
        frames = value.get("frames")
        if not isinstance(frames, list) or not 1 <= len(frames) <= 512: raise ModuleFailure("invalid_data")
        for frame in frames:
            execution.fields(frame, {"x", "y", "width", "height"}, {"x", "y", "width", "height"})
            for key, item in frame.items():
                if type(item) is not int: raise ModuleFailure("invalid_data")
                number(item, 1 if key in ("width", "height") else 0, 4096)
            if frame["x"] + frame["width"] > 4096 or frame["y"] + frame["height"] > 4096: raise ModuleFailure("invalid_data")
        number(value.get("fps", 24), 1, 60)
        clips = value.get("clips", {})
        if not isinstance(clips, dict) or len(clips) > 32: raise ModuleFailure("invalid_data")
        for name, indexes in clips.items():
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", name) or name in ("__proto__", "prototype", "constructor"):
                raise ModuleFailure("invalid_data")
            if not isinstance(indexes, list) or not 1 <= len(indexes) <= 512 or any(type(index) is not int or not 0 <= index < len(frames) for index in indexes):
                raise ModuleFailure("invalid_data")
    return {**deepcopy(value), "url": f"/api/module-packages/{quote(package.module_id)}/{quote(package.version)}/{package.digest}/{quote(path, safe='/')}"}


def definition(who, module_id, value):
    from gravewright.audio.models import Track
    from gravewright.maps.models import Scene, SceneLevel
    execution.bounded(value, MAX_BYTES)
    execution.fields(value, {"sceneId", "levelId", "duration", "objects", "sounds", "spatial"}, {"sceneId", "duration"})
    scene_id = execution.identifier(value["sceneId"])
    scene = Scene.objects.filter(pk=scene_id, campaign_id=who.campaign_id).first()
    if scene is None: raise ModuleFailure("not_found")
    level_id = value.get("levelId")
    if level_id is not None and not SceneLevel.objects.filter(pk=execution.identifier(level_id), scene=scene).exists():
        raise ModuleFailure("not_found")
    number(value["duration"], 1, MAX_DURATION)
    objects, sounds = value.get("objects", []), value.get("sounds", [])
    if not isinstance(objects, list) or not isinstance(sounds, list) or not objects and not sounds:
        raise ModuleFailure("invalid_data")
    if len(objects) > MAX_OBJECTS or len(sounds) > MAX_SOUNDS: raise ModuleFailure("limit")
    selected = ModuleSet.objects.get(campaign_id=who.campaign_id)
    package = Package.objects.get(module_id=module_id, version=selected.modules[module_id])
    result, names = deepcopy(value), set()
    limits = CONTRACT["modules"]["limits"]
    counts = {"tracks": 0, "media": 0, "videos": 0, "filters": 0}
    result.update(sceneId=str(scene.pk), levelId=str(execution.identifier(level_id)) if level_id else None,
                  objects=deepcopy(objects), sounds=deepcopy(sounds))
    if "spatial" in value:
        if "levelId" in value or not objects: raise ModuleFailure("invalid_data")
        from .spatial_presentations import validate
        result["spatial"] = validate(value["spatial"], scene)
    for obj in result["objects"]:
        execution.fields(obj, {"id", "kind", "options", "source", "keyframes", "at", "until", "mask", "filters"}, {"id", "kind", "options"})
        name = execution.name(obj["id"])
        if name in names or not isinstance(obj["kind"], str) or obj["kind"] not in KINDS: raise ModuleFailure("invalid_data")
        names.add(name)
        visual_options(obj["kind"], obj["options"]); effects(obj)
        counts["filters"] += len(obj.get("filters", []))
        start = number(obj.get("at", 0), 0, value["duration"])
        until = number(obj.get("until", value["duration"]), start, value["duration"])
        if start == until: raise ModuleFailure("invalid_data")
        if obj["kind"] in ("sprite", "video", "animatedSprite"):
            counts["media"] += 1
            counts["videos"] += obj["kind"] == "video"
            obj["source"] = source(obj.get("source"), obj["kind"], package)
            if obj["options"].get("clip") not in (None, *obj["source"].get("clips", {}).keys()):
                raise ModuleFailure("invalid_data")
        elif "source" in obj: raise ModuleFailure("invalid_data")
        if "keyframes" in obj:
            counts["tracks"] += 1
            frames, last = obj["keyframes"], -1
            if not isinstance(frames, list) or not 2 <= len(frames) <= (63 if start else 64): raise ModuleFailure("invalid_data")
            used = set()
            for frame in frames:
                execution.fields(frame, MOVES | {"at", "easing"}, {"at"})
                at = number(frame["at"], 0, until - start)
                easing = frame.get("easing", "linear")
                if at <= last or not isinstance(easing, str) or easing not in CURVES: raise ModuleFailure("invalid_data")
                last = at
                moves = {key: item for key, item in frame.items() if key in MOVES}
                if not moves: raise ModuleFailure("invalid_data")
                visual_options("sprite", moves); used.update(moves)
            if frames[0]["at"] != 0 or used - frames[0].keys(): raise ModuleFailure("invalid_data")
    if (counts["tracks"] > min(limits["renderTimelineTracks"], limits["renderAnimations"])
            or counts["media"] > min(limits["renderMedia"], limits["renderSprites"])
            or counts["videos"] > limits["renderVideos"] or counts["filters"] > limits["renderFilters"]):
        raise ModuleFailure("limit")
    for sound in result["sounds"]:
        execution.fields(sound, {"trackId", "at", "until", "gain", "loop"}, {"trackId"})
        track = Track.objects.filter(pk=execution.identifier(sound["trackId"]), campaign_id=who.campaign_id).first()
        if track is None: raise ModuleFailure("not_found")
        start = number(sound.get("at", 0), 0, value["duration"])
        if number(sound.get("until", value["duration"]), start, value["duration"]) == start: raise ModuleFailure("invalid_data")
        number(sound.get("gain", track.volume), 0, 1)
        if "loop" in sound and type(sound["loop"]) is not bool: raise ModuleFailure("invalid_data")
        sound.update(trackId=str(track.pk), src=f"/game/audio/{track.pk}", channel="sfx" if track.kind == "effect" else track.kind,
                     gain=sound.get("gain", track.volume))
    execution.bounded(result, MAX_BYTES)
    return result, package.version


def effective(row, now=None):
    now = milliseconds() if now is None else now
    state = row.state
    # Readiness is a preparation decision, unaffected by later pause/resume references.
    prepared = all(row.ready.get(user) is True for user in row.expected)
    deadline = row.definition.get("prepareUntil", row.starts_at)
    if row.policy == "cancel" and now >= deadline and not prepared:
        state = "cancelled"
    position = min(row.definition["duration"], row.position + (max(0, now - row.starts_at) if state == "playing" else 0))
    if state == "playing" and position >= row.definition["duration"]: state = "finished"
    return state, position


def receives(row, who, *, playback=True):
    from .live import Reader
    if not Reader(who).receives(row.audience): return False
    if who.role == "gm": return True
    from gravewright.maps.audience import destination
    from gravewright.maps.levels import bind
    scene = destination(who)
    if scene is None or str(scene.pk) != row.definition["sceneId"] or scene.visibility != "players": return False
    bind(scene, who)
    if "spatial" in row.definition:
        from .spatial_presentations import candidate
        return candidate(row.definition, who, scene)
    return (str(scene._level_id) if scene._level_id else None) == row.definition.get("levelId")


def active(campaign_id):
    rows = list(Presentation.objects.filter(campaign_id=campaign_id, expires_at__gt=timezone.now()).order_by("created_at"))
    if not rows: return []
    selected = ModuleSet.objects.filter(campaign_id=campaign_id).values_list("modules", flat=True).first() or {}
    from .live import running
    enabled = running(campaign_id)
    return [row for row in rows
            if row.module_id in enabled and selected.get(row.module_id) == row.package_version]


def project(row, who, now=None):
    now = milliseconds() if now is None else now
    state, position = effective(row, now)
    result = {"id": str(row.pk), "module": row.module_id, "definition": deepcopy(row.definition), "state": state,
              "revision": row.revision, "startsAt": row.starts_at, "position": row.position,
              "currentPosition": position, "serverTime": now, "lateJoin": row.late_join,
              "onUnready": row.policy, "prepareUntil": row.definition.get("prepareUntil", row.starts_at),
              "prepared": all(row.ready.get(user) is True for user in row.expected),
              "canAcknowledge": who.role != "streamer" and str(who.user_id) in row.expected and str(who.user_id) not in row.ready}
    result["definition"].pop("prepareUntil", None)
    if "spatial" in row.definition:
        from .spatial_presentations import project as spatial_project
        projected = spatial_project(row.definition, who)
        result["projection"] = projected["projection"]
        result["definition"]["levelId"] = projected["levelId"]
        result["definition"].pop("spatial", None)
        if not projected["projection"]["visible"]:
            result["definition"].update(objects=[], sounds=[])
    if who.role == "gm":
        from .live import public_audience
        result.update(audience=public_audience(row.audience), preparation={"expected": len(row.expected),
                      "ready": sum(row.ready.get(user) is True for user in row.expected),
                      "failed": sum(row.ready.get(user) is False for user in row.expected)})
    return result


def state(who):
    with scope():
        return [project(row, who) for row in active(who.campaign_id) if receives(row, who)]


def follows_board(campaign_id):
    now = milliseconds()
    rows = Presentation.objects.filter(campaign_id=campaign_id, expires_at__gt=timezone.now(), state__in=("playing", "paused"))
    # Do not load visual descriptions or keep every movement refreshing a finished
    # effect merely because its retry record remains available for a day.
    for status, starts, position, duration, policy, deadline, expected, ready in rows.values_list(
            "state", "starts_at", "position", "definition__duration", "policy", "definition__prepareUntil", "expected", "ready"):
        if policy == "cancel" and now >= deadline and not all(ready.get(user) is True for user in expected): continue
        if status == "paused" or position + max(0, now - starts) < duration: return True
    return False


def delivers_track(track, who):
    with scope():
        return any(receives(row, who) and effective(row)[0] not in ("cancelled", "finished") and
                   any(sound["trackId"] == str(track.pk) for sound in row.definition.get("sounds", [])) and
                   ("spatial" not in row.definition or project(row, who)["projection"]["visible"])
                   for row in active(who.campaign_id))


def command(who, module_id, data):
    """Called under the campaign lock; retries never duplicate or silently refresh a write."""
    action = data.get("action")
    common = {"action", "requestId", "moduleSetRevision"}
    shapes = {"play": ({"definition", "options"}, {"definition"}),
              "ready": ({"id", "ready"}, {"id", "ready"}),
              "pause": ({"id", "expectedRevision"}, {"id", "expectedRevision"}),
              "resume": ({"id", "expectedRevision"}, {"id", "expectedRevision"}),
              "cancel": ({"id", "expectedRevision"}, {"id", "expectedRevision"})}
    if not isinstance(action, str) or action not in shapes: raise ModuleFailure("invalid_data")
    allowed, required = shapes[action]
    execution.fields(data, common | allowed, {"action", "requestId"} | required)
    request_id = execution.identifier(data["requestId"])
    if who.role != "gm" and action != "ready" or who.role == "streamer": raise ModuleFailure("permission_denied")
    payload = {key: item for key, item in data.items() if key != "moduleSetRevision"}
    execution.bounded(payload, MAX_BYTES + 4096)
    now = timezone.now()
    PresentationReceipt.objects.filter(campaign_id=who.campaign_id, created_at__lt=now - RETENTION).delete()
    Presentation.objects.filter(campaign_id=who.campaign_id, expires_at__lte=now).delete()
    receipt = PresentationReceipt.objects.filter(campaign_id=who.campaign_id, module_id=module_id, request_id=request_id).first()
    if receipt:
        if receipt.user_id != who.user_id or not execution.same(receipt.payload, payload): raise ModuleFailure("conflict")
        if receipt.invalidated: raise ModuleFailure("stale_context")
        if action == "ready":
            existing = Presentation.objects.filter(pk=execution.identifier(data["id"]), campaign_id=who.campaign_id, module_id=module_id).first()
            if existing is None or not receives(existing, who): raise ModuleFailure("not_found")
        return receipt.result
    if PresentationReceipt.objects.filter(campaign_id=who.campaign_id).count() >= 4096: raise ModuleFailure("limit")
    if action == "play":
        options = data.get("options", {})
        execution.fields(options, {"audience", "preparationMs", "onUnready", "lateJoin"})
        preparation = number(options.get("preparationMs", 1000), 100, MAX_PREPARATION)
        if options.get("onUnready", "start") not in ("start", "cancel") or options.get("lateJoin", "seek") not in ("seek", "restart", "skip"):
            raise ModuleFailure("invalid_data")
        rows = active(who.campaign_id)
        playing = [row for row in rows if effective(row)[0] not in ("cancelled", "finished")]
        if len(playing) >= 16 or sum(row.module_id == module_id for row in playing) >= 4 or len(rows) >= 128: raise ModuleFailure("limit")
        cleaned, version = definition(who, module_id, data["definition"])
        from .live import clean_audience
        starts = milliseconds() + int(preparation)
        cleaned["prepareUntil"] = starts
        row = Presentation(campaign_id=who.campaign_id, module_id=module_id, package_version=version,
                           definition=cleaned, audience=clean_audience(options.get("audience"), who.campaign_id),
                           starts_at=starts, expires_at=now + RETENTION, policy=options.get("onUnready", "start"),
                           late_join=options.get("lateJoin", "seek"))
        people = list(Membership.objects.filter(campaign_id=who.campaign_id, user__is_active=True).exclude(role="streamer"))
        if len(people) > 100: raise ModuleFailure("limit")
        row.expected = [str(person.user_id) for person in people if receives(row, person)]
    else:
        row = Presentation.objects.filter(pk=execution.identifier(data["id"]), campaign_id=who.campaign_id, module_id=module_id).first()
        if row is None or not receives(row, who): raise ModuleFailure("not_found")
        current, position = effective(row)
        if action == "ready":
            if type(data["ready"]) is not bool: raise ModuleFailure("invalid_data")
            if str(who.user_id) not in row.expected: raise ModuleFailure("permission_denied")
            if milliseconds() >= row.definition.get("prepareUntil", row.starts_at):
                raise ModuleFailure("stale_context", "The presentation preparation deadline passed.")
            if str(who.user_id) in row.ready:
                raise ModuleFailure("conflict", "This participant already acknowledged preparation.")
            row.ready[str(who.user_id)] = data["ready"]
        else:
            if type(data["expectedRevision"]) is not int or data["expectedRevision"] != row.revision: raise ModuleFailure("conflict")
            if current in ("cancelled", "finished"): raise ModuleFailure("stale_context")
            if action == "pause" and current != "playing" or action == "resume" and current != "paused": raise ModuleFailure("conflict")
            row.position = position
            row.state = {"pause": "paused", "resume": "playing", "cancel": "cancelled"}[action]
            row.starts_at = max(milliseconds() + 250, row.definition.get("prepareUntil", 0)) if action == "resume" else milliseconds()
            row.revision += 1
    row.save()
    result = {"id": str(row.pk), "ready": data["ready"], "acceptedAt": milliseconds()} if action == "ready" else project(row, who)
    PresentationReceipt.objects.create(campaign_id=who.campaign_id, module_id=module_id, request_id=request_id,
                                       user_id=who.user_id, payload=payload, result=result)
    from gravewright.realtime.dispatch import live_changed
    live_changed(who.campaign_id)
    return result


@require_http_methods(["GET", "POST"])
@authenticated
@explained
def call(request, table_id, module_id):
    from .views import identity
    received = milliseconds()
    if request.method == "GET":
        if len(request.GET.get("question", "")) > 2000: raise ModuleFailure("limit")
        try: data = json.loads(request.GET.get("question", "{}"))
        except (ValueError, TypeError): raise ModuleFailure("invalid_data") from None
        execution.fields(data, {"action", "moduleSetRevision"}, {"action", "moduleSetRevision"})
        identity(request, table_id, module_id, data)
        who = execution.membership(table_id, request.user.pk)
        if data["action"] == "clock": value = {"receivedAt": received, "sentAt": milliseconds()}
        elif data["action"] == "list": value = [row for row in state(who) if row["module"] == module_id]
        else: raise ModuleFailure("invalid_data")
    else:
        data = read_json(request)
        if not isinstance(data, dict): raise ModuleFailure("invalid_data")
        with transaction.atomic():
            Campaign.objects.select_for_update().filter(pk=table_id).first()
            identity(request, table_id, module_id, data)
            who = execution.membership(table_id, request.user.pk, write=True)
            value = command(who, module_id, data)
    return JsonResponse({"value": value}, headers={"Cache-Control": "no-store"})
