"""Validated campaign palette preferences with GM-only, retry-safe writes."""
from uuid import UUID

from django.db import transaction

from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps.services import MapError
from .models import TrayPreference, TrayPreferenceReceipt, default_tray_faces

FACES = tuple(default_tray_faces())


def validate_faces(faces):
    if (not isinstance(faces, list) or not 1 <= len(faces) <= len(FACES)
            or any(not isinstance(face, str) or face not in FACES for face in faces)
            or len(set(faces)) != len(faces)):
        raise ValueError('Invalid dice palette')
    return [face for face in FACES if face in faces]


def export_palette(campaign):
    row = TrayPreference.objects.filter(campaign=campaign).first()
    return row.faces if row else list(FACES)


def import_palette(campaign, faces, *, merge=False):
    """Campaign settings survive archives; merging content keeps target choices."""
    if merge:
        return
    faces = validate_faces(faces)
    row, _ = TrayPreference.objects.get_or_create(campaign=campaign, defaults={'faces': faces, 'version': 0})
    row.faces = faces
    row.version += 1
    row.save()
    from gravewright.realtime.dispatch import send
    transaction.on_commit(lambda: send(campaign.pk, {'type': 'room.dice_preferences'}), robust=True)


def member(campaign_id, user_id):
    who = Membership.objects.filter(campaign_id=campaign_id, user_id=user_id, user__is_active=True).first()
    if who is None:
        raise MapError('Not a member of this table.', 'forbidden')
    return who


def state(campaign_id, user_id):
    member(campaign_id, user_id)
    row = TrayPreference.objects.filter(campaign_id=campaign_id).first()
    return {'faces': row.faces if row else list(FACES), 'version': row.version if row else 0}


@transaction.atomic
def update(campaign_id, user_id, payload):
    # Campaign locking also serializes creation of the first preference row.
    Campaign.objects.select_for_update().filter(pk=campaign_id).first()
    who = member(campaign_id, user_id)
    if who.role != 'gm':
        raise MapError('Only the GM can configure the dice tray.', 'forbidden')
    if not isinstance(payload, dict) or set(payload) != {'faces', 'version', 'requestId'}:
        raise MapError('Invalid dice tray preferences.')
    faces, version = payload['faces'], payload['version']
    try:
        validate_faces(faces)
        if type(version) is not int or version < 0:
            raise ValueError()
    except ValueError:
        raise MapError('Choose at least one die from the available types.') from None
    try:
        request_id = UUID(payload['requestId'])
    except (ValueError, TypeError, AttributeError):
        raise MapError('Invalid dice tray preferences.') from None
    receipt = TrayPreferenceReceipt.objects.filter(campaign_id=campaign_id, user_id=user_id, request_id=request_id).first()
    if receipt:
        return receipt.result
    row = TrayPreference.objects.select_for_update().filter(campaign_id=campaign_id).first()
    if version != (row.version if row else 0):
        raise MapError('Dice tray preferences changed. Review the current selection and try again.', 'conflict')
    row = row or TrayPreference(campaign_id=campaign_id, version=0)
    row.faces = [face for face in FACES if face in faces]
    row.version += 1
    row.save()
    result = {'faces': row.faces, 'version': row.version}
    TrayPreferenceReceipt.objects.create(campaign_id=campaign_id, user_id=user_id, request_id=request_id, result=result)
    from gravewright.realtime.dispatch import send
    transaction.on_commit(lambda: send(campaign_id, {'type': 'room.dice_preferences'}), robust=True)
    return result
