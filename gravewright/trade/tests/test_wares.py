"""Any system can stock a merchant: with equipment only, with its price, or by writing it."""

from django.test import SimpleTestCase

from api.errors import MapError
from gravewright.compendiums.models import Entry, Pack
from gravewright.items.models import Item
from gravewright.modules.models import Package
from gravewright.trade import services, wares
from gravewright.trade.models import StockEntry

from .test_trading import RULES, TradeCase

KINDS = [{'id': kind, 'label': kind.title()} for kind in
         ('weapon', 'gear', 'relic', 'spell', 'class', 'class-feature', 'background', 'weapon-mastery')]


class PriceTests(SimpleTestCase):
    def test_prices_are_read_in_any_language_and_shape(self):
        for value, wanted in (
                ('15 PO', 1500), ('5 PP', 50), ('5 pp', 5000), ('7 PC', 7), ('1.500 PO', 150_000), ('40.000 PO', 4_000_000),
                ('R$ 1.500,50', 150_050), ('PO 15', 1500), ('30 créditos', 3000), ('15 PO cada', 1500), (2.5, 250),
                ({'value': 5, 'unit': 'sp'}, 50), ({'gp': 1, 'sp': 5}, 150), ('Varia', None), ('2d6 gp', None),
                ('10-20 gp', None), ('1e9', None), ({'type': 'string'}, None), (float('inf'), None), ('9' * 5000, None)):
            with self.subTest(value=value):
                self.assertEqual(wares.amount(value, RULES['price']['units']), wanted)

    def test_a_system_that_declares_nothing_still_has_prices(self):
        for data, wanted in (({'price': 5}, 500), ({'system': {'cost': '15 gp'}}, 1500), ({'Preço': '3 PO'}, 300),
                             ({'details': {'price': {'value': 2, 'denomination': 'sp'}}}, 20), ({'damage': 8}, None), ({}, None)):
            with self.subTest(data=data):
                self.assertEqual(wares.price(None, data), wanted)

    def test_equipment_is_told_from_the_rest_by_its_type(self):
        self.assertEqual(wares.sold_types(None, KINDS), ['weapon', 'gear', 'relic'])
        self.assertEqual(wares.sold_types(RULES, KINDS), ['weapon', 'gear'])
        self.assertIsNone(wares.sold_types(None, []))


class StockingTests(TradeCase):
    def types(self, rules=RULES):
        self.install(rules)
        package = Package.objects.get()
        package.manifest['system']['itemTypes'] = KINDS
        if rules is None:
            del package.manifest['system']['trade']
        package.save()

    def offered(self, shop):
        rows = services.public_goods(self.campaign.pk, self.gm.pk, shop, None)['items']
        return {row['name']: row['price'] for row in rows}

    def test_only_equipment_is_offered_with_or_without_trade_rules(self):
        pack = Pack.objects.create(campaign=self.campaign, name='Book')
        for name, kind, cost in (('Rope', 'gear', '2 PO'), ('Fire', 'spell', '1 PO'), ('Wizard', 'class', '')):
            Entry.objects.create(pack=pack, name=name, kind='item', data={'name': name, 'type': kind, 'data': {'cost': cost}})
        for rules in (RULES, None):
            with self.subTest(rules=bool(rules)):
                Package.objects.all().delete()
                self.types(rules)
                self.assertEqual(self.offered(self.shop()), {'Sword': 1500, 'Arrows': 100, 'Rope': 200})
        with self.assertRaises(MapError):
            services.public_goods(self.campaign.pk, self.player.pk, self.shop(), None)

    def test_an_item_can_be_written_in_the_stock(self):
        shop = self.shop()
        self.run_command('entry-add', {'id': shop, 'sources': [{'name': 'Clock'}], 'price': 4000}, self.gm)
        self.assertEqual((self.entry('Clock').price, self.entry('Clock').type), (4000, ''))
        self.types()
        self.run_command('entry-add', {'id': shop, 'sources': [{'name': 'Map', 'type': 'gear'}], 'price': 200}, self.gm)
        self.buy(shop, 'Map')
        self.hero.refresh_from_db()
        self.assertEqual([row['name'] for row in self.hero.data['bag']['items']], ['Map'])
        for source in ({'name': 'Map'}, {'name': 'Map', 'type': 'spell'}, {'name': 'Map', 'type': 'x'}, {'name': ' ', 'type': 'gear'}):
            with self.subTest(source=source), self.assertRaises(MapError):
                self.run_command('entry-add', {'id': shop, 'sources': [source]}, self.gm)

    def test_the_price_follows_the_item_until_the_gm_changes_it(self):
        self.types()
        self.shop((self.sword, {}))

        def reprice(cost):
            item = Item.objects.get(pk=self.sword.pk)
            item.data = {**item.data, 'cost': cost}
            item.save()
            return StockEntry.objects.get().price
        self.assertEqual(reprice('20 gp'), 2000)
        StockEntry.objects.update(price=1)
        self.assertEqual(reprice('30 gp'), 1)
