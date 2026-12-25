"""Is there a fresh backup, and was it proven to restore? (ticket 068)

`watch_backups` asks once a day and sends the alarm; the operator page shows the same state and
works out `overdue` itself, so it is right even when the daily job no longer runs.
"""

import datetime
import json
import re
from dataclasses import dataclass
from pathlib import Path

from django.utils import timezone

from accounts.models import PushSubscription
from ledger.models import JobRun

VERIFY = "verify_backup"
WATCH = "watch_backups"
MAX_BACKUP_AGE = datetime.timedelta(hours=36)
MAX_CHECK_AGE = datetime.timedelta(days=8)
# How long after its last run a job counts as overdue.
JOBS = {
    "run_daily": datetime.timedelta(hours=36),
    "send_notifications": datetime.timedelta(hours=36),
    WATCH: datetime.timedelta(hours=36),
    VERIFY: MAX_CHECK_AGE,
}
_DUMP = re.compile(r"sharelo-\d{4}-\d{2}-\d{2}\.dump")


@dataclass(frozen=True)
class Backup:
    name: str
    taken_at: datetime.datetime


def newest_backup(folder: Path) -> Backup | None:
    names = sorted(p.name for p in folder.glob("sharelo-*.dump") if _DUMP.fullmatch(p.name))
    if not names:
        return None
    dump = folder / names[-1]
    try:
        taken = json.loads(dump.with_suffix(".json").read_text())["taken_at"]
        at = datetime.datetime.fromisoformat(taken).astimezone(datetime.UTC)
    except (OSError, ValueError, KeyError, TypeError):
        at = datetime.datetime.fromtimestamp(dump.stat().st_mtime, datetime.UTC)
    return Backup(dump.name, at)


def problems(backup: Backup | None, now: datetime.datetime) -> list[str]:
    found = []
    if backup is None:
        found.append("There is no backup")
    elif now - backup.taken_at > MAX_BACKUP_AGE:
        hours = int((now - backup.taken_at).total_seconds() // 3600)
        found.append(f"The newest backup is {hours} hours old")
    check = JobRun.objects.filter(name=VERIFY).first()
    if check is None:
        found.append("The restore check has never run")
    elif not check.ok:
        found.append(f"The restore check failed: {check.summary}")
    elif now - check.last_run_at > MAX_CHECK_AGE:
        days = (now - check.last_run_at).days
        found.append(f"The restore check last ran {days} days ago")
    return found


def describe(backup: Backup | None) -> str:
    if backup is None:
        return "no backup found"
    at = timezone.localtime(backup.taken_at)
    return f"newest backup {backup.name}, taken {at:%Y-%m-%d %H:%M}"


def job_rows(now: datetime.datetime) -> list[dict]:
    """One row per known job, in a fixed order, for the operator page."""
    runs = {run.name: run for run in JobRun.objects.filter(name__in=JOBS)}
    rows = []
    for name, limit in JOBS.items():
        run = runs.get(name)
        if run is None:
            state = "never ran"
        elif run.ok is False:
            state = "failed"
        elif now - run.last_run_at > limit:
            state = "overdue"
        else:
            state = "OK" if run.ok else "ran"
        rows.append(
            {
                "name": name,
                "state": state,
                "bad": state in ("never ran", "failed", "overdue"),
                "last_run_at": run.last_run_at if run else None,
                "summary": run.summary if run else "",
            }
        )
    return rows


def alarm_devices() -> int:
    return PushSubscription.objects.filter(
        profile__user__is_superuser=True, profile__user__is_active=True
    ).count()
