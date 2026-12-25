from django.core.management.base import BaseCommand
from django.utils import timezone

from ledger.services.recurring import record_job_run


class Command(BaseCommand):
    help = "Store a job's result, shown on /admin/health/ (deploy/verify-backup.sh)."

    def add_arguments(self, parser):
        parser.add_argument("name")
        parser.add_argument("result", choices=["ok", "failed"])
        parser.add_argument("summary")

    def handle(self, *args, **options):
        ok = options["result"] == "ok"
        record_job_run(options["name"], timezone.now(), ok=ok, summary=options["summary"])
