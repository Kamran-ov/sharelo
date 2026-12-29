import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from ledger.services import backup_watch, notifications
from ledger.services.recurring import record_job_run


class Command(BaseCommand):
    help = "08:15 Rome (deploy/crontab): alarm when backups are old or not proven to restore."

    def handle(self, *args, **options):
        # Same default as deploy/backup.sh.
        folder = Path(os.environ.get("BACKUP_DIR") or "/var/backups/sharelo")
        now = timezone.now()
        backup = backup_watch.newest_backup(folder)
        remote = os.environ.get("BACKUP_REMOTE", "")
        copies, wrong = backup_watch.off_server(remote, now)
        old = backup_watch.kept_too_long(folder, remote, now)
        problems = backup_watch.problems(backup, now, wrong) + old
        summary = "; ".join([backup_watch.describe(backup), copies, *problems])
        record_job_run(backup_watch.WATCH, now, ok=not problems, summary=summary)
        sent = notifications.send_backup_alarm(problems, timezone.localdate())
        self.stdout.write(f"{len(problems)} problems; {summary}; pushes sent: {sent}")
        if problems:
            raise CommandError("; ".join(problems))
