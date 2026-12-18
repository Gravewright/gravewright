"""HTTP adapters for the private raster lab."""
import json

from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods, require_GET
from gravewright.journals.services import JournalError
from .services import MapError
from . import wall_training as service


def response(request, work):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentication required.'}, status=403)
    try:
        result = work()
        result = result if isinstance(result, HttpResponse) else JsonResponse(result)
        result['Cache-Control'] = 'private, no-store'
        return result
    except (MapError, JournalError) as error:
        code = getattr(error, 'code', '')
        return JsonResponse({'error': str(error), 'code': code}, status=409 if code == 'conflict' else 403 if code == 'forbidden' else 400)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return JsonResponse({'error': 'Invalid wall training sample.'}, status=400)


@require_http_methods(['GET', 'POST'])
def dataset(request, map_id):
    def work():
        if request.method == 'GET':
            return service.state(map_id, request.user.pk)
        if len(request.body) > 65536:
            raise MapError('Invalid wall training sample.')
        return service.command(map_id, request.user.pk, json.loads(request.body))
    return response(request, work)


@require_GET
def image(request, map_id):
    return response(request, lambda: HttpResponse(service.image_bytes(map_id, request.user.pk), content_type='image/png'))


@require_GET
def preview(request, map_id):
    return response(request, lambda: service.preview(map_id, request.user.pk, int(request.GET.get('size', '32')), int(request.GET.get('version', '0'))))
