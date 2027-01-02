"""Security headers on every answer, static files included, and the size limit of a request body
(067, ADR 024)."""

import re

from django.conf import settings
from django.http import JsonResponse

# Google's own list for "Sign in with Google". 'unsafe-inline' is for styles only: Google's button
# writes a <style>.
CONTENT_SECURITY_POLICY = "; ".join(
    (
        "default-src 'self'",
        "script-src 'self' https://accounts.google.com/gsi/client",
        "frame-src https://accounts.google.com/gsi/",
        "connect-src 'self' https://accounts.google.com/gsi/",
        "style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style",
        "img-src 'self' data: blob:",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    )
)
DOCS_PATH = "/api/docs/"
# The only addresses a search engine may keep (085); their titles are in sharelo/spa.py.
INDEXED = {"/", "/privacy", "/terms"}
# The largest other upload is a 2 MiB bank file; Django reads JSON up to 2.5 MB.
MAX_BODY_BYTES = 5 * 1024 * 1024
# 070: a file of 10,485,760 bytes (receipts.MAX_FILE_BYTES) and 65,536 for its multipart wrapping.
MAX_RECEIPT_BODY_BYTES = 10_551_296
# 095: a photo to read has the same limit.
RECEIPT_UPLOAD = re.compile(r"/api/groups/[0-9]+/(?:expenses/[0-9]+/receipts|pantry/readings)/")


class HeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # The interactive docs load their scripts from a CDN and exist only with DEBUG=1.
        if not (settings.DEBUG and request.path == DOCS_PATH):
            response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        # 085: join links and mail links hold keys, and nothing else here is for a search engine.
        if request.path not in INDEXED:
            response.headers.setdefault("X-Robots-Tag", "noindex")
        if request.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


class BodyLimitMiddleware:
    """Refuses from Content-Length, before a byte is read. A chunked body has no length and
    Django reads nothing of it (pinned in tests/test_body_limit.py), so it cannot get past."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        receipt = RECEIPT_UPLOAD.fullmatch(request.path)
        if length > (MAX_RECEIPT_BODY_BYTES if receipt else MAX_BODY_BYTES):
            limit = 10 if receipt else MAX_BODY_BYTES // (1024 * 1024)
            return JsonResponse(
                {"code": "file_too_large", "detail": f"the limit is {limit} MiB"}, status=413
            )
        return self.get_response(request)
