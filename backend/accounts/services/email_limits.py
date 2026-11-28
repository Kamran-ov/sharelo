"""5 mails per hour per inbox and per IP, one budget per kind (reset, verify)."""

import datetime
import hashlib

from django.db import transaction
from django.utils import timezone

from accounts.models import EmailRequest
from ledger.errors import LedgerError

LIMIT = 5
WINDOW = datetime.timedelta(hours=1)


def email_hash(normalized_email: str) -> str:
    return hashlib.sha256(normalized_email.encode()).hexdigest()


def record(kind: str, normalized_email: str, ip: str | None, *, enforce: bool = True) -> None:
    """Counts only this `kind`. Over the limit → `throttled` and nothing recorded, so the window
    frees an hour after the last accepted request. `enforce=False` records without refusing."""
    now = timezone.now()
    digest = email_hash(normalized_email)
    ip = ip or None
    with transaction.atomic():
        EmailRequest.objects.filter(created_at__lt=now - WINDOW).delete()
        recent = EmailRequest.objects.filter(kind=kind, created_at__gte=now - WINDOW)
        if enforce and (
            recent.filter(email_hash=digest).count() >= LIMIT
            or (ip is not None and recent.filter(ip=ip).count() >= LIMIT)
        ):
            raise LedgerError("throttled", "Too many requests. Try again in an hour.")
        EmailRequest.objects.create(kind=kind, email_hash=digest, ip=ip, created_at=now)
