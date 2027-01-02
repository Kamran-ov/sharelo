from django.contrib import admin
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularAPIView

from accounts.admin_login import admin_login
from accounts.api.errors import api_not_found

from .about import AboutView
from .api_docs import DocsView
from .demo.api import DemoStartView
from .operator_health import operator_accounts, operator_change, operator_health
from .spa import FrontPageView, SpaIndexView

urlpatterns = [
    path("admin/login/", admin_login),
    path("admin/health/", operator_health),
    path("admin/accounts/", operator_accounts),
    path("admin/accounts/<slug:action>", operator_change),
    path("admin/", admin.site.urls),
    path("", FrontPageView.as_view()),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", DocsView.as_view(url_name="schema")),
    path("api/about/", AboutView.as_view()),
    path("api/demo/start", DemoStartView.as_view()),
    path("api/", include("accounts.api.urls")),
    path("api/", include("ledger.api.urls")),
    path("api/", include("importers.api.urls")),
    path("api/", include("pantry.api.urls")),
    path("api/", include("ai.api.urls")),
    # After every API include: an unmatched /api/ path (a non-numeric id) is a JSON 404 (038).
    re_path(r"^api/", api_not_found),
    # Last, so every real route wins. The exclusion keeps unknown /api/ and /admin/ paths from
    # answering with the shell; the regex sees paths without the leading slash.
    re_path(r"^(?!api(/|$)|admin(/|$)|static/).*$", SpaIndexView.as_view()),
]
