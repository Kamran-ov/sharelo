"""/admin/health/ (ticket 068): how the scheduled jobs and backups are, for superusers only.
`/api/health` is public and says nothing about them."""

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from ledger.services import backup_watch, receipts


@never_cache
def operator_health(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        return redirect_to_login(request.path, "/admin/login/")
    if not request.user.is_superuser:
        raise PermissionDenied
    context = {
        "rows": backup_watch.job_rows(timezone.now()),
        "devices": backup_watch.alarm_devices(),
        "unknown_files": receipts.unknown_files(),
    }
    return render(request, "ledger/operator_health.html", context)
