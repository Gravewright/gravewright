"""Transport, authentication and protocol rules of the GM MCP endpoint."""

import base64
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from gravewright.assistant import tools
from gravewright.campaigns.models import Membership

from . import CampaignFixture, MODERN

INITIALIZE = {'protocolVersion': '2025-06-18', 'capabilities': {},
              'clientInfo': {'name': 'legacy-client', 'version': '1.0.0'}}


class TransportTests(CampaignFixture, TestCase):
    def test_disabled_endpoint_does_not_exist(self):
        with override_settings(GRAVEWRIGHT_MCP_ENABLED=False):
            self.assertEqual(self.legacy('initialize', INITIALIZE).status_code, 404)
            self.assertEqual(self.client.get('/mcp', **{'HTTP_HOST': '127.0.0.1:3000'}).status_code, 404)

    def test_only_post_is_served(self):
        for method in (self.client.get, self.client.delete):
            response = method('/mcp', HTTP_HOST='127.0.0.1:3000', HTTP_AUTHORIZATION=f'Bearer {self.raw}')
            self.assertEqual(response.status_code, 405)
            self.assertEqual(response['Allow'], 'POST')

    def test_a_bearer_token_is_required_and_the_session_cookie_is_ignored(self):
        self.client.force_login(self.gm)
        response = self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': INITIALIZE},
                             token=False)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response['WWW-Authenticate'], 'Bearer realm="gravewright-mcp"')
        self.assertIsNone(response.json()['id'])
        for raw in ('gwmcp_not-a-real-token', 'unrelated', self.raw + 'x'):
            with self.subTest(raw=raw):
                response = self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}, token=raw)
                self.assertEqual(response.status_code, 401)

    def test_revoked_and_expired_tokens_stop_working(self):
        self.assertEqual(self.legacy('ping').status_code, 200)
        self.token.expires_at = timezone.now() - timedelta(seconds=1)
        self.token.save()
        self.assertEqual(self.legacy('ping').status_code, 401)
        self.token.expires_at = timezone.now() + timedelta(days=1)
        self.token.revoked_at = timezone.now()
        self.token.save()
        self.assertEqual(self.legacy('ping').status_code, 401)

    def test_live_gm_membership_is_required_on_every_request(self):
        membership = Membership.objects.get(campaign=self.campaign, user=self.gm)
        membership.role = 'player'
        membership.save()
        response = self.legacy('ping')
        self.assertEqual(response.status_code, 403)
        self.assertIn('GM', response.json()['error']['message'])
        membership.delete()
        self.assertEqual(self.legacy('ping').status_code, 403)
        Membership.objects.create(campaign=self.campaign, user=self.gm, role='gm')
        self.gm.is_active = False
        self.gm.save()
        self.assertEqual(self.legacy('ping').status_code, 403)

    def test_last_use_is_recorded(self):
        self.assertIsNone(self.token.last_used_at)
        self.legacy('ping')
        self.token.refresh_from_db()
        self.assertIsNotNone(self.token.last_used_at)

    def test_only_this_computer_is_served_by_default(self):
        message = {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}
        self.assertEqual(self.post(message, REMOTE_ADDR='203.0.113.7').status_code, 403)
        # A local tunnel agent forwards the public Host from loopback.
        self.assertEqual(self.post(message, HTTP_HOST='vtt.example.test').status_code, 403)
        self.assertEqual(self.post(message, HTTP_HOST='localhost:3000').status_code, 200)

    def test_trusted_proxy_clients_are_remote(self):
        message = {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}
        with override_settings(TRUSTED_PROXIES=['127.0.0.1/32']):
            response = self.post(message, HTTP_X_FORWARDED_FOR='198.51.100.4')
        self.assertEqual(response.status_code, 403)

    def test_remote_clients_need_the_explicit_setting_and_https(self):
        message = {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}
        remote = {'REMOTE_ADDR': '203.0.113.7', 'HTTP_HOST': 'vtt.example.test'}
        with override_settings(GRAVEWRIGHT_MCP_ALLOW_REMOTE=True):
            plain = self.post(message, **remote)
            self.assertEqual(plain.status_code, 403)
            self.assertIn('HTTPS', plain.json()['error']['message'])
            self.assertEqual(self.post(message, secure=True, **remote).status_code, 200)

    def test_browser_origins_are_validated(self):
        message = {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}
        for origin in ('https://evil.example', 'null', 'http://127.0.0.1.evil.example'):
            with self.subTest(origin=origin):
                self.assertEqual(self.post(message, HTTP_ORIGIN=origin).status_code, 403)
        self.assertEqual(self.post(message, HTTP_ORIGIN='http://localhost:6274').status_code, 200)
        # The page this server delivered, at the address it was opened with.
        same = {'HTTP_HOST': 'vtt.example.test', 'REMOTE_ADDR': '203.0.113.7', 'secure': True}
        with override_settings(GRAVEWRIGHT_MCP_ALLOW_REMOTE=True):
            self.assertEqual(self.post(message, HTTP_ORIGIN='https://vtt.example.test', **same).status_code, 200)
            for origin in ('http://vtt.example.test', 'https://other.example.test'):
                with self.subTest(origin=origin):
                    response = self.post(message, HTTP_ORIGIN=origin, **same)
                    self.assertEqual(response.status_code, 403)
                    self.assertIn('origin', response.json()['error']['message'])

    def test_malformed_messages(self):
        response = self.post('{not json')
        self.assertEqual((response.status_code, response.json()['error']['code']), (400, -32700))
        response = self.post([{'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}])
        self.assertEqual((response.status_code, response.json()['error']['code']), (400, -32600))
        response = self.post({'jsonrpc': '2.0', 'id': True, 'method': 'ping'})
        self.assertEqual(response.status_code, 400)
        response = self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}, content_type='text/plain')
        self.assertEqual(response.status_code, 415)
        response = self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'ping', 'params': {'pad': 'x' * 300_000}})
        self.assertEqual(response.status_code, 413)

    def test_client_responses_are_accepted_without_a_reply(self):
        response = self.post({'jsonrpc': '2.0', 'id': 7, 'result': {}})
        self.assertEqual((response.status_code, response.content), (202, b''))


class LegacyProtocolTests(CampaignFixture, TestCase):
    def test_initialize_negotiates_a_supported_version(self):
        result = self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': INITIALIZE}).json()
        self.assertEqual(result['result']['protocolVersion'], '2025-06-18')
        self.assertEqual(result['result']['capabilities'], {'tools': {'listChanged': False}})
        self.assertEqual(result['result']['serverInfo']['name'], 'gravewright')
        self.assertIn('campaign_overview', result['result']['instructions'])
        older = {**INITIALIZE, 'protocolVersion': '2024-11-05'}
        result = self.post({'jsonrpc': '2.0', 'id': 2, 'method': 'initialize', 'params': older}).json()
        self.assertEqual(result['result']['protocolVersion'], '2025-11-25')

    def test_handshake_notification_ping_and_tool_list(self):
        response = self.post({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        self.assertEqual((response.status_code, response.content), (202, b''))
        self.assertEqual(self.legacy('ping').json()['result'], {})
        listed = self.legacy('tools/list').json()['result']['tools']
        self.assertEqual([tool['name'] for tool in listed],
                         ['campaign_overview', 'search_documents', 'read_quest', 'create_quest', 'update_quest',
                          'read_journal', 'create_journal', 'update_journal', 'create_folder', 'create_clock',
                          'create_clue', 'create_npc', 'add_quest_to_board', 'import_map_image', 'cancel_map_image_import',
                          'list_map_resources', 'read_map_context',
                          'map_behavior_capabilities', 'read_map_catalog', 'read_behavior_template', 'preview_map_asset', 'preview_map_changes',
                          'apply_map_changes', 'update_map_scene', 'test_map_behavior', 'undo_map_change',
                          'list_comfyui_workflows', 'start_comfyui_image', 'get_comfyui_job',
                          'list_comfyui_jobs', 'import_comfyui_image'])
        annotations = {tool['name']: tool['annotations'] for tool in listed}
        self.assertTrue(annotations['read_quest']['readOnlyHint'])
        self.assertTrue(annotations['update_quest']['destructiveHint'])
        self.assertFalse(annotations['create_quest']['destructiveHint'])
        for tool in listed:
            self.assertEqual(tool['inputSchema']['type'], 'object')
            self.assertFalse(tool['inputSchema']['additionalProperties'])

    def test_a_missing_version_header_is_accepted_and_an_unknown_one_rejected(self):
        response = self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
        self.assertEqual(response.status_code, 200)
        response = self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'},
                             headers={'MCP-Protocol-Version': '1999-01-01'})
        self.assertEqual(response.status_code, 400)
        response = self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'},
                             headers={'MCP-Protocol-Version': MODERN})
        self.assertEqual((response.status_code, response.json()['error']['code']), (400, -32602))

    def test_unknown_methods_and_tools(self):
        self.assertEqual(self.legacy('resources/list').json()['error']['code'], -32601)
        error = self.legacy('tools/call', {'name': 'delete_everything', 'arguments': {}}).json()['error']
        self.assertEqual((error['code'], error['message']), (-32602, 'Unknown tool: delete_everything'))
        error = self.legacy('tools/call', {'name': 'read_quest', 'arguments': []}).json()['error']
        self.assertEqual(error['code'], -32602)

    def test_tool_calls_work_without_meta(self):
        result = self.legacy('tools/call', {'name': 'campaign_overview'}).json()['result']
        self.assertFalse(result['isError'])
        self.assertNotIn('resultType', result)
        self.assertEqual(result['structuredContent']['campaign']['name'], 'Shadows of Vael')


class ModernProtocolTests(CampaignFixture, TestCase):
    def test_discover_and_list(self):
        result = self.modern('server/discover').json()['result']
        self.assertEqual(result['resultType'], 'complete')
        self.assertEqual(result['supportedVersions'], [MODERN])
        self.assertEqual(result['capabilities'], {'tools': {'listChanged': False}})
        self.assertEqual(result['_meta']['io.modelcontextprotocol/serverInfo']['name'], 'gravewright')
        self.assertIn('ttlMs', result)
        self.assertEqual(result['cacheScope'], 'private')
        listed = self.modern('tools/list').json()['result']
        self.assertEqual(listed['resultType'], 'complete')
        self.assertEqual(len(listed['tools']), 31)
        self.assertEqual(self.modern('ping').json()['error']['code'], -32601)

    def test_required_headers_must_match_the_body(self):
        cases = [
            ('server/discover', {'Mcp-Method': None}),
            ('server/discover', {'Mcp-Method': 'tools/list'}),
            ('server/discover', {'MCP-Protocol-Version': '2025-11-25'}),
            ('tools/call', {'Mcp-Name': 'search_documents'}),
            ('tools/call', {'Mcp-Name': None}),
        ]
        for method, headers in cases:
            with self.subTest(method=method, headers=headers):
                params = {'name': 'campaign_overview', 'arguments': {}} if method == 'tools/call' else None
                response = self.modern(method, params, headers=headers)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()['error']['code'], -32020)

    def test_base64_tool_name_header(self):
        encoded = '=?base64?' + base64.b64encode(b'campaign_overview').decode() + '?='
        response = self.modern('tools/call', {'name': 'campaign_overview', 'arguments': {}},
                               headers={'Mcp-Name': encoded})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['result']['isError'])

    def test_unsupported_version_and_missing_capabilities(self):
        message = {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/list', 'params': {'_meta': {
            'io.modelcontextprotocol/protocolVersion': '2027-01-01',
            'io.modelcontextprotocol/clientCapabilities': {}}}}
        response = self.post(message, headers={'MCP-Protocol-Version': '2027-01-01', 'Mcp-Method': 'tools/list'})
        self.assertEqual(response.status_code, 400)
        error = response.json()['error']
        self.assertEqual(error['code'], -32022)
        self.assertEqual(error['data']['requested'], '2027-01-01')
        self.assertIn(MODERN, error['data']['supported'])
        message['params']['_meta'] = {'io.modelcontextprotocol/protocolVersion': MODERN}
        response = self.post(message, headers={'MCP-Protocol-Version': MODERN, 'Mcp-Method': 'tools/list'})
        self.assertEqual((response.status_code, response.json()['error']['code']), (400, -32602))

    def test_tool_results_carry_the_result_type(self):
        result = self.tool('campaign_overview')
        self.assertEqual(result['resultType'], 'complete')
        self.assertFalse(result['isError'])

    def test_invalid_arguments_are_tool_errors_the_agent_can_fix(self):
        result = self.tool('create_quest', {'summary': 'No title'})
        self.assertTrue(result['isError'])
        self.assertEqual(result['structuredContent']['error'], 'invalid_data')
        self.assertIn('title', result['structuredContent']['message'])
        result = self.tool('create_quest', {'title': 'Quest', 'surprise': True})
        self.assertTrue(result['isError'])

    def test_unexpected_failures_are_internal_errors(self):
        def boom(who, arguments):
            raise RuntimeError('broken')
        with patch.dict(tools.HANDLERS, {'campaign_overview': boom}), \
                self.assertLogs('gravewright.assistant.protocol', 'ERROR'):
            response = self.modern('tools/call', {'name': 'campaign_overview', 'arguments': {}})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()['error']['code'], -32603)
        self.assertNotIn('broken', response.content.decode())
