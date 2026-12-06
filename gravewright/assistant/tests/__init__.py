"""Shared fixtures for the GM MCP endpoint tests."""

import json
import uuid

from django.test import override_settings

from gravewright.accounts.models import User
from gravewright.assistant import tokens
from gravewright.campaigns.models import Campaign, Membership

MODERN = '2026-07-28'
META = {
    'io.modelcontextprotocol/protocolVersion': MODERN,
    'io.modelcontextprotocol/clientCapabilities': {},
    'io.modelcontextprotocol/clientInfo': {'name': 'test-client', 'version': '1.0.0'},
}
LOCAL = {'HTTP_HOST': '127.0.0.1:3000', 'REMOTE_ADDR': '127.0.0.1'}


SETTINGS = dict(GRAVEWRIGHT_MCP_ENABLED=True, GRAVEWRIGHT_MCP_ALLOW_REMOTE=False,
                COMMAND_PALETTE_ENABLED=True,
                # Independent of the checkout's .env, which may configure the assistant.
                GRAVEWRIGHT_ASSISTANT_CLI=())


class CampaignFixture:
    """A campaign with one GM, one player and a GM token (mix into a Django TestCase)."""

    def setUp(self):
        configured = override_settings(**SETTINGS)
        configured.enable()
        self.addCleanup(configured.disable)
        self.gm = User.objects.create_user(email='gm-mcp@example.test', password='a-long-password',
                                           name='GM', role='owner')
        self.player = User.objects.create_user(email='player-mcp@example.test', password='a-long-password',
                                               name='Player')
        self.campaign = Campaign.objects.create(owner=self.gm, name='Shadows of Vael')
        Membership.objects.create(campaign=self.campaign, user=self.gm, role='gm')
        Membership.objects.create(campaign=self.campaign, user=self.player, role='player')
        self.token, self.raw = tokens.issue(self.campaign.pk, self.gm.pk, name='tests')

    def post(self, message, *, token=None, headers=None, **extra):
        meta = dict(LOCAL)
        if token is not False:
            meta['HTTP_AUTHORIZATION'] = f'Bearer {token or self.raw}'
        for name, value in (headers or {}).items():
            meta['HTTP_' + name.upper().replace('-', '_')] = value
        meta.update(extra)
        body = message if isinstance(message, (str, bytes)) else json.dumps(message)
        return self.client.post('/mcp', data=body, content_type=meta.pop('content_type', 'application/json'),
                                **meta)

    def legacy(self, method, params=None, message_id=1):
        message = {'jsonrpc': '2.0', 'id': message_id, 'method': method}
        if params is not None:
            message['params'] = params
        return self.post(message, headers={'MCP-Protocol-Version': '2025-11-25'})

    def modern(self, method, params=None, message_id=1, headers=None):
        params = {**(params or {}), '_meta': dict(META)}
        sent = {'MCP-Protocol-Version': MODERN, 'Mcp-Method': method}
        if method == 'tools/call':
            sent['Mcp-Name'] = params.get('name', '')
        sent.update(headers or {})
        sent = {name: value for name, value in sent.items() if value is not None}
        return self.post({'jsonrpc': '2.0', 'id': message_id, 'method': method, 'params': params}, headers=sent)

    def tool(self, name, arguments=None):
        response = self.modern('tools/call', {'name': name, 'arguments': arguments or {}})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['result']

    def ok(self, name, arguments=None):
        result = self.tool(name, arguments)
        self.assertFalse(result['isError'], result)
        self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])
        return result['structuredContent']

    def new_request_id(self):
        return str(uuid.uuid4())
