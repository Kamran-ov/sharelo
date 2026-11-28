import datetime

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from ledger.services.notifications import send_budget_alerts, send_weekly_summaries
from ledger.services.recurring import record_job_run


class Command(BaseCommand):
    help = "08:00 Rome (deploy/crontab): budget alerts every day, the weekly summary on Mondays."

    def add_arguments(self, parser):
        parser.add_argument("--today", help="YYYY-MM-DD; default is today's local (Rome) date")

    def handle(self, *args, **options):
        if options["today"]:
            try:
                today = datetime.date.fromisoformat(options["today"])
            except ValueError as exc:
                raise CommandError(f"invalid --today {options['today']!r}") from exc
        else:
            today = timezone.localdate()
        budget_pushes = send_budget_alerts(today)
        weekly_pushes = send_weekly_summaries(today)
        record_job_run("send_notifications", timezone.now())
        self.stdout.write(
            f"budget pushes sent: {budget_pushes}\nweekly pushes sent: {weekly_pushes}"
        )
