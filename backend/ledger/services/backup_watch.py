"""Is there a fresh backup, and was it proven to restore? (ticket 068)

`watch_backups` asks once a day and sends the alarm; the operator page shows the same state and
works out `overdue` itself, so it is right even when the daily job no longer runs.
"""

import datetime
import json
import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from django.utils import timezone

from accounts.models import PushSubscription
from ledger.models import JobRun

log = logging.getLogger(__name__)

VERIFY = "verify_backup"
WATCH = "watch_backups"
MAX_BACKUP_AGE = datetime.timedelta(hours=36)
MAX_CHECK_AGE = datetime.timedelta(days=8)
# For one question to the remote; newest_copy asks two.
REMOTE_SECONDS = 60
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


class RemoteUnreadable(Exception):
    """The remote gave no usable answer. The reason is in the log, never in the push."""


def _newest(names: list[str]) -> str | None:
    return max((name for name in names if _DUMP.fullmatch(name)), default=None)


def newest_backup(folder: Path) -> Backup | None:
    name = _newest([p.name for p in folder.glob("sharelo-*.dump")])
    if name is None:
        return None
    dump = folder / name
    try:
        taken = json.loads(dump.with_suffix(".json").read_text())["taken_at"]
        at = datetime.datetime.fromisoformat(taken).astimezone(datetime.UTC)
    except (OSError, ValueError, KeyError, TypeError):
        at = datetime.datetime.fromtimestamp(dump.stat().st_mtime, datetime.UTC)
    return Backup(dump.name, at)


def _rclone(*args: str) -> str:
    # Two short attempts, or a dead remote would hold the daily alarm for many minutes.
    limits = ["--retries", "2", "--low-level-retries", "2", "--contimeout", "10s"]
    try:
        done = subprocess.run(
            ["rclone", *args, *limits, "--timeout", "20s"],
            capture_output=True,
            text=True,
            timeout=REMOTE_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.error("rclone %s: %s", args[0], type(exc).__name__)
        raise RemoteUnreadable from exc
    if done.returncode != 0:
        log.error("rclone %s: exit %s: %s", args[0], done.returncode, done.stderr.strip())
        raise RemoteUnreadable
    return done.stdout


def newest_copy(remote: str) -> Backup | None:
    """The newest dump in BACKUP_REMOTE (079). Its time is the file's own, which rclone keeps, so
    this is the age of the data and not of the upload."""
    # Names first: R2 answers a listing at once, but the time of a file costs a request per file.
    listing = _rclone("lsf", "--files-only", "--include", "sharelo-*.dump", remote)
    name = _newest(listing.splitlines())
    if name is None:
        return None
    try:
        at = json.loads(_rclone("lsjson", "--stat", f"{remote.rstrip('/')}/{name}"))["ModTime"]
        return Backup(name, datetime.datetime.fromisoformat(at).astimezone(datetime.UTC))
    except (ValueError, KeyError, TypeError) as exc:
        log.error("rclone lsjson: %s", type(exc).__name__)
        raise RemoteUnreadable from exc


def off_server(remote: str, now: datetime.datetime) -> tuple[str, list[str]]:
    """What to say about the copies off the server, and what is wrong with them."""
    if not remote:
        return "only on this server", []
    try:
        copy = newest_copy(remote)
    except RemoteUnreadable:
        return "copies off the server unknown", ["The backups off the server cannot be read"]
    if copy is None:
        return "no copy off the server", ["There is no backup off the server"]
    said = f"newest copy off the server taken {timezone.localtime(copy.taken_at):%Y-%m-%d %H:%M}"
    if now - copy.taken_at > MAX_BACKUP_AGE:
        hours = int((now - copy.taken_at).total_seconds() // 3600)
        return said, [f"The newest backup off the server is {hours} hours old"]
    return said, []


def problems(
    backup: Backup | None, now: datetime.datetime, elsewhere: list[str] | None = None
) -> list[str]:
    """`elsewhere`: the problems off_server found; they follow the ones of the backup here."""
    found = []
    if backup is None:
        found.append("There is no backup")
    elif now - backup.taken_at > MAX_BACKUP_AGE:
        hours = int((now - backup.taken_at).total_seconds() // 3600)
        found.append(f"The newest backup is {hours} hours old")
    found.extend(elsewhere or [])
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
