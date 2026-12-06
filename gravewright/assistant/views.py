"""HTTP transport for the optional GM MCP endpoint.

The endpoint exists when ``GRAVEWRIGHT_MCP_ENABLED`` is true or the table assistant
is configured (``GRAVEWRIGHT_ASSISTANT_CLI``). It accepts a
bearer token, never the browser session cookie, so it is exempt from CSRF. By
default it answers loopback clients only; ``GRAVEWRIGHT_MCP_ALLOW_REMOTE`` also
admits remote clients over HTTPS. Origins other than loopback pages and the
configured public origin are rejected to prevent DNS rebinding.
"""

import json
from ipaddress import ip_address
from urllib.parse import urlsplit

from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from gravewright.accounts.client_ip import client_ip
from gravewright.realtime.security import origin_tuple

from . import protocol
from .tokens import TokenError, authenticate

MAX_BODY = 256 * 1024
LOOPBACK_HOSTS = {'127.0.0.1', 'localhost', '::1'}
FORWARDED_HEADERS = ('mcp-protocol-version', 'mcp-method', 'mcp-name')


def failure(status, message, **headers):
    """An HTTP-level failure with a JSON-RPC error body that has no request ID."""
    response = JsonResponse({'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': message}},
                            status=status)
    for name, value in headers.items():
        response[name.replace('_', '-')] = value
    return response


def hostname(value):
    try:
        return urlsplit('//' + value).hostname
    except ValueError:
        return None


def local(request):
    """Whether both the client and the requested host are this machine's loopback."""
    try:
        peer = ip_address(client_ip(request))
    except ValueError:
        return False
    return peer.is_loopback and hostname(request.get_host()) in LOOPBACK_HOSTS


def origin_allowed(request):
    origin = request.headers.get('Origin')
    if origin is None:
        return True
    try:
        parsed = urlsplit(origin)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname:
            return False
    except ValueError:
        return False
    if parsed.hostname in LOOPBACK_HOSTS:
        return True
    # Otherwise only the page this server delivered, at the same address, may call it.
    scheme = 'https' if request.is_secure() else 'http'
    try:
        return origin_tuple(origin) == origin_tuple(f'{scheme}://{request.get_host()}')
    except ValueError:
        return False


@csrf_exempt
def endpoint(request):
    # The table assistant's CLI reaches the tools through this endpoint too.
    if not (settings.GRAVEWRIGHT_MCP_ENABLED or settings.GRAVEWRIGHT_ASSISTANT_CLI):
        raise Http404
    if request.method != 'POST':
        response = HttpResponse(status=405)
        response['Allow'] = 'POST'
        return response
    if not origin_allowed(request):
        return failure(403, 'This origin may not use the Gravewright MCP endpoint.')
    if not local(request):
        if not settings.GRAVEWRIGHT_MCP_ALLOW_REMOTE:
            return failure(403, 'The Gravewright MCP endpoint only accepts connections from this computer.')
        if not request.is_secure():
            return failure(403, 'Remote MCP connections require HTTPS.')
    scheme, _, raw = request.headers.get('Authorization', '').partition(' ')
    try:
        grant = authenticate(raw.strip() if scheme.lower() == 'bearer' else None)
    except TokenError as error:
        extra = {'WWW_Authenticate': 'Bearer realm="gravewright-mcp"'} if error.status == 401 else {}
        return failure(error.status, str(error), **extra)
    if request.content_type != 'application/json':
        return failure(415, 'Send the JSON-RPC message as application/json.')
    declared = request.META.get('CONTENT_LENGTH', '')
    if declared.isdecimal() and int(declared) > MAX_BODY:
        return failure(413, 'The MCP message is too large.')
    body = request.body
    if len(body) > MAX_BODY:
        return failure(413, 'The MCP message is too large.')
    try:
        message = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error.'}},
                            status=400)
    headers = {name: request.headers[name] for name in FORWARDED_HEADERS if name in request.headers}
    reply = protocol.handle(message, headers, grant)
    if reply.body is None:
        return HttpResponse(status=reply.status)
    return JsonResponse(reply.body, status=reply.status, json_dumps_params={'ensure_ascii': False})
