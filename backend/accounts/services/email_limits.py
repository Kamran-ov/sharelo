"""Limits per email address, in Postgres: 5 mails per hour per inbox and per visitor, one budget
per kind (reset, verify, change), and 20 wrong passwords per hour per account (067)."""

import datetime

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from accounts.models import EmailRequest, EmailRequestKind
from ledger.errors import LedgerError
from sharelo.net import rate_ident

LIMIT = 5
LOGIN_LIMIT = 20
WINDOW = datetime.timedelta(hours=1)


def email_hash(normalized_email: str) -> str:
    """Keyed with SECRET_KEY (067): a plain hash could be matched against a list of addresses."""
    return salted_hmac("sharelo.email-limits", normalized_email, algorithm="sha256").hexdigest()


def prune(now: datetime.datetime | None = None) -> None:
    """Rows live one hour: removed by every new row, and by `run_daily` when nobody asks."""
    now = now or timezone.now()
    EmailRequest.objects.filter(created_at__lt=now - WINDOW).delete()


def record(kind: str, normalized_email: str, ip: str | None, *, enforce: bool = True) -> None:
    """Counts only this `kind`. Over the limit → `throttled` and nothing recorded, so the window
    frees an hour after the last accepted request. `enforce=False` records without refusing."""
    now = timezone.now()
    digest = email_hash(normalized_email)
    ip = rate_ident(ip) if ip else None
    with transaction.atomic():
        prune(now)
        recent = EmailRequest.objects.filter(kind=kind, created_at__gte=now - WINDOW)
        if enforce and (
            recent.filter(email_hash=digest).count() >= LIMIT
            or (ip is not None and recent.filter(ip=ip).count() >= LIMIT)
        ):
            raise LedgerError("throttled", "Too many requests. Try again in an hour.")
        EmailRequest.objects.create(kind=kind, email_hash=digest, ip=ip, created_at=now)


def check_login(normalized_email: str) -> None:
    """Refuses an account with too many wrong passwords, before the password is looked at. The
    answer is the same for an address without an account."""
    recent = EmailRequest.objects.filter(
        kind=EmailRequestKind.LOGIN,
        email_hash=email_hash(normalized_email),
        created_at__gte=timezone.now() - WINDOW,
    )
    if recent.count() >= LOGIN_LIMIT:
        raise LedgerError(
            "throttled",
            "Too many wrong passwords. Try again in an hour, or use Forgot password.",
        )


def wrong_password(normalized_email: str) -> None:
    record(EmailRequestKind.LOGIN, normalized_email, None, enforce=False)
