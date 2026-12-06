"""Reject WebSocket handshakes whose browser origin does not match the request host."""

from urllib.parse import urlsplit

from django.http.request import split_domain_port


def origin_tuple(value):
    """Parse an HTTP origin without accepting URL credentials or hidden delimiters."""
    # urlsplit strips some control characters; reject them before parsing.
    if (not value or any(char.isspace() or ord(char) < 32 or ord(char) == 127
                         for char in value) or '?' in value or '#' in value):
        raise ValueError('Invalid origin.')
    origin = urlsplit(value)
    if (origin.scheme not in {'http', 'https'} or not origin.hostname
            or origin.username is not None or origin.password is not None
            or origin.path not in ('', '/') or origin.netloc.endswith(':')):
        raise ValueError('Invalid origin.')
    port = origin.port
    if port is None:
        port = 443 if origin.scheme == 'https' else 80
    if port == 0:
        raise ValueError('Invalid origin port.')
    return origin.scheme, origin.hostname, port


class SameOriginWebSocketMiddleware:
    """Require the socket's browser origin to be the address the page was served from.

    Any domain, IP or tunnel may serve the VTT (see
    gravewright/administration/network.py), so the origin itself sets the scheme:
    TLS may end at a tunnel or proxy in front of the server. Host and effective port
    must match that origin exactly, and the address must be one the owner allows.
    A page served over HTTP cannot open a socket that arrived over TLS. Headers
    cannot override this policy.
    """
    def __init__(self, application):
        self.application = application

    async def __call__(self, scope, receive, send):
        from gravewright.administration.network import allowed_domain
        headers = scope.get('headers', [])
        hosts = [v.decode('latin1') for k, v in headers if k.lower() == b'host']
        origins = [v.decode('latin1') for k, v in headers if k.lower() == b'origin']
        valid = False
        if len(hosts) == len(origins) == 1:
            try:
                expected = origin_tuple(origins[0])
                domain, _ = split_domain_port(hosts[0].lower())
                valid = (bool(domain) and allowed_domain(domain)
                         and origin_tuple(expected[0] + '://' + hosts[0]) == expected
                         and not (scope.get('scheme') == 'wss' and expected[0] == 'http'))
            except ValueError:
                pass
        if not valid:
            await send({'type': 'websocket.close', 'code': 4403})
            return
        await self.application(scope, receive, send)
