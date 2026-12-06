"""Real HTTP ComfyUI protocol with synthetic outputs; no models or GPU needed."""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import tempfile
from threading import Thread
from unittest.mock import patch

from django.test import TestCase, override_settings
from PIL import Image

from gravewright.assistant import comfyui, tools
from gravewright.assistant.models import AssistantChange, ComfyImageJob
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps.models import MapAsset
from . import CampaignFixture


PROFILE = {'name': 'Synthetic overhead objects', 'description': 'Fixture only',
    'workflow': {'1': {'class_type': 'TestGenerator', 'inputs': {'text': '', 'width': 512, 'height': 512, 'seed': 1}},
                 '2': {'class_type': 'SaveImage', 'inputs': {'images': ['1', 0]}}},
    'inputs': {'prompt': ['1', 'text'], 'width': ['1', 'width'], 'height': ['1', 'height'], 'seed': ['1', 'seed']},
    'outputNodes': ['2']}


class ComfyTests(CampaignFixture, TestCase):
    def setUp(self):
        super().setUp()
        directory = tempfile.TemporaryDirectory(prefix='comfy-tests-')
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.profiles = self.root / 'profiles'; self.profiles.mkdir()
        self.save_profile()
        output = BytesIO()
        Image.new('RGBA', (80, 16), (100, 40, 20, 96)).save(output, 'PNG')
        self.image_raw = output.getvalue()
        self.sent, self.reads, self.history = [], [], {}
        self.response_code, self.image_code = 200, 200
        self.running = False
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, value, code=200, binary=False):
                raw = value if binary else json.dumps(value).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'image/png' if binary else 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                if code == 302:
                    self.send_header('Location', '/not-allowed')
                self.end_headers(); self.wfile.write(raw)

            def do_POST(self):
                value = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                owner.sent.append((self.path, value))
                self.reply({'prompt_id': 'synthetic-job', 'number': 1}, owner.response_code)

            def do_GET(self):
                owner.reads.append(self.path)
                if self.path == '/system_stats':
                    self.reply({'system': {}})
                elif self.path.startswith('/history/'):
                    self.reply(owner.history)
                elif self.path == '/queue':
                    self.reply({'queue_running': [[1, 'synthetic-job']] if owner.running else [],
                                'queue_pending': [] if owner.running else [[1, 'synthetic-job']]})
                elif self.path.startswith('/view?'):
                    self.reply(owner.image_raw, owner.image_code, binary=True)
                else:
                    self.reply({}, 404)

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = Thread(target=self.server.serve_forever, daemon=True); thread.start()
        def close():
            self.server.shutdown(); self.server.server_close(); thread.join(timeout=2)
        self.addCleanup(close)
        configured = override_settings(GRAVEWRIGHT_COMFYUI_URL=f'http://127.0.0.1:{self.server.server_port}',
                                       GRAVEWRIGHT_COMFYUI_WORKFLOWS=self.profiles, MEDIA_ROOT=self.root / 'media')
        configured.enable(); self.addCleanup(configured.disable)

    def save_profile(self, value=None):
        (self.profiles / 'objects.json').write_text(json.dumps(PROFILE if value is None else value))

    def arguments(self, **extra):
        return {'requestId': self.new_request_id(), 'workflowId': 'objects', 'name': 'Wooden door',
                'prompt': 'orthographic overhead wooden door, horizontal strip', 'width': 640, 'height': 128, 'seed': 123, **extra}

    def complete(self, **extra):
        entry = {'filename': 'door.png', 'subfolder': 'generated/doors', 'type': 'output', **extra}
        self.history = {'synthetic-job': {'status': {'completed': True, 'status_str': 'success'},
                                        'outputs': {'2': {'images': [entry]}}}}

    def test_full_generation_import_retry_and_geometry_preserving_application(self):
        listed = self.ok('list_comfyui_workflows')
        self.assertTrue(listed['reachable'])
        self.assertEqual(listed['workflows'][0]['id'], 'objects')
        args = self.arguments()
        queued = self.ok('start_comfyui_image', args)
        key = {'jobId': queued['jobId']}
        self.assertEqual(self.ok('start_comfyui_image', args), queued)
        self.assertEqual(len(self.sent), 1)
        sent = self.sent[0][1]['prompt']['1']['inputs']
        self.assertEqual((sent['width'], sent['height'], sent['seed']), (640, 128, 123))
        self.assertEqual(self.ok('get_comfyui_job', key)['status'], 'queued')
        self.running = True
        self.assertEqual(self.ok('get_comfyui_job', key)['status'], 'running')
        self.assertTrue(self.tool('import_comfyui_image', key)['isError'])
        self.complete()
        self.assertEqual(self.ok('get_comfyui_job', key)['status'], 'completed')
        imported = self.ok('import_comfyui_image', key)
        self.assertEqual(self.ok('import_comfyui_image', key), imported)
        self.assertEqual(MapAsset.objects.count(), 1)
        with MapAsset.objects.get().file.open('rb') as file, Image.open(file) as image:
            self.assertEqual(image.getpixel((0, 0)), (100, 40, 20, 96))
        self.assertEqual(sum(path.startswith('/view?') for path in self.reads), 1)
        self.assertEqual(AssistantChange.objects.filter(kind='image_job').count(), 1)
        self.assertEqual(AssistantChange.objects.filter(kind='map_image').count(), 1)
        self.assertTrue(all(change['undoable'] is False for change in tools.changes(self.token.pk)))
        # Exercise the real proposal/apply contract with the generated asset.
        from gravewright.maps import builder_services
        from gravewright.maps.models import MapBuilderProject
        layer = self.new_request_id()
        doc = {'schemaVersion': 3, 'name': 'Synthetic generation test', 'columns': 12, 'rows': 12, 'cellSize': 32,
               'background': '#112233', 'layers': [{'id': layer, 'name': 'Base', 'visible': True, 'locked': False}],
               'assets': [], 'floors': [], 'walls': [], 'doors': [], 'decorations': [], 'lights': []}
        project_id = self.new_request_id()
        builder_services.save(self.campaign.pk, self.gm.pk, project_id,
            {'request_id': self.new_request_id(), 'expected_version': 0, 'folder_id': None, 'document': doc})
        row = MapBuilderProject.objects.get(pk=project_id)
        operation = {'action': 'createElement', 'kind': 'doors', 'element': {
            'id': self.new_request_id(), 'layerId': layer, 'assetId': imported['assetId'],
            'x1': 2, 'y1': 2, 'x2': 3, 'y2': 2, 'thickness': .2, 'state': 'closed'}}
        edit = {'projectId': str(row.pk), 'expectedVersion': row.version, 'operations': [operation]}
        preview = self.ok('preview_map_changes', edit)
        self.ok('apply_map_changes', {**edit, 'previewHash': preview['previewHash'], 'requestId': self.new_request_id()})
        row.refresh_from_db()
        self.assertEqual(row.document['doors'][0]['assetId'], imported['assetId'])
        self.assertEqual(row.document['doors'][0]['thickness'], .2)

    def test_disabled_and_unreachable_are_explained(self):
        with override_settings(GRAVEWRIGHT_COMFYUI_URL=''):
            self.assertFalse(self.ok('list_comfyui_workflows')['configured'])
            self.assertTrue(self.tool('start_comfyui_image', self.arguments())['isError'])
        with patch('gravewright.assistant.comfyui.request', side_effect=tools.ToolError('unavailable', 'offline')):
            self.assertEqual(self.ok('list_comfyui_workflows')['issues'], ['offline'])
        self.assertFalse(ComfyImageJob.objects.exists())

    def test_permission_and_job_ownership(self):
        job = self.ok('start_comfyui_image', self.arguments())
        key = {'jobId': job['jobId']}
        other = Campaign.objects.create(owner=self.gm, name='Other')
        Membership.objects.create(campaign=other, user=self.gm, role='gm')
        for campaign, user in [(other.pk, self.gm.pk), (self.campaign.pk, self.player.pk)]:
            for tool in ['get_comfyui_job', 'import_comfyui_image']:
                ok, _ = tools.call(campaign, user, tool, key)
                self.assertFalse(ok)
        ok, _ = tools.call(self.campaign.pk, self.player.pk, 'start_comfyui_image', self.arguments())
        self.assertFalse(ok)
        self.assertEqual(len(self.sent), 1)

        # Another GM of the same campaign cannot retrieve this GM's jobs.
        Membership.objects.filter(campaign=self.campaign, user=self.player).update(role='gm')
        ok, result = tools.call(self.campaign.pk, self.player.pk, 'list_comfyui_jobs', {})
        self.assertTrue(ok)
        self.assertEqual(result['jobs'], [])
        ok, result = tools.call(self.campaign.pk, self.player.pk, 'get_comfyui_job', key)
        self.assertFalse(ok)

    def test_unknown_submission_is_not_repeated_and_jobs_survive_new_chat(self):
        args = self.arguments()
        self.response_code = 503
        job = self.ok('start_comfyui_image', args)
        self.assertEqual(job['status'], 'unknown')
        self.response_code = 200
        self.assertEqual(self.ok('start_comfyui_image', args), job)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.ok('list_comfyui_jobs')['jobs'][0]['jobId'], job['jobId'])
        self.assertTrue(self.tool('start_comfyui_image', {**args, 'prompt': 'different'})['isError'])

    def test_rejected_and_failed_generation_do_not_import(self):
        self.response_code = 400
        self.assertEqual(self.ok('start_comfyui_image', self.arguments())['status'], 'failed')
        self.response_code = 200
        job = self.ok('start_comfyui_image', self.arguments())
        self.history = {'synthetic-job': {'status': {'status_str': 'error', 'completed': False}}}
        self.assertEqual(self.ok('get_comfyui_job', {'jobId': job['jobId']})['status'], 'failed')
        self.assertFalse(MapAsset.objects.exists())

    def test_invalid_profiles_parameters_and_traversal_do_not_submit(self):
        for change in [{'workflowId': '../escape'}, {'width': 2056}, {'width': 123}, {'negativePrompt': 'unsupported'}]:
            self.assertTrue(self.tool('start_comfyui_image', self.arguments(**change))['isError'])
        invalid = deepcopy(PROFILE); invalid['inputs']['prompt'] = ['missing', 'text']
        self.save_profile(invalid)
        self.assertTrue(self.tool('start_comfyui_image', self.arguments())['isError'])
        self.assertTrue(self.ok('list_comfyui_workflows')['issues'])
        self.assertEqual(self.sent, [])

    def test_bad_outputs_and_redirects_are_not_downloaded(self):
        job = self.ok('start_comfyui_image', self.arguments()); key = {'jobId': job['jobId']}
        for extra in [{'filename': '../secret.png'}, {'subfolder': '../outside'}, {'type': 'input'}]:
            self.complete(**extra)
            self.assertTrue(self.tool('get_comfyui_job', key)['isError'])
        self.complete()
        self.ok('get_comfyui_job', key)
        self.image_code = 302
        self.assertTrue(self.tool('import_comfyui_image', key)['isError'])
        self.assertNotIn('/not-allowed', self.reads)
        self.image_code = 200; self.image_raw = b'not an image'
        self.assertTrue(self.tool('import_comfyui_image', key)['isError'])
        self.assertFalse(MapAsset.objects.exists())

    def test_workflow_output_allowlist_and_server_change(self):
        job = self.ok('start_comfyui_image', self.arguments()); key = {'jobId': job['jobId']}
        self.complete()
        self.history['synthetic-job']['outputs']['unapproved'] = {'images': [{'filename': '../secret'}]}
        self.assertEqual(self.ok('get_comfyui_job', key)['imageCount'], 1)
        with override_settings(GRAVEWRIGHT_COMFYUI_URL='http://127.0.0.1:1'):
            self.assertTrue(self.tool('import_comfyui_image', key)['isError'])
        self.assertFalse(MapAsset.objects.exists())

    def test_pending_limit(self):
        for _ in range(8):
            self.ok('start_comfyui_image', self.arguments())
        self.assertTrue(self.tool('start_comfyui_image', self.arguments())['isError'])
        self.assertEqual(len(self.sent), 8)

    def test_missing_outputs_do_not_claim_success(self):
        job = self.ok('start_comfyui_image', self.arguments())
        self.complete(); self.history['synthetic-job']['outputs'] = {}
        result = self.ok('get_comfyui_job', {'jobId': job['jobId']})
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['imageCount'], 0)
