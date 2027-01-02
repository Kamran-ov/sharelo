"""What a server log may hold (067, ADR 024): no email address, no token, no key."""

import logging
import re

from django.conf import settings

HIDDEN = "[hidden]"
_PATTERNS = (
    # Links whose path is a secret: /join/<token>, /reset/<uid>/<token>, /verify/<token>, ...
    # Not /api/auth/sign-up/confirm: its token is in the body.
    (
        re.compile(r"/(join|reset|verify|confirm-email|(?<!/auth/)sign-up)/[^\s\"'<>?#)]+"),
        r"/\1/" + HIDDEN,
    ),
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+"), HIDDEN),
    (
        re.compile(
            r"(?i)\b(sessionid|csrftoken|x-csrftoken|x-splitwise-key|api-key|authorization)"
            r"(['\"]?\s*[=:]\s*['\"]?)(?:bearer\s+)?[^\s;,'\"]+"
        ),
        r"\1\2" + HIDDEN,
    ),
    (re.compile(r"\bsk-ant-[A-Za-z0-9_\-]+"), HIDDEN),
)
_SECRET_SETTINGS = ("SECRET_KEY", "BREVO_API_KEY", "VAPID_PRIVATE_KEY", "ANTHROPIC_API_KEY")


def redact(text: str) -> str:
    for name in _SECRET_SETTINGS:
        value = getattr(settings, name, "")
        if value:
            text = text.replace(value, HIDDEN)
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class RedactingFormatter(logging.Formatter):
    """Works on the finished text, so a traceback and its exception message are covered too."""

    def __init__(self):
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))
