from django.conf import settings
from drf_spectacular.utils import extend_schema
from drf_spectacular.views import SpectacularSwaggerView

from accounts.api.errors import api_not_found


class DocsView(SpectacularSwaggerView):
    """Development only (067): the page runs scripts from a CDN on this origin, where a session
    cookie lives."""

    @extend_schema(exclude=True)
    def get(self, request, *args, **kwargs):
        if not settings.DEBUG:
            return api_not_found(request)
        return super().get(request, *args, **kwargs)
