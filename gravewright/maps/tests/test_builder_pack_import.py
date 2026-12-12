"""Module artwork imports retain campaign authority, receipts and local copies."""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import uuid

from django.test import TestCase

from gravewright.maps import builder_services, public
from gravewright.maps.models import MapAsset, Receipt
from . import test_builder_projects as fixtures


class BuilderPackImportTests(TestCase):
    asset = fixtures.BuilderProjectTests.asset
    files = fixtures.BuilderProjectTests.files

    def setUp(self):
        fixtures.BuilderProjectTests.setUp(self)
        self.pack = {"moduleId": "example.art", "version": "1.0.0", "digest": "a" * 64,
            "id": "garden", "name": "Garden", "author": "Example Artist", "license": "CC0-1.0",
            "perspective": "top-down", "source": "https://example.test/art",
            "assets": [{"id": "grass", "name": "Grass", "file": "grass.png", "role": "floor",
                        "path": self.floor.file.path, "width": 32, "height": 32},
                       {"id": "tree", "name": "Tree", "file": "tree.png", "role": "decoration",
                        "path": self.wall.file.path, "width": 32, "height": 32, "family": "Trees"}]}
        self.reader = patch('gravewright.maps.builder_asset_packs.read_pack', return_value=self.pack)
        self.read = self.reader.start()
        self.addCleanup(self.reader.stop)

    def invoke(self, *, request_id=None, user=None, campaign=None, module='example.art'):
        return public.invoke((campaign or self.campaign).pk, (user or self.gm).pk,
            'mapBuilder', 'importAssetPack', {'moduleId': module, 'packId': 'garden'}, request_id or uuid.uuid4())

    def test_import_copies_art_reuses_receipts_and_preserves_credits(self):
        request_id = uuid.uuid4()
        response = self.invoke(request_id=request_id)
        self.assertEqual([x['role'] for x in response['classifications']], ['floor', 'decoration'])
        row = MapAsset.objects.get(pk=response['assets'][0]['id'])
        self.assertNotEqual(row.file.path, self.floor.file.path)
        self.assertEqual(Path(row.file.path).read_bytes(), Path(self.floor.file.path).read_bytes())
        self.assertEqual(row.builder_metadata['pack']['author'], 'Example Artist')
        self.read.reset_mock()
        self.assertEqual(self.invoke(request_id=request_id), response)
        self.read.assert_not_called()
        again = self.invoke()
        self.assertEqual(again, response)
        self.assertEqual(MapAsset.objects.filter(builder_metadata__pack__id='garden').count(), 2)
        with self.assertRaisesRegex(Exception, 'new request'):
            self.invoke(request_id=request_id, module='other.art')
        catalog = builder_services.catalog(self.campaign.pk, self.gm.pk)
        imported = next(x for x in catalog['assets'] if x['id'] == str(row.pk))
        self.assertEqual(imported['builder']['pack']['license'], 'CC0-1.0')

    def test_players_streamers_and_foreign_users_cannot_import(self):
        for user in (self.player, self.streamer):
            with self.subTest(user=user.pk), self.assertRaises(Exception):
                self.invoke(user=user)
        self.read.assert_not_called()
        self.assertFalse(MapAsset.objects.filter(builder_metadata__pack__id='garden').exists())

    def test_campaign_copies_are_separate_and_deleted_asset_can_be_reimported(self):
        response = self.invoke()
        other = self.invoke(campaign=self.other)
        self.assertNotEqual(response['assets'][0]['id'], other['assets'][0]['id'])
        row = MapAsset.objects.get(pk=response['assets'][0]['id'])
        row.file.delete(save=False); row.delete()
        replacement = self.invoke()
        self.assertEqual(replacement['assets'][0]['id'], response['assets'][0]['id'])
        self.assertTrue(Path(MapAsset.objects.get(pk=replacement['assets'][0]['id']).file.path).is_file())

    def test_file_failure_rolls_back_rows_receipt_and_written_files(self):
        before = self.files()
        broken = deepcopy(self.pack)
        broken['assets'][1]['path'] = str(self.media / 'missing.png')
        self.read.return_value = broken
        request_id = uuid.uuid4()
        with self.assertRaisesRegex(Exception, 'Check the server storage'):
            self.invoke(request_id=request_id)
        self.assertFalse(Receipt.objects.filter(request_id=request_id).exists())
        self.assertFalse(MapAsset.objects.filter(builder_metadata__pack__id='garden').exists())
        self.assertEqual(self.files(), before)

    def test_classifications_use_normal_project_revision_and_validation(self):
        result = self.invoke()
        doc = deepcopy(self.doc)
        doc.update(schemaVersion=3, layers=[], floors=[], walls=[], doors=[], decorations=[], lights=[])
        doc['assets'] = result['classifications']
        saved = builder_services.save(self.campaign.pk, self.gm.pk, self.project_id,
            {'request_id': str(uuid.uuid4()), 'expected_version': 0, 'document': doc})
        self.assertEqual(saved['project']['document']['assets'], result['classifications'])
        with self.assertRaisesRegex(Exception, 'changed'):
            builder_services.save(self.campaign.pk, self.gm.pk, self.project_id,
                {'request_id': str(uuid.uuid4()), 'expected_version': 0, 'document': doc})
