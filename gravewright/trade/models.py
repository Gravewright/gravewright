"""Stocks of items and money kept outside character sheets.

A merchant sells and buys; a chest is taken from. The core knows quantities and amounts; what a coin
is called or where a sheet keeps it belongs to the system package.
"""

import uuid

from django.db import models


LOOTED = ('chest', 'loot')  # What players take from.


class Stock(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey('gravewright_campaigns.Campaign', on_delete=models.CASCADE, related_name='+')
    kind = models.CharField(max_length=12, choices=[('merchant', 'Merchant'), ('chest', 'Chest'),
                                                              ('drops', 'Drops of a sheet'), ('loot', 'Loot of a token')], default='merchant')
    name = models.CharField(max_length=120)
    description = models.TextField(max_length=4000, blank=True, default='')
    image = models.ForeignKey('gravewright_maps.MapAsset', null=True, blank=True, on_delete=models.SET_NULL,
                              related_name='+')
    # Amounts are hundredths of one unit of currency, so no sum ever rounds.
    money = models.BigIntegerField(default=0)
    currency = models.CharField(max_length=12, blank=True, default='')
    # Percentage of an item's price paid when buying from a character.
    rate = models.PositiveSmallIntegerField(default=50)
    # An open stock can be used. A chest may also be shown while it is closed.
    open = models.BooleanField(default=False)
    shown = models.BooleanField(default=False)
    # The drops linked to a sheet are only a list: each of its tokens that dies gets its own loot.
    actor = models.OneToOneField('gravewright_actors.Actor', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    token = models.OneToOneField('gravewright_tokens.Token', null=True, blank=True, on_delete=models.CASCADE, related_name='+')
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def visible(self):
        """Whether players may know about it, before asking where it stands."""
        return self.kind != 'drops' and (self.open or self.kind in LOOTED and self.shown)

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [
            models.CheckConstraint(condition=models.Q(money__gte=0), name='trade_stock_money'),
            models.CheckConstraint(condition=models.Q(kind__in=['merchant', 'chest', 'drops', 'loot']), name='trade_stock_kind'),
        ]


class StockEntry(models.Model):
    """One item for sale: a copy that follows the campaign item it is linked to."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stock = models.ForeignKey(Stock, on_delete=models.CASCADE, related_name='entries')
    # Deleting the item keeps the copy for sale; compendium entries never have an item.
    item = models.ForeignKey('gravewright_items.Item', null=True, blank=True, on_delete=models.SET_NULL,
                             related_name='+')
    name = models.CharField(max_length=120)
    type = models.CharField(max_length=80)
    system_id = models.CharField(max_length=120)
    data = models.JSONField(default=dict)
    price = models.BigIntegerField(default=0)
    # Null means the stock never runs out.
    quantity = models.PositiveIntegerField(null=True, blank=True)
    hidden = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [models.CheckConstraint(condition=models.Q(price__gte=0), name='trade_entry_price')]
