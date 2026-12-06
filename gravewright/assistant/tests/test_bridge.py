"""The stdio bridge forwards each line to the server with the required headers."""

import importlib.util
import io
import json
import socket
import urllib.error
from pathlib import Path

from django.test import SimpleTestCase, TestCase

from gravewright.journals.models import Journal

from . import CampaignFixture, META, MODERN

SCRIPT = Path(__file__).resolve().parents[3] / 'scripts' / 'mcp_stdio.py'
spec = importlib.util.spec_from_file_location('gravewright_mcp_stdio', SCRIPT)
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class ClientOpener:
    """Send the bridge's requests through Django's test client instead of a socket."""

    def __init__(self, client):
        self.client = client
        self.seen = []

    def open(self, request, timeout=None):
        headers = {name.lower(): value for name, value in request.header_items()}
        self.seen.append(headers)
        meta = {'HTTP_HOST': '127.0.0.1:3000', 'REMOTE_ADDR': '127.0.0.1'}
        for name, value in headers.items():
            if name != 'content-type':
                meta['HTTP_' + name.upper().replace('-', '_')] = value
        response = self.client.post('/mcp', data=request.data, content_type=headers['content-type'], **meta)
        if response.status_code >= 400:
            raise urllib.error.HTTPError(request.full_url, response.status_code, 'error', {},
                                         io.BytesIO(response.content))
        return Reply(response.status_code, response.content)


class Reply:
    def __init__(self, status, body):
        self.status = status
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def line(message):
    return json.dumps(message).encode('utf-8')


class HeaderTests(SimpleTestCase):
    def test_modern_and_legacy_headers(self):
        message = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                   'params': {'name': 'criar_missão', 'arguments': {}, '_meta': META}}
        headers = bridge.headers_for(message, None)
        self.assertEqual(headers['MCP-Protocol-Version'], MODERN)
        self.assertEqual(headers['Mcp-Method'], 'tools/call')
        self.assertTrue(headers['Mcp-Name'].startswith('=?base64?'))
        legacy = {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}
        self.assertNotIn('MCP-Protocol-Version', bridge.headers_for(legacy, None))
        self.assertEqual(bridge.headers_for(legacy, '2025-11-25')['MCP-Protocol-Version'], '2025-11-25')
        initialize = {'jsonrpc': '2.0', 'id': 3, 'method': 'initialize'}
        self.assertNotIn('MCP-Protocol-Version', bridge.headers_for(initialize, '2025-11-25'))

    def test_unreachable_server_becomes_a_json_rpc_error(self):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        client = bridge.Bridge(f'http://127.0.0.1:{port}/mcp', 'gwmcp_x', timeout=5)
        reply = json.loads(client.forward(line({'jsonrpc': '2.0', 'id': 9, 'method': 'ping'})))
        self.assertEqual(reply['id'], 9)
        self.assertIn('not reachable', reply['error']['message'])
        from unittest import mock
        with mock.patch('sys.stderr', new_callable=io.StringIO) as stderr:
            self.assertIsNone(client.forward(line({'jsonrpc': '2.0', 'method': 'notifications/initialized'})))
        self.assertIn('not reachable', stderr.getvalue())
        self.assertEqual(json.loads(client.forward(b'{oops'))['error']['code'], -32700)

    def test_main_requires_a_token(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {'GRAVEWRIGHT_MCP_TOKEN': ''}), \
                mock.patch('sys.stderr', new_callable=io.StringIO):
            self.assertEqual(bridge.main([]), 2)


class BridgeEndToEndTests(CampaignFixture, TestCase):
    def test_legacy_session_through_the_bridge(self):
        opener = ClientOpener(self.client)
        client = bridge.Bridge('http://127.0.0.1:3000/mcp', self.raw, opener=opener)
        reply = json.loads(client.forward(line({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {
            'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '1'}}})))
        self.assertEqual(reply['result']['protocolVersion'], '2025-11-25')
        self.assertIsNone(client.forward(line({'jsonrpc': '2.0', 'method': 'notifications/initialized'})))
        reply = json.loads(client.forward(line({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {
            'name': 'create_quest', 'arguments': {'title': 'Bridge quest', 'rewards': [{'text': 'A map'}]}}})))
        self.assertFalse(reply['result']['isError'], reply)
        self.assertEqual(opener.seen[-1]['mcp-protocol-version'], '2025-11-25')
        self.assertEqual(Journal.objects.get(type='quest').title, 'Bridge quest')

    def test_modern_request_and_transport_errors_through_the_bridge(self):
        client = bridge.Bridge('http://127.0.0.1:3000/mcp', self.raw, opener=ClientOpener(self.client))
        reply = json.loads(client.forward(line({'jsonrpc': '2.0', 'id': 'a', 'method': 'tools/call', 'params': {
            'name': 'campaign_overview', 'arguments': {}, '_meta': META}})))
        self.assertEqual(reply['result']['resultType'], 'complete')
        denied = bridge.Bridge('http://127.0.0.1:3000/mcp', 'gwmcp_wrong', opener=ClientOpener(self.client))
        reply = json.loads(denied.forward(line({'jsonrpc': '2.0', 'id': 5, 'method': 'tools/list'})))
        self.assertEqual(reply['id'], 5)
        self.assertIn('token', reply['error']['message'])
