import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from accounts.models import EmailRequestKind, Profile
from accounts.services import email_limits, emails, push
from ledger.errors import LedgerError
from sharelo.background import after_answer

User = get_user_model()
logger = logging.getLogger(__name__)


def request_reset(email: str, ip: str | None, origin: str) -> None:
    """Same outcome for every address (the caller always answers 200): no way to learn whether
    an account exists. Only the throttle can refuse, and it counts unknown addresses too. The
    mail goes out after the answer, so the time taken does not tell either (067)."""
    email = (email or "").strip().lower()
    email_limits.record(EmailRequestKind.RESET, email, ip)
    user = User.objects.filter(username=email, is_active=True).first() if email else None
    if user is None:
        return
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    message = emails.reset_message(user, origin, uid, token)
    after_answer(lambda: _send(message, user.pk))


def _send(message, user_id: int) -> None:
    try:
        message.send()
    except Exception:
        # Swallowed on purpose: a 5xx here would reveal that the account exists.
        logger.exception("password reset email failed (user %s)", user_id)


def confirm_reset(uid: str, token: str, new_password: str):
    try:
        pk = int(force_str(urlsafe_base64_decode(uid or "")))
    except (ValueError, TypeError, OverflowError, UnicodeDecodeError):
        raise LedgerError(
            "reset_link_invalid", "This link has expired or was already used."
        ) from None
    user = User.objects.filter(pk=pk, is_active=True).first()
    # The token hashes the password and last_login, so it stops working once either changes.
    if user is None or not default_token_generator.check_token(user, token or ""):
        raise LedgerError("reset_link_invalid", "This link has expired or was already used.")
    try:
        validate_password(new_password, user)
    except ValidationError as exc:
        raise LedgerError("weak_password", " ".join(exc.messages)) from exc
    # Changes the session auth hash: every other session of this user ends on its next request.
    with transaction.atomic():
        user.set_password(new_password)
        user.save(update_fields=["password"])
        profile = Profile.objects.filter(user=user).first()
        if profile is not None:
            push.forget_devices(profile)
            if profile.email_verified_at is None:
                # The link went to this inbox, which is all a verification mail proves.
                profile.email_verified_at = timezone.now()
                profile.save(update_fields=["email_verified_at"])
    return user
