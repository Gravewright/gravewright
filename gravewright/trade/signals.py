"""Keep stocks consistent with the campaign items and sheets they are linked to."""

from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver

from gravewright.actors.models import Actor
from gravewright.items.models import Item

from .models import Stock, StockEntry


@receiver(post_save, sender=Item, dispatch_uid='trade-item-copies')
def refresh_copies(instance, created, raw=False, **kwargs):
    if not created and not raw:
        StockEntry.objects.filter(item_id=instance.pk).update(
            name=instance.name, type=instance.type, system_id=instance.system_id, data=instance.data)


@receiver(pre_delete, sender=Actor, dispatch_uid='trade-sheet-drops')
def keep_drops(instance, **kwargs):
    """The drops of a deleted sheet stay with the GM, as a chest that players do not see."""
    Stock.objects.filter(actor=instance).update(kind='chest', actor=None, open=False, shown=False)
