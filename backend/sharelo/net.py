import ipaddress

from django.conf import settings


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
