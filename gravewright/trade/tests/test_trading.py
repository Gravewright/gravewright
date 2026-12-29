"""Buying and selling change money, stock and sheet together, or nothing at all."""

import json
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings

from api import trade
from api.errors import AuthError, JournalError, MapError
from gravewright.accounts.models import User
from gravewright.actors.models import Actor
from gravewright.campaigns.models import Campaign, Membership
from gravewright.chat.models import Message
from gravewright.chat.services import public_message
from gravewright.items.models import Item
from gravewright.modules import frontend
from gravewright.modules.models import ModuleSet, Package
from gravewright.modules.packages import ModuleFailure, host
from gravewright.trade import sheets
from gravewright.trade.models import Stock, StockEntry

COINS = [{'path': 'purse.pp', 'value': 1000}, {'path': 'purse.gp', 'value': 100},
         {'path': 'purse.sp', 'value': 10}, {'path': 'purse.cp', 'value': 1}]
RULES = {
    'currency': 'gp', 'actorTypes': ['hero'], 'coins': COINS,
    'price': {'path': 'cost', 'units': {'pp': 1000, 'gp': 100, 'sp': 10, 'cp': 1}}, 'lot': 'bundle',
    'items': [{'path': 'weapons', 'types': ['weapon']}, {'path': 'bag.items', 'types': ['gear']}],
    'entry': {'id': '$id', 'source': '$source', 'name': '$name', 'type': '$type', 'data': '$data',
              'quantity': '$quantity', 'equipped': False},
}


def manifest(rules):
    return {'id': 'test.wares', 'name': 'Wares', 'version': '1.0.0', 'description': 'Test system', 'author': 'Test',
            'license': 'MIT', 'entry': 'main.js', 'sdk': {'requires': '>=1.0.0 <2.0.0', 'tested': '1.4.0'},
            'system': {'actorTypes': [{'id': 'hero', 'label': 'Hero'}, {'id': 'beast', 'label': 'Beast'}],
                       'itemTypes': [{'id': 'weapon', 'label': 'Weapon'}], 'trade': rules}}


class SheetRuleTests(SimpleTestCase):
    def test_the_manifest_block_is_validated(self):
        validate = lambda rules: host().contracts.validate('schemas/manifest.json', manifest(rules))  # noqa: E731
        validate(RULES)
        validate({key: RULES[key] for key in ('coins', 'items', 'entry')})
        for change in ({'coins': []}, {'coins': [{'path': 'a..b', 'value': 1}]}, {'coins': [{'path': 'a', 'value': 0}]},
                       {'price': {'path': 'cost', 'units': {'gp': 1.5}}}, {'items': [{'types': ['x']}]}, {'script': 'x'}):
            with self.subTest(change=change), self.assertRaises((ValidationError, ModuleFailure)):
                validate({**RULES, **change})

    def test_prices_are_read_from_numbers_and_text(self):
        for value, wanted in (('15 gp', 1500), ('1,500 GP', 150_000), ('2.5 sp', 25), ('0,5 gp', 50), ('$200', 20_000), (3, 300),
                              ('12', 1200), ('5 cp.', 5), (0, 0), ('', None), ('Varies', None), ('10 gp per day', None),
                              ('3 shells', None), (-1, None), (True, None), (None, None), ('1e9999999', None), ([], None)):
            with self.subTest(value=value):
                self.assertEqual(sheets.price(RULES, {'cost': value}), wanted)
        self.assertEqual(sheets.price({'price': {'path': 'a.cost', 'value': 1}}, {'a': {'cost': 25}}), 25)

    def purse(self, coins=COINS, **held):
        return sheets.Purse({'coins': coins}, {'purse': held})

    def test_paying_uses_the_fewest_coins_and_breaks_at_most_one(self):
        for held, price, left in (
                ({'gp': 20, 'cp': 300}, 1500, {'gp': 5, 'cp': 300}),
                ({'gp': 2}, 150, {'gp': 0, 'sp': 5}),
                ({'pp': 1}, 1, {'pp': 0, 'gp': 9, 'sp': 9, 'cp': 9}),
                ({'gp': 1, 'sp': 5, 'cp': 3}, 153, {'gp': 0, 'sp': 0, 'cp': 0}),
                ({'gp': '7', 'note': 'x'}, 200, {'gp': '5', 'note': 'x'}),
                ({'gp': 2.5}, 100, {'gp': 1.5})):
            with self.subTest(held=held, price=price):
                purse = self.purse(**held)
                before = purse.total
                purse.pay(price)
                self.assertEqual(purse.data['purse'], left)
                self.assertEqual(self.purse(**{k: v for k, v in left.items()}).total, before - price)

    def test_money_that_is_missing_or_unreadable_is_refused(self):
        with self.assertRaisesRegex(MapError, 'enough money'):
            self.purse(gp=1).pay(101)
        for value in ('ten', -5, True, [], '1/2', '9e999999999'):
            with self.subTest(value=value), self.assertRaisesRegex(MapError, 'not a number'):
                self.purse(gp=value)

    def test_whole_and_divisible_single_coins(self):
        single = [{'path': 'purse.cash', 'value': 100}]
        purse = self.purse(single, cash=10)
        self.assertEqual(sheets.step({'coins': single}), 100)
        with self.assertRaisesRegex(MapError, 'exactly'):
            purse.pay(250)
        purse = self.purse([{**single[0], 'fraction': True}], cash='10')
        purse.pay(250)
        self.assertEqual(purse.data['purse'], {'cash': '7.5'})
        purse = self.purse([{**single[0], 'fraction': True}], cash='')
        purse.receive(333)
        self.assertEqual(purse.data['purse'], {'cash': 3.33})

    def test_a_payment_is_received_up_to_the_main_unit(self):
        purse = self.purse()
        purse.receive(5025)
        self.assertEqual(purse.data['purse'], {'gp': 50, 'sp': 2, 'cp': 5})


@override_settings(CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}})
class TradeCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gm = User.objects.create(email='trade-gm@example.test', name='GM', role='owner')
        cls.player = User.objects.create(email='trade-player@example.test', name='Player')
        cls.other = User.objects.create(email='trade-other@example.test', name='Other')
        cls.campaign = Campaign.objects.create(owner=cls.gm, name='Trade campaign')
        for user, role in ((cls.gm, 'gm'), (cls.player, 'player'), (cls.other, 'player')):
            Membership.objects.create(campaign=cls.campaign, user=user, role=role)
        cls.sword = Item.objects.create(campaign=cls.campaign, name='Sword', type='weapon', system_id='test.wares',
                                        data={'cost': '15 gp', 'damage': 8})
        cls.arrows = Item.objects.create(campaign=cls.campaign, name='Arrows', type='gear', system_id='test.wares',
                                         data={'cost': '1 gp', 'bundle': 20})
        cls.hero = Actor.objects.create(campaign=cls.campaign, name='Aria', type='hero',
                                        permissions={str(cls.player.pk): 'owner'}, data={'purse': {'gp': 50}, 'level': 3})

    def install(self, rules=RULES):
        Package.objects.create(module_id='test.wares', version='1.0.0', digest='0' * 64, manifest=manifest(rules), record={})
        ModuleSet.objects.update_or_create(campaign=self.campaign, defaults={'modules': {'test.wares': '1.0.0'}})
        self.campaign.system = 'test.wares'
        self.campaign.save()

    def run_command(self, action, payload, user=None, request_id=None):
        return trade.command(self.campaign.pk, (user or self.player).pk, action, payload, request_id or uuid4())

    def shop(self, *items, **fields):
        shop = self.run_command('create', {'name': 'Mira', 'open': True, 'money': 10_000, **fields}, self.gm)['id']
        for item, values in items:
            self.run_command('entry-add', {'id': shop, 'sources': [{'itemId': str(item.pk)}], **values}, self.gm)
        return shop

    def entry(self, name):
        return StockEntry.objects.get(name=name)

    def buy(self, shop, name, quantity=1, user=None, **changes):
        entry = self.entry(name)
        return self.run_command('buy', {'id': shop, 'entryId': str(entry.pk), 'actorId': str(self.hero.pk),
                                        'quantity': quantity, 'price': entry.price, **changes}, user)

    def goods(self, shop, user=None):
        return trade.goods(self.campaign.pk, (user or self.player).pk, shop, str(self.hero.pk))

    def sell(self, shop, owned, quantity=1, user=None, **changes):
        item = next(row for row in self.goods(shop)['items'] if row['name'] == owned)
        return self.run_command('sell', {'id': shop, 'itemId': item['id'], 'actorId': str(self.hero.pk),
                                         'quantity': quantity, 'price': item['price'], **changes}, user)

    def snapshot(self):
        self.hero.refresh_from_db()
        return (self.hero.data, self.hero.version, self.hero.sheet_version, Message.objects.count(),
                [(row.money, row.version) for row in Stock.objects.all()],
                sorted((str(row.pk), row.name, row.quantity) for row in StockEntry.objects.all()))

    def refused(self, error, call, *args, **values):
        before = self.snapshot()
        with self.assertRaisesRegex((MapError, JournalError, AuthError), error):
            call(*args, **values)
        self.assertEqual(self.snapshot(), before)


class TradingTests(TradeCase):
    def test_the_system_gives_the_first_price_and_currency(self):
        self.install()
        shop = self.shop((self.sword, {}), (self.arrows, {'price': 5}))
        self.assertEqual((self.entry('Sword').price, self.entry('Arrows').price), (1500, 5))
        self.assertEqual(Stock.objects.get(pk=shop).currency, 'gp')

    def test_buying_moves_money_and_item_together(self):
        self.install()
        shop = self.shop((self.sword, {'quantity': 3}), (self.arrows, {}))
        result = self.buy(shop, 'Sword', 2)
        self.assertEqual((result['total'], result['quantity']), (3000, 2))
        self.hero.refresh_from_db()
        owned, = self.hero.data['weapons']
        self.assertEqual({key: owned[key] for key in ('name', 'type', 'data', 'quantity', 'equipped', 'source')},
                         {'name': 'Sword', 'type': 'weapon', 'data': {'cost': '15 gp', 'damage': 8}, 'quantity': 2,
                          'equipped': False, 'source': str(self.sword.pk)})
        self.assertEqual((self.hero.data['purse'], self.hero.data['level'], self.hero.sheet_version), ({'gp': 20}, 3, 2))
        self.assertEqual((Stock.objects.get().money, self.entry('Sword').quantity), (13_000, 1))
        # A pack is bought by its pieces, and an identical item joins the one already owned.
        self.buy(shop, 'Arrows', 2)
        self.buy(shop, 'Arrows')
        self.buy(shop, 'Sword')
        self.hero.refresh_from_db()
        self.assertEqual([row['quantity'] for row in self.hero.data['bag']['items']], [60])
        self.assertEqual([row['quantity'] for row in self.hero.data['weapons']], [3])
        self.assertIsNone(self.entry('Arrows').quantity)

    def test_an_equipped_item_is_not_joined(self):
        self.install()
        shop = self.shop((self.sword, {}))
        self.buy(shop, 'Sword')
        self.hero.refresh_from_db()
        self.hero.data['weapons'][0]['equipped'] = True
        self.hero.save()
        self.buy(shop, 'Sword')
        self.hero.refresh_from_db()
        self.assertEqual([(row['quantity'], row['equipped']) for row in self.hero.data['weapons']], [(1, True), (1, False)])
        self.assertEqual(len({row['id'] for row in self.hero.data['weapons']}), 2)

    def test_refused_purchases_change_nothing(self):
        self.install()
        shop = self.shop((self.sword, {'quantity': 2}))
        self.refused('enough left', self.buy, shop, 'Sword', 3)
        self.refused('price changed', self.buy, shop, 'Sword', price=1)
        for quantity in (0, -1, 1.5, True, None, '1'):
            self.refused('quantity', self.buy, shop, 'Sword', quantity)
        self.refused('denied', self.buy, shop, 'Sword', user=self.other)
        self.refused('denied', self.buy, shop, 'Sword', actorId=str(uuid4()))
        self.refused('Invalid', self.buy, shop, 'Sword', actorId=None)
        self.refused('Invalid merchant or chest', self.buy, shop, 'Sword', discount=1)
        StockEntry.objects.update(price=2600)
        self.refused('enough money', self.buy, shop, 'Sword', 2)
        StockEntry.objects.update(type='spell')
        self.refused('does not fit', self.buy, shop, 'Sword')
        StockEntry.objects.update(type='weapon', hidden=True)
        self.refused('no longer here', self.buy, shop, 'Sword')
        StockEntry.objects.update(hidden=False)
        Stock.objects.update(open=False)
        self.refused('not found', self.buy, shop, 'Sword')
        Stock.objects.update(open=True)
        Actor.objects.update(type='beast')
        self.refused('cannot trade', self.buy, shop, 'Sword')

    def test_the_last_item_goes_to_one_buyer_and_a_retry_buys_once(self):
        self.install()
        shop, request = self.shop((self.sword, {'quantity': 1})), uuid4()
        entry = self.entry('Sword')
        payload = {'id': shop, 'entryId': str(entry.pk), 'actorId': str(self.hero.pk), 'quantity': 1, 'price': 1500}
        first = self.run_command('buy', payload, request_id=request)
        self.assertEqual(self.run_command('buy', payload, request_id=request), first)
        self.hero.refresh_from_db()
        self.assertEqual((self.hero.data['purse']['gp'], Message.objects.count()), (35, 1))
        self.refused('enough left', self.buy, shop, 'Sword')

    def test_selling_pays_the_rate_and_puts_the_item_on_display(self):
        self.install()
        shop = self.shop()
        self.hero.data.update(weapons=[{'id': 'a', 'name': 'Axe', 'type': 'weapon', 'data': {'cost': '25 gp'}, 'quantity': 3}],
                              bag={'items': [{'id': 'b', 'name': 'Arrows', 'type': 'gear', 'data': self.arrows.data, 'quantity': 30}]},
                              spells=[{'id': 'c', 'name': 'Light', 'type': 'spell', 'data': {}}])
        self.hero.save()
        seen = self.goods(shop)
        self.assertEqual((seen['money'], seen['step']), (5000, 1))
        self.assertEqual([(row['name'], row['quantity'], row['lot'], row['price']) for row in seen['items']],
                         [('Axe', 3, 1, 2500), ('Arrows', 1, 20, 100)])
        self.assertEqual(self.sell(shop, 'Axe', 2)['total'], 2500)
        self.assertEqual(self.sell(shop, 'Arrows')['total'], 50)
        self.hero.refresh_from_db()
        self.assertEqual(self.hero.data['purse'], {'gp': 75, 'sp': 5})
        self.assertEqual((self.hero.data['weapons'][0]['quantity'], self.hero.data['bag']['items'][0]['quantity']), (1, 10))
        self.assertEqual(Stock.objects.get().money, 10_000 - 2550)
        self.assertEqual((self.entry('Axe').quantity, self.entry('Axe').price, self.entry('Axe').item_id), (2, 2500, None))
        self.sell(shop, 'Axe')
        self.hero.refresh_from_db()
        self.assertEqual((self.hero.data['weapons'], self.entry('Axe').quantity), ([], 3))
        self.buy(shop, 'Axe')

    def test_the_merchant_buys_only_what_it_can_pay(self):
        self.install()
        shop = self.shop(money=1000)
        self.hero.data['weapons'] = [{'id': 'a', 'name': 'Relic', 'type': 'weapon', 'data': {'cost': '1000 gp'}, 'quantity': 1},
                                     {'id': 'b', 'name': 'Odd', 'type': 'weapon', 'data': {}, 'quantity': 1}]
        self.hero.save()
        self.refused('merchant does not have enough', self.sell, shop, 'Relic')
        self.refused('no price', self.sell, shop, 'Odd', price=100)
        self.refused('price changed', self.sell, shop, 'Relic', price=1)
        self.refused('enough left', self.sell, shop, 'Relic', 2)
        self.refused('denied', self.sell, shop, 'Relic', user=self.other)
        self.refused('no longer in', self.sell, shop, 'Relic', itemId='zz')
        self.refused('Invalid merchant or chest', self.sell, shop, 'Relic', name='Relic')
        Stock.objects.update(rate=0)
        self.refused('does not buy', self.sell, shop, 'Relic')

    def test_the_price_on_display_is_for_the_same_item_only(self):
        self.install()
        shop = self.shop((self.sword, {'price': 4000, 'quantity': 1}))
        self.hero.data['weapons'] = [
            {'id': 'a', 'name': 'Sword', 'type': 'weapon', 'data': self.sword.data, 'quantity': 1},
            {'id': 'b', 'name': 'Sword', 'type': 'weapon', 'data': {'cost': '1 gp', 'damage': 1}, 'quantity': 1}]
        self.hero.save()
        self.assertEqual([row['price'] for row in self.goods(shop)['items']], [4000, 100])
        self.sell(shop, 'Sword')
        self.assertEqual(self.entry('Sword').quantity, 2)
        # A hidden entry neither tells its price nor receives the item.
        StockEntry.objects.update(hidden=True)
        self.assertEqual([row['price'] for row in self.goods(shop)['items']], [100])

    def test_goods_require_the_sheet_and_an_open_merchant(self):
        self.install()
        shop = self.shop()
        with self.assertRaises(MapError):
            self.goods(shop, self.other)
        Actor.objects.update(permissions={str(self.player.pk): 'read'})
        with self.assertRaises(MapError):
            self.goods(shop)
        Actor.objects.update(permissions={str(self.player.pk): 'owner'})
        self.assertEqual(frontend.invoke(self.campaign.pk, self.player.pk, 'trade', 'goods',
                                         {'id': shop, 'actorId': str(self.hero.pk)})['money'], 5000)
        Stock.objects.update(open=False)
        with self.assertRaises(MapError):
            self.goods(shop)

    def test_without_rules_the_sheet_is_left_to_the_table(self):
        shop, sheet = self.shop((self.sword, {'price': 1500, 'quantity': 1})), self.hero.data
        self.buy(shop, 'Sword')
        self.assertEqual((Stock.objects.get().money, self.entry('Sword').quantity), (11_500, 0))
        self.assertEqual(self.run_command('sell', {'id': shop, 'name': 'sword', 'quantity': 1, 'price': 1500})['total'], 750)
        self.assertEqual((StockEntry.objects.count(), self.entry('Sword').quantity), (1, 1))
        self.refused('price changed', self.run_command, 'sell', {'id': shop, 'name': 'Sword', 'quantity': 1, 'price': 9000})
        self.run_command('sell', {'id': shop, 'name': 'Gem', 'quantity': 3, 'price': 333, 'actorId': str(self.hero.pk)})
        gem = self.entry('Gem')
        self.assertEqual((gem.quantity, gem.price, gem.type, Stock.objects.get().money), (3, 333, '', 11_500 - 750 - 499))
        self.refused('enough', self.run_command, 'sell', {'id': shop, 'name': 'Crown', 'quantity': 1, 'price': 10 ** 9})
        self.refused('denied', self.run_command, 'sell', {'id': shop, 'name': 'Gem', 'quantity': 1, 'price': 333,
                                                          'actorId': str(self.hero.pk)}, self.other)
        self.hero.refresh_from_db()
        self.assertEqual((self.hero.data, self.hero.version), (sheet, 1))
        with self.assertRaises(MapError):
            self.goods(shop)

    def test_the_chat_records_a_trade_and_a_gm_trades_in_private(self):
        self.install()
        shop = self.shop((self.sword, {}))
        self.buy(shop, 'Sword', 2)
        row = Message.objects.get()
        self.assertEqual((row.visibility, row.text), ('public', 'Aria bought 2 × Sword from Mira: 30 gp'))
        html = public_message(row)['html']
        self.assertIn('Purchase', html)
        self.assertNotIn(str(self.sword.pk), json.dumps(public_message(row)))
        Stock.objects.update(open=False)
        self.buy(shop, 'Sword', user=self.gm)
        row = Message.objects.latest('id')
        self.assertEqual((row.visibility, [entry.user_id for entry in row.recipients.all()]), ('gm', [self.gm.pk]))

    def test_a_streamer_cannot_trade(self):
        self.install()
        shop = self.shop((self.sword, {}))
        Membership.objects.filter(user=self.other).update(role='streamer')
        with self.assertRaises((MapError, JournalError, AuthError)):
            self.buy(shop, 'Sword', user=self.other)
        self.assertEqual(Stock.objects.get().money, 10_000)
