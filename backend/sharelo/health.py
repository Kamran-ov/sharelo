"""`GET /api/health` (044 class 25): answered before host validation, the SSL redirect,
sessions and every view, so a probe works whatever Host header it sends.

`/api/health` touches nothing (liveness). `/api/health?db=1` also queries Postgres, and is what
`deploy/autodeploy.sh` gates on: a release that boots but cannot reach or query its database
must fail the gate and roll back (ADR 004).
"""

import logging
from collections.abc import Callable

from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponse, JsonResponse

PATH = "/api/health"
DEMO_PATH = "/demo/api/health"  # the app in a demo asks whether the server answers (085)
logger = logging.getLogger(__name__)


def _database_answers() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.execute("SELECT MAX(id) FROM django_migrations")
            cursor.fetchone()
    except DatabaseError:
        logger.exception("health check: database query failed")
        return False
    return True


def health_response(request: HttpRequest) -> HttpResponse:
    if request.method not in ("GET", "HEAD"):
        return JsonResponse({"code": "method_not_allowed"}, status=405, headers={"Allow": "GET"})
    if request.GET.get("db") != "1":
        return JsonResponse({"ok": True})
    if _database_answers():
        return JsonResponse({"ok": True, "db": True})
    return JsonResponse({"ok": False, "db": False}, status=503)


class HealthMiddleware:
    """First in MIDDLEWARE: nothing before it may call `request.get_host()`."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.path_info in (PATH, PATH + "/", DEMO_PATH):
            response = health_response(request)
            response.headers["X-Robots-Tag"] = "noindex"  # answered before headers.py
            return response
        return self.get_response(request)
