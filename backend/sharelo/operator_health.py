"""The operator's pages (068, 084), for superusers only: /admin/health/ says how the scheduled jobs
and backups are, /admin/accounts/ shows the accounts. `/api/health` is public and says nothing
about them."""

import functools
from collections.abc import Callable
from urllib.parse import urlencode

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from accounts.models import Profile
from accounts.services import block, operator_overview
from ai import spending
from ledger.errors import LedgerError
from ledger.services import backup_watch, receipts

ACCOUNTS = "/admin/accounts/"


def _operator_only(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
    @never_cache
    @functools.wraps(view)
    def checked(request: HttpRequest, **kwargs) -> HttpResponse:
        if not request.user.is_authenticated:
            return redirect_to_login(request.path, "/admin/login/")
        if not request.user.is_superuser:
            raise PermissionDenied
        return view(request, **kwargs)

    return checked


@_operator_only
def operator_health(request: HttpRequest) -> HttpResponse:
    context = {
        "rows": backup_watch.job_rows(timezone.now()),
        "devices": backup_watch.alarm_devices(),
        "unknown_files": receipts.unknown_files(),
        "missing": operator_overview.missing_settings(),
    }
    return render(request, "ledger/operator_health.html", context)


def _number(text: str | None) -> int:
    """A page or account number from the address or a form; anything else is 0."""
    text = text or ""
    return int(text) if text.isascii() and text.isdigit() and len(text) < 10 else 0


@_operator_only
@require_GET
def operator_accounts(request: HttpRequest) -> HttpResponse:
    text = request.GET.get("q", "").strip()[:150]
    near = request.GET.get("near") == "1"
    page = operator_overview.page(text, near, _number(request.GET.get("page")))
    filters = {"q": text} | ({"near": "1"} if near else {})

    def link(number: int) -> str:
        return "?" + urlencode(filters | {"page": number})

    context = {
        "page": page,
        "previous": link(page.number - 1) if page.number > 1 else "",
        "next": link(page.number + 1) if page.number < page.pages else "",
        "q": text,
        "near": near,
        "totals": operator_overview.totals(),
        "sign_ups": operator_overview.sign_ups(),
        "sign_up": operator_overview.sign_up_state(),
        "server": operator_overview.server(),
        "ai": spending.overview(timezone.now()),
    }
    return render(request, "ledger/operator_accounts.html", context)


CHANGES: dict[str, Callable[[Profile], None]] = {
    "block": block.block,
    "unblock": block.unblock,
    "free": lambda p: operator_overview.set_no_limits(p, True),
    "limit": lambda p: operator_overview.set_no_limits(p, False),
    "ai-on": lambda p: operator_overview.set_ai(p, True),
    "ai-off": lambda p: operator_overview.set_ai(p, False),
}
SWITCHES = {"close-sign-up": True, "open-sign-up": False}


@_operator_only
@require_POST
def operator_change(request: HttpRequest, action: str) -> HttpResponse:
    """One button of /admin/accounts/. Back to the page, or one line that says why not."""
    if action in SWITCHES:
        operator_overview.close_sign_up(SWITCHES[action])
        return HttpResponseRedirect(ACCOUNTS)
    profile = Profile.objects.filter(pk=_number(request.POST.get("account"))).first()
    if profile is None or action not in CHANGES:
        return HttpResponse("No such account.", status=404, content_type="text/plain")
    try:
        CHANGES[action](profile)
    except LedgerError as exc:
        return HttpResponse(exc.message, status=409, content_type="text/plain")
    return HttpResponseRedirect(ACCOUNTS)
