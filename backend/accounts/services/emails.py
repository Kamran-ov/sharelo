"""Builds every email the app sends. Each builder takes an explicit `origin` (scheme://host):
links and the logo must point at the real site, and a management command has no request."""

import datetime
from urllib.parse import urlsplit

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from ledger.errors import LedgerError
from sharelo.demo import schemas

# Light values of docs/design/tokens.css; email clients ignore stylesheets, so they are inline.
# tests/test_emails.py fails when a token changes and this copy does not.
BRAND = {
    "primary": "#0B6F6A",  # --brand-primary
    "text_on_primary": "#FFFFFF",  # --text-on-primary
    "text": "#0F2E33",  # --text
    "text_muted": "#3F5B5F",  # --text-muted
    "ground": "#F4F9F8",  # --surface-ground
    "card": "#FFFFFF",  # --surface-card
    "border": "#DCEBE8",  # --border
}
LOGO_PATH = "/icons/icon-192.png"


def check_origin(origin: str) -> str:
    parts = urlsplit(origin)
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.path not in ("", "/"):
        raise LedgerError("invalid_origin", f"{origin!r} is not scheme://host")
    if parts.query or parts.fragment:
        raise LedgerError("invalid_origin", f"{origin!r} is not scheme://host")
    return f"{parts.scheme}://{parts.netloc}"


def origin_of(request) -> str:
    # Host is validated against ALLOWED_HOSTS by Django; on the server that is only SHARELO_HOST.
    return check_origin(request.build_absolute_uri("/"))


def default_origin() -> str:
    """Origin for code without a request (send_test_email)."""
    hosts = [h for h in settings.ALLOWED_HOSTS if h and not h.startswith(".") and h != "*"]
    if settings.HTTPS and hosts:
        return f"https://{hosts[0]}"
    return "http://localhost:8000"


def _message(to: str, subject: str, template: str, origin: str, context: dict):
    if schemas.current() is not None:
        raise RuntimeError("a demo sends no mail")  # 085: refused long before; a second lock
    ctx = {"brand": BRAND, "logo_url": origin + LOGO_PATH, "origin": origin, **context}
    text = render_to_string(f"email/{template}.txt", ctx)
    html = render_to_string(f"email/{template}.html", ctx)
    message = EmailMultiAlternatives(subject, text, settings.DEFAULT_FROM_EMAIL, [to])
    message.attach_alternative(html, "text/html")
    return message


def reset_message(user, origin: str, uid: str, token: str) -> EmailMultiAlternatives:
    link = f"{origin}/reset/{uid}/{token}"
    return _message(user.email, "Reset your Sharelo password", "reset", origin, {"link": link})


def verify_message(user, origin: str, token: str) -> EmailMultiAlternatives:
    link = f"{origin}/verify/{token}"
    return _message(user.email, "Verify your email for Sharelo", "verify", origin, {"link": link})


def clean_up_message(user, origin: str, token: str, day: datetime.date) -> EmailMultiAlternatives:
    """084. Eight days before an account nobody confirmed or used is deleted."""
    return _message(
        user.email,
        f"Your Sharelo account will be deleted on {day.day} {day:%B}",
        "clean_up",
        origin,
        {"link": f"{origin}/verify/{token}", "day": f"{day.day} {day:%B}"},
    )


def test_message(to: str, origin: str) -> EmailMultiAlternatives:
    return _message(to, "Sharelo test email", "test", origin, {"link": f"{origin}/login"})


def change_email_message(new_email: str, origin: str, token: str) -> EmailMultiAlternatives:
    link = f"{origin}/confirm-email/{token}"
    return _message(
        new_email, "Confirm your new email for Sharelo", "change_email", origin, {"link": link}
    )


def sign_up_message(email: str, origin: str, token: str) -> EmailMultiAlternatives:
    """075. The typed name is left out on purpose: anybody could use it to mail strangers."""
    link = f"{origin}/sign-up/{token}"
    return _message(
        email, "Finish creating your Sharelo account", "sign_up", origin, {"link": link}
    )


def email_taken_message(new_email: str, origin: str) -> EmailMultiAlternatives:
    """Sent instead of a change link (043) or a sign-up link (075) when the address already has
    an account."""
    return _message(
        new_email,
        "This address already has a Sharelo account",
        "email_taken",
        origin,
        {"link": f"{origin}/login"},
    )


def payment_details_message(to: str, changed: list[str], origin: str) -> EmailMultiAlternatives:
    """083. Names what changed, never the values: a mailbox is not the place for an IBAN."""
    return _message(
        to,
        "Your payment details in Sharelo were changed",
        "payment_details",
        origin,
        {"link": f"{origin}/login", "changed": ", ".join(changed)},
    )


def email_changed_message(old_email: str, new_email: str, origin: str) -> EmailMultiAlternatives:
    # No reset link on purpose: a reset would now go to the new address.
    return _message(
        old_email,
        "Your Sharelo email was changed",
        "email_changed",
        origin,
        {"link": f"{origin}/login", "new_email": new_email},
    )
