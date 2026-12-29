"""Keep stocks consistent with the campaign items and sheets they are linked to."""

from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver

from gravewright.actors.models import Actor
from gravewright.items.models import Item

from . import sheets
from .models import Stock, StockEntry


@receiver(post_save, sender=Item, dispatch_uid='trade-item-copies')
def refresh_copies(instance, created, raw=False, **kwargs):
    if not created and not raw:
        for entry in StockEntry.objects.filter(item_id=instance.pk).select_related('stock__campaign'):
            rule = sheets.rules(entry.stock.campaign)
            # The price follows the item until the GM writes another one in the stock.
            if entry.price == (sheets.price(rule, entry.data) or 0):
                entry.price = sheets.price(rule, instance.data) or 0
            entry.name, entry.type, entry.system_id, entry.data = instance.name, instance.type, instance.system_id, instance.data
            entry.save(update_fields=['name', 'type', 'system_id', 'data', 'price'])


@receiver(pre_delete, sender=Actor, dispatch_uid='trade-sheet-drops')
def keep_drops(instance, **kwargs):
    """The drops of a deleted sheet stay with the GM, as a chest that players do not see."""
    Stock.objects.filter(actor=instance).update(kind='chest', actor=None, open=False, shown=False)
