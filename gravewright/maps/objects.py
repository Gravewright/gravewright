"""Validated scene layer commands and recipient-specific render state."""

from django.conf import settings
from copy import deepcopy
import math
from .models import MapAsset, SceneObject, SceneState
from .services import MapError, color, manage
from .element_names import copy_name
from gravewright.campaigns.read_scope import reuse
from gravewright.journals.services import identifier
from gravewright.administration.configuration import runtime
from .levels import elements as level_elements, key as level_key, environment as level_environment


def number(value, low=-1e6, high=1e6):
    if (
        type(value) not in (int, float)
        or not math.isfinite(value)
        or not low <= value <= high
    ):
        raise MapError("Invalid scene coordinate or value.")
    return value


def boolean(value):
    if type(value) is not bool:
        raise MapError("Invalid boolean value.")
    return value


def choice(value, options):
    if not isinstance(value, str) or value not in options:
        raise MapError("Invalid scene option.")
    return value


def wall(raw, previous=None, *, campaign_id=None, scene_id=None):
    if not isinstance(raw, dict):
        raise MapError("Invalid wall.")
    p = {**(previous or {}), **raw}
    data = {k: number(p.get(k)) for k in ("x1", "y1", "x2", "y2")}
    if math.hypot(data["x2"] - data["x1"], data["y2"] - data["y1"]) < 0.01:
        raise MapError("Wall endpoints must differ.")
    data["kind"] = choice(p.get("kind", "wall"), {"wall", "door"})
    data["presentation"] = choice(
        p.get("presentation", "normal"),
        {"normal", "secret", "window", "bars", "invisible"},
    )
    data["door_state"] = choice(
        p.get("door_state", "closed"), {"open", "closed", "locked"}
    )
    if data["kind"] == "door" and p.get("rotationAnchor") is not None:
        data["rotationAnchor"] = choice(p["rotationAnchor"], {"start", "center", "end"})
    data["discovered"] = boolean(p.get("discovered", False))
    behavior = p.get("behavior", {})
    if not isinstance(behavior, dict):
        raise MapError("Invalid wall behavior.")
    for key in ("movement", "vision", "light", "sound"):
        data[key + "_behavior"] = choice(
            behavior.get(key, p.get(key + "_behavior", "block")),
            {"block", "pass", "attenuate"} if key == "sound" else {"block", "pass"},
        )
    vertical = p.get("vertical", {})
    if not isinstance(vertical, dict):
        raise MapError("Invalid elevation range.")
    for key in ("bottom", "top"):
        value = vertical.get(key, p.get("vertical_" + key))
        data["vertical_" + key] = None if value is None else number(value)
    if (data["vertical_bottom"] is None) != (data["vertical_top"] is None) or (
        data["vertical_bottom"] is not None
        and data["vertical_bottom"] >= data["vertical_top"]
    ):
        raise MapError("Upper height must be greater than lower height.")
    data["blocks_light"] = int(data["light_behavior"] == "block")
    data["blocks_sight"] = int(data["vision_behavior"] == "block")
    # Door art belongs to the live door, so opening it never leaves a closed
    # texture baked into the scene raster. Keep references campaign-local.
    asset_id = p.get("asset_id")
    if asset_id is not None and data["kind"] == "door":
        asset_id = identifier(asset_id)
        if campaign_id is not None and not MapAsset.objects.filter(
            pk=asset_id, campaign_id=campaign_id
        ).exists():
            raise MapError("Choose an image from this campaign.")
        data["asset_id"] = str(asset_id)
        data["thickness"] = number(p.get("thickness", 14), 0.1, 512)
    if data["kind"] == "door" and p.get("blueprint") is not None:
        from .blueprint_runtime import clean_native_blueprint, clean_sprite
        data["blueprint"] = clean_native_blueprint(p["blueprint"], campaign_id, scene_id, kind="door")
        data.setdefault("thickness", number(p.get("thickness", 14), 0.1, 512))
        # A live Change Sprite appearance is runtime state: edits keep it, but
        # authored payloads cannot set it directly.
        sprite = clean_sprite((previous or {}).get("sprite"))
        if sprite is not None:
            data["sprite"] = sprite
    if "interactionEnabled" in raw:
        data["interactionEnabled"] = boolean(raw["interactionEnabled"])
    from .blueprint_variables import copy_runtime
    from .blueprint_actions import preserve_interaction
    return preserve_interaction(previous, copy_runtime(previous, copy_name(data, p)))


def light(raw, previous=None):
    if not isinstance(raw, dict):
        raise MapError("Invalid light.")
    p = {
        "bright_radius": 2,
        "dim_radius": 4,
        "intensity": 0.85,
        "angle": 360,
        "rotation": 0,
        "animation": "none",
        "color": "#ffd8a8",
        "enabled": True,
        "provides_vision": False,
        "elevation": 0,
        **(previous or {}),
        **raw,
    }
    data = {k: number(p.get(k)) for k in ("x", "y", "elevation")}
    for k, lo, hi in [
        ("bright_radius", 0, 200),
        ("dim_radius", 0, 200),
        ("intensity", 0, 1),
        ("angle", 5, 360),
        ("rotation", -36000, 36000),
    ]:
        data[k] = number(p[k], lo, hi)
    if 0 < data["dim_radius"] < data["bright_radius"]:
        data["dim_radius"] = data["bright_radius"]
    data["rotation"] %= 360
    data["color"] = color(p["color"]).lower()
    data["animation"] = choice(
        p["animation"], {"none", "torch", "pulse", "candle", "fire", "arcane", "smoke"}
    )
    data["enabled"] = boolean(p["enabled"])
    data["provides_vision"] = boolean(p["provides_vision"])
    return copy_name(data, p)


def get_object(scene, pk, kind=None):
    obj = level_elements(scene).filter(pk=identifier(pk)).first()
    if not obj or (kind and obj.kind != kind):
        raise MapError("Scene object not found.")
    obj.scene = scene
    return obj


def entry(obj):
    data = {"id": str(obj.pk), **obj.data, "version": obj.version, "levelId": str(obj.level_id) if obj.level_id else None}
    data.pop("areaPresence", None)
    if obj.kind == "images" and data.get("empty") is True:
        # Older saved scenes are private immediately, before their next edit.
        data["layer"] = "gm-image-layer"
        if isinstance(data.get("lever"), dict):
            data["lever"] = {**data["lever"], "baseLayer": "gm-image-layer"}
    if data.get("blueprint") is not None:
        from .blueprints import clean_blueprint
        from .blueprint_memory import reconcile_memory
        data["blueprint"] = clean_blueprint(data["blueprint"])
        if "automationMemory" in data:
            memory = reconcile_memory(data["blueprint"], data["automationMemory"])
            if memory:
                data["automationMemory"] = memory
            else:
                data.pop("automationMemory")
    return data


# What a player's board needs to draw, clip and operate each kind of object.
# Authored names, graphs, private runtime state and future fields are absent
# unless they are listed here on purpose.
PLAYER_FIELDS = {
    "walls": ("id", "version", "x1", "y1", "x2", "y2", "kind", "presentation", "door_state", "discovered",
              "movement_behavior", "vision_behavior", "light_behavior", "sound_behavior",
              "vertical_bottom", "vertical_top", "blocks_light", "blocks_sight", "rotationAnchor",
              "asset_id", "thickness", "interactionEnabled", "blueprintAppearance", "blueprintInteraction"),
    "lights": ("id", "version", "x", "y", "elevation", "bright_radius", "dim_radius", "intensity", "angle",
               "rotation", "color", "animation", "enabled", "provides_vision"),
    "particles": ("id", "version", "x", "y", "color", "enabled", "rotation", "scale", "light_response",
                  "light_emission", "density", "kind"),
    "shaders": ("id", "version", "x", "y", "color", "enabled", "rotation", "scale", "light_response",
                "light_emission", "radius", "opacity", "intensity", "speed", "provides_vision", "blend_mode",
                "source"),
    "images": ("id", "version", "asset_id", "scene_id", "src", "natural_width", "natural_height", "x", "y",
               "rotation", "scale", "z_index", "layer", "surface", "surfacePlane", "interactionEnabled"),
}
# A shared zone's classification (type and tags), who else sees it and which
# package made it are authoring data.
PLAYER_ZONE_FIELDS = ("id", "version", "geometry", "vertical", "enabled")

# Kinds players receive only while the object is switched on.
PLAYER_SWITCHED = ("lights", "particles", "shaders", "zones")


def player_entry(kind, row):
    """Build the player's copy of an already projected object from listed fields only."""
    result = {key: row[key] for key in PLAYER_FIELDS[kind] if key in row}
    if kind == "images":
        # A mechanism shows its state and active image, never its graphs.
        if isinstance(row.get("lever"), dict):
            result["lever"] = {"state": row["lever"]["state"]}
        if isinstance(row.get("torch"), dict):
            result["torch"] = {"state": row["torch"]["state"], "lit": row["torch"]["lit"]}
    return result


# Every wall field a player reads besides identity, position and elevation range.
PLAIN_WALL = {"kind": "wall", "presentation": "normal", "door_state": "closed", "discovered": False,
              **{f"{channel}_behavior": "block" for channel in ("movement", "vision", "light", "sound")},
              "blocks_light": 1, "blocks_sight": 1}


def concealed(data):
    """Whether players have not discovered this secret or invisible barrier yet."""
    return data.get("presentation") in ("secret", "invisible") and not data.get("discovered")


def set_door_state(data, state):
    """Change a door's state; opening a secret door also discovers it.

    Every path that opens a live door goes through here, so players never face an
    open passage that their board still draws as a solid wall. Closing it again
    does not hide it: only the GM can conceal a discovered door.
    """
    if state == "open" and data.get("door_state") != "open" and data.get("presentation") == "secret":
        data["discovered"] = True
    data["door_state"] = state


def player_wall(row):
    """Disguise an undiscovered barrier as an ordinary wall, or leave it out.

    A secret barrier must equal a common wall field by field: any remaining
    behavior or state would mark it. The server still applies the real one. An
    invisible barrier only stops movement, which the server refuses by itself; one
    that also blocks sight or light stays as a common wall, because removing it
    would uncover the area behind it.
    """
    if not concealed(row):
        return player_entry("walls", row)
    if row["presentation"] == "invisible":
        opened = row.get("kind") == "door" and row.get("door_state") == "open"
        if opened or row.get("vision_behavior") == row.get("light_behavior") == "pass":
            return None
    return plain_wall(row)


def plain_wall(row):
    """An ordinary wall where this one stands."""
    placement = ("id", "version", "x1", "y1", "x2", "y2", "vertical_bottom", "vertical_top")
    return player_entry("walls", {**{key: row[key] for key in placement if key in row}, **PLAIN_WALL})


def interact_lever(scene, who, p):
    """Start a Blueprint interaction, or toggle a native image mechanism.

    Players may use visible levers and torches. The command keeps the map command
    transaction and receipt, like operating a door.
    """
    from .blueprint_runtime import automation_paused, operate, record_paused
    obj = get_object(scene, p.get("image_id"), "images")
    from .blueprint_actions import require_interaction
    require_interaction(obj, who)
    element_key = "torch" if isinstance(obj.data.get("torch"), dict) else "lever"
    lever = obj.data.get(element_key)
    if not isinstance(lever, dict):
        raise MapError("Choose a lever.")
    if element_key == "torch":
        from .torches import clean_native
        clean_native(lever)
    from .concealment import shows_object
    if who.role != "gm" and (obj.data.get("empty") is True or obj.data.get("layer") in ("gm", "gm-image-layer")
                             or not shows_object(scene, who, obj)):
        error = MapError("This torch cannot be used." if element_key == "torch" else "This lever cannot be used.")
        if obj.data.get("blueprint") is not None:
            error.automation_run = {"requested": "off" if lever["state"] == "on" else "on",
                                    "stateBefore": lever["state"], "stateAfter": lever["state"],
                                    "events": [], "message": str(error)}
        raise error
    target = "off" if lever["state"] == "on" else "on"
    if obj.data.get("blueprint") is not None:
        if automation_paused(scene):
            record_paused(scene, who, obj, lever["state"])
            result = {}
        else:
            result = operate(scene, who, obj, target)
        if who.role != "gm":
            result.pop("blueprint", None)
    else:
        from .blueprint_runtime import apply_lever_appearance
        before = deepcopy(obj.data)
        lever["state"] = target
        apply_lever_appearance(obj)
        if element_key == "torch":
            from .torches import sync_components
            sync_components(obj, before, remember=True)
        obj.version += 1
        obj.save()
        result = {}
    public = {"state": obj.data[element_key]["state"]}
    if element_key == "torch":
        public["lit"] = obj.data["torch"]["lit"]
    result["image"] = entry(obj) if who.role == "gm" else {"id": str(obj.pk), element_key: public}
    return result


def torch_light(scene, who, p):
    """Change flame without moving the mechanism or executing its state graphs."""
    from .torches import sync_components
    obj = get_object(scene, p.get("image_id"), "images")
    from .blueprint_actions import require_interaction
    require_interaction(obj, who)
    if not isinstance(obj.data.get("torch"), dict):
        raise MapError("Choose a torch.")
    from .torches import clean_native
    clean_native(obj.data["torch"])
    from .concealment import shows_object
    if who.role != "gm" and (obj.data.get("layer") in ("gm", "gm-image-layer") or not shows_object(scene, who, obj)):
        raise MapError("This torch cannot be used.")
    lit = boolean(p.get("lit"))
    if obj.data["torch"]["lit"] != lit:
        obj.data["torch"]["lit"] = lit
        sync_components(obj, remember=True)
        obj.version += 1
        obj.save(update_fields=["data", "version"])
    return {"image": entry(obj) if who.role == "gm" else {"id": str(obj.pk), "torch": {
        "state": obj.data["torch"]["state"], "lit": obj.data["torch"]["lit"]}}}


def door_presentation(row, *, private=False, automation_enabled=True):
    """Keep graphs and inactive state assets confined to the game master."""
    if not private:
        row.pop("automationVariables", None)
        row.pop("automationMemory", None)
    if row.get("kind") == "door" and "blueprint" in row:
        from .blueprint_runtime import appearance
        row["blueprintAppearance"] = appearance(row)
        if not private:
            from .blueprints import has_event_path
            # Players need only know whether a gesture has an authored handler.
            # The server still validates visibility, lock rules and permissions.
            row["blueprintInteraction"] = bool(automation_enabled and row.get("interactionEnabled", True)
                and has_event_path(row["blueprint"], "interact"))
            row.pop("blueprint", None)
            row.pop("sprite", None)
            if row["blueprintAppearance"]["assetId"]:
                row["asset_id"] = row["blueprintAppearance"]["assetId"]
            else:
                row.pop("asset_id", None)
    return row


def environment(scene):
    """The scene's stored lighting, fog and drawings, read once per delivery."""
    return reuse(("scene-state", level_key(scene)), lambda: level_environment(scene))


def layer_state(scene, who):
    env = environment(scene)
    result = {
        "levelId": str(scene._level_id) if getattr(scene, '_level_id', None) else None,
        "containerId": str(scene.campaign_id),
        "blockId": str(scene.block_id),
        "sceneId": str(scene.pk),
        "viewerId": str(who.user_id),
        "version": env.version if env else 1,
        "walls": [],
        "lights": [],
        "particles": [],
        "images": [],
        "shaders": [],
        "cards": [],
        "markers": [],
        "journalPins": [],
        "stockPins": [],
        "spatialSounds": [],
        "vision": __import__("gravewright.tokens.services", fromlist=["vision"]).vision(
            scene, who
        ),
        "zones": [],
        "surfaces": [],
        "combat": {
            "active": False,
            "round": 0,
            "combatants": [],
            "current_name": "",
            "combat_id": "",
        },
        "audio": [],
        "drawings": {"version": 0, "rows": []},
        "lighting": {
            "mode": "none",
            "darkness": 1,
            "lights_out": True,
            "remember_exploration": False,
            "restrict_gm_movement": False,
            **(env.lighting if env else {}),
        },
        "fog": {
            "enabled": False,
            "baseline": "reveal_all",
            "ops": [],
            "version": 1,
            **(env.fog if env else {}),
        },
    }
    stocks = []
    for obj in level_elements(scene).all():
        if obj.kind == "surfaces" and who.role != "gm":
            continue
        if obj.kind == "stockPins":
            stocks.append(obj)
            continue
        # Audible sources reach players through the audio state, which knows the listener.
        if obj.kind == "spatialSounds" and who.role != "gm":
            continue
        # A switched-off effect or zone is preparation; switching it on delivers it.
        if obj.kind in PLAYER_SWITCHED and who.role != "gm" and not obj.data.get("enabled", True):
            continue
        if obj.kind in result:
            result[obj.kind].append(entry(obj))
    from .blueprint_runtime import automation_paused
    automation_enabled = not automation_paused(scene)
    for row in result["walls"]:
        door_presentation(row, private=who.role == "gm", automation_enabled=automation_enabled)
    for row in result['images']:
        if row.get('layer') == 'gm':row['layer'] = 'gm-image-layer'
    if who.role != "gm":
        result["images"] = [r for r in result["images"] if r.get("layer") != "gm-image-layer" and r.get("empty") is not True]
        for kind in PLAYER_FIELDS:
            if kind != "walls":
                result[kind] = [player_entry(kind, row) for row in result[kind]]
        result["walls"] = [row for row in map(player_wall, result["walls"]) if row is not None]
    from .zones import visible as zone_visible
    from .regions import projection as region_projection
    if who.role == 'gm':
        result['zones'] = [{**region_projection(z), 'sceneId': str(scene.pk)} for z in result['zones']]
    else:
        result['zones'] = [{**{key: z[key] for key in PLAYER_ZONE_FIELDS if key in z}, 'sceneId': str(scene.pk)}
                           for z in result['zones'] if zone_visible(z, who) and 'region' not in z]
    from .markers import visible as visible_markers
    result['markers'] = visible_markers(result['markers'], who)
    from .drawings import document as drawing_document, visible as visible_drawings
    drawing_version, drawing_rows = drawing_document(env)
    result['drawings'] = {'version': drawing_version, 'rows': visible_drawings(deepcopy(drawing_rows), who)}
    from .journal_pins import visible as visible_pins
    result['journalPins'] = visible_pins(result['journalPins'], who)
    from gravewright.trade.pins import visible as visible_stocks
    result['stockPins'] = visible_stocks(scene, who, stocks)
    result['capabilities'] = {
        'dynamicLighting': settings.DYNAMIC_LIGHTING_ENABLED,
        'fogExpectedVersion': settings.FOG_REQUIRE_EXPECTED_VERSION,
        'fogMaxOps': settings.FOG_MAX_OPS_PER_COMMAND,
        'fogMaxPoints': settings.FOG_MAX_POLYGON_POINTS,
        'maxMeasurements': runtime.BOARD_MEASUREMENTS_MAX_PER_USER,
        'maxMarkers': runtime.BOARD_MARKERS_MAX_PER_SCENE,
    }
    if not settings.DYNAMIC_LIGHTING_ENABLED:
        result['lights'] = []
        if result['lighting']['mode'] == 'dynamic':
            result['lighting']['mode'] = 'none'
            result['lighting']['darkness'] = 0
    from gravewright.cards.services import scene_cards
    from gravewright.combat.services import state as combat_state
    cards = scene_cards(scene, who)
    result['cards'] = [{**c,'can_manage':c['canControl'],'card':{**c,'src':c['frontUrl'] if c['face_state']=='face_up' else c['backUrl']}} for c in cards]
    result['combat'] = combat_state(who,str(scene.pk))
    from gravewright.audio.services import soundscape_state
    result['soundscape'] = soundscape_state(scene)
    lighting = result["lighting"]
    lighting["effective_darkness"] = (
        lighting["darkness"] if lighting["lights_out"] else 0
    )
    from .concealment import conceal
    from .exploration import view as exploration_view
    result["exploration"] = exploration_view(scene, who)
    from .travel import summary
    result["travel"] = summary(scene, who)
    from .cross_level_raster import projection as cross_level_projection
    result["crossLevelRaster"] = cross_level_projection(scene, who)
    return conceal(scene, who, result)


def apply(scene, who, area, action, p):
    if (
        not isinstance(area, str)
        or not isinstance(action, str)
        or not isinstance(p, dict)
    ):
        raise MapError("Invalid scene command.")
    if not settings.DYNAMIC_LIGHTING_ENABLED and (
        area == 'lights' or area == 'lighting' and p.get('mode') == 'dynamic'
    ):
        raise MapError('Dynamic lighting is disabled.', 'forbidden')
    env = level_environment(scene, create=True)
    result = {}
    if area == "surfaces":
        from .surfaces import apply as surfaces
        result = surfaces(scene, who, action, p)
        env.version += 1
        env.save()
        return result
    if area == 'journalPins':
        from .journal_pins import apply as pins
        return pins(scene, who, env, action, p)
    if area == 'stockPins':
        from gravewright.trade.pins import apply as stock_pins
        return stock_pins(scene, who, env, action, p)
    if area == "zones":
        from .zones import apply as zones
        result=zones(scene,who,action,p)
        env.version+=1;env.save()
        from .blueprint_delays import cancel_invalid_delays
        cancel_invalid_delays(scene)
        return result
    if area == "soundscape":
        from gravewright.audio.services import set_soundscape
        if action != 'set':raise MapError('Unknown soundscape command.')
        return set_soundscape(scene, who, p)
    if area == "markers":
        if action == 'patch':
            from .markers import patch
            return patch(scene, who, env, p)
        if action != "replace":raise MapError("Unknown marker command.")
        from .markers import replace
        return replace(scene,who,env,p)
    if area == "drawings" and action == "patch":
        from .drawings import patch as drawing_patch
        result = drawing_patch(env, who, p)
        env.version += 1
        env.save()
        return result
    if area == "images" and action == "interact":
        return interact_lever(scene, who, p)
    if area == "images" and action == "torch-light":
        return torch_light(scene, who, p)
    if area in ("drawings", "images", "particles", "shaders", "effects"):
        from .extra_objects import apply as extra

        result = extra(scene, who, env, area, action, p)
        env.version += 1
        env.save()
        from .blueprint_delays import cancel_invalid_delays
        cancel_invalid_delays(scene)
        return result
    if area == "automation":
        manage(who)
        from .blueprint_runtime import automation_command
        return automation_command(scene, action, p)
    if area == "walls" and action == "door":
        obj = get_object(scene, p.get("wall_id"), "walls")
        target = choice(p.get("door_state"), {"open", "closed", "locked"})

        def refused():
            error = MapError("This door cannot be operated.")
            if obj.data.get("blueprint") is not None:
                # The GM's automation log also shows attempts refused before any graph ran.
                error.automation_run = {"requested": target, "stateBefore": obj.data["door_state"],
                                        "stateAfter": obj.data["door_state"], "events": [], "message": str(error)}
            return error

        from .concealment import shows_object
        if who.role != "gm" and (obj.data["kind"] != "door" or concealed(obj.data)
                                 or not shows_object(scene, who, obj)):
            # A common wall, an undiscovered door and one under the fog give players the same answer.
            raise refused()
        from .blueprint_actions import require_interaction
        require_interaction(obj, who)
        if obj.data["kind"] != "door":
            raise MapError("Choose a door.")
        from .door_reach import require_door_reach
        require_door_reach(scene, who, obj.data)
        # A GM must unlock explicitly before using the ordinary door gesture.
        if who.role == "gm" and obj.data["door_state"] == "locked":
            raise MapError("This door cannot be operated.")
        from .blueprint_runtime import automation_paused
        # Paused blueprints keep their state; objects without a blueprint use native controls.
        automated = obj.data.get("blueprint") is not None and not automation_paused(scene)
        from .blueprints import has_event_path
        locked_interaction = (automated and obj.data["door_state"] == "locked"
                              and has_event_path(obj.data.get("blueprint"), "interact"))
        if who.role != "gm" and (
            obj.data["door_state"] == "locked" and not locked_interaction
            or target == "locked" and not automated
        ):
            raise refused()
        if automated:
            from .blueprint_runtime import operate
            result = operate(scene, who, obj, target)
            if who.role != "gm":
                result.pop("blueprint", None)
        else:
            if obj.data.get("blueprint") is not None:
                from .blueprint_runtime import record_paused
                record_paused(scene, who, obj, obj.data["door_state"])
            else:
                set_door_state(obj.data, target)
                obj.version += 1
                obj.save()
        row = door_presentation(entry(obj), private=who.role == "gm", automation_enabled=automated)
        row = row if who.role == "gm" else player_wall(row)
        if row is not None:
            result["wall"] = row
    else:
        manage(who)
        if area in ("walls", "lights"):
            def validator(raw, previous=None):
                return (wall(raw, previous, campaign_id=scene.campaign_id, scene_id=scene.pk)
                        if area == "walls" else light(raw, previous))
            key = "wall" if area == "walls" else "light"
            if action == "clear":
                if area == "lights":
                    from .blueprint_runtime import detach_scene_lights
                    detach_scene_lights(scene.pk, level_elements(scene).filter(kind="lights").values_list("pk", flat=True))
                    from .torches import detach_component
                    for child in list(level_elements(scene).filter(kind="lights")):
                        detach_component(scene, child.pk)
                if area == "walls":
                    from .blueprint_lifecycle import destroy_objects
                    destroy_objects(scene, who, level_elements(scene).filter(kind=area))
                else:
                    level_elements(scene).filter(kind=area).delete()
            elif action == "create":
                if scene.elements.count() >= 5000:
                    raise MapError("Scene object limit reached.")
                obj = SceneObject.objects.create(
                    scene=scene, kind=area, data=validator(p)
                )
                result = {key: entry(obj)}
            elif action in ("update", "delete"):
                obj = get_object(scene, p.get(key + "_id", p.get("id")), area)
                if action == "delete":
                    expected = p.get("expected_version", p.get("version"))
                    if expected is not None and (type(expected) is not int or expected != obj.version):
                        raise MapError("This object changed. Reopen it and try again.", "conflict")
                    if area == "lights":
                        from .blueprint_runtime import detach_scene_lights
                        detach_scene_lights(scene.pk, [obj.pk])
                        from .torches import detach_component
                        detach_component(scene, obj.pk)
                    if area == "walls":
                        from .blueprint_lifecycle import destroy_objects
                        destroy_objects(scene, who, [obj])
                    else:
                        obj.delete()
                else:
                    if "version" in p and p["version"] != obj.version:
                        raise MapError(
                            "This object changed. Reopen it and try again.", "conflict"
                        )
                    previous_state, previous_version = obj.data.get("door_state"), obj.version
                    obj.data = validator(p, obj.data)
                    if area == "lights":
                        from .torches import gate_edit
                        gate_edit(scene, obj, p)
                    if (area == "walls" and obj.data.get("kind") == "door"
                            and previous_state is not None and obj.data["door_state"] != previous_state):
                        from .blueprint_runtime import automation_paused, operate, record_paused
                        target = obj.data["door_state"]
                        obj.data["door_state"] = previous_state
                        if not obj.data.get("blueprint"):
                            set_door_state(obj.data, target)
                        elif automation_paused(scene):
                            record_paused(scene, who, obj, target)
                            set_door_state(obj.data, target)
                        else:
                            result = operate(scene, who, obj, target, interact=False)
                    obj.version = previous_version + 1
                    obj.save()
                    result[key] = door_presentation(entry(obj), private=True) if area == "walls" else entry(obj)
            elif area == "walls" and action in ("move-node", "move-endpoint"):
                to_x = number(p.get("to_x"))
                to_y = number(p.get("to_y"))
                rows = (
                    [get_object(scene, p.get("wall_id"), "walls")]
                    if action == "move-endpoint"
                    else list(level_elements(scene).filter(kind="walls"))
                )
                endpoint = p.get("endpoint")
                if action == "move-endpoint" and endpoint not in (1, 2):
                    raise MapError("Invalid endpoint.")
                from_x = number(p.get("from_x", 0))
                from_y = number(p.get("from_y", 0))
                for obj in rows:
                    data = deepcopy(obj.data)
                    changed = False
                    for n in (1, 2):
                        if (action == "move-endpoint" and n == endpoint) or (
                            action == "move-node"
                            and math.hypot(
                                data[f"x{n}"] - from_x, data[f"y{n}"] - from_y
                            )
                            <= 1
                        ):
                            data[f"x{n}"] = to_x
                            data[f"y{n}"] = to_y
                            changed = True
                    if changed:
                        obj.data = wall(data, obj.data)
                        obj.version += 1
                        obj.save()
            elif area == "walls" and action == "split":
                obj = get_object(scene, p.get("wall_id"), "walls")
                if obj.data["kind"] != "wall":
                    raise MapError("Doors cannot be split.")
                x, y = number(p.get("x")), number(p.get("y"))
                w = obj.data
                dx = w["x2"] - w["x1"]
                dy = w["y2"] - w["y1"]
                t = ((x - w["x1"]) * dx + (y - w["y1"]) * dy) / (dx * dx + dy * dy)
                if not 0.001 < t < 0.999:
                    raise MapError("Choose a point inside the wall.")
                x = w["x1"] + t * dx
                y = w["y1"] + t * dy
                SceneObject.objects.create(
                    scene=scene, kind="walls", data=wall({**w, "x1": x, "y1": y})
                )
                obj.data = wall({**w, "x2": x, "y2": y})
                obj.version += 1
                obj.save()
            else:
                raise MapError("Unknown object command.")
        elif area == "light-selection":
            if action == "clear":
                from .blueprint_runtime import detach_scene_lights
                detach_scene_lights(scene.pk, level_elements(scene).filter(kind="lights").values_list("pk", flat=True))
                from .torches import detach_component
                for child in list(level_elements(scene).filter(kind="lights")):
                    detach_component(scene, child.pk)
                level_elements(scene).filter(kind="lights").delete()
            elif action == "paste":
                rows = p.get("effects")
                if (
                    not isinstance(rows, list)
                    or not 1 <= len(rows) <= 500
                    or scene.elements.count() + len(rows) > 5000
                ):
                    raise MapError("Invalid light selection.")
                result = {"effects": []}
                for row in rows:
                    if not isinstance(row, dict) or row.get("kind") != "light":
                        raise MapError("Invalid light selection.")
                    obj = SceneObject.objects.create(
                        scene=scene, kind="lights", data=light(row.get("data"))
                    )
                    result["effects"].append({"kind": "light", "id": str(obj.pk)})
            elif action in ("transform", "delete"):
                refs = p.get("effects")
                if not isinstance(refs, list) or not 1 <= len(refs) <= 500:
                    raise MapError("Invalid light selection.")
                for ref in refs:
                    if not isinstance(ref, dict) or ref.get("kind") != "light":
                        raise MapError("Invalid light selection.")
                    obj = get_object(scene, ref.get("id"), "lights")
                    if action == "delete":
                        from .blueprint_runtime import detach_scene_lights
                        detach_scene_lights(scene.pk, [obj.pk])
                        from .torches import detach_component
                        detach_component(scene, obj.pk)
                        obj.delete()
                    else:
                        obj.data = light(
                            {
                                **obj.data,
                                "x": obj.data["x"] + number(p.get("dx", 0)),
                                "y": obj.data["y"] + number(p.get("dy", 0)),
                                "rotation": (
                                    obj.data["rotation"] + number(p.get("rotation", 0))
                                )
                                % 360,
                            }
                        )
                        obj.version += 1
                        obj.save()
            else:
                raise MapError("Unknown light selection command.")
        elif area == "wall-selection":
            if action == "clear":
                from .blueprint_lifecycle import destroy_objects
                destroy_objects(scene, who, level_elements(scene).filter(kind="walls"))
            elif action == "paste":
                rows = p.get("walls")
                if not isinstance(rows, list) or not 1 <= len(rows) <= 500:
                    raise MapError("Invalid wall selection.")
                if scene.elements.count() + len(rows) > 5000:
                    raise MapError("Scene object limit reached.")
                result = {
                    "walls": [
                        str(
                            SceneObject.objects.create(
                                scene=scene, kind="walls", data=wall(
                                    w, campaign_id=scene.campaign_id, scene_id=scene.pk
                                )
                            ).pk
                        )
                        for w in rows
                    ]
                }
            elif action in ("move", "delete"):
                ids = p.get("wall_ids")
                if not isinstance(ids, list) or not 1 <= len(ids) <= 500:
                    raise MapError("Invalid wall selection.")
                rows = [get_object(scene, pk, "walls") for pk in ids]
                if action == "delete":
                    from .blueprint_lifecycle import destroy_objects
                    destroy_objects(scene, who, rows)
                for obj in rows:
                    if action == "delete":
                        continue
                    else:
                        dx, dy = number(p.get("dx")), number(p.get("dy"))
                        obj.data = wall(
                            {
                                **obj.data,
                                **{
                                    f"{axis}{n}": obj.data[f"{axis}{n}"]
                                    + (dx if axis == "x" else dy)
                                    for n in (1, 2)
                                    for axis in ("x", "y")
                                },
                            }
                        )
                        obj.version += 1
                        obj.save()
            else:
                raise MapError("Unknown wall selection command.")
        elif area == "lighting" and action == "update":
            env.lighting = {
                "mode": choice(p.get("mode"), {"none", "manual", "dynamic"}),
                "darkness": number(p.get("darkness", 1), 0, 1),
                "lights_out": boolean(p.get("lights_out", True)),
                **{key: boolean(p.get(key, env.lighting.get(key, False)))
                   for key in ("remember_exploration", "restrict_gm_movement")},
            }
        elif area == "fog":
            fog = {
                "enabled": False,
                "baseline": "reveal_all",
                "ops": [],
                "version": 1,
                **env.fog,
            }
            expected = p.get('expected_version')
            if (settings.FOG_REQUIRE_EXPECTED_VERSION or expected is not None) and (
                type(expected) is not int or expected != fog['version']
            ):
                raise MapError('Manual lighting changed. Refresh and try again.', 'conflict')
            if action == "enable":
                fog.update(
                    enabled=True,
                    baseline=choice(p.get("initial"), {"hide_all", "reveal_all"}),
                    ops=[],
                )
            elif action == "disable":
                fog["enabled"] = False
            elif action == "reset":
                fog.update(
                    baseline=choice(p.get("to"), {"hide_all", "reveal_all"}), ops=[]
                )
            elif action == "paint":
                if not fog["enabled"]:
                    raise MapError("Manual lighting is not active in this scene.")
                ops = p.get("ops")
                if not isinstance(ops, list) or not 1 <= len(ops) <= settings.FOG_MAX_OPS_PER_COMMAND:
                    raise MapError("Invalid brush stroke.")
                if len(fog["ops"]) + len(ops) > 10000:
                    raise MapError("Reset manual lighting before adding more strokes.")
                for op in ops:
                    if not isinstance(op, dict):
                        raise MapError("Invalid brush stroke.")
                    mode = choice(op.get("mode"), {"hide", "reveal"})
                    shape = choice(op.get("shape"), {"circle", "square", "polygon"})
                    geom = op.get("geom")
                    if not isinstance(geom, dict):
                        raise MapError("Invalid brush geometry.")
                    if shape == "polygon":
                        points = geom.get("points_cells")
                        if (
                            not isinstance(points, list)
                            or not 3 <= len(points) <= settings.FOG_MAX_POLYGON_POINTS
                            or any(
                                not isinstance(pt, list) or len(pt) != 2
                                for pt in points
                            )
                        ):
                            raise MapError("Invalid brush polygon.")
                        clean = {
                            "points_cells": [[number(x, -settings.FOG_MAX_COORDINATE_ABS, settings.FOG_MAX_COORDINATE_ABS), number(y, -settings.FOG_MAX_COORDINATE_ABS, settings.FOG_MAX_COORDINATE_ABS)] for x, y in points]
                        }
                    else:
                        radius = "radius_cells" if shape == "circle" else "size_cells"
                        clean = {
                            k: number(geom.get(k), -settings.FOG_MAX_COORDINATE_ABS, settings.FOG_MAX_COORDINATE_ABS)
                            for k in ("center_x_cells", "center_y_cells")
                        }
                        clean[radius] = number(geom.get(radius), 0.01, 1000)
                    fog["ops"].append({"mode": mode, "shape": shape, "geom": clean})
            else:
                raise MapError("Unknown manual lighting command.")
            fog["version"] += 1
            env.fog = fog
        else:
            raise MapError("Unknown scene area.")
    env.version += 1
    env.save()
    from .blueprint_delays import cancel_invalid_delays
    cancel_invalid_delays(scene)
    return result
