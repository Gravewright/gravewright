import json
import uuid
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.core.files.storage import default_storage
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST
from gravewright.campaigns.models import Campaign
from gravewright.journals.services import JournalError, member
from . import services, tiling
from .models import Scene, Tile, SceneNavigation
from gravewright.administration.configuration import runtime


def notify(campaign_id):
    async_to_sync(get_channel_layer().group_send)(
        f"table.{campaign_id.hex}", {"type": "room.maps"}
    )


@require_POST
def empty(request, campaign_id):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=403)
    from . import empty_maps
    try:
        payload = json.loads(request.body)
        result = empty_maps.create(campaign_id, request.user.pk, payload)
        return JsonResponse(result, status=201)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid empty map settings."}, status=400)
    except (services.MapError, JournalError) as error:
        return JsonResponse({"error": str(error)}, status=400)


@require_POST
def upload(request, campaign_id):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=403)
    stored = []
    try:
        who = member(campaign_id, request.user.pk)
        services.manage(who)
        name = services.title(request.POST.get("name"))
        try:
            raw_settings = json.loads(request.POST.get("settings", "{}"))
        except json.JSONDecodeError:
            raise services.MapError("Invalid scene settings.") from None
        options = services.settings(raw_settings)
        visibility = raw_settings.get("visibility", "players")
        if visibility not in ("players", "gm"):
            raise services.MapError("Invalid visibility.")
        target = services.folder(raw_settings.get("groupId"), who)
        from . import layers
        try:
            placement = layers.destination(json.loads(request.POST['layer']), who) if 'layer' in request.POST else None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise services.MapError("Invalid map layer.") from None
        incoming = request.FILES.get("map")
        if incoming is None or incoming.size > runtime.MAP_UPLOAD_MAX_BYTES:
            raise services.MapError("Choose a map image within the configured upload limit.")
        tiles = []

        def save_tile(lod, x, y, content):
            path = default_storage.save(
                "maps/tiles/" + uuid.uuid4().hex + ".webp", content
            )
            stored.append(path)
            tiles.append(Tile(lod=lod, x=x, y=y, file=path, byte_size=content.size))

        width, height, max_lod = tiling.generate_pyramid(incoming, save_tile)
        with transaction.atomic():
            Campaign.objects.select_for_update().get(pk=campaign_id)
            who = member(campaign_id, request.user.pk)
            services.manage(who)
            target = services.folder(raw_settings.get("groupId"), who)
            row = Scene.objects.create(
                campaign_id=campaign_id,
                name=name,
                folder=target,
                visibility=visibility,
                width=width,
                height=height,
                max_lod=max_lod,
                settings=options,
            )
            for tile in tiles:
                tile.scene = row
            Tile.objects.bulk_create(tiles)
            if placement:
                layers.attach(row, placement, who)
            if request.POST.get("activate") == "true":
                from .audience import broadcast
                broadcast(who, row)
            SceneNavigation.objects.update_or_create(
                membership=who,
                defaults={"scene": None if request.POST.get("activate") == "true" else row},
            )
        stored.clear()
        notify(campaign_id)
        return JsonResponse(services.view(row, relationships=True), status=201)
    except (services.MapError, JournalError) as error:
        return JsonResponse({"error": str(error)}, status=400)
    finally:
        for path in stored:
            default_storage.delete(path)


def authorized(request, map_id):
    if not request.user.is_authenticated:
        raise Http404
    row = Scene.objects.filter(pk=map_id).first()
    if row is None:
        raise Http404
    try:
        return services.scene(map_id, member(row.campaign_id, request.user.pk))
    except services.MapError, JournalError:
        raise Http404 from None


@require_GET
def hexes(request, map_id):
    """Regions and places of a map; only the GM may read them."""
    from . import hexcrawl
    row = authorized(request, map_id)
    try:
        response = JsonResponse(hexcrawl.view(row, member(row.campaign_id, request.user.pk)))
    except services.MapError:
        raise Http404 from None
    response["Cache-Control"] = "private, no-store"
    return response


@require_GET
def travel(request, map_id):
    """The journey over a map, with what this member knows of its costs."""
    from .travel import view
    row = authorized(request, map_id)
    response = JsonResponse(view(row, member(row.campaign_id, request.user.pk)))
    response["Cache-Control"] = "private, no-store"
    return response


@require_GET
def manifest(request, map_id):
    response = JsonResponse(services.manifest(authorized(request, map_id)))
    response["Cache-Control"] = "private, no-store"
    return response


@require_GET
def tile(request, map_id, lod, x, y):
    row = authorized(request, map_id)
    if 'floor' in request.GET and request.GET['floor'] != str(getattr(row, '_level_id', None) or ''):
        raise Http404
    item = Tile.objects.filter(scene=row, lod=lod, x=x, y=y).first()
    if item is None:
        raise Http404
    if getattr(row, '_level_id', None):
        # The original raster belongs to the implicit base floor. Other floors use
        # their own authenticated image placements in the same coordinate space.
        from io import BytesIO
        from PIL import Image
        content = BytesIO()
        Image.new('RGBA', (row.tile_size, row.tile_size)).save(content, 'PNG')
        return HttpResponse(content.getvalue(), content_type='image/png', headers={'Cache-Control': 'private, no-store'})
    from . import fog
    try:
        cover = fog.over(row, member(row.campaign_id, request.user.pk))
        masked = fog.tile(cover, item, row.tile_size) if cover else None
        response = (FileResponse(item.file.open("rb"), content_type="image/webp") if masked is None
                    else HttpResponse(masked, content_type="image/webp"))
    except FileNotFoundError:
        raise Http404 from None
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_GET
def state(request, campaign_id):
    if not request.user.is_authenticated:
        raise Http404
    try:
        return JsonResponse(services.state(campaign_id, request.user.pk))
    except services.MapError, JournalError:
        raise Http404 from None


@require_GET
def cross_level_raster(request, map_id):
    from gravewright.campaigns.read_scope import scope
    from . import cross_level_raster as cutouts
    with scope():
        row = authorized(request, map_id)
        who = member(row.campaign_id, request.user.pk)
        found = cutouts.context(row, who)
        if (found is None or request.GET.get('floor') != str(row._level_id)
                or request.GET.get('v') != found[2]):
            raise Http404
        try:
            image = cutouts.render(row, who)
        except (services.MapError, FileNotFoundError):
            raise Http404 from None
    return HttpResponse(image, content_type='image/png', headers={
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


@require_GET
def automation(request, map_id):
    """Recent object blueprint runs for the scene's game masters only."""
    from .blueprint_runtime import automation_doors, automation_memory, automation_paused, automation_runs, automation_variables
    from .blueprint_delays import pending_delays

    row = authorized(request, map_id)
    try:
        services.manage(member(row.campaign_id, request.user.pk))
    except services.MapError, JournalError:
        raise Http404 from None
    response = JsonResponse({"sceneId": str(row.pk), "paused": automation_paused(row),
                             "doors": automation_doors(row), "runs": automation_runs(row),
                             "variables": automation_variables(row), "memory": automation_memory(row),
                             "delays": pending_delays(row)})
    response["Cache-Control"] = "private, no-store"
    return response


@require_GET
def automation_network(request, map_id):
    from . import blueprint_network
    row = authorized(request, map_id)
    try:
        result = blueprint_network.state(row.campaign_id, request.user.pk, row.pk)
    except (services.MapError, JournalError):
        raise Http404 from None
    response = JsonResponse(result)
    response["Cache-Control"] = "private, no-store"
    return response


@require_POST
def automation_network_element(request, map_id, element_id):
    from . import blueprint_network
    row = authorized(request, map_id)
    try:
        if len(request.body) > 1024 * 1024:
            raise services.MapError("The scene network command is too large.")
        result = blueprint_network.save(row.campaign_id, request.user.pk, row.pk, element_id, json.loads(request.body))
        response = JsonResponse(result)
    except (ValueError, UnicodeDecodeError, RecursionError):
        response = JsonResponse({"error": "Invalid scene network command."}, status=400)
    except (services.MapError, JournalError) as error:
        code = getattr(error, "code", "invalid_input")
        response = JsonResponse({"error": str(error), "code": code}, status={"conflict": 409, "forbidden": 403, "not_found": 404}.get(code, 400))
    response["Cache-Control"] = "private, no-store"
    return response


@require_GET
def layers(request, map_id):
    from .objects import layer_state

    row = authorized(request, map_id)
    response = JsonResponse(layer_state(row, member(row.campaign_id, request.user.pk)))
    response["Cache-Control"] = "private, no-store"
    return response
