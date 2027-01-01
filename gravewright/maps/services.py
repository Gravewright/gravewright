"""Campaign-scoped scenes and publication commands, independent of HTTP/Channels."""

import math
import re
from django.conf import settings as django_settings
from django.db import transaction
from gravewright.accounts.models import UserPreference
from gravewright.campaigns.models import Campaign
from gravewright.journals.services import member, identifier
from .hexgrid import GRID_TYPES
from .models import Scene, Folder, Broadcast, Receipt, SceneNavigation

DEFAULTS = {
    "gridType": "square",
    "gridSize": 70,
    "gridOffsetX": 0,
    "gridOffsetY": 0,
    "imageScale": 1,
    "measureValue": 1,
    "measureUnit": "",
    "gridVisible": True,
    "gridColor": "#79d9c0",
    "gridOpacity": 0.4,
}


class MapError(Exception):
    def __init__(self, message, code="invalid_input"):
        super().__init__(message)
        self.code = code


def title(value, limit=120):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise MapError(f"Use a name with 1 to {limit} characters.")
    return value.strip()


def color(value):
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise MapError("Invalid color.")
    return value


def settings(raw, previous=None):
    if not isinstance(raw, dict):
        raise MapError("Invalid scene settings.")
    result = {**DEFAULTS, **(previous or {})}
    for key, low, high in [
        ("gridSize", 1, 10000),
        ("gridOffsetX", -1000000, 1000000),
        ("gridOffsetY", -1000000, 1000000),
        ("imageScale", 0.01, 100),
        ("measureValue", 0.0001, 1000000),
        ("gridOpacity", 0, 1),
    ]:
        if key not in raw:
            continue
        value = raw[key]
        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or not low <= value <= high
        ):
            raise MapError(f"Invalid {key}.")
        result[key] = value
    if "gridType" in raw:
        if raw["gridType"] not in GRID_TYPES:
            raise MapError("Invalid grid type.")
        result["gridType"] = raw["gridType"]
    if "measureUnit" in raw:
        if not isinstance(raw["measureUnit"], str) or len(raw["measureUnit"]) > 24:
            raise MapError("Invalid measurement unit.")
        result["measureUnit"] = raw["measureUnit"].strip()
    if "gridColor" in raw:
        result["gridColor"] = color(raw["gridColor"])
    if "gridVisible" in raw:
        if type(raw["gridVisible"]) is not bool:
            raise MapError("Invalid grid visibility.")
        result["gridVisible"] = raw["gridVisible"]
    if "playerNavigation" in raw:
        if type(raw["playerNavigation"]) is not bool:
            raise MapError("Invalid player navigation.")
        result["playerNavigation"] = raw["playerNavigation"]
    if "initialView" in raw:
        value = raw["initialView"]
        if value is None:
            result.pop("initialView", None)
        elif (
            not isinstance(value, dict)
            or any(
                type(value.get(k)) not in (int, float) or not math.isfinite(value[k])
                for k in ("x", "y", "scale")
            )
            or not 0.00001 <= value["scale"] <= 1000
            or max(abs(value["x"]), abs(value["y"])) > 1e9
        ):
            raise MapError("Invalid initial view.")
        else:
            result["initialView"] = {k: value[k] for k in ("x", "y", "scale")}
    return result


def manage(who):
    if who.role != "gm":
        raise MapError("Only the GM can manage scenes.", "forbidden")


def scene(scene_id, who, write=False):
    """Resolve a scene through the member's assigned destination and read grants.

    Read access answers are reused while one member's projections are read
    together (gravewright.campaigns.read_scope); writes always check again.
    """
    if write:
        return _scene(scene_id, who, write)
    from gravewright.campaigns.read_scope import reuse
    return reuse(('scene', str(scene_id), who.pk, who.role), lambda: _scene(scene_id, who, write))


def _scene(scene_id, who, write):
    from .levels import selected_query
    row = selected_query(Scene.objects.filter(
        pk=identifier(scene_id), campaign_id=who.campaign_id
    ), who).first()
    if write:
        manage(who)
    from gravewright.table.ownership import resource_allows
    from .audience import destination
    assigned = destination(who) if who.role != 'gm' else None
    if row is None or (
        who.role != "gm"
        and (
            row.visibility != "players"
            or not resource_allows(who, 'scenes', row, default='read')
            or assigned is None or assigned.pk != row.pk
        )
    ):
        raise MapError("Scene not found or access denied.", "not_found")
    from .levels import bind
    row._selected_level_reader = (who.pk, who.role)
    return bind(row, who)


def folder(folder_id, who):
    if not folder_id:
        return None
    row = Folder.objects.filter(
        pk=identifier(folder_id), campaign_id=who.campaign_id
    ).first()
    if row is None:
        raise MapError("Folder not found.")
    return row


def validate_nesting(who, target, moving=None):
    """Original scene tree: root depth zero, at most two nested levels."""
    parents = dict(
        Folder.objects.filter(campaign_id=who.campaign_id).values_list(
            "id", "parent_id"
        )
    )
    chain = set()
    cursor = target.pk if target else None
    while cursor:
        if cursor in chain or (moving and cursor == moving.pk):
            raise MapError("A folder cannot contain itself.")
        chain.add(cursor)
        cursor = parents.get(cursor)

    def height(pk):
        children = [child for child, parent in parents.items() if parent == pk]
        return 1 + max(map(height, children)) if children else 0

    if len(chain) + (height(moving.pk) if moving else 0) > 2:
        raise MapError("Scene folders support at most two nested levels.")


def view(row, *, relationships=False):
    return {
        "id": str(row.pk),
        "containerId": str(row.campaign_id),
        "blockId": str(row.block_id),
        "name": row.name,
        "status": "ready",
        "width": row.width,
        "height": row.height,
        "tileSize": row.tile_size,
        "maxLod": row.max_lod,
        "viewportLimits": {"width":django_settings.SCENE_VIEWPORT_MAX_WIDTH_CHUNKS,"height":django_settings.SCENE_VIEWPORT_MAX_HEIGHT_CHUNKS,"area":django_settings.SCENE_VIEWPORT_MAX_AREA_CHUNKS},
        "groupId": str(row.folder_id) if row.folder_id else None,
        "visibility": row.visibility,
        **{key: value for key, value in row.settings.items() if key not in ("automationVariables", "exploration", "travel")},
        "levelId": None,
        "sceneLevels": [],
        **({"floor": row.floor, "parentId": str(row.parent_id) if row.parent_id else None} if relationships else {}),
        "version": row.version,
        "createdAt": int(row.created_at.timestamp() * 1000),
        "updatedAt": int(row.updated_at.timestamp() * 1000),
    }


def shown_name(row, who):
    """Return a scene's name for the GM, and one label for everybody else.

    Names such as a villain's lair would announce what the players are about to find.
    """
    return row.name if who.role == "gm" else "Scene"


def state(campaign_id, user_id):
    who = member(campaign_id, user_id)
    from gravewright.table.ownership import resource_allows
    from .audience import destination, players, trail
    broadcast = destination(who)
    if broadcast and who.role != "gm" and (broadcast.visibility == "gm" or not resource_allows(who, 'scenes', broadcast, default='read')):
        broadcast = None
    maps = (
        Scene.objects.filter(campaign_id=campaign_id)
        if who.role == "gm"
        else ([broadcast] if broadcast else [])
    )
    builder_projects = {}
    if who.role == "gm":
        from .models import MapBuilderProject
        # Only the currently linked scene can be updated from this source.
        # Read IDs together, without loading private documents for each scene.
        for scene_id, project_id in MapBuilderProject.objects.filter(
            campaign_id=who.campaign_id, scene__campaign_id=who.campaign_id
        ).order_by("-updated_at", "id").values_list("scene_id", "id"):
            builder_projects.setdefault(scene_id, str(project_id))
    projected_maps = []
    maps = list(maps)
    from .levels import catalog as level_catalog
    floors_by_scene = level_catalog(maps, who)
    for row in maps:
        projected = view(row, relationships=who.role == "gm")
        floors = floors_by_scene[row.pk]
        projected['levelId'] = floors['selected']
        projected['sceneLevels'] = floors['levels']
        projected.pop("builderProjectId", None)
        projected["name"] = shown_name(row, who)
        if who.role == "gm":
            # Players must not learn that a map belongs to a larger one, nor to which.
            projected["parentId"] = str(row.parent_id) if row.parent_id else None
        else:
            projected.pop("playerNavigation", None)
            projected.pop("floor", None)
            projected.pop("parentId", None)
        if row.pk in builder_projects:
            projected["builderProjectId"] = builder_projects[row.pk]
        projected_maps.append(projected)
    folders = Folder.objects.filter(campaign_id=campaign_id) if who.role == "gm" else []
    navigation = (
        SceneNavigation.objects.filter(
            membership=who, scene__campaign_id=campaign_id
        ).first()
        if who.role == "gm" else None
    )
    active_id = str(broadcast.pk) if broadcast else None
    return {
        "is_gm": who.role == "gm",
        "maps": projected_maps,
        "activeMapId": active_id,
        "navigatingMapId": str(navigation.scene_id) if navigation else active_id,
        "followingActiveMap": navigation is None,
        **({'players': players(campaign_id)} if who.role == 'gm' else {}),
        # The maps the GM opened to players, with their names: they form the player's trail.
        **({'layers': layers} if who.role == 'player' and (layers := trail(who)) else {}),
        "folders": [
            {
                "id": str(row.pk),
                "containerId": str(row.campaign_id),
                "parentId": str(row.parent_id) if row.parent_id else None,
                "label": row.label,
                "color": row.color,
                "tone": row.tone,
            }
            for row in folders
        ],
    }


def manifest(row):
    width = row.width
    height = row.height
    return {
        "mapId": str(row.pk),
        "floorId": str(row._level_id) if getattr(row, '_level_id', None) else None,
        "blockId": str(row.block_id),
        "width": width,
        "height": height,
        "tileSize": row.tile_size,
        "maxLod": row.max_lod,
        "levels": [
            {
                "lod": lod,
                "width": math.ceil(width / 2**lod),
                "height": math.ceil(height / 2**lod),
                "columns": math.ceil(row.width / (row.tile_size * 2**lod)),
                "rows": math.ceil(row.height / (row.tile_size * 2**lod)),
            }
            for lod in range(row.max_lod + 1)
        ],
        "tileUrlTemplate": f"/api/maps/{row.pk}/tiles/{{lod}}/{{x}}/{{y}}.webp?v={row.version}&floor={getattr(row, '_level_id', None) or ''}",
    }


def command(campaign_id, user_id, action, payload, request_id):
    """Apply an authorized scene mutation once and enqueue committed invalidations."""
    if not isinstance(action, str) or not isinstance(payload, dict):
        raise MapError("Invalid command.")
    rid = identifier(request_id)
    try:
        from .legacy_floors import conversion_files
        with conversion_files(action):
            return _command(campaign_id, user_id, action, payload, rid)
    except MapError as error:
        run = getattr(error, "automation_run", None)
        if run is not None:
            record_failed_run(campaign_id, user_id, payload, run)
        raise


def record_failed_run(campaign_id, user_id, payload, run):
    """Log a refused or failed element run after its transaction rolled back.

    Only the diagnostic row is written; none of the failed effects persist. A
    failure to write the log never replaces the original error.
    """
    import logging
    from django.db import DatabaseError
    from gravewright.journals.services import JournalError
    from .blueprint_runtime import elements, record_run
    try:
        with transaction.atomic():
            who = member(campaign_id, user_id)
            scene_row = scene(payload.get("mapId"), who)
            data = payload.get("data") or {}
            id_key = "image_id" if payload.get("area") == "images" else "zone_id" if payload.get("area") == "zones" else "wall_id"
            element_id = run.get("elementId") or data.get(id_key, data.get("placement_id", data.get("id")))
            door = elements(scene_row).select_related("scene").filter(
                pk=identifier(element_id)).first()
            if door is not None:
                record_run(door.scene, who, door, "failed", run)
    except (MapError, JournalError, DatabaseError, TypeError, ValueError):
        logging.getLogger(__name__).exception("Could not record a failed automation run.")


def _command(campaign_id, user_id, action, payload, rid):
    with transaction.atomic():
        Campaign.objects.select_for_update().get(pk=campaign_id)
        who = member(campaign_id, user_id)
        from gravewright.journals.services import writable
        writable(who)
        # Shared measurements and drawings authorize each row in their own module.
        # Players move between the maps that the GM opened to them (audience.py).
        # They also draw routes for the GM (travel.py).
        own_move = action in ('navigate', 'travel') and who.role == 'player'
        shared_patch = action == 'objects' and payload.get('action') == 'patch' and payload.get('area') in ('markers', 'drawings')
        surface_command = action == 'objects' and payload.get('area') == 'surfaces'
        floor_command = action in ('floor', 'convert-levels', 'stairs-create')
        if not own_move and not (
            action == "objects"
            and (payload.get("area") == "markers" or shared_patch
                 or payload.get("area") == "walls" and payload.get("action") == "door"
                 or payload.get("area") == "images" and payload.get("action") in ("interact", "torch-light"))
        ):
            manage(who)
        receipt = Receipt.objects.filter(
            campaign_id=campaign_id, user_id=user_id, request_id=rid
        ).first()
        if surface_command or floor_command:
            import hashlib
            import json
            try:
                digest_payload = {"action": action, "payload": payload} if floor_command else payload
                operation_digest = hashlib.sha256(json.dumps(digest_payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
            except (TypeError, ValueError):
                raise MapError('Invalid scene command.') from None
        if shared_patch:
            # Results are recipient-specific; receipts keep only a payload digest
            # and a retry returns the caller's current projection.
            from . import drawings, markers
            rows = markers if payload['area'] == 'markers' else drawings
            patch_scene = scene(payload.get('mapId'), who)
            patch_receipt = rows.receipt(payload)
        if receipt:
            if surface_command or floor_command:
                receipt_key = 'floorOperation' if floor_command else 'surfaceOperation'
                if receipt.result.get(receipt_key) != operation_digest:
                    raise MapError('The request identifier belongs to another operation.', 'conflict')
                return receipt.result['value']
            if 'floorOperation' in receipt.result:
                raise MapError('The request identifier belongs to another operation.', 'conflict')
            if action == 'travel' and who.role != 'gm' and receipt.result:
                raise MapError('Only the GM can read what the party met.', 'forbidden')
            if shared_patch:
                if receipt.result != patch_receipt:
                    raise MapError('The request identifier belongs to another operation.', 'conflict')
                return rows.replay(patch_scene, who)
            return receipt.result
        from gravewright.modules import document_events
        from .blueprint_delays import automation_request
        with document_events.operation(rid):
            captured = document_events.before(who, 'maps', action, payload)
            with automation_request(rid):
                result = apply(who, action, payload)
                if action == 'activate':
                    from .blueprint_native_events import dispatch as native_trigger
                    native_trigger(scene(payload.get('mapId'), who), who, 'scene:activate')
            document_events.after(who, 'maps', action, payload, result, rid, captured)
        receipt_result = result
        if shared_patch:
            receipt_result = patch_receipt
        elif surface_command or floor_command:
            receipt_key = 'floorOperation' if floor_command else 'surfaceOperation'
            receipt_result = {receipt_key: operation_digest, 'value': result}
        Receipt.objects.create(
            campaign_id=campaign_id, user_id=user_id, request_id=rid,
            result=receipt_result
        )
        from gravewright.realtime.dispatch import changed
        if action == 'objects' and payload.get('area') == 'walls' and payload.get('action') == 'door':
            from gravewright.modules.events import native_event
            native_event(who, 'maps', action, payload, rid)
        changed(campaign_id,user_id,'maps',action,rid,result)
    return result


def apply(who, action, p):
    if action == "navigate" and who.role == "player":
        from .audience import navigate
        target = navigate(who, p.get("mapId"))
        return {"navigatingMapId": str(target.pk) if target else None}
    if action == "navigate":
        target = scene(p["mapId"], who) if p.get("mapId") is not None else None
        SceneNavigation.objects.update_or_create(
            membership=who, defaults={"scene": target}
        )
        return {"navigatingMapId": str(target.pk) if target else None}
    if action == "objects":
        from .objects import apply as object_command

        row = scene(p.get("mapId"), who)
        return object_command(
            row, who, p.get("area"), p.get("action"), p.get("data", {})
        )
    if action == "hexes":
        from .hexcrawl import apply as hex_command
        return hex_command(scene(p.get("mapId"), who, write=True), who, p)
    if action == "travel":
        from .travel import apply as travel_command
        return travel_command(scene(p.get("mapId"), who, write=who.role == "gm"), who, p)
    if action.startswith("folder-"):
        if action == "folder-create":
            target = folder(p.get("parentId"), who)
            validate_nesting(who, target)
            row = Folder.objects.create(
                campaign_id=who.campaign_id,
                parent=target,
                label=title(p.get("label"), 60),
                color=color(p.get("color", "#c9a44c")),
            )
        else:
            row = folder(p.get("folderId"), who)
            if row is None:
                raise MapError("Folder not found.")
            if action == "folder-update":
                if "label" in p:
                    row.label = title(p["label"], 60)
                if "color" in p:
                    row.color = color(p["color"])
                if "parentId" in p:
                    target = folder(p["parentId"], who)
                    ancestor = target
                    while ancestor:
                        if ancestor.pk == row.pk:
                            raise MapError("A folder cannot contain itself.")
                        ancestor = ancestor.parent
                    validate_nesting(who, target, row)
                    row.parent = target
                row.save()
            elif action == "folder-delete":
                if p.get("recursive") is True:
                    ids = {row.pk}
                    while True:
                        children = set(
                            Folder.objects.filter(parent_id__in=ids).values_list(
                                "pk", flat=True
                            )
                        )
                        if children <= ids:
                            break
                        ids |= children
                    Scene.objects.filter(folder_id__in=ids).delete()
                    from .hexcrawl import touch
                    touch(who.campaign_id)
                    Folder.objects.filter(pk__in=ids).delete()
                else:
                    Folder.objects.filter(parent=row).update(parent=row.parent)
                    Scene.objects.filter(folder=row).update(folder=row.parent)
                    row.delete()
                return {}
            else:
                raise MapError("Unknown folder command.")
        return {"folderId": str(row.pk)}
    row = scene(p.get("mapId"), who, write=True)
    from . import layers
    if action == "floor":
        from .scene_floors import apply as floor_command
        return floor_command(who, row, p)
    if action == "convert-levels":
        from .legacy_floors import convert
        return convert(row, who, p)
    if action == "stairs-create":
        from .floor_transitions import create_pair
        return create_pair(who, row, p)
    if action == "activate":
        from .audience import assign, broadcast
        if 'playerIds' in p:
            # Validate recipients before publishing any previously private scene.
            assign(who, row, p['playerIds'])
        # Broadcasting is the GM's explicit decision to show a prepared scene.
        if row.visibility != "players":
            row.visibility = "players"
            row.version += 1
            row.save(update_fields=["visibility", "version", "updated_at"])
        if 'playerIds' not in p:
            broadcast(who, row)
    elif action == "update":
        if type(p.get("version")) is not int or p["version"] != row.version:
            raise MapError(
                "The scene changed. Reopen its settings and try again.", "conflict"
            )
        raw = p.get("settings")
        if not isinstance(raw, dict):
            raise MapError("Invalid scene settings.")
        if 'lighting' in p:
            from .levels import environment as level_environment
            from .objects import apply as object_command
            environment = level_environment(row)
            expected = p.get('environmentVersion')
            if type(expected) is not int or expected != (environment.version if environment else 1):
                raise MapError('The scene environment changed. Reopen its settings and try again.', 'conflict')
            object_command(row, who, 'lighting', 'update', p['lighting'])
        if "name" in raw:
            row.name = title(raw["name"])
        if "visibility" in raw:
            if raw["visibility"] not in ["players", "gm"]:
                raise MapError("Invalid visibility.")
            row.visibility = raw["visibility"]
        if "groupId" in raw:
            target = folder(raw["groupId"], who)
            if target != row.folder:
                layers.move(row, target)
        previous_grid = tuple(row.settings.get(key, DEFAULTS[key]) for key in ("gridSize", "gridOffsetX", "gridOffsetY", "imageScale"))
        previous_type = row.settings.get("gridType", DEFAULTS["gridType"])
        row.settings = settings(raw, row.settings)
        row.version += 1
        row.save()
        resized = previous_grid != tuple(row.settings[key] for key in ("gridSize", "gridOffsetX", "gridOffsetY", "imageScale"))
        if resized:
            from .regions import rebaseline
            rebaseline(row)
        if (resized or previous_type != row.settings["gridType"]) and row.settings.get("travel") is True:
            from .terrain import refresh
            refresh(row, regrid=True)
    elif action == "move":
        layers.move(row, folder(p.get("groupId"), who))
    elif action == "layer":
        layers.place(row, scene(p["parentId"], who, write=True) if p.get("parentId") is not None else None)
    elif action == "delete":
        from .hexcrawl import touch
        layers.remove(row)
        # Regions and points of interest of other maps no longer open this one.
        touch(who.campaign_id)
        return {}
    else:
        raise MapError("Unknown scene command.")
    return {"map": view(row, relationships=True)}


def ping(campaign_id, user_id, payload):
    who = member(campaign_id, user_id)
    if not isinstance(payload, dict):
        raise MapError("Invalid ping.")
    row = scene(payload.get("mapId"), who)
    for key, maximum in [("x", row.width), ("y", row.height)]:
        value = payload.get(key)
        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or not 0 <= value <= maximum
        ):
            raise MapError("Ping outside the map.")
    ping_color = (
        UserPreference.objects.filter(user_id=user_id)
        .values_list("ping_color", flat=True)
        .first()
    )
    return {
        "mapId": str(row.pk),
        "levelId": str(row._level_id) if row._level_id else None,
        "x": payload["x"],
        "y": payload["y"],
        "focus": payload.get("focus") is True and who.role == "gm",
        "color": ping_color or "#f2c679",
    }


def travel_state(campaign_id, user_id, scene_id):
    """The journey over a scene, with what this member knows of it (travel.py)."""
    from .travel import view
    who = member(campaign_id, user_id)
    return view(scene(scene_id, who), who)


def layer_state(campaign_id, user_id, scene_id):
    """Recipient-filtered scene layers; no raw model escapes the public API."""
    from .objects import layer_state as project
    who = member(campaign_id, user_id)
    target = scene(scene_id, who)
    return project(target, who)
