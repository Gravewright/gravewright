"""A placed merchant is reached only where the player sees it."""

import json
from uuid import uuid4

from django.test import TestCase

from api import maps as maps_api
from api import trade
from api.errors import AuthError, MapError
from gravewright.administration import archives
from gravewright.maps import services as maps
from gravewright.maps.models import Broadcast, MapAsset, Scene, SceneObject
from gravewright.maps.tests.test_concealment import DarkScene
from gravewright.maps.tests.test_fog import FogScene, square
from gravewright.realtime.dispatch import refreshes
from gravewright.trade import pins, services
from gravewright.trade.models import Stock, StockEntry


class Placing:
    def stock(self, **fields):
        row = Stock.objects.create(campaign=self.campaign, **{'name': 'Mira', 'open': True, 'money': 1000, **fields})
        StockEntry.objects.create(stock=row, name='Rope', type='gear', system_id=self.campaign.system, price=100)
        return row

    def objects(self, action, data, user=None):
        return maps_api.command(self.campaign.pk, (user or self.gm).pk, 'objects',
                                {'mapId': str(self.scene.pk), 'area': 'stockPins', 'action': action, 'data': data}, uuid4())

    def pin(self, stock, x, y=None, **fields):
        return self.objects('create', {'stockId': str(stock.pk), 'x': x, 'y': y or 1.5 * self.cell, **fields})['stockPin']

    def shops(self, user=None):
        return [row['id'] for row in trade.state(self.campaign.pk, (user or self.player).pk)['stocks']]

    def buy(self, stock):
        entry = stock.entries.get()
        return trade.command(self.campaign.pk, self.player.pk, 'buy',
                             {'id': str(stock.pk), 'entryId': str(entry.pk), 'quantity': 1, 'price': 100}, uuid4())


class FogTests(Placing, FogScene, TestCase):
    def test_the_gm_places_moves_and_removes_a_merchant(self):
        stock = self.stock(open=False)
        pin = self.pin(stock, self.far)
        row, = self.layers(self.master)['stockPins']
        self.assertEqual((row['label'], row['size'], row['open'], row['covered']), ('Mira', 1, False, True))
        moved = self.objects('update', {'id': pin['id'], 'version': 1, 'x': 1.5 * self.cell, 'size': 2})['stockPin']
        self.assertEqual((moved['version'], moved['size'], moved['stockId']), (2, 2, str(stock.pk)))
        self.assertFalse(self.layers(self.master)['stockPins'][0]['covered'])
        for data in ({'id': pin['id'], 'version': 1, 'x': 5}, {'id': pin['id'], 'version': 2, 'size': 9},
                     {'id': pin['id'], 'version': 2, 'x': 'a'}, {'id': pin['id'], 'version': 2, 'stockId': str(uuid4())}):
            with self.subTest(data=data), self.assertRaises(MapError):
                self.objects('update', data)
        with self.assertRaises(MapError):
            self.objects('create', {'stockId': str(uuid4()), 'x': 1, 'y': 1})
        with self.assertRaises(MapError):
            self.objects('delete', {'id': pin['id'], 'version': 2}, self.player)
        self.objects('delete', {'id': pin['id'], 'version': 2})
        self.assertFalse(SceneObject.objects.filter(kind=pins.KIND).exists())

    def test_a_player_sees_only_open_merchants_outside_the_fog(self):
        near, far, closed = self.stock(), self.stock(name='SECRET_FENCE'), self.stock(name='SECRET_CLOSED', open=False)
        self.pin(near, 1.5 * self.cell)
        self.pin(far, self.far)
        self.pin(closed, 1.5 * self.cell)
        row, = self.layers()['stockPins']
        self.assertEqual(set(row), {'id', 'kind', 'stockId', 'x', 'y', 'size', 'label', 'image'})
        self.assertEqual(row['stockId'], str(near.pk))
        self.assertNotIn('SECRET_', json.dumps(self.layers(), default=str))
        # The list of shops and the trades follow what the board shows.
        self.assertEqual(self.shops(), [str(near.pk)])
        self.buy(near)
        with self.assertRaisesRegex(MapError, 'not found'):
            self.buy(far)
        self.assertEqual(len(self.shops(self.gm)), 3)
        self.paint(square(1.5, 1.5, 3), square(8, 1.5, 3))
        self.assertEqual(set(self.shops()), {str(near.pk), str(far.pk)})
        self.buy(far)

    def test_a_merchant_without_a_place_is_reached_from_anywhere(self):
        stock = self.stock()
        self.assertEqual(self.shops(), [str(stock.pk)])
        elsewhere = Scene.objects.create(campaign=self.campaign, name='Cellar', visibility='players', width=500, height=500)
        SceneObject.objects.create(scene=elsewhere, kind=pins.KIND, data={'stockId': str(stock.pk), 'x': 1, 'y': 1, 'size': 1})
        self.assertEqual(self.shops(), [])
        Broadcast.objects.filter(campaign=self.campaign).delete()
        self.assertEqual(self.shops(), [])
        elsewhere.delete()
        self.assertEqual(self.shops(), [str(stock.pk)])

    def test_the_image_follows_the_merchant(self):
        image = MapAsset.objects.create(campaign=self.campaign, name='m.png', width=1, height=1)
        stock = self.stock(image=image)
        self.assertTrue(services.shows_asset(self.who, image.pk))
        self.pin(stock, self.far)
        self.assertFalse(services.shows_asset(self.who, image.pk))

    def test_changes_reach_the_boards_only_when_there_is_a_place(self):
        stock = self.stock()
        update = lambda version: trade.command(self.campaign.pk, self.gm.pk, 'update',  # noqa: E731
                                               {'id': str(stock.pk), 'version': version, 'name': 'Tomas'}, uuid4())
        self.assertNotIn('board', update(1))
        self.pin(stock, 1.5 * self.cell)
        result = update(2)
        self.assertEqual(set(refreshes(self.campaign.pk, 'trade', 'update', result)), {'maps.layers', 'resources:trade'})
        self.assertIn('resources:trade', refreshes(self.campaign.pk, 'maps', 'objects', {'stockPin': None}))
        self.assertNotIn('resources:trade', refreshes(self.campaign.pk, 'maps', 'objects', {}))
        self.assertIn('maps.layers', refreshes(self.campaign.pk, 'library', 'delete', {}))
        trade.command(self.campaign.pk, self.gm.pk, 'delete', {'id': str(stock.pk), 'version': 3}, uuid4())
        self.assertFalse(SceneObject.objects.filter(kind=pins.KIND).exists())

    def test_copies_of_the_campaign_keep_the_place_of_their_own_merchant(self):
        stock = self.stock()
        self.pin(stock, 1.5 * self.cell)
        raw = archives.export_campaign(self.campaign)
        copy = archives.import_campaign(raw, self.gm, 'Copy')
        row = SceneObject.objects.get(scene__campaign=copy, kind=pins.KIND)
        self.assertEqual(row.data['stockId'], str(Stock.objects.get(campaign=copy).pk))
        bare = archives.import_campaign(archives.export_campaign(self.campaign, {'trade': False}), self.gm, 'Bare')
        scene = Scene.objects.get(campaign=bare)
        from gravewright.maps import objects
        self.assertEqual(objects.layer_state(scene, maps.member(bare.pk, self.gm.pk))['stockPins'], [])
        payload, _ = archives.read_archive(raw)
        record = next(row for row in payload['records'] if row['fields'].get('kind') == pins.KIND)
        for change in ({'size': 99}, {'x': 'left'}, {'script': 1}):
            broken = {**record, 'fields': {**record['fields'], 'data': {**record['fields']['data'], **change}}}
            with self.subTest(change=change), self.assertRaises(AuthError):
                archives.validate_archived_trade(broken)


class DarkTests(Placing, DarkScene, TestCase):
    def test_a_merchant_in_the_dark_is_out_of_reach(self):
        near, far = self.stock(), self.stock(name='SECRET_FENCE')
        self.pin(near, 2 * self.cell)
        self.pin(far, 5 * self.cell)
        self.assertEqual([row['stockId'] for row in self.layers()['stockPins']], [str(near.pk)])
        self.assertEqual(self.shops(), [str(near.pk)])
        self.assertEqual(len(self.layers(self.master)['stockPins']), 2)
