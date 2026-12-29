"""Drops of a sheet: every creature that dies leaves its own loot, reached only where it is seen dead."""

import json
from uuid import uuid4

from django.test import TestCase

from api import tokens as tokens_api
from api import trade
from api.errors import MapError
from gravewright.actors.models import Actor
from gravewright.administration import archives
from gravewright.maps.models import MapAsset
from gravewright.maps.tests.test_fog import FogScene, square
from gravewright.realtime.dispatch import refreshes
from gravewright.tokens import services as tokens
from gravewright.tokens.models import Token
from gravewright.trade import services
from gravewright.trade.models import Stock, StockEntry


class DropTests(FogScene, TestCase):
    def setUp(self):
        super().setUp()
        self.goblin = Actor.objects.create(campaign=self.campaign, name='Goblin', type='npc', data={'token': {}})
        self.drops = self.run_command('create', {'kind': 'chest', 'name': 'SECRET_LIST', 'money': 300, 'currency': 'gp',
                                                 'actorId': str(self.goblin.pk)})['id']
        for name, hidden in (('Dagger', False), ('SECRET_RING', True)):
            StockEntry.objects.create(stock_id=self.drops, name=name, type='gear', system_id=self.campaign.system, quantity=2, hidden=hidden)

    def run_command(self, action, payload, user=None):
        return trade.command(self.campaign.pk, (user or self.gm).pk, action, payload, uuid4())

    def creature(self, x=1, actor=None, **fields):
        return Token.objects.create(scene=self.scene, actor=actor or self.goblin, grid_x=x, grid_y=1, **{'linked': False, **fields})

    def die(self, *rows):
        tokens_api.death_marker.set(self.campaign.pk, self.gm.pk, [str(row.pk) for row in rows], request_id=uuid4())

    def rise(self, *rows):
        tokens_api.death_marker.clear(self.campaign.pk, self.gm.pk, [str(row.pk) for row in rows], request_id=uuid4())

    def seen(self, user=None):
        return trade.state(self.campaign.pk, (user or self.player).pk)['stocks']

    def board(self, who=None):
        return {row['id']: row.get('loot') for row in tokens.rows(self.scene, who or self.who)}

    def loot(self, token):
        return Stock.objects.get(token=token)

    def take(self, token, quantity=1, user=None):
        loot = self.loot(token)
        entry = loot.entries.get(name='Dagger')
        return self.run_command('take', {'id': str(loot.pk), 'entryId': str(entry.pk), 'quantity': quantity}, user or self.player)

    def test_each_dead_creature_has_its_own_loot(self):
        rows = [self.creature(x) for x in (0, 1, 2)]
        self.assertEqual(self.seen(), [])
        self.die(*rows)
        self.assertEqual(len(self.seen()), 3)
        self.take(rows[0], 2)
        self.assertEqual([self.loot(row).entries.filter(name='Dagger').count() for row in rows], [0, 1, 1])
        self.assertEqual(StockEntry.objects.get(stock_id=self.drops, name='Dagger').quantity, 2)
        stock = self.seen()[0]
        self.assertEqual((stock['kind'], stock['name'], stock['money'], stock['open']), ('loot', 'Goblin', 300, True))

    def test_the_player_learns_nothing_before_the_death_or_about_the_list(self):
        row = self.creature()
        self.assertNotIn('loot', next(r for r in tokens.rows(self.scene, self.master) if r['id'] == str(row.pk)))
        self.die(row)
        text = json.dumps([self.seen(), tokens.rows(self.scene, self.who)], default=str)
        self.assertNotIn('SECRET_', text)
        self.assertNotIn(self.drops, text)
        self.assertEqual(self.board()[str(row.pk)], {'stockId': str(self.loot(row).pk), 'look': 'open'})
        self.assertEqual({stock['kind'] for stock in self.seen(self.gm)}, {'drops', 'loot'})
        with self.assertRaisesRegex(MapError, 'not found'):
            self.run_command('split', {'id': self.drops, 'count': 1, 'each': 300}, self.player)
        with self.assertRaises(MapError):
            self.run_command('take-money', {'id': self.drops, 'amount': 1})

    def test_hidden_drops_are_shown_after_a_test(self):
        row = self.creature()
        self.die(row)
        self.take(row, 2)
        self.run_command('take-money', {'id': str(self.loot(row).pk), 'amount': 300}, self.player)
        self.assertEqual(self.board()[str(row.pk)]['look'], 'empty')
        self.assertEqual(self.board(self.master)[str(row.pk)]['look'], 'open')
        ring = self.loot(row).entries.get()
        result = self.run_command('entry-update', {'id': str(ring.stock_id), 'entryId': str(ring.pk), 'version': 1, 'hidden': False})
        self.assertIn('tokens', refreshes(self.campaign.pk, 'trade', 'entry-update', result))
        self.assertEqual(self.board()[str(row.pk)]['look'], 'open')
        self.assertIn('SECRET_RING', json.dumps(self.seen()))

    def test_removing_the_marker_takes_the_loot_away_and_marking_again_does_not_refill_it(self):
        row = self.creature()
        self.die(row)
        self.take(row)
        self.rise(row)
        self.assertEqual((self.seen(), self.board()[str(row.pk)]), ([], None))
        self.assertEqual([stock['kind'] for stock in self.seen(self.gm)], ['drops'])
        with self.assertRaisesRegex(MapError, 'not found'):
            self.take(row)
        self.die(row)
        self.assertEqual(self.loot(row).entries.get(name='Dagger').quantity, 1)
        self.take(row)

    def test_the_loot_follows_what_the_player_sees(self):
        image = MapAsset.objects.create(campaign=self.campaign, name='d.png', width=1, height=1)
        Stock.objects.filter(pk=self.drops).update(image=image)
        self.assertFalse(services.shows_asset(self.who, image.pk))
        away, hidden = self.creature(8), self.creature(hidden=True)
        self.die(away, hidden)
        self.assertEqual(self.seen(), [])
        self.assertFalse(services.shows_asset(self.who, image.pk))
        for row in (away, hidden):
            with self.assertRaisesRegex(MapError, 'not found'):
                self.take(row)
        self.paint(square(1.5, 1.5, 3), square(8.5, 1.5, 3))
        self.assertEqual([stock['id'] for stock in self.seen()], [str(self.loot(away).pk)])
        self.assertTrue(services.shows_asset(self.who, image.pk))
        self.take(away)

    def test_a_masked_name_stays_masked(self):
        self.goblin.data = {'token': {'display': {'name': False}}}
        self.goblin.name = 'SECRET_LICH'
        self.goblin.save()
        row = self.creature(linked=True)
        self.die(row)
        self.assertEqual(self.seen()[0]['name'], '')
        self.take(row)
        from gravewright.chat.models import Message
        self.assertNotIn('SECRET', Message.objects.get().text)

    def test_closed_loot_waits_for_the_gm(self):
        self.run_command('update', {'id': self.drops, 'version': 1, 'open': False, 'shown': True})
        row = self.creature()
        self.die(row)
        self.assertEqual(self.board()[str(row.pk)]['look'], 'closed')
        self.assertEqual(set(self.seen()[0]), {'id', 'kind', 'name', 'image', 'open'})
        self.run_command('update', {'id': str(self.loot(row).pk), 'version': 1, 'shown': False})
        self.assertIsNone(self.board()[str(row.pk)])
        self.assertEqual(self.seen(), [])

    def test_linking_and_unlinking_a_sheet(self):
        chest = self.run_command('create', {'kind': 'chest', 'name': 'Coffer', 'open': True})['id']
        with self.assertRaisesRegex(MapError, 'already has drops'):
            self.run_command('update', {'id': chest, 'version': 1, 'actorId': str(self.goblin.pk)})
        with self.assertRaises(MapError):
            self.run_command('create', {'name': 'Shop', 'actorId': str(self.goblin.pk)})
        self.maps_place(chest)
        with self.assertRaisesRegex(MapError, 'not found'):
            self.maps_place(self.drops)
        orc = Actor.objects.create(campaign=self.campaign, name='Orc', type='npc', data={})
        self.assertEqual(len(self.layers()['stockPins']), 1)
        self.assertTrue(self.run_command('update', {'id': chest, 'version': 1, 'actorId': str(orc.pk)})['board'])
        self.assertEqual((self.layers(self.master)['stockPins'], self.seen()), ([], []))
        self.run_command('update', {'id': chest, 'version': 2, 'actorId': None})
        row = Stock.objects.get(pk=chest)
        self.assertEqual((row.kind, row.actor, row.open, row.shown), ('chest', None, False, False))

    def maps_place(self, stock):
        from api import maps
        maps.command(self.campaign.pk, self.gm.pk, 'objects', {'mapId': str(self.scene.pk), 'area': 'stockPins', 'action': 'create',
                     'data': {'stockId': stock, 'x': 1.5 * self.cell, 'y': 1.5 * self.cell}}, uuid4())

    def test_deleting_the_sheet_keeps_its_drops_away_from_players(self):
        row = self.creature()
        self.die(row)
        self.goblin.delete()
        kept = Stock.objects.get()
        self.assertEqual((str(kept.pk), kept.kind, kept.open), (self.drops, 'chest', False))
        self.assertEqual(self.seen(), [])

    def test_sheets_without_drops_leave_nothing(self):
        orc = Actor.objects.create(campaign=self.campaign, name='Orc', type='npc', data={})
        row = self.creature(actor=orc)
        self.die(row)
        self.assertFalse(Stock.objects.filter(kind='loot').exists())
        Stock.objects.filter(pk=self.drops).update(money=0)
        StockEntry.objects.all().delete()
        self.die(self.creature())
        self.assertFalse(Stock.objects.filter(kind='loot').exists())

    def test_archives_keep_loot_only_with_its_creature(self):
        row = self.creature()
        self.die(row)
        self.take(row)
        copy = archives.import_campaign(archives.export_campaign(self.campaign), self.gm, 'Copy')
        loot = Stock.objects.get(campaign=copy, kind='loot')
        self.assertEqual((loot.token.scene.campaign_id, loot.entries.get(name='Dagger').quantity), (copy.pk, 1))
        self.assertEqual(Stock.objects.get(campaign=copy, kind='drops').actor.name, 'Goblin')
        copy = archives.import_campaign(archives.export_campaign(self.campaign, {'actors': False}), self.gm, 'No sheets')
        kept = Stock.objects.get(campaign=copy)
        self.assertEqual((kept.kind, kept.open, kept.actor), ('chest', False, None))
        payload, _ = archives.read_archive(archives.export_campaign(self.campaign))
        record = next(r for r in payload['records'] if r['model'] == 'gravewright_trade.stock' and r['fields']['kind'] == 'loot')
        for change in ({'token': None}, {'kind': 'chest'}, {'actor': str(self.goblin.pk)}, {'kind': 'bag'}):
            with self.subTest(change=change), self.assertRaises(archives.AuthError):
                archives.validate_archived_trade({**record, 'fields': {**record['fields'], **change}})

    def test_the_table_is_told(self):
        self.assertIn('resources:trade', refreshes(self.campaign.pk, 'tokens', 'death-marker', {}))
        self.assertIn('resources:trade', refreshes(self.campaign.pk, 'actors', 'actor.delete', {}))
        row = self.creature()
        self.die(row)
        self.assertTrue(self.take(row)['loot'])
