import datetime

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

# Through the module, so a test's patch of `rates.fetch_ecb_rates` holds whenever this was imported.
from ledger.services import rates


def _date(options, name: str) -> datetime.date | None:
    if not options[name]:
        return None
    try:
        return datetime.date.fromisoformat(options[name])
    except ValueError as exc:
        raise CommandError(f"invalid --{name} {options[name]!r}") from exc


class Command(BaseCommand):
    help = (
        "Download ECB reference rates (latest day, or everything since --since); with "
        "--currency, fill that currency's missing days from its source (049)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--since", help="YYYY-MM-DD")
        parser.add_argument("--until", help="YYYY-MM-DD (with --currency; default today)")
        parser.add_argument("--currency", help="three-letter code, e.g. VND")

    def handle(self, *args, **options):
        since, until = _date(options, "since"), _date(options, "until")
        currency = (options["currency"] or "").upper()
        if not currency:
            if until is not None:
                raise CommandError("--until needs --currency")
            self.stdout.write(f"{rates.fetch_ecb_rates(since)} rates written")
            return
        if len(currency) != 3 or not currency.isalpha() or not currency.isascii():
            raise CommandError(f"invalid --currency {options['currency']!r}")
        if since is None:
            raise CommandError("--currency needs --since")
        until = until or timezone.localdate()
        if since > until:
            raise CommandError("--since is after --until")
        result = rates.ensure_rates(currency, since, until)
        self.stdout.write(
            f"{result.fetched_days} days fetched, {len(result.still_missing)} still missing"
        )
