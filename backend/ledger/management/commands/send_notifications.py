import datetime

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from ledger.services.notifications import (
    Failures,
    send_budget_alerts,
    send_price_changes,
    send_weekly_summaries,
)
from ledger.services.recurring import record_job_run


class Command(BaseCommand):
    help = (
        "08:00 Rome (deploy/crontab): budget alerts and price changes daily; "
        "weekly summary Monday, retry Tuesday."
    )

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
        failures = Failures()
        budget_pushes = send_budget_alerts(today, failures)
        weekly_pushes = send_weekly_summaries(today, failures)
        price_pushes = send_price_changes(today, failures)
        record_job_run("send_notifications", timezone.now())
        self.stdout.write(
            f"budget pushes sent: {budget_pushes}\nweekly pushes sent: {weekly_pushes}\n"
            f"price pushes sent: {price_pushes}"
        )
        if failures.items:
            # Same shape as run_daily: everything that could run ran, then the job says it failed.
            names = ", ".join(f"{job} group {g} ({code})" for job, g, code in failures.items)
            raise CommandError(f"failed: {names}")
