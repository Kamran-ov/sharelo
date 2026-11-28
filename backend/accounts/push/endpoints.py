"""Which push endpoints the server will ever POST to (ticket 033, plan review round 1 point 2).

An endpoint comes from the browser, so it is untrusted: without this list any signed-in profile
could make the server send requests to loopback, private addresses or other containers.
"""

from urllib.parse import urlsplit

from ledger.errors import LedgerError

EXACT_HOSTS = frozenset({"fcm.googleapis.com", "updates.push.services.mozilla.com"})
# Subdomains only: `web.push.apple.com`, `wns2-par02p.notify.windows.com`.
SUFFIX_HOSTS = (".push.apple.com", ".notify.windows.com")
MAX_LENGTH = 2000


def endpoint_allowed(endpoint: str) -> bool:
    if not isinstance(endpoint, str) or len(endpoint) > MAX_LENGTH:
        return False
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    if parts.scheme != "https" or parts.username is not None or parts.password is not None:
        return False
    if port not in (None, 443):
        return False
    # netloc must be exactly the host: rules out `host:443`-style tricks we did not parse.
    host = (parts.hostname or "").lower()
    if parts.netloc.lower() not in (host, f"{host}:443"):
        return False
    return host in EXACT_HOSTS or any(host.endswith(s) for s in SUFFIX_HOSTS)


def check_endpoint(endpoint: str) -> None:
    if not endpoint_allowed(endpoint):
        raise LedgerError("invalid_request", "endpoint is not a known push service")
