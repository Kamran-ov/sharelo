import datetime
import logging

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.services import clean_up, email_limits
from ai import spending
from ledger.services import notifications, receipts
from ledger.services.rates import ensure_rates, fetch_ecb_rates, used_secondary_currencies
from ledger.services.recurring import generate_due, record_job_run
from pantry.services import receipt_reading
from sharelo.healthchecks import ping

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Daily job: refresh ECB rates, then create the recurring expenses that are due."

    def add_arguments(self, parser):
        parser.add_argument("--today", help="YYYY-MM-DD; default is today's local date")

    def handle(self, *args, **options):
        url = settings.HC_DAILY_URL
        ping(url, "/start")
        try:
            summary = self._run(options)
        except Exception as exc:
            reason = str(exc) if isinstance(exc, CommandError) else f"{type(exc).__name__}: {exc}"
            ping(url, "/fail", reason)
            raise
        ping(url, "", summary)

    def _run(self, options) -> str:
        if options["today"]:
            try:
                today = datetime.date.fromisoformat(options["today"])
            except ValueError as exc:
                raise CommandError(f"invalid --today {options['today']!r}") from exc
        else:
            today = timezone.localdate()

        # A network failure must not stop the expenses: rates are retried tomorrow and
        # rate lookups tolerate gaps of up to 7 days.
        try:
            rates = fetch_ecb_rates()
            rate_note = ""
        except Exception:
            logger.exception("ECB rate fetch failed")
            self.stderr.write("rate fetch failed; continuing with recurring rules")
            rates = 0
            rate_note = ", rate fetch failed"

        failed_codes = self._refresh_secondary(today)
        if failed_codes:
            rate_note += f", secondary rate fetch failed for {', '.join(failed_codes)}"

        email_limits.prune()  # 067: nothing about sign-ins stays longer than a day

        result = generate_due(today)
        notifications.notify_rules_paused(result.paused)
        cleaned = self._clean_up_accounts()
        # After the clean-up: receipts of a group that just went are erased today.
        erased = ", ".join(t for t in (self._erase_receipts(), self._forget_readings()) if t)
        # Recorded before the failure check: the job did run, some rules just failed.
        record_job_run("run_daily", timezone.now())
        self.stdout.write(
            f"rates upserted: {rates}\n"
            f"expenses created: {len(result.created)}\n"
            f"rules paused: {len(result.paused)}\n"
            f"rules failed: {len(result.failed)}\n"
            f"{cleaned}"
        )
        if erased:
            self.stdout.write(erased)
        if result.failed:
            detail = ", ".join(f"rule {rid}: {code}" for rid, code in result.failed)
            raise CommandError(f"{len(result.failed)} rule(s) failed ({detail})")
        return (
            f"rates upserted: {rates}, expenses created: {len(result.created)}, "
            f"rules paused: {len(result.paused)}, rules failed: 0{rate_note}, {cleaned}"
            + (f", {erased}" if erased else "")
        )

    def _clean_up_accounts(self) -> str:
        """084: numbers only, never an address."""
        try:
            done = clean_up.run(timezone.now())
        except Exception:
            logger.exception("cleaning up accounts failed")
            self.stderr.write("cleaning up accounts failed")
            return "cleaning up accounts failed"
        text = f"accounts reminded: {done.reminded}, deleted: {done.deleted}"
        return text + (f", failed: {done.failed}" if done.failed else "")

    def _erase_receipts(self) -> str:
        """070: files deleted 30 days ago. A failure is noted; what is left goes tomorrow."""
        try:
            count = receipts.erase_due(timezone.now())
        except Exception:
            logger.exception("erasing receipts failed")
            self.stderr.write("erasing receipts failed")
            return "erasing receipts failed"
        if count is None:
            return "receipts not erased today: a backup is running"
        return f"receipts erased: {count}" if count else ""

    def _forget_readings(self) -> str:
        """095: what was read from receipts 30 days ago, and the record of very old calls."""
        try:
            emptied = receipt_reading.empty_old(timezone.now())
            spending.forget_old(timezone.now())
        except Exception:
            logger.exception("emptying read receipts failed")
            self.stderr.write("emptying read receipts failed")
            return "emptying read receipts failed"
        return f"read receipts emptied: {emptied}" if emptied else ""

    def _refresh_secondary(self, today: datetime.date) -> list[str]:
        """049: currencies the ECB does not publish, for the last week; a failure is noted and
        never stops the recurring expenses."""
        failed = []
        for currency in used_secondary_currencies():
            try:
                result = ensure_rates(currency, today - datetime.timedelta(days=7), today)
            except Exception:
                logger.exception("secondary rate fetch for %s failed", currency)
                result = None
            # A day the lookup still cannot answer (the 7-day carry covers a file not yet out).
            if result is None or result.still_missing:
                failed.append(currency)
        if failed:
            self.stderr.write(f"secondary rate fetch failed for {', '.join(failed)}")
        return failed
