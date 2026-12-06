#!/usr/bin/env python3
"""Transfer a generated image through MCP without putting base64 in model context."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit
import uuid

if __package__:
    from .mcp_stdio import Bridge
else:
    from mcp_stdio import Bridge

CHUNK_BYTES = 147456
MAX_BYTES = 25 * 1024 * 1024


def import_file(bridge, path, upload_id, name=None):
    path = Path(path)
    with path.open('rb') as file:
        digest, size = hashlib.sha256(), 0
        while data := file.read(CHUNK_BYTES):
            size += len(data)
            if size > MAX_BYTES:
                raise ValueError('Choose an image up to 25 MiB.')
            digest.update(data)
        if not size:
            raise ValueError('The image file is empty.')
        file.seek(0)
        metadata = {'uploadId': str(uuid.UUID(str(upload_id))), 'name': name or path.name,
                    'totalBytes': size, 'sha256': digest.hexdigest()}
        bridge.negotiated = '2025-11-25'
        result, offset = None, 0
        while data := file.read(CHUNK_BYTES):
            message = {'jsonrpc': '2.0', 'id': offset // CHUNK_BYTES + 1, 'method': 'tools/call',
                       'params': {'name': 'import_map_image', 'arguments': {
                           **metadata, 'offset': offset, 'data': base64.b64encode(data).decode('ascii')}}}
            raw = bridge.forward(json.dumps(message).encode('utf-8'))
            if raw is None:
                raise ValueError('The image transfer received no response. Retry with the same upload ID.')
            reply = json.loads(raw)
            if reply.get('error'):
                raise ValueError(reply['error'].get('message', 'Image transfer failed.'))
            result = reply.get('result', {})
            if result.get('isError'):
                raise ValueError(result.get('structuredContent', {}).get('message', 'Image transfer failed.'))
            result = result.get('structuredContent', {})
            offset += len(data)
            if result.get('complete'):
                return result
            if result.get('nextOffset') != offset:
                # A retried earlier chunk may acknowledge later stored chunks;
                # sending the remaining identical chunks still verifies them.
                if type(result.get('nextOffset')) is not int or not offset <= result['nextOffset'] <= size:
                    raise ValueError('The image transfer returned an invalid offset.')
        raise ValueError('The server did not confirm a complete image import.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--name')
    parser.add_argument('--upload-id', type=uuid.UUID, default=None,
                        help='Reuse this UUID only to retry the same file transfer.')
    parser.add_argument('--url', default=os.environ.get('GRAVEWRIGHT_MCP_URL', 'http://127.0.0.1:3000/mcp'))
    args = parser.parse_args(argv)
    upload_id = args.upload_id or uuid.uuid4()
    token = os.environ.get('GRAVEWRIGHT_MCP_TOKEN', '').strip()
    try:
        if not token:
            raise ValueError('Set GRAVEWRIGHT_MCP_TOKEN before importing an image.')
        if urlsplit(args.url).scheme not in ('http', 'https'):
            raise ValueError('The MCP URL must use HTTP or HTTPS.')
        print(f'Image upload ID: {upload_id}', file=sys.stderr)
        result = import_file(Bridge(args.url, token), args.file, upload_id, args.name)
    except (OSError, ValueError) as error:
        print(json.dumps({'uploadId': str(upload_id), 'error': str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
