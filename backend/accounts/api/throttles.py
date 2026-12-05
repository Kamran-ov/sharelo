from rest_framework.throttling import SimpleRateThrottle

from sharelo.net import client_ip


class AuthThrottle(SimpleRateThrottle):
    """Not AnonRateThrottle: that one lets every signed-in caller through unthrottled."""

    scope = "auth"

    def get_ident(self, request):
        # Behind the tunnel REMOTE_ADDR is cloudflared for everyone: one bucket for the internet.
        return client_ip(request)

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}
