"""Chests: closed ones tell nothing, and what is taken leaves the chest exactly once."""

import json
from uuid import uuid4

from django.test import TestCase

from api import trade
from api.errors import MapError
from gravewright.administration import archives
from gravewright.actors.models import Actor
from gravewright.chat.models import Message
from gravewright.maps.models import Broadcast, MapAsset, Scene
from gravewright.maps.tests.test_fog import FogScene, square
from gravewright.tokens.models import Token
from gravewright.trade import services
from gravewright.trade.models import Stock, StockEntry
from gravewright.trade.tests.test_pins import Placing
from gravewright.trade.tests.test_trading import TradeCase


class ChestCase(TradeCase):
    def chest(self, *items, **fields):
        return self.shop(*items, kind='chest', **{'name': 'Old chest', **fields})

    def take(self, chest, name, quantity=1, user=None, **changes):
        return self.run_command('take', {'id': chest, 'entryId': str(self.entry(name).pk), 'actorId': str(self.hero.pk),
                                         'quantity': quantity, **changes}, user)

    def seen(self, user=None):
        return trade.state(self.campaign.pk, (user or self.player).pk)['stocks']

    def second(self, user=None, **fields):
        return Actor.objects.create(campaign=self.campaign, name='Bram', type='hero', data={'purse': {}},
                                    permissions={str((user or self.other).pk): 'owner'}, **fields)


class ChestTests(ChestCase):
    def test_a_closed_chest_tells_nothing_about_its_contents(self):
        chest = self.chest((self.sword, {}), open=False, description='SECRET_TEXT')
        self.assertEqual(self.seen(), [])
        self.run_command('update', {'id': chest, 'version': 1, 'shown': True}, self.gm)
        row, = self.seen()
        self.assertEqual(row, {'id': chest, 'kind': 'chest', 'name': 'Old chest', 'image': None, 'open': False})
        for call in (lambda: self.take(chest, 'Sword'), lambda: self.run_command('take-money', {'id': chest, 'amount': 1}),
                     lambda: self.run_command('split', {'id': chest, 'count': 2, 'each': 5000})):
            self.refused('not found', call)
        self.run_command('update', {'id': chest, 'version': 2, 'open': True}, self.gm)
        row, = self.seen()
        self.assertEqual((row['money'], row['description'], [entry['name'] for entry in row['entries']]), (10_000, 'SECRET_TEXT', ['Sword']))
        self.assertNotIn('price', row['entries'][0])
        self.assertNotIn('rate', row)

    def test_hidden_items_appear_only_when_the_gm_shows_them(self):
        chest = self.chest((self.sword, {}), (self.arrows, {'hidden': True}))
        self.assertNotIn('Arrows', json.dumps(self.seen()))
        self.refused('no longer here', self.take, chest, 'Arrows')
        self.assertEqual(len(self.seen(self.gm)[0]['entries']), 2)
        entry = self.entry('Arrows')
        self.run_command('entry-update', {'id': chest, 'entryId': str(entry.pk), 'version': 1, 'hidden': False}, self.gm)
        self.take(chest, 'Arrows')

    def test_the_last_item_goes_to_one_player(self):
        chest = self.chest((self.sword, {'quantity': 2}))
        self.take(chest, 'Sword', 2)
        self.assertFalse(StockEntry.objects.exists())
        with self.assertRaises((MapError, StockEntry.DoesNotExist)):
            self.take(chest, 'Sword', user=self.other)
        chest = self.chest((self.arrows, {}))
        self.refused('not enough left', self.take, chest, 'Arrows', 2)
        record = Message.objects.get()
        self.assertEqual((record.text, record.visibility), ('Aria took 2 × Sword from Old chest', 'public'))

    def test_a_retried_take_happens_once(self):
        chest, request = self.chest((self.sword, {'quantity': 5})), uuid4()
        payload = {'id': chest, 'entryId': str(self.entry('Sword').pk), 'quantity': 1}
        for _attempt in range(2):
            self.run_command('take', payload, request_id=request)
        self.assertEqual(self.entry('Sword').quantity, 4)

    def test_with_rules_the_item_and_the_money_reach_the_sheet(self):
        self.install()
        chest = self.chest((self.sword, {'quantity': 2}))
        self.take(chest, 'Sword')
        self.run_command('take-money', {'id': chest, 'actorId': str(self.hero.pk), 'amount': 2550})
        self.hero.refresh_from_db()
        self.assertEqual([row['name'] for row in self.hero.data['weapons']], ['Sword'])
        self.assertEqual(self.hero.data['purse'], {'gp': 75, 'sp': 5})
        self.assertEqual(Stock.objects.get().money, 7450)
        self.refused('not enough money left', self.run_command, 'take-money', {'id': chest, 'actorId': str(self.hero.pk), 'amount': 7451})
        self.refused('Invalid amount', self.run_command, 'take-money', {'id': chest, 'actorId': str(self.hero.pk), 'amount': 0})
        self.refused('', self.run_command, 'take-money', {'id': chest, 'amount': 5})
        self.refused('', self.take, chest, 'Sword', user=self.other)  # Someone else's sheet.

    def test_the_money_splits_equally_among_the_characters(self):
        self.install()
        chest, bram = self.chest(money=1001), self.second()
        self.assertEqual(self.seen()[0]['split'], {'count': 2, 'each': 500})
        self.refused('shares changed', self.run_command, 'split', {'id': chest, 'count': 1, 'each': 1001})
        self.run_command('split', {'id': chest, 'count': 2, 'each': 500})
        self.hero.refresh_from_db()
        bram.refresh_from_db()
        self.assertEqual((self.hero.data['purse'], bram.data['purse']), ({'gp': 55}, {'gp': 5}))
        self.assertEqual(Stock.objects.get().money, 1)
        self.assertIsNone(self.seen()[0]['split'])
        self.refused('not enough money to split', self.run_command, 'split', {'id': chest, 'count': 2, 'each': 0})

    def test_characters_on_the_map_share_before_the_absent_ones(self):
        self.install()
        self.chest(money=1000)
        self.second()
        scene = Scene.objects.create(campaign=self.campaign, name='Cave', visibility='players', width=500, height=500)
        Broadcast.objects.create(campaign=self.campaign, scene=scene)
        self.assertEqual(self.seen()[0]['split'], {'count': 2, 'each': 500})
        Token.objects.create(scene=scene, actor=self.hero, grid_x=1, grid_y=1)
        self.assertEqual(self.seen()[0]['split'], {'count': 1, 'each': 1000})
        self.assertEqual(self.seen(self.gm)[0]['split'], {'count': 1, 'each': 1000})

    def test_without_rules_the_players_share_and_no_sheet_changes(self):
        chest = self.chest(money=1000)
        before = self.hero.data
        self.assertEqual(self.seen()[0]['split'], {'count': 2, 'each': 500})
        self.run_command('split', {'id': chest, 'count': 2, 'each': 500}, self.gm)
        self.hero.refresh_from_db()
        self.assertEqual((self.hero.data, Stock.objects.get().money), (before, 0))
        self.assertEqual(Message.objects.get().visibility, 'public')

    def test_a_share_that_a_sheet_cannot_hold_changes_nothing(self):
        self.install()
        chest = self.chest(money=1000)
        Actor.objects.create(campaign=self.campaign, name='Broken', type='hero', data={'purse': {'gp': 'many'}},
                             permissions={str(self.other.pk): 'owner'})
        self.refused('not a number', self.run_command, 'split', {'id': chest, 'count': 2, 'each': 500})

    def test_each_kind_keeps_its_own_fields_and_commands(self):
        chest, shop = self.chest((self.sword, {})), self.shop()
        for payload in ({'name': 'x', 'kind': 'chest', 'rate': 50}, {'name': 'x', 'shown': True}, {'name': 'x', 'kind': 'bag'}):
            self.refused('Invalid', self.run_command, 'create', payload, self.gm)
        self.refused('Invalid', self.run_command, 'update', {'id': shop, 'version': 1, 'shown': True}, self.gm)
        self.refused('', self.buy, chest, 'Sword')
        self.refused('', self.run_command, 'split', {'id': shop, 'count': 2, 'each': 1})
        entry = self.entry('Sword')
        for quantity in (None, 0):
            self.refused('Invalid quantity', self.run_command, 'entry-update',
                         {'id': chest, 'entryId': str(entry.pk), 'version': 1, 'quantity': quantity}, self.gm)

    def test_an_archive_keeps_the_chest(self):
        self.chest((self.sword, {'quantity': 2, 'hidden': True}), shown=True)
        copy = archives.import_campaign(archives.export_campaign(self.campaign), self.gm, 'Copy')
        row = Stock.objects.get(campaign=copy)
        self.assertEqual((row.kind, row.shown, row.open, row.money), ('chest', True, True, 10_000))
        self.assertEqual(list(row.entries.values_list('name', 'quantity', 'hidden')), [('Sword', 2, True)])


class ChestPinTests(Placing, FogScene, TestCase):
    def chest(self, **fields):
        return self.stock(kind='chest', **{'name': 'Coffer', 'open': False, **fields})

    def test_a_chest_on_the_map_shows_how_it_looks(self):
        chest = self.chest(money=0)
        self.pin(chest, 1.5 * self.cell)
        self.assertEqual(self.layers()['stockPins'], [])
        Stock.objects.update(shown=True)
        row, = self.layers()['stockPins']
        self.assertEqual((row['kind'], row['look']), ('chest', 'closed'))
        Stock.objects.update(open=True)
        self.assertEqual(self.layers()['stockPins'][0]['look'], 'open')
        chest.entries.update(hidden=True)  # A player is not told that something is still hidden.
        self.assertEqual(self.layers()['stockPins'][0]['look'], 'empty')
        self.assertEqual(self.layers(self.master)['stockPins'][0]['look'], 'open')
        chest.entries.all().delete()
        self.assertEqual(self.layers(self.master)['stockPins'][0]['look'], 'empty')
        Stock.objects.update(money=5)
        self.assertEqual(self.layers()['stockPins'][0]['look'], 'open')

    def test_a_chest_under_the_fog_is_out_of_reach(self):
        chest = self.chest(open=True, shown=True, image=MapAsset.objects.create(campaign=self.campaign, name='c.png', width=1, height=1))
        self.pin(chest, self.far)
        self.assertEqual((self.shops(), self.layers()['stockPins']), ([], []))
        self.assertFalse(services.shows_asset(self.who, chest.image_id))
        entry = chest.entries.get()
        take = lambda: trade.command(self.campaign.pk, self.player.pk, 'take',  # noqa: E731
                                     {'id': str(chest.pk), 'entryId': str(entry.pk), 'quantity': 1}, uuid4())
        chest.entries.update(quantity=1)
        with self.assertRaisesRegex(MapError, 'not found'):
            take()
        self.paint(square(1.5, 1.5, 3), square(8, 1.5, 3))
        self.assertIn('board', take())
