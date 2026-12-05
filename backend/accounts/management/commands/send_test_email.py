from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.email.brevo import BrevoError
from accounts.services import emails
from ledger.errors import LedgerError

BACKEND_NAMES = {
    "accounts.email.backend.BrevoEmailBackend": "brevo",
    "django.core.mail.backends.console.EmailBackend": "console",
    "django.core.mail.backends.filebased.EmailBackend": "filebased",
    "django.core.mail.backends.locmem.EmailBackend": "locmem",
}


class Command(BaseCommand):
    help = "Send one test email through the configured backend (docs/ops.md 'Email (Brevo)')."

    def add_arguments(self, parser):
        parser.add_argument("to")
        parser.add_argument(
            "--origin",
            help="https://<host> for the logo and link; default: the first ALLOWED_HOSTS "
            "entry under HTTPS=1, else http://localhost:8000",
        )

    def handle(self, *args, to: str, origin: str | None, **options):
        try:
            origin = emails.check_origin(origin) if origin else emails.default_origin()
        except LedgerError as exc:
            raise CommandError(str(exc)) from exc
        message = emails.test_message(to, origin)
        try:
            message.send()
        except BrevoError as exc:
            raise CommandError(str(exc)) from exc
        backend = BACKEND_NAMES.get(settings.EMAIL_BACKEND, settings.EMAIL_BACKEND)
        message_id = message.extra_headers.get("X-Brevo-Message-Id")
        suffix = f", message id {message_id}" if message_id else ""
        self.stdout.write(f"sent via {backend}{suffix} (logo {origin}{emails.LOGO_PATH})")
