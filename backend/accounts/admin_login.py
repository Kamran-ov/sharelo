"""/admin/login/ under the same limits as the app's own sign-in (067): the superuser is a normal
account, so an unlimited second door would undo the limits on the first."""

from django.contrib import admin
from django.http import HttpResponse

from accounts.api.throttles import AuthThrottle
from accounts.services import email_limits
from ledger.errors import LedgerError


def _refused() -> HttpResponse:
    return HttpResponse(
        "Too many attempts. Try again later.", status=429, content_type="text/plain"
    )


def admin_login(request, extra_context=None):
    if request.method != "POST":
        return admin.site.login(request, extra_context)
    if not AuthThrottle().allow_request(request, None):
        return _refused()
    email = request.POST.get("username", "").strip().lower()
    try:
        email_limits.check_login(email)
    except LedgerError:
        return _refused()
    response = admin.site.login(request, extra_context)
    if response.status_code == 200:  # the form again; a sign-in redirects
        email_limits.wrong_password(email)
    return response
