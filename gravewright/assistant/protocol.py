"""A stateless Model Context Protocol server for one JSON-RPC message at a time.

One endpoint serves both protocol eras, as the 2026-07-28 revision permits:

* clients that open with ``initialize`` (2025-03-26 to 2025-11-25), and
* clients that send per-request ``_meta`` (2026-07-28), which require the
  ``MCP-Protocol-Version``, ``Mcp-Method`` and ``Mcp-Name`` headers.

Responses are single JSON objects. There are no sessions, SSE streams, resources,
prompts or server-initiated requests; only the tools in :mod:`.tools`.
"""

import base64
import binascii
import json
import logging

from gravewright.version import release_version

from . import tools

logger = logging.getLogger(__name__)

MODERN = '2026-07-28'
LEGACY = ('2025-11-25', '2025-06-18', '2025-03-26')
# A legacy client that omits the header predates 2025-06-18 (transport rule).
LEGACY_DEFAULT = '2025-03-26'
META_VERSION = 'io.modelcontextprotocol/protocolVersion'
META_CAPABILITIES = 'io.modelcontextprotocol/clientCapabilities'
META_SERVER = 'io.modelcontextprotocol/serverInfo'
HEADER_MISMATCH = -32020
UNSUPPORTED_VERSION = -32022


def server_info():
    return {'name': 'gravewright', 'title': 'Gravewright', 'version': release_version()}


class Reply:
    """HTTP status and optional JSON body for one message."""

    def __init__(self, status, body=None):
        self.status = status
        self.body = body


def error(message_id, code, message, status=200, data=None):
    body = {'jsonrpc': '2.0', 'id': message_id, 'error': {'code': code, 'message': message}}
    if data is not None:
        body['error']['data'] = data
    return Reply(status, body)


def result(message_id, value):
    return Reply(200, {'jsonrpc': '2.0', 'id': message_id, 'result': value})


def header_value(value):
    """Decode ``=?base64?...?=`` header values used for non-ASCII names."""
    if value and value.startswith('=?base64?') and value.endswith('?='):
        try:
            return base64.b64decode(value[9:-2], validate=True).decode('utf-8')
        except (binascii.Error, UnicodeDecodeError):
            return None
    return value


def tool_result(ok, value):
    """Return structured data plus its JSON text, as the tools specification recommends."""
    return {'content': [{'type': 'text', 'text': json.dumps(value, ensure_ascii=False)}],
            'structuredContent': value, 'isError': not ok}


def call_tool(message_id, params, grant):
    name = params.get('name')
    arguments = params.get('arguments', {})
    if arguments is None:
        arguments = {}
    if not isinstance(name, str) or not isinstance(arguments, dict):
        return None, error(message_id, -32602, 'tools/call needs a tool name and an arguments object.')
    if not tools.exists(name):
        return None, error(message_id, -32602, f'Unknown tool: {name}')
    try:
        ok, value = tools.call(grant.campaign_id, grant.user_id, name, arguments, token_id=grant.token_id)
    except Exception:
        logger.exception('MCP tool %s failed for campaign %s', name, grant.campaign_id)
        return None, error(message_id, -32603, 'The tool failed inside Gravewright. See the server log.', 500)
    image = value.pop('_image', None) if ok and name == 'preview_map_asset' else None
    response = tool_result(ok, value)
    if image is not None:
        response['content'].append(image)
    return response, None


def valid_id(value):
    return isinstance(value, str) or (isinstance(value, int) and not isinstance(value, bool))


def handle(message, headers, grant):
    """Answer one parsed JSON-RPC message for an authenticated GM grant.

    ``headers`` maps lowercase HTTP header names to values.
    """
    if not isinstance(message, dict) or message.get('jsonrpc') != '2.0':
        return error(None, -32600, 'Send exactly one JSON-RPC 2.0 message.', 400)
    method = message.get('method')
    if method is None and ('result' in message or 'error' in message):
        # This server never sends requests, so a client response needs no answer.
        return Reply(202)
    if not isinstance(method, str):
        return error(None, -32600, 'The message has no method.', 400)
    notification = 'id' not in message
    message_id = message.get('id')
    if not notification and not valid_id(message_id):
        return error(None, -32600, 'The request ID must be a string or an integer.', 400)
    params = message.get('params', {})
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return error(message_id, -32602, 'params must be an object.', 400)
    meta = params.get('_meta')
    if isinstance(meta, dict) and META_VERSION in meta:
        return modern(method, message_id, notification, params, meta, headers, grant)
    return legacy(method, message_id, notification, params, headers, grant)


def legacy(method, message_id, notification, params, headers, grant):
    version = headers.get('mcp-protocol-version')
    if version == MODERN:
        return error(message_id, -32602, f'{MODERN} requests must carry _meta.{META_VERSION}.', 400)
    if method == 'initialize':
        if notification:
            return error(None, -32600, 'initialize must be a request.', 400)
        requested = params.get('protocolVersion')
        return result(message_id, {
            'protocolVersion': requested if requested in LEGACY else LEGACY[0],
            'capabilities': {'tools': {'listChanged': False}},
            'serverInfo': server_info(),
            'instructions': tools.INSTRUCTIONS,
        })
    if version is not None and version not in LEGACY:
        return error(message_id, -32600, f'Unsupported MCP-Protocol-Version: {version}', 400,
                     {'supported': [MODERN, *LEGACY], 'requested': version})
    if notification:
        return Reply(202)
    if method == 'ping':
        return result(message_id, {})
    if method == 'tools/list':
        return result(message_id, {'tools': tools.definitions()})
    if method == 'tools/call':
        value, failure = call_tool(message_id, params, grant)
        return failure or result(message_id, value)
    return error(message_id, -32601, f'Method not found: {method}')


def modern(method, message_id, notification, params, meta, headers, grant):
    requested = meta.get(META_VERSION)
    if requested != MODERN:
        return error(message_id, UNSUPPORTED_VERSION, 'Unsupported protocol version.', 400,
                     {'supported': [MODERN, *LEGACY], 'requested': requested})
    if not isinstance(meta.get(META_CAPABILITIES), dict):
        return error(message_id, -32602, f'_meta.{META_CAPABILITIES} is required.', 400)
    expected = {'mcp-protocol-version': requested, 'mcp-method': method}
    if method == 'tools/call':
        expected['mcp-name'] = params.get('name')
    for name, value in expected.items():
        received = headers.get(name)
        if received is None or header_value(received) != value:
            return error(message_id, HEADER_MISMATCH,
                         f'The {name} header is missing or does not match the request body.', 400)
    if notification:
        return Reply(202)
    if method == 'server/discover':
        return result(message_id, {
            'resultType': 'complete',
            'supportedVersions': [MODERN],
            'capabilities': {'tools': {'listChanged': False}},
            'instructions': tools.INSTRUCTIONS,
            'ttlMs': 300_000,
            'cacheScope': 'private',
            '_meta': {META_SERVER: server_info()},
        })
    if method == 'tools/list':
        return result(message_id, {'resultType': 'complete', 'tools': tools.definitions()})
    if method == 'tools/call':
        value, failure = call_tool(message_id, params, grant)
        return failure or result(message_id, {'resultType': 'complete', **value})
    return error(message_id, -32601, f'Method not found: {method}')
