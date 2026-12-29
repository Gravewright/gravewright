"""Chat cards a module publishes for the member who is using it.

The message keeps the card's title and text, so it stays readable when the module is
turned off. Its buttons name actions; each reader's browser runs the one the module
registered there (``api.chat.action``), because code cannot travel in a message.
"""
import json
import mimetypes
import re
import uuid

from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from gravewright.accounts.services import AuthError
from gravewright.accounts.views import read_json
from gravewright.campaigns.models import Membership
from gravewright.campaigns.read_scope import scope as read_scope
from gravewright.campaigns.views import authenticated
from gravewright.journals.services import JournalError, identifier, member, writable
from gravewright.maps.services import MapError

from .models import ModuleSet, Package
from .packages import ModuleFailure, explained, host, safe_path

MAX_BUTTONS = 6
MAX_BUTTON_DATA = 2048
ACTION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", re.ASCII)
READERS = {"gm", "player", "everyone"}


def text(value, limit, name, *, required=False):
    if value is None and not required:
        return ""
    if not isinstance(value, str) or len(value.strip()) > limit or required and not value.strip():
        raise ModuleFailure("invalid_data", f"The card's {name} takes up to {limit} characters.")
    return value.strip()


def clean_button(value):
    if not isinstance(value, dict) or set(value) - {"label", "action", "data", "for"}:
        raise ModuleFailure("invalid_data", "Invalid card button.")
    action, reader = value.get("action"), value.get("for", "everyone")
    if not isinstance(action, str) or not ACTION.fullmatch(action) or reader not in READERS:
        raise ModuleFailure("invalid_data", "Invalid card button.")
    try:
        if len(json.dumps(value.get("data"), allow_nan=False)) > MAX_BUTTON_DATA:
            raise ModuleFailure("limit", "The data of a card button takes at most 2 KB.")
    except (TypeError, ValueError, RecursionError):
        raise ModuleFailure("invalid_data", "Invalid card button.") from None
    return {"label": text(value.get("label"), 60, "button label", required=True), "action": action,
            "data": value.get("data"), "for": reader}


def installed(campaign_id, module_id):
    version = (ModuleSet.objects.filter(campaign_id=campaign_id).values_list("modules", flat=True).first()
               or {}).get(module_id)
    return Package.objects.filter(module_id=module_id, version=version, revoked=False).first() if version else None


def clean_image(value, who, module_id):
    """A picture of the package, or of an actor or token this member can read."""
    if value is None:
        return None
    if isinstance(value, str):
        path = str(safe_path(value))
        if not (mimetypes.guess_type(path)[0] or "").startswith("image/"):
            raise ModuleFailure("invalid_data", "The card's image is not a picture.")
        host().verify_installed(installed(who.campaign_id, module_id), path)
        return {"asset": path}
    if not isinstance(value, dict) or len(value) != 1 or set(value) - {"actor", "token"}:
        raise ModuleFailure("invalid_data", "Unknown card image.")
    (kind, target), = value.items()
    if kind == "actor":
        from gravewright.actors.services import get
        get(target, who)
    else:
        from gravewright.tokens.services import get
        get(target, who)
    return {kind: str(identifier(target))}


def clean_style(value, who, module_id):
    """A stylesheet of the package; each reader's page loads it for this card only."""
    if value is None:
        return None
    path = str(safe_path(value)) if isinstance(value, str) else ""
    if not path.endswith(".css"):
        raise ModuleFailure("invalid_data", "The card's style is a CSS file of the package.")
    host().verify_installed(installed(who.campaign_id, module_id), path)
    return path


def recipients(value, who):
    """The chat visibility and readers of a card audience; None means everyone."""
    if value in (None, "everyone"):
        return "public", None
    members = Membership.objects.filter(campaign_id=who.campaign_id, user__is_active=True)
    readers = set(members.filter(role="gm").values_list("user_id", flat=True)) | {who.user_id}
    if value == "gm":
        return "gm", readers
    if not isinstance(value, dict) or set(value) != {"players"} or not isinstance(value["players"], list):
        raise ModuleFailure("invalid_data", "Unknown card audience.")
    chosen = {identifier(entry) for entry in value["players"]}
    found = set(members.filter(user_id__in=chosen).values_list("user_id", flat=True))
    if not chosen or {str(pk) for pk in found} != {str(pk) for pk in chosen}:
        raise ModuleFailure("not_found", "A player of the card's audience is not at this table.")
    return "whisper", readers | found


def publish(campaign_id, user_id, module_id, payload, request_id):
    """Post one card as this member; retrying the same request answers the first message."""
    from gravewright.chat.context import scene_for
    from gravewright.chat.models import Message, Recipient
    from gravewright.chat.services import consume_limit, public_message
    from gravewright.realtime.dispatch import changed, message as deliver
    if not isinstance(payload, dict) or set(payload) - {"title", "text", "image", "buttons", "audience", "sceneId", "style"}:
        raise ModuleFailure("invalid_data", "Unknown card field.")
    title = text(payload.get("title"), 120, "title")
    body = text(payload.get("text"), 1800, "text")
    if not title and not body:
        raise ModuleFailure("invalid_data", "A card needs a title or a text.")
    buttons = payload.get("buttons") or []
    if not isinstance(buttons, list) or len(buttons) > MAX_BUTTONS:
        raise ModuleFailure("limit", f"A card takes at most {MAX_BUTTONS} buttons.")
    buttons = [clean_button(row) for row in buttons]
    with transaction.atomic():
        who = Membership.objects.select_for_update().select_related("user", "campaign").get(
            pk=member(campaign_id, user_id).pk)
        writable(who)
        previous = Message.objects.filter(campaign_id=campaign_id, author_id=user_id, request_id=request_id).first()
        if previous:
            return public_message(previous)
        image = clean_image(payload.get("image"), who, module_id)
        style = clean_style(payload.get("style"), who, module_id)
        visibility, readers = recipients(payload.get("audience"), who)
        scene = scene_for(who, payload.get("sceneId"))
        consume_limit(who)
        row = Message.objects.create(
            campaign_id=campaign_id, author=who.user, author_name=who.user.name, scene=scene,
            text="\n".join(filter(None, (title, body))), visibility=visibility, request_id=request_id,
            metadata={"card": {"module": module_id, "title": title, "text": body, "buttons": buttons, "image": image,
                               "style": style}})
        if readers is not None:
            Recipient.objects.bulk_create([Recipient(message=row, user_id=pk) for pk in readers])
        deliver(campaign_id, row.pk)
        changed(campaign_id, user_id, "chat", "send", request_id)
        return public_message(row)


@require_POST
@authenticated
@explained
def call(request, table_id, module_id):
    from .views import identity
    data = read_json(request)
    if not isinstance(data, dict) or set(data) != {"payload", "requestId", "moduleSetRevision"}:
        raise ModuleFailure("invalid_data")
    identity(request, table_id, module_id, data)
    try:
        value = publish(table_id, request.user.pk, module_id, data["payload"], uuid.UUID(str(data["requestId"])))
    except ModuleFailure:
        raise
    except (JournalError, MapError) as error:
        code = {"not_found": "not_found", "invalid_input": "invalid_data"}.get(error.code, "permission_denied")
        raise ModuleFailure(code, str(error)) from None
    except AuthError as error:
        code = {"too_many_messages": "limit", "invalid_scene": "not_found"}.get(error.code, "invalid_data")
        raise ModuleFailure(code) from None
    except ValueError:
        raise ModuleFailure("invalid_data") from None
    return JsonResponse({"value": value})


@require_GET
@read_scope()
def image(request, table_id, message_id):
    """The picture of a card, for those who can read its message."""
    from gravewright.chat.context import readable
    from gravewright.chat.models import Message
    from .live import picture
    if not request.user.is_authenticated:
        raise Http404
    try:
        who = member(table_id, request.user.pk)
        row = Message.objects.filter(pk=message_id, campaign_id=table_id, deleted=False).first()
        card = row.metadata.get("card") if row else None
        if (not card or not card.get("image") or not readable(table_id, who.user_id, row.scene_id)
                or row.visibility != "public" and not row.recipients.filter(user_id=who.user_id).exists()):
            raise Http404
        if "asset" not in card["image"]:
            return picture(card["image"])
        package, path = installed(table_id, card["module"]), card["image"]["asset"]
        if package is None:
            raise Http404
        response = HttpResponse(host().verify_installed(package, path), content_type=mimetypes.guess_type(path)[0])
    except (JournalError, MapError, ModuleFailure):
        raise Http404 from None
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
