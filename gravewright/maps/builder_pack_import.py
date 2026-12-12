"""Copy authorized module artwork into a campaign without changing its projects."""
from copy import deepcopy
import logging
from pathlib import Path
from uuid import uuid5

from django.core.files import File
from django.db import transaction

from gravewright.campaigns.models import Campaign
from gravewright.journals.services import identifier
from . import builder_services as builder
from .models import MapAsset
from .services import MapError

logger = logging.getLogger(__name__)


def asset_view(row):
    return {"id": str(row.pk), "name": row.name, "url": f"/game/map-assets/{row.pk}",
            "width": row.width, "height": row.height, "builder": deepcopy(row.builder_metadata)}


def import_pack(campaign_id, user_id, module_id, pack_id, *, request_id):
    """Import an active package pack; retries reuse a receipt and stable asset IDs.

    Returned classifications can be added to a project with ``map_builder.save``.
    Existing project metadata and live scenes are never changed by this call.
    """
    from .builder_asset_packs import read_pack

    request_id = identifier(request_id)
    payload = {"moduleId": module_id, "packId": pack_id}
    digest = builder.fingerprint("import-asset-pack", campaign_id, payload)
    written = []
    try:
        with transaction.atomic():
            who = builder.authority(campaign_id, user_id)
            Campaign.objects.select_for_update().get(pk=who.campaign_id)
            who = builder.authority(campaign_id, user_id)
            cached = builder.replay(campaign_id, user_id, request_id, digest)
            if cached is not None:
                return cached
            pack = read_pack(campaign_id, user_id, module_id, pack_id)
            credits = {key: pack[key] for key in ("moduleId", "version", "id", "name", "author", "license",
                "source", "licenseUrl", "perspective") if key in pack}
            assets, classifications = [], []
            for entry in pack["assets"]:
                asset_id = uuid5(who.campaign_id, f'map-builder:{module_id}:{pack["digest"]}:{pack_id}:{entry["id"]}')
                row = MapAsset.objects.filter(pk=asset_id, campaign=who.campaign, generated_for__isnull=True).first()
                if row is None:
                    classification = {key: entry[key] for key in ("role", "name", "collection", "family") if key in entry}
                    classification.setdefault("collection", pack["name"][:80])
                    row = MapAsset(id=asset_id, campaign=who.campaign, name=entry["name"],
                        width=entry["width"], height=entry["height"],
                        builder_metadata={**classification, "pack": credits})
                    with Path(entry["path"]).open("rb") as stream:
                        row.file.save(f'{asset_id}{Path(entry["file"]).suffix.lower()}', File(stream), save=False)
                    written.append((row.file.storage, row.file.name))
                    row.save()
                assets.append(asset_view(row))
                classifications.append({"assetId": str(row.pk), **{key: row.builder_metadata[key]
                    for key in ("role", "name", "collection", "family") if key in row.builder_metadata}})
            response = {"assets": assets, "classifications": classifications, "pack": credits}
            builder.record(campaign_id, user_id, request_id, digest, response)
        return response
    except Exception as cause:
        for storage, name in written:
            try:
                storage.delete(name)
            except OSError:
                logger.exception("Could not clean up imported module image %s", name)
        if isinstance(cause, OSError):
            logger.exception("Could not copy module artwork into campaign %s", campaign_id)
            raise MapError("Could not copy the module images. Check the server storage and retry.") from None
        raise
