import ipaddress

from django.conf import settings


def rate_ident(ip: str) -> str:
    """What a limit counts: an IPv4 address, or the /64 network of an IPv6 one (067), because
    one visitor owns the whole /64."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if isinstance(address, ipaddress.IPv4Address):
        return ip
    if address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return str(ipaddress.ip_network((address, 64), strict=False).network_address)


def client_ip(request) -> str:
    """The caller's address: Cloudflare's CF-Connecting-IP when TRUST_CF_HEADER is on and the
    header is a real address, else REMOTE_ADDR. The only place that knows the header."""
    if settings.TRUST_CF_HEADER:
        header = request.META.get("HTTP_CF_CONNECTING_IP", "").strip()
        try:
            return str(ipaddress.ip_address(header))
        except ValueError:
            pass
    return request.META.get("REMOTE_ADDR", "")
