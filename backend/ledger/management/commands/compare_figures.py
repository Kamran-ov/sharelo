import datetime
import json
import sys
from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils import timezone

from ledger.services import db_figures, receipt_backup


class Command(BaseCommand):
    help = (
        "Compare figures written by db_figures (ticket 068, deploy/verify-backup.sh). The last "
        "line is OK: … or FAILED: … and holds no amounts; exit 1 when it failed."
    )
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--taken", required=True, help="figures taken with the backup")
        parser.add_argument("--dump", help="check this file's size and SHA-256 against --taken")
        parser.add_argument("--restored", help="figures of the restored copy")
        parser.add_argument("--live", help="figures of the live database")
        parser.add_argument("--backup-receipts", help="folder with the backup's receipt files")
        parser.add_argument("--live-receipts", help="folder with the app's receipt files")
        parser.add_argument("--exact", action="store_true", help="live must equal the copy")

    def handle(self, *args, **options):
        try:
            taken = json.loads(Path(options["taken"]).read_text())
            assert taken["format"] == db_figures.FORMAT
            at = datetime.datetime.fromisoformat(taken["taken_at"])
        except (OSError, ValueError, KeyError, TypeError, AssertionError):
            self._fail("the figures file of the backup is not readable")
        if options["dump"]:
            self._check_file(Path(options["dump"]), taken, at)
        if options["restored"]:
            self._check_figures(taken, options)

    def _check_file(self, dump: Path, taken: dict, at: datetime.datetime) -> None:
        facts = db_figures.file_facts(dump)
        local = timezone.localtime(at)
        self.stdout.write(f"{dump.name} taken {local:%Y-%m-%d %H:%M}, {facts['dump_bytes']} bytes")
        had = taken.get("dump_bytes")
        if facts["dump_bytes"] != had:
            self._fail(f"the file has {facts['dump_bytes']} bytes, the backup had {had}")
        if facts["dump_sha256"] != taken.get("dump_sha256"):
            self._fail("the file's SHA-256 is not the one of the backup")

    def _check_figures(self, taken: dict, options: dict) -> None:
        restored = json.loads(Path(options["restored"]).read_text())
        wrong = db_figures.compare(taken, restored)
        if wrong:
            self._list("the restored copy is not what was backed up:", wrong)
            self._fail(f"the restored copy differs from the backup ({len(wrong)} differences)")
        groups = db_figures.unbalanced_groups(restored)
        if groups:
            ids = ", ".join(map(str, groups))
            self._fail(f"the balances do not add up to 0 in group {ids}")
        if options["live"]:
            live = json.loads(Path(options["live"]).read_text())
            changed = db_figures.compare(restored, live)
            if changed and options["exact"]:
                self._list("the live database is not what was backed up:", changed)
                self._fail(f"the live database changed after the backup ({len(changed)} changes)")
            if changed:
                self._list("changed since the backup (not an error):", changed)
        self._check_receipts(taken, options["backup_receipts"], "the backup")
        # Without --live (a move) the restored copy is the live database.
        current = json.loads(Path(options["live"]).read_text()) if options["live"] else restored
        self._check_receipts(current, options["live_receipts"], "the app's folder")
        self.stdout.write(f"OK: {db_figures.summary(restored)} are the same in the restored copy")

    def _check_receipts(self, figures: dict, folder: str | None, where: str) -> None:
        if folder is None:
            return
        rows = [receipt_backup.Named(*row) for row in figures.get("files", [])]
        wrong = receipt_backup.check(rows, Path(folder))
        if wrong:
            self._list(f"receipt files in {where}:", wrong)
            files = "file is" if len(wrong) == 1 else "files are"
            self._fail(f"{len(wrong)} receipt {files} missing or damaged in {where}")

    def _list(self, title: str, lines: list[str]) -> None:
        self.stdout.write("\n  ".join([title, *lines]))

    def _fail(self, reason: str):
        self.stdout.write(f"FAILED: {reason}")
        sys.exit(1)
