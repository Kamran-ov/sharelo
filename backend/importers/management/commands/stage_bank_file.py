import datetime
from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from importers.banks import staging
from importers.models import BankFormat
from ledger.errors import LedgerError
from ledger.models import Group, Member


def _money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    whole, rest = divmod(abs(cents), 100)
    return f"{sign}{whole}.{rest:02d}"


class Command(BaseCommand):
    help = (
        "Stage a bank export as pending bank rows, read with one of the uploader's own bank "
        "formats (060). Use --dry-run first on any new export: it writes nothing."
    )

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--group", type=int, required=True, help="our group id")
        parser.add_argument("--member", type=int, required=True, help="uploader's member id")
        parser.add_argument(
            "--format", type=int, required=True, help="bank format id (the uploader's own)"
        )
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument(
            "--from-date",
            type=datetime.date.fromisoformat,
            default=None,
            help="YYYY-MM-DD: rows before it are counted, not staged",
        )

    def handle(self, *args, **options):
        group = Group.objects.filter(pk=options["group"]).first()
        if group is None:
            raise CommandError(f"--group {options['group']}: no such group")
        member = Member.objects.filter(pk=options["member"]).first()
        if member is None:
            raise CommandError(f"--member {options['member']}: no such member")
        fmt = BankFormat.objects.filter(pk=options["format"]).first()
        if fmt is None:
            raise CommandError(f"--format {options['format']}: no such live format")
        path = Path(options["file"])
        if not path.is_file():
            raise CommandError(f"{path}: no such file")
        out = self.stdout.write
        try:
            with path.open("rb") as fh:
                upload = File(fh, name=path.name)
                if options["dry_run"]:
                    r = staging.dry_run(group, member, fmt, upload, options["from_date"])
                else:
                    result = staging.stage_bank_file(
                        group, member, fmt, upload, options["from_date"]
                    )
        except LedgerError as exc:
            raise CommandError(str(exc)) from exc

        if options["dry_run"]:
            out(
                f"DRY RUN {r.format.name}  seen {r.rows_seen}  ignored {r.ignored}  "
                f"would create {r.would_create}  would skip {r.would_skip}  "
                f"before start {r.before_start}"
            )
            if r.already_uploaded_on is not None:
                out(f"  this exact file was already uploaded on {r.already_uploaded_on}")
            for currency in sorted(r.cents_by_currency):
                out(
                    f"  {currency}  total {_money(r.cents_by_currency[currency])}"
                    f"  rows {r.rows_by_currency[currency]}"
                )
            out(f"  money in rows {r.money_in}")
            skipped = ", ".join(f"{k} {n}" for k, n in r.skipped.items())
            out(f"  skipped: {skipped or '-'}")
            out("Nothing written.")
            return
        b = result.batch
        out(
            f"{result.format.name} batch {b.pk}  seen {b.rows_seen}  created {result.created}  "
            f"duplicate {result.duplicate}  ignored {result.ignored}  "
            f"before start {result.before_start}  always skipped {result.always_skipped}"
        )
        skipped = ", ".join(f"{k} {n}" for k, n in result.skipped.items())
        out(f"  skipped: {skipped or '-'}")
