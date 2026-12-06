"""Open network access with same-origin protection.

The VTT answers any address: a domain, an IP on the local network, a tunnel or a
reverse proxy. The owner may restrict it in Settings → Network to some domains or
addresses; this computer is always accepted, so a wrong list never locks the
owner out. Pages, forms (CSRF) and sockets must still come from the origin that
served them. Cookies are marked Secure on every HTTPS response, because the same
installation may be reached over HTTP on the local network and HTTPS through a
tunnel at the same time.
"""

from ipaddress import ip_address

from django.core.exceptions import DisallowedHost
from django.http import HttpResponseBadRequest
from django.http.request import split_domain_port
from django.utils.deprecation import MiddlewareMixin

LOOPBACK_NAMES = {'localhost', '127.0.0.1', '::1', '[::1]'}


def clean_domain(value):
    """A domain or IP address as typed by the owner, lowercased, without scheme, port or path.

    ``*.example.com`` accepts every subdomain of example.com.
    """
    if not isinstance(value, str):
        raise ValueError('Invalid address.')
    text = value.strip().lower()
    if '://' in text:
        text = text.split('://', 1)[1]
    text = text.split('/', 1)[0]
    if text.startswith('['):
        domain = text[1:text.index(']')] if ']' in text else ''
    elif text.count(':') == 1:
        domain = text.split(':', 1)[0]
    else:
        domain = text
    if not domain or len(domain) > 253:
        raise ValueError('Invalid address.')
    try:
        return str(ip_address(domain))
    except ValueError:
        pass
    labels = domain.removeprefix('*.').split('.')
    if not all(label and len(label) <= 63 and all(char.isalnum() or char == '-' for char in label)
               and not label.startswith('-') and not label.endswith('-') for label in labels):
        raise ValueError('Invalid address.')
    return domain


def loopback(domain):
    if domain in LOOPBACK_NAMES:
        return True
    try:
        return ip_address(domain.strip('[]')).is_loopback
    except ValueError:
        return False


def allowed_domain(domain):
    """Whether a request Host's domain may open the VTT (any, unless the owner restricted it)."""
    from .configuration import runtime
    domain = (domain or '').lower().strip('[]')
    if not domain:
        return False
    allowed = runtime.NETWORK_ALLOWED_DOMAINS
    if not allowed or loopback(domain):
        return True
    for entry in allowed:
        if entry.startswith('*.'):
            if domain.endswith(entry[1:]):
                return True
        elif domain == entry:
            return True
    return False


def host_domain(host):
    domain, _ = split_domain_port((host or '').lower())
    return domain


class AllowedAddressMiddleware(MiddlewareMixin):
    """Refuse HTTP requests for an address outside the owner's list."""

    def process_request(self, request):
        try:
            host = request.get_host()
        except DisallowedHost:
            host = ''
        if not allowed_domain(host_domain(host)):
            return HttpResponseBadRequest('This address may not open this Gravewright installation.',
                                          content_type='text/plain')
        return None


class SecureCookieMiddleware(MiddlewareMixin):
    """Mark every cookie Secure on HTTPS responses."""

    def process_response(self, request, response):
        if request.is_secure():
            for morsel in response.cookies.values():
                morsel['secure'] = True
        return response


def local_addresses():
    """IPv4 addresses of this computer's network interfaces, for players on the same network."""
    import socket
    found = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    try:
        # Asking the routing table which interface reaches the internet sends no packet.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(('192.0.2.1', 9))
            found.add(probe.getsockname()[0])
    except OSError:
        pass
    return sorted(address for address in found if not ip_address(address).is_loopback)
