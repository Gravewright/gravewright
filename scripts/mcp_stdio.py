#!/usr/bin/env python3
"""Connect a stdio-only MCP client to a running Gravewright MCP endpoint.

Configure the client to start this file with any Python 3.10+ interpreter, for
example ``python3 /path/to/gravewright/scripts/mcp_stdio.py --url
http://127.0.0.1:3000/mcp``, and pass the token in the ``GRAVEWRIGHT_MCP_TOKEN``
environment variable. Each newline-delimited JSON-RPC message read from stdin
becomes one HTTP POST, and the JSON reply is written to stdout.

The tools always run inside the Gravewright server, so the table's realtime
updates reach connected players. This bridge uses only the standard library,
ignores proxy variables, refuses redirects and writes no files.
"""

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit

META_VERSION = 'io.modelcontextprotocol/protocolVersion'
DEFAULT_URL = 'http://127.0.0.1:3000/mcp'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never resend the bearer token to another address."""

    def redirect_request(self, *args, **kwargs):
        return None


def header_name(value):
    """Return a header-safe tool name, using the MCP base64 form when needed."""
    if value.isascii() and value.isprintable():
        return value
    return '=?base64?' + base64.b64encode(value.encode('utf-8')).decode('ascii') + '?='


def headers_for(message, negotiated):
    """Derive the HTTP headers the Streamable HTTP transport requires for a message."""
    headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
    if not isinstance(message, dict):
        return headers
    params = message.get('params')
    meta = params.get('_meta') if isinstance(params, dict) else None
    if isinstance(meta, dict) and META_VERSION in meta:
        headers['MCP-Protocol-Version'] = str(meta[META_VERSION])
        headers['Mcp-Method'] = str(message.get('method'))
        if message.get('method') == 'tools/call' and isinstance(params.get('name'), str):
            headers['Mcp-Name'] = header_name(params['name'])
    elif negotiated and message.get('method') != 'initialize':
        headers['MCP-Protocol-Version'] = negotiated
    return headers


def error(message_id, code, text):
    return json.dumps({'jsonrpc': '2.0', 'id': message_id, 'error': {'code': code, 'message': text}},
                      ensure_ascii=False).encode('utf-8')


class Bridge:
    def __init__(self, url, token, *, timeout=120.0, opener=None):
        self.url = url
        self.token = token
        self.timeout = timeout
        self.opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self.negotiated = None

    def problem(self, message, text):
        if isinstance(message, dict) and 'id' in message:
            return error(message['id'], -32603, text)
        print(text, file=sys.stderr)
        return None

    def forward(self, line):
        """Send one JSON-RPC line and return the reply line, or None when there is none."""
        try:
            message = json.loads(line)
        except ValueError:
            return error(None, -32700, 'Parse error.')
        request = urllib.request.Request(self.url, data=line, method='POST', headers={
            **headers_for(message, self.negotiated), 'Authorization': 'Bearer ' + self.token})
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                status, body = response.status, response.read()
        except urllib.error.HTTPError as failure:
            status, body = failure.code, failure.read()
        except (urllib.error.URLError, OSError) as failure:
            reason = getattr(failure, 'reason', failure)
            return self.problem(message, f'Gravewright is not reachable at {self.url}: {reason}. '
                                         'Is it running with GRAVEWRIGHT_MCP_ENABLED=true?')
        if status == 202 or not body:
            if status >= 400:
                return self.problem(message, f'Gravewright answered HTTP {status}.')
            return None
        try:
            reply = json.loads(body)
        except ValueError:
            return self.problem(message, f'Gravewright answered HTTP {status} without a JSON-RPC message.')
        if not isinstance(reply, dict):
            return self.problem(message, 'Gravewright answered with an unexpected message.')
        if reply.get('id') is None and isinstance(message, dict) and 'id' in message:
            # Transport failures (token, origin, size) carry no ID; match them to the request.
            reply['id'] = message['id']
        if isinstance(message, dict) and message.get('method') == 'initialize':
            self.negotiated = (reply.get('result') or {}).get('protocolVersion') or self.negotiated
        if isinstance(message, dict) and 'id' not in message:
            # A notification never gets a reply on stdio, even when it was rejected.
            print(json.dumps(reply.get('error', reply), ensure_ascii=False), file=sys.stderr)
            return None
        return json.dumps(reply, ensure_ascii=False).encode('utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Bridge a stdio MCP client to a Gravewright MCP endpoint.')
    parser.add_argument('--url', default=os.environ.get('GRAVEWRIGHT_MCP_URL', DEFAULT_URL),
                        help=f'Gravewright MCP endpoint (default {DEFAULT_URL}).')
    parser.add_argument('--timeout', type=float, default=120.0, help='Seconds to wait for each reply.')
    options = parser.parse_args(argv)
    token = os.environ.get('GRAVEWRIGHT_MCP_TOKEN', '').strip()
    if not token:
        print('Set GRAVEWRIGHT_MCP_TOKEN to a token from "manage.py mcp_token create".', file=sys.stderr)
        return 2
    if urlsplit(options.url).scheme not in ('http', 'https'):
        print('--url must be an http:// or https:// address.', file=sys.stderr)
        return 2
    bridge = Bridge(options.url, token, timeout=options.timeout)
    for line in sys.stdin.buffer:
        line = line.strip()
        if not line:
            continue
        reply = bridge.forward(line)
        if reply is not None:
            sys.stdout.buffer.write(reply + b'\n')
            sys.stdout.buffer.flush()
    return 0


if __name__ == '__main__':
    sys.exit(main())
