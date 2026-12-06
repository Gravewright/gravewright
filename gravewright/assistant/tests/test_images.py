"""Actual binary transfers, native image decoding, retry, ownership and placement."""
import base64
from datetime import timedelta
import hashlib
from io import BytesIO
from pathlib import Path
import random
import tempfile
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from gravewright.assistant import image_tools, tools
from gravewright.assistant.models import AssistantChange, AssistantImageChunk, AssistantImageUpload
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps import builder_services, image_import
from gravewright.maps.models import MapAsset, MapBuilderProject
from gravewright.maps.services import MapError
from . import CampaignFixture


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ImageImportTests(CampaignFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.directory = tempfile.TemporaryDirectory(prefix='mcp-images-')
        self.addCleanup(self.directory.cleanup)
        settings = override_settings(MEDIA_ROOT=self.directory.name)
        settings.enable(); self.addCleanup(settings.disable)

    def image(self, *, large=False, format='PNG'):
        image = (Image.frombytes('RGBA', (512, 512), random.Random(47).randbytes(512 * 512 * 4))
                 if large else Image.new('RGBA', (16, 16), (30, 200, 80, 96)))
        if format == 'JPEG':
            image = image.convert('RGB')
        output = BytesIO(); image.save(output, format); image.close()
        return output.getvalue()

    def chunks(self, data, **overrides):
        metadata = {'uploadId': self.new_request_id(), 'name': 'Generated tree.png',
                    'totalBytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(), **overrides}
        return [{**metadata, 'offset': offset, 'data': base64.b64encode(data[offset:offset + image_tools.CHUNK_BYTES]).decode()}
                for offset in range(0, len(data), image_tools.CHUNK_BYTES)]

    def test_import_preserves_transparency_and_retry_does_not_duplicate(self):
        chunk = self.chunks(self.image())[0]
        result = self.ok('import_map_image', chunk)
        self.assertTrue(result['complete'])
        self.assertEqual((result['width'], result['height']), (16, 16))
        self.assertEqual(self.ok('import_map_image', chunk), result)
        self.assertEqual(MapAsset.objects.count(), 1)
        self.assertFalse(AssistantImageChunk.objects.exists())
        self.assertEqual(AssistantChange.objects.filter(kind='map_image').count(), 1)
        self.assertFalse(tools.changes(self.token.pk)[0]['undoable'])
        with MapAsset.objects.get().file.open('rb') as file, Image.open(file) as image:
            self.assertEqual(image.getpixel((0, 0)), (30, 200, 80, 96))
        self.assertTrue(self.tool('import_map_image', {**chunk, 'name': 'Another image'})['isError'])
        self.assertTrue(self.tool('cancel_map_image_import', {'uploadId': chunk['uploadId']})['isError'])

    def test_large_import_uses_bounded_ordered_retryable_chunks(self):
        chunks = self.chunks(self.image(large=True))
        self.assertGreater(len(chunks), 1)
        self.assertTrue(self.tool('import_map_image', chunks[1])['isError'])
        for index, chunk in enumerate(chunks):
            result = self.ok('import_map_image', chunk)
            if index < len(chunks) - 1:
                self.assertEqual(result, self.ok('import_map_image', chunk))
                self.assertFalse(MapAsset.objects.exists())
                self.assertEqual(result['nextOffset'], chunk['offset'] + image_tools.CHUNK_BYTES)
        self.assertTrue(result['complete'])
        self.assertEqual(self.ok('import_map_image', chunks[0]), result)
        self.assertEqual(MapAsset.objects.count(), 1)
        self.assertFalse(AssistantImageChunk.objects.exists())

    def test_invalid_bytes_hash_formats_and_limits_do_not_create_assets(self):
        cases = [self.chunks(b'not an image')[0], self.chunks(self.image(), sha256='0' * 64)[0],
                 {**self.chunks(self.image())[0], 'data': '!!!!'},
                 {**self.chunks(self.image())[0], 'totalBytes': 26 * 1024 * 1024},
                 self.chunks(b'<svg xmlns="http://www.w3.org/2000/svg"/>')[0]]
        for chunk in cases:
            self.assertTrue(self.tool('import_map_image', chunk)['isError'])
            self.ok('cancel_map_image_import', {'uploadId': chunk['uploadId']})
        with patch('gravewright.maps.image_import.MAX_PIXELS', 1):
            self.assertTrue(self.tool('import_map_image', self.chunks(self.image())[0])['isError'])
        self.assertFalse(MapAsset.objects.exists())
        self.assertFalse(list(Path(self.directory.name).rglob('*.png')))

    def test_native_decoding_accepts_supported_formats(self):
        for format in ('PNG', 'JPEG', 'WEBP', 'TIFF'):
            with self.subTest(format=format):
                result = image_import.decode(ContentFile(self.image(format=format)))
                with Image.open(BytesIO(result['data'])) as decoded:
                    self.assertEqual(decoded.format, 'PNG')
                    self.assertEqual(decoded.size, (16, 16))
        with self.assertRaises(MapError):
            image_import.decode(None)

    def test_binary_helper_streams_a_generated_file_and_retries_the_same_upload(self):
        import json
        from scripts.mcp_import_image import import_file
        owner = self

        class LocalBridge:
            def forward(self, raw):
                self_size = len(raw)
                owner.assertLess(self_size, 256 * 1024)
                message = json.loads(raw)
                result = owner.tool(message['params']['name'], message['params']['arguments'])
                return json.dumps({'jsonrpc': '2.0', 'id': message['id'], 'result': result}).encode()

        path = Path(self.directory.name) / 'Árvore gerada.png'
        path.write_bytes(self.image(large=True))
        upload_id = self.new_request_id()
        result = import_file(LocalBridge(), path, upload_id)
        self.assertTrue(result['complete'])
        self.assertEqual(result['name'], path.name)
        self.assertEqual(import_file(LocalBridge(), path, upload_id), result)
        self.assertEqual(MapAsset.objects.count(), 1)

    def test_pending_transfers_are_scoped_expire_and_can_be_cancelled(self):
        chunks = self.chunks(self.image(large=True))
        self.ok('import_map_image', chunks[0])
        foreign = Campaign.objects.create(owner=self.gm, name='Other')
        Membership.objects.create(campaign=foreign, user=self.gm, role='gm')
        for campaign, user in ((foreign.pk, self.gm.pk), (self.campaign.pk, self.player.pk)):
            ok, _ = tools.call(campaign, user, 'import_map_image', chunks[1])
            self.assertFalse(ok)
        Membership.objects.filter(campaign=self.campaign, user=self.player).update(role='gm')
        ok, _ = tools.call(self.campaign.pk, self.player.pk, 'import_map_image', chunks[1])
        self.assertFalse(ok)
        for _ in range(image_tools.MAX_PENDING - 1):
            self.ok('import_map_image', {**chunks[0], 'uploadId': self.new_request_id()})
        self.assertTrue(self.tool('import_map_image', {**chunks[0], 'uploadId': self.new_request_id()})['isError'])
        self.ok('cancel_map_image_import', {'uploadId': chunks[0]['uploadId']})
        self.ok('cancel_map_image_import', {'uploadId': chunks[0]['uploadId']})
        self.assertFalse(AssistantImageChunk.objects.filter(upload_id=chunks[0]['uploadId']).exists())
        AssistantImageUpload.objects.update(created_at=timezone.now() - timedelta(days=2))
        self.ok('import_map_image', {**chunks[0], 'uploadId': self.new_request_id()})
        self.assertEqual(AssistantImageUpload.objects.count(), 1)

    def test_changed_chunks_and_failed_persistence_leave_no_library_file(self):
        chunks = self.chunks(self.image(large=True))
        self.ok('import_map_image', chunks[0])
        bad = {**chunks[0], 'data': base64.b64encode(b'x' * image_tools.CHUNK_BYTES).decode()}
        self.assertTrue(self.tool('import_map_image', bad)['isError'])
        small = self.chunks(self.image())[0]
        with patch.object(MapAsset, 'save', side_effect=RuntimeError('Synthetic failure')):
            with self.assertRaises(RuntimeError):
                image_tools.receive(builder_services.authority(self.campaign.pk, self.gm.pk), small)
        self.assertFalse(MapAsset.objects.exists())
        self.assertFalse(list(Path(self.directory.name).rglob('*.png')))
        self.assertTrue(self.ok('import_map_image', small)['complete'])

    def test_imported_image_can_be_placed_and_map_undo_keeps_library_asset(self):
        asset = self.ok('import_map_image', self.chunks(self.image())[0])
        project, layer, element = (self.new_request_id() for _ in range(3))
        builder_services.save(self.campaign.pk, self.gm.pk, project,
            {'request_id': self.new_request_id(), 'expected_version': 0, 'folder_id': None,
             'document': {'schemaVersion': 3, 'name': 'Image test', 'columns': 8, 'rows': 8, 'cellSize': 32,
                          'background': '#112233', 'assets': [], 'floors': [], 'walls': [], 'doors': [],
                          'decorations': [], 'lights': [],
                          'layers': [{'id': layer, 'name': 'Base', 'visible': True, 'locked': False}]}})
        args = {'projectId': project, 'expectedVersion': 1, 'operations': [
            {'action': 'createDecoration', 'id': element, 'assetId': asset['assetId'], 'layerId': layer,
             'x': 1, 'y': 1, 'width': 2, 'height': 2}]}
        preview = self.ok('preview_map_changes', args)
        changed = self.ok('apply_map_changes', {**args, 'previewHash': preview['previewHash'], 'requestId': self.new_request_id()})
        self.assertEqual(MapBuilderProject.objects.get(pk=project).document['decorations'][0]['assetId'], asset['assetId'])
        self.ok('undo_map_change', {'editId': changed['editId'], 'requestId': self.new_request_id()})
        self.assertFalse(MapBuilderProject.objects.get(pk=project).document['decorations'])
        self.assertTrue(MapAsset.objects.filter(pk=asset['assetId']).exists())
