"""Native dice palette preferences; role checks live in the domain service."""
import json
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from gravewright.maps.services import MapError
from . import preferences


@require_http_methods(['GET', 'POST'])
def tray_preferences(request, campaign_id):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentication required.'}, status=403)
    try:
        if request.method == 'POST':
            try:
                if len(request.body) > 4096:
                    raise ValueError()
                payload = json.loads(request.body)
            except (ValueError, UnicodeError, RecursionError):
                raise MapError('Invalid dice tray preferences.') from None
            result = preferences.update(campaign_id, request.user.pk, payload)
        else:
            result = preferences.state(campaign_id, request.user.pk)
    except MapError as error:
        return JsonResponse({'error': error.code, 'message': str(error)},
                            status={'forbidden': 403, 'conflict': 409}.get(error.code, 400))
    response = JsonResponse(result)
    response['Cache-Control'] = 'private, no-store'
    return response
