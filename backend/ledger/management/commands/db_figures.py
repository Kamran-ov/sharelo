import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from ledger.services import db_figures

NO_FIGURES = 3


class Command(BaseCommand):
    help = (
        "Write the figures of DATABASE_URL to --out (ticket 068). With --dump, also run pg_dump "
        "in the same snapshot. Exit 3: the dump is written, its figures are not."
    )

    def add_arguments(self, parser):
        parser.add_argument("--out", required=True)
        parser.add_argument("--dump")

    def handle(self, *args, **options):
        out = Path(options["out"])
        facts = {"taken_at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")}
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                if options["dump"]:
                    cursor.execute("SELECT pg_export_snapshot()")
                    self._dump(Path(options["dump"]), cursor.fetchone()[0])
            try:
                facts |= db_figures.collect()
                if options["dump"]:
                    facts |= db_figures.file_facts(Path(options["dump"]))
                out.write_text(json.dumps(facts))
            except Exception as exc:
                if not options["dump"]:
                    raise
                # A problem with the figures must never cost the backup.
                self.stderr.write(f"no figures: {type(exc).__name__}: {exc}")
                sys.exit(NO_FIGURES)

    def _dump(self, path: Path, snapshot: str) -> None:
        # The snapshot lives as long as this transaction, so pg_dump runs inside it.
        command = ["pg_dump", "--format=custom", "--no-owner", f"--snapshot={snapshot}"]
        command.append("--exclude-schema=demo_*")  # 085: as in deploy/backup.sh
        done = subprocess.run([*command, "--file", str(path), os.environ["DATABASE_URL"]])
        if done.returncode != 0:
            raise CommandError(f"pg_dump failed (exit {done.returncode})")
