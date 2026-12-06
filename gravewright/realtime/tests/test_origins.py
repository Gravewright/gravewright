"""Origin authorization at the ASGI boundary, including TLS proxy deployments."""

from channels.testing import WebsocketCommunicator
from django.test import SimpleTestCase, override_settings

from config.proxy import TrustedProxySchemeMiddleware
from gravewright.realtime.security import SameOriginWebSocketMiddleware


async def accept_socket(scope, receive, send):
    await receive()
    await send({'type': 'websocket.accept'})


@override_settings(NETWORK_ALLOWED_DOMAINS=(), TRUSTED_PROXIES=())
class OriginTests(SimpleTestCase):
    async def check(self, origin=b'https://vtt.example', host=b'vtt.example',
                    *, accepted=True, headers=(), scope=None):
        request_headers = list(headers)
        if origin is not None:
            request_headers.append((b'origin', origin))
        if host is not None:
            request_headers.append((b'host', host))
        application = TrustedProxySchemeMiddleware(SameOriginWebSocketMiddleware(accept_socket))
        socket = WebsocketCommunicator(application, '/ws/', headers=request_headers)
        socket.scope.update(scope or {})
        connected, detail = await socket.connect()
        self.assertEqual(connected, accepted)
        if not accepted:
            self.assertEqual(detail, 4403)
        await socket.wait()

    async def test_any_address_works_when_origin_and_host_agree(self):
        # Domains, LAN addresses and tunnels, with TLS ending in front of the server or not.
        for address in (b'vtt.example', b'192.168.0.5:3000', b'changing.trycloudflare.com', b'[::1]:8443'):
            for scheme in (b'http', b'https'):
                for scope in ({}, {'scheme': 'ws'}):
                    with self.subTest(address=address, scheme=scheme, scope=scope):
                        await self.check(origin=scheme + b'://' + address, host=address, scope=scope)

    async def test_default_ports_and_hostname_case_are_equivalent(self):
        await self.check(origin=b'https://VTT.EXAMPLE:443', host=b'VTT.EXAMPLE')
        await self.check(host=b'vtt.example:443')
        await self.check(origin=b'https://vtt.example/')

    async def test_port_must_match_both_origin_and_host(self):
        await self.check(origin=b'https://vtt.example:8443', host=b'vtt.example:8443')
        await self.check(origin=b'https://vtt.example:8443', accepted=False)
        await self.check(host=b'vtt.example:8443', accepted=False)
        await self.check(origin=b'https://[::1]', host=b'[::1]:8443', accepted=False)

    async def test_another_site_cannot_open_a_socket(self):
        await self.check(origin=b'https://other.example', accepted=False)
        await self.check(origin=b'https://vtt.example.other.example', accepted=False)
        await self.check(origin=b'http://localhost:3000', host=b'127.0.0.1:3000', accepted=False)

    async def test_a_page_served_over_http_cannot_open_a_tls_socket(self):
        await self.check(scope={'scheme': 'wss'})
        await self.check(origin=b'http://vtt.example', scope={'scheme': 'wss'}, accepted=False)

    @override_settings(NETWORK_ALLOWED_DOMAINS=('vtt.example', '*.tables.example'))
    async def test_owner_restriction_applies_and_this_computer_is_always_allowed(self):
        await self.check()
        await self.check(origin=b'https://a.tables.example', host=b'a.tables.example')
        await self.check(origin=b'https://other.example', host=b'other.example', accepted=False)
        await self.check(origin=b'https://tables.example.evil', host=b'tables.example.evil', accepted=False)
        await self.check(origin=b'http://localhost:3000', host=b'localhost:3000')
        await self.check(origin=b'http://127.0.0.1:3000', host=b'127.0.0.1:3000')

    async def test_missing_duplicate_and_malformed_headers_fail_closed(self):
        for origin in (None, b'null', b'', b'https://@vtt.example',
                       b'https://user:password@vtt.example', b'https://vtt.example:0',
                       b'https://vtt.example:65536', b'https://vtt.example:',
                       b'https://vtt.example/path', b'https://vtt.example?',
                       b'https://vtt.example#', b'https://vtt.example\t',
                       b'\x00https://vtt.example', b'https://vtt.example,https://evil.example',
                       b'ftp://vtt.example'):
            with self.subTest(origin=origin):
                await self.check(origin=origin, accepted=False)
        for host in (None, b'', b'vtt.example:0', b'vtt.example:',
                     b'@vtt.example', b'vtt.example/', b'vtt.example\n'):
            with self.subTest(host=host):
                await self.check(host=host, accepted=False)
        for header in ((b'origin', b'https://vtt.example'), (b'host', b'vtt.example')):
            await self.check(headers=[header], accepted=False)

    @override_settings(TRUSTED_PROXIES=('127.0.0.1/32',))
    async def test_forwarding_headers_cannot_change_the_origin_check(self):
        await self.check(scope={'client': ('127.0.0.1', 1234)},
                         headers=[(b'x-forwarded-proto', b'https')])
        await self.check(origin=b'http://vtt.example', accepted=False,
                         scope={'client': ('127.0.0.1', 1234)},
                         headers=[(b'x-forwarded-proto', b'https')])
        await self.check(origin=b'https://evil.example', accepted=False,
                         headers=[(b'x-forwarded-host', b'evil.example'),
                                  (b'forwarded', b'host=evil.example;proto=https')])
