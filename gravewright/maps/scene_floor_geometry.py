"""Coordinates between floor maps sharing a physical frame, without resampling."""
from . import scene_floors
from .services import DEFAULTS, MapError


def formation_scale(source, target):
    """One source cell expressed in destination cells of the same declared unit."""
    if source.settings.get("measureUnit", DEFAULTS["measureUnit"]) != target.settings.get("measureUnit", DEFAULTS["measureUnit"]):
        raise MapError("The floors use different measurement units.")
    return source.settings.get("measureValue", DEFAULTS["measureValue"]) / target.settings.get("measureValue", DEFAULTS["measureValue"])


def grid_point(source, target, x, y):
    """Map a local grid point through the building's native-pixel origin."""
    from .models import Scene
    from gravewright.tokens.services import geometry
    if source.campaign_id != target.campaign_id or scene_floors.building_id(source) != scene_floors.building_id(target):
        raise MapError("Invalid token command.")
    base_id = scene_floors.building_id(source)
    base = source if source.pk == base_id else target if target.pk == base_id else Scene.objects.get(pk=base_id, campaign_id=source.campaign_id)
    formation_scale(source, base)
    scale = formation_scale(source, target)
    source_cell, source_x, source_y, _, _ = geometry(source)
    target_cell, target_x, target_y, _, _ = geometry(target)
    base_cell = base.settings.get("gridSize", DEFAULTS["gridSize"])
    base_measure = base.settings.get("measureValue", DEFAULTS["measureValue"])
    target_measure = target.settings.get("measureValue", DEFAULTS["measureValue"])
    a, b = scene_floors.placement(source), scene_floors.placement(target)
    return tuple((point + origin / source_cell) * scale
                 + (a[offset] - b[offset]) * base_measure / base_cell / target_measure
                 - destination / target_cell
                 for point, origin, destination, offset in ((x, source_x, target_x, "offsetX"),
                                                            (y, source_y, target_y, "offsetY")))
