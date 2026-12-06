"""Receive images from capable clients without fetching URLs or reading paths."""
import base64
import binascii
from datetime import timedelta
import hashlib

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from gravewright.campaigns.models import Campaign
from gravewright.journals.services import identifier
from gravewright.maps import builder_services, image_import, services
from gravewright.maps.models import MapAsset
from .models import AssistantImageChunk, AssistantImageUpload

CHUNK_BYTES = 144 * 1024
MAX_PENDING = 4


def receive(who, args):
    from .tools import ToolError, record
    upload_id = identifier(args['uploadId'])
    name = services.title(args['name'], 240)
    total, offset = args['totalBytes'], args['offset']
    if (type(total) is not int or not 1 <= total <= image_import.MAX_BYTES
            or type(offset) is not int or offset < 0 or offset % CHUNK_BYTES):
        raise ToolError('invalid_data', 'Invalid image size or chunk offset.')
    try:
        data = base64.b64decode(args['data'], validate=True)
    except (ValueError, binascii.Error):
        raise ToolError('invalid_data', 'Send image bytes encoded as base64.') from None
    if len(data) != min(CHUNK_BYTES, total - offset) or not data:
        raise ToolError('invalid_data', 'Invalid image chunk size or offset.')
    part = {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
    with transaction.atomic():
        Campaign.objects.select_for_update().get(pk=who.campaign_id)
        builder_services.authority(who.campaign_id, who.user_id)
        AssistantImageUpload.objects.filter(campaign_id=who.campaign_id, result={},
            created_at__lt=timezone.now() - timedelta(hours=24)).delete()
        upload = AssistantImageUpload.objects.filter(pk=upload_id).first()
        if upload is None:
            if offset != 0:
                raise ToolError('conflict', 'Start the image transfer at offset zero.')
            if AssistantImageUpload.objects.filter(campaign_id=who.campaign_id, result={}).count() >= MAX_PENDING:
                raise ToolError('limit_exceeded', 'Finish or cancel a pending image transfer first.')
            upload = AssistantImageUpload.objects.create(id=upload_id, campaign_id=who.campaign_id,
                user_id=who.user_id, name=name, total_bytes=total, sha256=args['sha256'])
        if upload.campaign_id != who.campaign_id or upload.user_id != who.user_id:
            raise ToolError('not_found', 'Image transfer not found.')
        if (upload.name, upload.total_bytes, upload.sha256) != (name, total, args['sha256']):
            raise ToolError('conflict', 'Use a new uploadId for a different image.')
        previous = upload.parts.get(str(offset))
        if previous is not None:
            if previous != part:
                raise ToolError('conflict', 'A retried image chunk must contain the same bytes.')
        else:
            if offset != upload.received:
                raise ToolError('conflict', 'Send the next chunk at the returned nextOffset.')
            AssistantImageChunk.objects.create(upload=upload, offset=offset, data=data)
            upload.parts[str(offset)] = part
            upload.received += len(data)
            upload.save(update_fields=['parts', 'received'])
        if upload.received < total:
            return {'uploadId': str(upload.pk), 'complete': False, 'nextOffset': upload.received}
    result = finish(who, upload)
    record('map_image', str(upload.pk), name, 'created', assetId=result['assetId'], undoable=False)
    return result


def finish(who, upload):
    from .tools import ToolError
    if upload.result:
        return completed(who, upload)
    raw = b''.join(bytes(chunk.data) for chunk in upload.chunks.order_by('offset'))
    state = AssistantImageUpload.objects.filter(pk=upload.pk).values('result').first()
    if state is None:
        raise ToolError('not_found', 'Image transfer not found.')
    if state['result']:
        upload.result = state['result']
        return completed(who, upload)
    if len(raw) != upload.total_bytes or hashlib.sha256(raw).hexdigest() != upload.sha256:
        raise ToolError('invalid_data', 'The complete image does not match its declared size and SHA-256.')
    decoded = image_import.decode(ContentFile(raw))
    stored = None
    try:
        with transaction.atomic():
            Campaign.objects.select_for_update().get(pk=who.campaign_id)
            builder_services.authority(who.campaign_id, who.user_id)
            current = AssistantImageUpload.objects.filter(pk=upload.pk, campaign_id=who.campaign_id,
                                                         user_id=who.user_id).first()
            if current is None:
                raise ToolError('not_found', 'Image transfer not found.')
            if current.result:
                return completed(who, current)
            if (current.name, current.total_bytes, current.sha256, current.received) != (
                    upload.name, upload.total_bytes, upload.sha256, upload.total_bytes):
                raise ToolError('conflict', 'The image transfer changed. Start a new transfer.')
            asset = MapAsset(campaign_id=who.campaign_id, name=upload.name,
                             width=decoded['width'], height=decoded['height'])
            asset.file.save('image.png', ContentFile(decoded['data']), save=False)
            stored = asset.file
            asset.save()
            current.result = {'uploadId': str(upload.pk), 'complete': True, 'assetId': str(asset.pk),
                              'name': asset.name, 'width': asset.width, 'height': asset.height,
                              'previewUrl': f'/game/map-assets/{asset.pk}'}
            current.save(update_fields=['result'])
            current.chunks.all().delete()
            from gravewright.maps.views import notify
            from gravewright.table.media import announce
            transaction.on_commit(lambda: notify(who.campaign_id), robust=True)
            transaction.on_commit(lambda: announce(who.campaign_id), robust=True)
        stored = None
        return current.result
    finally:
        if stored is not None:
            stored.delete(save=False)


def completed(who, upload):
    from .tools import ToolError
    if not MapAsset.objects.filter(pk=upload.result['assetId'], campaign_id=who.campaign_id).exists():
        raise ToolError('not_found', 'The imported image was removed from the library.')
    return upload.result


def cancel(who, args):
    from .tools import ToolError
    with transaction.atomic():
        Campaign.objects.select_for_update().get(pk=who.campaign_id)
        builder_services.authority(who.campaign_id, who.user_id)
        upload = AssistantImageUpload.objects.filter(pk=identifier(args['uploadId']), campaign_id=who.campaign_id,
                                                     user_id=who.user_id).first()
        if upload and upload.result:
            raise ToolError('conflict', 'The image is already imported. Manage it in the library.')
        if upload:
            upload.delete()
    return {'uploadId': args['uploadId'], 'cancelled': True}
