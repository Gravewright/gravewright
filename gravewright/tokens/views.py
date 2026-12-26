import json

from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET, require_http_methods

from gravewright.journals.services import JournalError, member
from gravewright.maps.services import MapError

from . import death_markers, services


@require_GET
def state(request, campaign_id, map_id):
    if not request.user.is_authenticated:
        raise Http404
    try:
        return JsonResponse(services.state(campaign_id, request.user.pk, map_id))
    except JournalError, MapError:
        raise Http404 from None


@require_http_methods(["GET", "POST"])
def death_marker_preference(request, campaign_id):
    """The campaign's death mark: every member reads it, only the GM chooses it."""
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=403)
    try:
        if request.method == "POST":
            try:
                if len(request.body) > 4096:
                    raise ValueError()
                payload = json.loads(request.body)
                if not isinstance(payload, dict) or set(payload) != {"icon", "requestId"}:
                    raise ValueError()
            except (ValueError, UnicodeError, RecursionError):
                raise MapError("Choose one of the available marks.", "invalid_data") from None
            result = death_markers.choose(campaign_id, request.user.pk, payload["icon"], payload["requestId"])
        else:
            member(campaign_id, request.user.pk)
            result = death_markers.preference(campaign_id)
    except (JournalError, MapError) as error:
        denied = error.code in ("forbidden", "not_a_member")
        return JsonResponse({"error": error.code, "message": str(error)}, status=403 if denied else 400)
    response = JsonResponse(result)
    response["Cache-Control"] = "private, no-store"
    return response
