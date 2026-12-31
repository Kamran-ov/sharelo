from rest_framework.throttling import SimpleRateThrottle

from sharelo.net import client_ip, rate_ident


class _PerVisitor(SimpleRateThrottle):
    """Not AnonRateThrottle: that one lets every signed-in caller through unthrottled. Counted in
    each gunicorn worker's memory; the limit that stops guessing is per account and in Postgres
    (`email_limits.check_login`)."""

    def get_ident(self, request):
        # Behind the tunnel REMOTE_ADDR is cloudflared for everyone: one bucket for the internet.
        return rate_ident(client_ip(request))

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class AuthThrottle(_PerVisitor):
    scope = "auth"


class LinkThrottle(_PerVisitor):
    """Looking at, joining and claiming through a share link (067)."""

    scope = "link"


class DemoThrottle(_PerVisitor):
    """Starting a demo (085). How many can be open is counted in `sharelo/demo/demos.py`."""

    scope = "demo"
