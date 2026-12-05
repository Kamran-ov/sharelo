import json

from django.core.management.base import BaseCommand, CommandError

from importers.splitwise import importer
from importers.splitwise.check import CheckLine, CheckReport, check_group
from importers.splitwise.client import SplitwiseClient
from importers.splitwise.mapper import format_cents
from ledger.errors import LedgerError
from ledger.models import Group, Member

STATUS_TEXT = {"ok": "OK", "diff": "DIFF", "not_compared": "INFO not compared"}


def _value(line: CheckLine, cents: int) -> str:
    if line.unit == "count":
        return str(cents)
    if line.section == "balance":
        return ("+" if cents > 0 else "") + format_cents(cents)
    return format_cents(cents)


def _status(line: CheckLine) -> str:
    if line.status == "ok_adjusted":
        return f"OK ({line.note})"
    return STATUS_TEXT[line.status]


def _ids(ids: list[int]) -> str:
    return ", ".join(str(i) for i in ids) or "-"


class Command(BaseCommand):
    help = (
        "Compare an imported Splitwise group with ours: counts, balances, totals per year and "
        "per category. Read-only; exits non-zero on any DIFF."
    )

    def add_arguments(self, parser):
        parser.add_argument("--group", type=int, required=True, help="Splitwise group id")
        parser.add_argument("--into", type=int, required=True, help="our group id")
        parser.add_argument(
            "--map", action="append", default=[], help="<splitwise_user_id>=<member_id>"
        )
        parser.add_argument("--json", action="store_true", help="one JSON object on stdout")

    def handle(self, *args, **options):
        try:
            user_map = importer.parse_user_map(options["map"])
        except LedgerError as exc:
            # Today's --map wording, without the code prefix (same as import_splitwise).
            raise CommandError(exc.message) from exc
        group = Group.objects.filter(pk=options["into"]).first()
        if group is None:
            raise CommandError(f"--into {options['into']}: no such group")
        try:
            report = check_group(
                SplitwiseClient.from_env(),
                splitwise_group_id=options["group"],
                group=group,
                user_map=user_map,
            )
        except LedgerError as exc:
            raise CommandError(str(exc)) from exc

        if report.refusal is not None:
            self._print_refusal(report, group)
        if options["json"]:
            self.stdout.write(json.dumps(self._as_json(report), ensure_ascii=False))
        else:
            self._print_table(report, group)
        if report.diffs:
            raise CommandError(f"{report.diffs} DIFF")

    def _print_refusal(self, report: CheckReport, group: Group) -> None:
        out = self.stdout.write
        refusal = report.refusal
        if refusal.unmapped_users:
            out("Unmapped Splitwise users:")
            for user_id, name in refusal.unmapped_users:
                out(f"  {user_id}  {name}")
            out(f"Members of our group {group.pk} ({group.name}):")
            for member_id, name in Member.objects.filter(group=group).values_list(
                "id", "display_name"
            ):
                out(f"  {member_id}  {name}")
            raise CommandError("unmapped Splitwise users; add --map for each. Nothing checked.")
        out(f"Rows that cannot be mapped ({len(refusal.errors)}):")
        for sw_id, code, detail in refusal.errors:
            out(f"  {sw_id}  {code}  {detail}")
        raise CommandError("mapping errors; nothing checked.")

    def _print_table(self, report: CheckReport, group: Group) -> None:
        out = self.stdout.write
        out(
            f"Splitwise group {report.sw_group_id} ({report.sw_group_name}) -> "
            f"our group {group.pk} ({group.name})"
        )
        rows = [
            (
                line.section,
                line.key,
                "splitwise " + _value(line, line.splitwise),
                "ours " + _value(line, line.ours),
                _status(line),
            )
            for line in report.lines
        ]
        widths = [max((len(r[i]) for r in rows), default=0) for i in range(4)]
        for row in rows:
            out("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row[:4])) + "  " + row[4])
        out(f"only in Splitwise: {_ids(report.only_in_splitwise)}")
        out(f"only ours: {_ids(report.only_ours)}")
        skipped = report.skipped
        out(
            f"not imported by design: deleted {skipped.get('deleted', 0)}, "
            f"zero cost {skipped.get('zero_cost', 0)}"
        )
        out(f"Check: {report.diffs} DIFF")

    def _as_json(self, report: CheckReport) -> dict:
        return {
            "splitwise_group": report.sw_group_id,
            "group": report.group_id,
            "lines": [
                {
                    "section": line.section,
                    "key": line.key,
                    "splitwise": line.splitwise,
                    "ours": line.ours,
                    "unit": line.unit,
                    "status": line.status,
                    "note": line.note,
                }
                for line in report.lines
            ],
            "only_in_splitwise": report.only_in_splitwise,
            "only_ours": report.only_ours,
            "skipped": {
                "deleted": report.skipped.get("deleted", 0),
                "zero_cost": report.skipped.get("zero_cost", 0),
            },
            "diffs": report.diffs,
        }
