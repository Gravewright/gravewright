"""Resolve one encounter across explicitly related floor maps.

The encounter keeps its original primary key and sightings. Ordinary nested maps
remain separate; ambiguous existing encounters are never silently merged.
"""
from gravewright.maps.scene_floors import building_id, siblings
from gravewright.maps.services import MapError
from django.db.models import Q
from .models import Encounter


def scenes(scene):
    return siblings(scene).values("pk")


def find(scene, *, strict=False):
    rows = list(Encounter.objects.filter(scene_id__in=scenes(scene)).select_related("scene"))
    populated = [row for row in rows if row.active or row.combatants or row.history]
    if len(populated) > 1:
        if strict:
            raise MapError("This building has more than one encounter. Finish or clear the other encounters first.", "conflict")
        # Keep the local tracker available so its GM can resolve the conflict.
        return next((row for row in rows if row.scene_id == scene.pk), None)
    if populated:
        return populated[0]
    return next((row for row in rows if row.scene_id == scene.pk),
                next((row for row in rows if row.scene_id == building_id(scene)), rows[0] if rows else None))


def get_or_create(scene):
    row = find(scene)
    if row is not None:
        return row, False
    find(scene, strict=True)
    return Encounter.objects.get_or_create(scene_id=building_id(scene))


def validate_detach(scene):
    """A relationship edit cannot strand participants in another map's tracker."""
    from gravewright.tokens.models import Token
    rows = list(Encounter.objects.filter(scene_id__in=scenes(scene)))
    ids = {entry["tokenId"] for row in rows for entry in row.combatants if entry.get("tokenId")}
    locations = {str(pk): owner for pk, owner in Token.objects.filter(pk__in=ids, scene__campaign_id=scene.campaign_id)
                 .values_list("pk", "scene_id")}
    for row in rows:
        for entry in row.combatants:
            location = locations.get(entry.get("tokenId"))
            if location is not None and ((row.scene_id == scene.pk) != (location == scene.pk)):
                raise MapError("Remove this map's combatants from the shared encounter before changing its floor relationship.", "conflict")


def validate_attach(scene, parent):
    """Linking maps must not choose between two existing initiative orders."""
    if building_id(scene) == building_id(parent):
        return
    rows = Encounter.objects.filter(Q(scene_id=scene.pk) | Q(scene_id__in=scenes(parent)))
    if sum(bool(row.active or row.combatants or row.history) for row in rows) > 1:
        raise MapError("This building has more than one encounter. Finish or clear the other encounters first.", "conflict")
