"""Merchants keep closed shops, hidden items and unlinked documents away from players."""

import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings

from api import items, resources, trade
from api.errors import MapError
from gravewright.accounts.models import User
from gravewright.accounts.services import AuthError
from gravewright.administration import archives
from gravewright.campaigns.models import Campaign, Membership
from gravewright.compendiums.models import Entry, Pack
from gravewright.items.models import Item
from gravewright.maps.models import MapAsset
from gravewright.realtime.dispatch import refreshes
from gravewright.trade import services
from gravewright.trade.models import Stock, StockEntry

PNG = bytes.fromhex('89504e470d0a1a0a0000000d4948445200000001000000010806000000'
                    '1f15c4890000000d49444154789c6360000002000001000500010d0a2db40000000049454e44ae426082')


@override_settings(CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}})
class MerchantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gm = User.objects.create(email='shop-gm@example.test', name='GM', role='owner')
        cls.player = User.objects.create(email='shop-player@example.test', name='Player')
        cls.campaign = Campaign.objects.create(owner=cls.gm, name='Shop campaign')
        cls.foreign = Campaign.objects.create(owner=cls.gm, name='Other campaign')
        for campaign in (cls.campaign, cls.foreign):
            Membership.objects.create(campaign=campaign, user=cls.gm, role='gm')
        Membership.objects.create(campaign=cls.campaign, user=cls.player, role='player')
        cls.sword = Item.objects.create(campaign=cls.campaign, name='Sword', type='weapon', system_id='x',
                                        data={'secret': 'CURSED_BLADE'})

    def run_command(self, action, payload, user=None, request_id=None):
        return trade.command(self.campaign.pk, (user or self.gm).pk, action, payload, request_id or uuid4())

    def state(self, user=None):
        return trade.state(self.campaign.pk, (user or self.gm).pk)

    def shop(self, **fields):
        return self.run_command('create', {'name': 'Mira', **fields})

    def stocked(self, **fields):
        shop = self.shop(open=True)
        entry = self.run_command('entry-add', {'id': shop['id'], 'sources': [{'itemId': str(self.sword.pk)}], **fields})
        return shop['id'], entry['entryIds'][0]

    def test_player_receives_nothing_about_a_closed_shop(self):
        shop = self.shop(description='SECRET_FENCE', money=10_000)
        self.assertEqual(self.state(self.player), {'stocks': [], 'types': [], 'sheets': None, 'isGM': False})
        self.assertEqual(self.state()['stocks'][0]['money'], 10_000)
        self.run_command('update', {'id': shop['id'], 'version': 1, 'open': True})
        seen = self.state(self.player)['stocks'][0]
        self.assertEqual((seen['name'], seen['money']), ('Mira', 10_000))
        self.assertFalse({'open', 'version', 'assetId'} & set(seen))

    def test_hidden_entries_and_item_documents_never_reach_the_player(self):
        shop, entry = self.stocked(price=1500, quantity=2, hidden=True)
        self.assertEqual(self.state(self.player)['stocks'][0]['entries'], [])
        self.run_command('entry-update', {'id': shop, 'entryId': entry, 'version': 1, 'hidden': False})
        row, = self.state(self.player)['stocks'][0]['entries']
        self.assertEqual(row, {'id': entry, 'name': 'Sword', 'type': 'weapon', 'price': 1500, 'quantity': 2, 'itemId': None})
        self.assertNotIn('CURSED_BLADE', json.dumps(self.state(self.player)))
        Item.objects.filter(pk=self.sword.pk).update(permissions={str(self.player.pk): 'read'})
        row, = self.state(self.player)['stocks'][0]['entries']
        self.assertEqual(row['itemId'], str(self.sword.pk))

    def test_linked_item_is_followed_and_survives_its_deletion(self):
        shop, _ = self.stocked()
        items.command(self.campaign.pk, self.gm.pk, 'update', {'id': str(self.sword.pk), 'version': 1,
                      'name': 'Long sword', 'data': {'damage': 8}}, uuid4())
        self.assertEqual(self.state()['stocks'][0]['entries'][0]['name'], 'Long sword')
        items.command(self.campaign.pk, self.gm.pk, 'delete', {'id': str(self.sword.pk), 'version': 2}, uuid4())
        row, = self.state()['stocks'][0]['entries']
        self.assertEqual((row['name'], row['itemId']), ('Long sword', None))
        self.assertEqual(StockEntry.objects.get().data, {'damage': 8})

    def test_compendium_entries_are_copied_in_the_given_order(self):
        pack = Pack.objects.create(campaign=self.campaign, name='Goods')
        rope = Entry.objects.create(pack=pack, name='Rope', kind='item', data={'name': 'Rope', 'type': 'gear', 'data': {'m': 15}})
        npc = Entry.objects.create(pack=pack, name='Thug', kind='actor', data={'name': 'Thug', 'type': 'npc', 'data': {}})
        shop = self.shop()['id']
        self.run_command('entry-add', {'id': shop, 'sources': [
            {'packId': str(pack.pk), 'id': str(rope.pk)}, {'itemId': str(self.sword.pk)}]})
        self.assertEqual([row['name'] for row in self.state()['stocks'][0]['entries']], ['Rope', 'Sword'])
        self.assertEqual(StockEntry.objects.get(name='Rope').data, {'m': 15})
        for source in ({'packId': str(pack.pk), 'id': str(npc.pk)}, {'packId': str(pack.pk), 'id': str(uuid4())},
                       {'packId': 'native:missing', 'id': 'x'}, {'itemId': str(uuid4())}, {}, 'x'):
            with self.subTest(source=source), self.assertRaises(MapError):
                self.run_command('entry-add', {'id': shop, 'sources': [source]})
        self.assertEqual(StockEntry.objects.count(), 2)

    def test_players_cannot_change_a_shop(self):
        shop, entry = self.stocked()
        for action, payload in (('create', {'name': 'Mine'}), ('update', {'id': shop, 'version': 1, 'money': 5}),
                                ('delete', {'id': shop, 'version': 1}),
                                ('entry-update', {'id': shop, 'entryId': entry, 'version': 1, 'price': 0}),
                                ('entry-remove', {'id': shop, 'entryId': entry, 'version': 1}),
                                ('entry-add', {'id': shop, 'sources': [{'itemId': str(self.sword.pk)}]})):
            with self.subTest(action=action), self.assertRaises(MapError):
                self.run_command(action, payload, self.player)

    def test_values_revisions_and_campaigns_are_checked(self):
        shop, entry = self.stocked()
        for fields in ({'money': -1}, {'money': 1.5}, {'money': True}, {'money': services.MAX_MONEY + 1}, {'rate': 201},
                       {'name': ' '}, {'currency': 'x' * 13}, {'open': 1}, {'kind': 'loot'}, {'assetId': str(uuid4())}):
            with self.subTest(fields=fields), self.assertRaises(MapError):
                self.run_command('update', {'id': shop, 'version': 1, **fields})
        for fields in ({'price': -1}, {'quantity': 1.5}, {'quantity': -1}, {'hidden': 'no'}, {'name': 'Other'}):
            with self.subTest(fields=fields), self.assertRaises(MapError):
                self.run_command('entry-update', {'id': shop, 'entryId': entry, 'version': 1, **fields})
        with self.assertRaisesRegex(MapError, 'changed'):
            self.run_command('update', {'id': shop, 'version': 2, 'money': 1})
        other = Stock.objects.create(campaign=self.foreign, name='Foreign')
        with self.assertRaises(MapError):
            self.run_command('update', {'id': str(other.pk), 'version': 1, 'money': 1})
        with self.assertRaises(MapError):
            self.run_command('entry-update', {'id': str(self.shop()['id']), 'entryId': entry, 'version': 1, 'price': 1})

    def test_repeated_request_creates_one_shop(self):
        rid = uuid4()
        self.assertEqual(self.run_command('create', {'name': 'A'}, request_id=rid),
                         self.run_command('create', {'name': 'A'}, request_id=rid))
        self.assertEqual(Stock.objects.count(), 1)

    def test_only_an_open_shop_shows_its_image(self):
        asset = MapAsset(campaign=self.campaign, name='SECRET_NAME.png', width=1, height=1)
        asset.file.save('image.png', ContentFile(PNG))
        self.addCleanup(asset.file.storage.delete, asset.file.name)
        shop = self.shop(assetId=str(asset.pk))
        self.client.force_login(self.player)
        url = f'/game/map-assets/{asset.pk}'
        self.assertEqual(self.client.get(url).status_code, 404)
        self.run_command('update', {'id': shop['id'], 'version': 1, 'open': True})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), PNG)
        self.assertEqual(self.state(self.player)['stocks'][0]['image'], url)
        self.assertNotIn('SECRET_NAME', json.dumps(self.state(self.player)))

    def test_item_and_image_changes_refresh_shops_only_when_there_are_any(self):
        self.assertNotIn('resources:trade', refreshes(self.campaign.pk, 'items', 'update', {}))
        self.assertEqual(refreshes(self.campaign.pk, 'library', 'delete', {}), [])
        self.shop()
        self.assertIn('resources:trade', refreshes(self.campaign.pk, 'items', 'update', {}))
        self.assertEqual(refreshes(self.campaign.pk, 'library', 'delete', {}), ['resources:trade'])
        self.assertEqual(refreshes(self.campaign.pk, 'trade', 'update', {}), ['resources:trade'])

    def test_archive_keeps_the_shop_and_rejects_invalid_amounts(self):
        self.stocked(price=250, quantity=3)
        raw = archives.export_campaign(self.campaign)
        copy = archives.import_campaign(raw, self.gm, 'Copy')
        entry = StockEntry.objects.get(stock__campaign=copy)
        self.assertEqual((entry.name, entry.price, entry.quantity), ('Sword', 250, 3))
        self.assertEqual(entry.item.campaign_id, copy.pk)
        without_items = archives.export_campaign(self.campaign, {'items': False})
        copy = archives.import_campaign(without_items, self.gm, 'No items')
        self.assertIsNone(StockEntry.objects.get(stock__campaign=copy).item_id)
        payload, blobs = archives.read_archive(raw)
        record = next(row for row in payload['records'] if row['model'] == 'gravewright_trade.stockentry')
        record['fields']['price'] = -5
        with self.assertRaises(AuthError):
            archives.validate_archived_trade(record)

    def test_selected_edition_filters_what_is_sold(self):
        from gravewright.campaigns.variants import VariantPolicy
        self.stocked()
        StockEntry.objects.create(stock=Stock.objects.get(), name='Old', type='weapon', system_id='x', data={'edition': 'a'})
        policy = VariantPolicy({'documentPath': 'edition'}, 'b')
        with patch('gravewright.trade.services.variant_policy', return_value=policy):
            self.assertEqual([row['name'] for row in services.state(
                Membership.objects.get(campaign=self.campaign, user=self.gm))['stocks'][0]['entries']], ['Sword'])
        self.assertEqual(len(self.state()['stocks'][0]['entries']), 2)

    def test_public_contract_names_every_command(self):
        contract = json.loads((Path(services.__file__).parents[1] / 'modules/contracts/frontend.json').read_text())
        for action in contract['domains']['trade'].values():
            with self.assertRaises(MapError) as caught:
                resources.command(self.campaign.pk, self.gm.pk, 'trade', action, {}, uuid4())
            self.assertNotEqual(str(caught.exception), 'Unknown merchant command.')
