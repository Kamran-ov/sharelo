import logging

from django.core import signing
from django.utils import timezone

from accounts.models import EmailRequestKind, Profile
from accounts.services import email_limits, emails
from ledger.errors import LedgerError

logger = logging.getLogger(__name__)
SALT = "sharelo.verify-email"
# 7 days: the mail before a clean-up (084) carries this link and says when the account goes.
MAX_AGE_SECONDS = 7 * 24 * 3600
INVALID = "This link has expired. Send a new one from Settings."


def make_token(profile: Profile) -> str:
    return signing.dumps({"p": profile.id, "e": profile.user.email}, salt=SALT)


def confirm(token: str) -> Profile:
    """Idempotent: a second tap (or a mail scanner) on a used link is not an error."""
    try:
        data = signing.loads(token or "", salt=SALT, max_age=MAX_AGE_SECONDS)
        profile_id, email = int(data["p"]), str(data["e"])
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        raise LedgerError("verify_link_invalid", INVALID) from None
    profile = Profile.objects.select_related("user").filter(id=profile_id).first()
    if profile is None or profile.user.email != email:
        raise LedgerError("verify_link_invalid", INVALID)
    if profile.email_verified_at is None:
        profile.email_verified_at = timezone.now()
        profile.save(update_fields=["email_verified_at"])
    return profile


def send_verification(profile: Profile, ip: str | None, origin: str) -> None:
    """The Settings button: throttled, and a send failure is the caller's error to show."""
    if profile.email_verified_at is not None:
        raise LedgerError("already_verified", "Your email is already verified.")
    email_limits.record(EmailRequestKind.VERIFY, profile.user.email, ip)
    try:
        emails.verify_message(profile.user, origin, make_token(profile)).send()
    except Exception as exc:
        logger.exception("verification email failed (profile %s)", profile.id)
        raise LedgerError("email_send_failed", "Couldn't send the email. Try again later.") from exc


def send_after_register(profile: Profile, ip: str | None, origin: str) -> None:
    """Recorded against the verify budget but never refused, and a failure never fails sign-up."""
    email_limits.record(EmailRequestKind.VERIFY, profile.user.email, ip, enforce=False)
    try:
        emails.verify_message(profile.user, origin, make_token(profile)).send()
    except Exception:
        logger.exception("verification email after register failed (profile %s)", profile.id)
