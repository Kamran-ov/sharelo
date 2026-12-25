import logging
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

from accounts.email import brevo

logger = logging.getLogger(__name__)


class NotSentBackend(BaseEmailBackend):
    """A server without a Brevo key (067): says that a mail was not sent, never to whom or what."""

    def send_messages(self, email_messages) -> int:
        for _ in email_messages:
            logger.warning("email not sent: BREVO_API_KEY is empty")
        return 0


class BrevoEmailBackend(BaseEmailBackend):
    """Django email backend over `brevo.send`; one API call per recipient."""

    def send_messages(self, email_messages) -> int:
        sent = 0
        for message in email_messages:
            html = next(
                (
                    body
                    for body, mime in getattr(message, "alternatives", [])
                    if mime == "text/html"
                ),
                "",
            )
            sender = parseaddr(message.from_email)
            for to in message.recipients():
                try:
                    message.extra_headers["X-Brevo-Message-Id"] = brevo.send(
                        api_key=settings.BREVO_API_KEY,
                        sender=sender,
                        to=to,
                        subject=message.subject,
                        text=message.body,
                        html=html,
                    )
                except brevo.BrevoError:
                    if not self.fail_silently:
                        raise
                    continue
                sent += 1
        return sent
