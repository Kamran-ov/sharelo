import sys
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from ledger.services import receipt_backup as files


class Command(BaseCommand):
    help = (
        "Receipt files and backups (070), for deploy/*.sh. "
        "backup: copy what --figures names (without it: everything) into --folder. "
        "prune: remove from --folder what no backup in --backups names, print the names. "
        "restore: copy what --figures names from --folder into RECEIPTS_DIR. "
        "list: print the file names --figures names. Exit 1 when a file is missing or damaged."
    )
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["backup", "prune", "restore", "list"])
        parser.add_argument("--figures", type=Path)
        parser.add_argument("--folder", type=Path)
        parser.add_argument("--backups", type=Path)

    def handle(self, *args, **options):
        action, folder, figures = options["action"], options["folder"], options["figures"]
        live = settings.RECEIPTS_DIR
        if action == "list":
            for row in files.named_in(figures):
                self.stdout.write(row.name)
            return
        if action == "prune":
            for name in files.prune(options["backups"], folder):
                self.stdout.write(name)
            return
        if action == "backup":
            live.mkdir(parents=True, exist_ok=True)
            if figures:
                done = files.copy_files(files.named_in(figures), live, folder)
            else:
                done = files.copy_everything(live, folder)
        else:
            done = files.copy_files(files.named_in(figures), folder, live)
        for problem in done.problems:
            self.stderr.write(problem)
        self.stdout.write(f"{done.total} receipts, {done.new} new")
        if done.problems:
            sys.exit(1)
