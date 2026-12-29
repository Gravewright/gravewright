"""Keep the copies in every stock equal to the campaign item they are linked to."""

from django.db.models.signals import post_save
from django.dispatch import receiver

from gravewright.items.models import Item

from .models import StockEntry


@receiver(post_save, sender=Item, dispatch_uid='trade-item-copies')
def refresh_copies(instance, created, raw=False, **kwargs):
    if not created and not raw:
        StockEntry.objects.filter(item_id=instance.pk).update(
            name=instance.name, type=instance.type, system_id=instance.system_id, data=instance.data)
