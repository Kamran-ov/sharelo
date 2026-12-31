"""Ticket 068: the daily watch over backups, its alarm, and the operator page."""

import datetime
import json
import os
import re
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from django.utils import timezone

from accounts.models import NotificationSent
from accounts.services import auth
from ledger.models import Group, JobRun, Member
from ledger.services import backup_watch, db_figures
from ledger.services.recurring import record_job_run
from tests.deploy_helpers import calls, stub_bin
from tests.push_stub import device

pytestmark = pytest.mark.django_db
ROOT = Path(__file__).resolve().parents[2]
H = datetime.timedelta(hours=1)
D = datetime.timedelta(days=1)
MINUTE = datetime.timedelta(minutes=1)
PASSWORD = "correct-horse-battery-staple"


@pytest.fixture
def clock(monkeypatch):
    now = datetime.datetime(2026, 12, 27, 7, 15, tzinfo=datetime.UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    return now


@pytest.fixture
def boss():
    profile = auth.register("boss@example.com", PASSWORD, "Boss")
    profile.user.is_staff = profile.user.is_superuser = True
    profile.user.save()
    return profile


@pytest.fixture
def folder(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    monkeypatch.delenv("BACKUP_REMOTE", raising=False)
    return tmp_path


def put_backup(folder: Path, taken: datetime.datetime, figures: bool = True) -> None:
    dump = folder / f"sharelo-{taken:%Y-%m-%d}.dump"
    dump.write_text("x")
    os.utime(dump, (taken.timestamp(), taken.timestamp()))
    if figures:
        dump.with_suffix(".json").write_text(json.dumps({"taken_at": taken.isoformat()}))


def watch() -> str:
    """The command's output, whether or not it ends in an error."""
    out = StringIO()
    try:
        call_command("watch_backups", stdout=out)
    except CommandError:
        assert not out.getvalue().startswith("0 problems")
    else:
        assert out.getvalue().startswith("0 problems")
    return out.getvalue()


def all_well(folder, now):
    put_backup(folder, now - 4 * H)
    record_job_run("verify_backup", now - H, ok=True, summary="OK: 41 tables")


@pytest.mark.parametrize("figures", [True, False])
def test_watch_is_silent_when_all_is_well(clock, folder, boss, push, figures):
    """At the limits exactly: 36 hours and 8 days are still fine."""
    device(boss)
    put_backup(folder, clock - 36 * H, figures=figures)
    record_job_run("verify_backup", clock - 8 * D, ok=True, summary="OK: 41 tables")
    assert watch().startswith("0 problems")
    assert push.calls == []
    assert JobRun.objects.get(name="watch_backups").ok is True


def failed(folder, now):
    record_job_run("verify_backup", now - H, ok=False, summary="the backup does not restore")


def unfinished(folder, now):
    record_job_run("verify_backup", now - H, ok=False, summary="started, not finished")


def missing(folder, now):
    record_job_run("verify_backup", now - 8 * D - MINUTE, ok=True, summary="OK")


def never_run(folder, now):
    JobRun.objects.all().delete()


def old_backup(folder, now):
    next(folder.glob("*.dump")).unlink()
    next(folder.glob("*.json")).unlink()
    put_backup(folder, now - 36 * H - MINUTE)


def no_backup(folder, now):
    next(folder.glob("*.dump")).unlink()


@pytest.mark.parametrize(
    ("break_it", "words"),
    [
        (failed, "The restore check failed: the backup does not restore"),
        (unfinished, "The restore check failed: started, not finished"),
        (missing, "The restore check last ran 8 days ago"),
        (never_run, "The restore check has never run"),
        (old_backup, "The newest backup is 36 hours old"),
        (no_backup, "There is no backup"),
    ],
)
def test_watch_pushes_when(clock, folder, boss, push, break_it, words):
    device(boss)
    all_well(folder, clock)
    break_it(folder, clock)
    assert "1 problems" in watch()
    assert push.payloads() == [
        {"title": "Backup problem", "body": words, "url": "/admin/health/", "tag": "backup"}
    ]
    run = JobRun.objects.get(name="watch_backups")
    assert run.ok is False and words in run.summary


def test_two_problems_are_one_push(clock, folder, boss, push):
    device(boss)
    watch()
    assert push.bodies() == ["There is no backup · The restore check has never run"]


def test_alarm_goes_to_superusers_only(clock, folder, boss, push):
    device(boss, "boss")
    device(auth.register("ann@example.com", PASSWORD, "Ann"), "ann")
    retired = auth.register("old@example.com", PASSWORD, "Old")
    retired.user.is_superuser, retired.user.is_active = True, False
    retired.user.save()
    device(retired, "old")
    watch()
    assert [c["endpoint"].rsplit("/", 1)[1] for c in push.calls] == ["boss"]


def test_alarm_text_has_no_amounts_or_names(clock, folder, boss, push):
    """The comparison lists amounts for the log; what is stored and pushed is its last line."""
    device(boss)
    put_backup(folder, clock - 4 * H)
    group = Group.objects.create(name="Secret trip", currency="EUR")
    Member.objects.create(group=group, display_name="Zoe")
    taken = {**db_figures.collect(), "taken_at": clock.isoformat()}
    restored = {**taken, "expenses": [[group.id, "EUR", 3, 765432]]}
    (folder / "taken.json").write_text(json.dumps(taken))
    (folder / "restored.json").write_text(json.dumps(restored))
    out = StringIO()
    with pytest.raises(SystemExit):
        call_command(
            "compare_figures",
            taken=str(folder / "taken.json"),
            restored=str(folder / "restored.json"),
            stdout=out,
        )
    lines = out.getvalue().strip().splitlines()
    assert "765432" in out.getvalue()  # the log does have it
    call_command("record_job", "verify_backup", "failed", lines[-1].removeprefix("FAILED: "))

    watch()

    (body,) = push.bodies()
    assert body == (
        "The restore check failed: the restored copy differs from the backup (1 differences)"
    )
    for private in ("765432", "7654.32", "Secret trip", "Zoe"):
        assert private not in body + JobRun.objects.get(name="watch_backups").summary


def test_alarm_once_a_day(clock, folder, boss, push, monkeypatch):
    device(boss)
    watch()
    watch()
    assert len(push.calls) == 1
    monkeypatch.setattr(timezone, "now", lambda: clock + D)
    watch()
    assert len(push.calls) == 2


def test_an_alarm_no_device_took_is_tried_again(clock, folder, boss, push):
    device(boss)
    push.status = 500
    watch()
    assert not NotificationSent.objects.exists()
    push.status = 201
    watch()
    assert len(push.calls) == 2 and NotificationSent.objects.count() == 1


def test_an_unreadable_figures_file_falls_back_to_the_file_time(folder, clock):
    put_backup(folder, clock - 5 * H)
    next(folder.glob("*.json")).write_text("{")
    assert backup_watch.newest_backup(folder).taken_at == clock - 5 * H


# ---- the copy off the server (079); the real rclone, a folder as the remote ----


@pytest.fixture
def remote(tmp_path_factory, folder, monkeypatch) -> Path:
    path = tmp_path_factory.mktemp("offsite")
    monkeypatch.setenv("BACKUP_REMOTE", str(path))
    monkeypatch.setenv("RCLONE_CONFIG", str(path.parent / "rclone.conf"))
    return path


def none_there(remote, now, monkeypatch):
    pass


def old_there(remote, now, monkeypatch):
    put_backup(remote, now - 36 * H - MINUTE)


def no_such_remote(remote, now, monkeypatch):
    monkeypatch.setenv("BACKUP_REMOTE", "nowhere:bucket")


def nobody_answers(remote, now, monkeypatch):
    Path(os.environ["RCLONE_CONFIG"]).write_text(
        "[r2]\ntype = s3\nprovider = Cloudflare\naccess_key_id = a\nsecret_access_key = b\n"
        "endpoint = http://127.0.0.1:9\nno_check_bucket = true\n"
    )
    monkeypatch.setenv("BACKUP_REMOTE", "r2:bucket")


def too_slow(remote, now, monkeypatch):
    monkeypatch.setattr(backup_watch, "REMOTE_SECONDS", 0.001, raising=False)


def no_rclone(remote, now, monkeypatch):
    monkeypatch.setenv("PATH", str(remote))


@pytest.mark.parametrize(
    ("break_it", "words"),
    [
        (none_there, "There is no backup off the server"),
        (old_there, "The newest backup off the server is 36 hours old"),
        (no_such_remote, "The backups off the server cannot be read"),
        (nobody_answers, "The backups off the server cannot be read"),
        (too_slow, "The backups off the server cannot be read"),
        (no_rclone, "The backups off the server cannot be read"),
    ],
)
def test_watch_pushes_when_the_copy_off_the_server_is_missing_or_old(
    clock, folder, remote, boss, push, monkeypatch, break_it, words
):
    """KEY 1. The backup here is fresh every time."""
    device(boss)
    all_well(folder, clock)
    break_it(remote, clock, monkeypatch)
    watch()
    assert push.payloads() == [
        {"title": "Backup problem", "body": words, "url": "/admin/health/", "tag": "backup"}
    ]
    run = JobRun.objects.get(name="watch_backups")
    assert run.ok is False and words in run.summary


@pytest.mark.parametrize(
    ("zone", "here", "there"),
    [
        ("Europe/Rome", "2026-12-27 04:15", "2026-12-25 20:15"),
        ("UTC", "2026-12-27 03:15", "2026-12-25 19:15"),
    ],
)
def test_watch_is_silent_when_the_copy_is_fresh(
    clock, folder, remote, boss, push, settings, zone, here, there
):
    """36 hours exactly are still fine, here and there. Both times are in the app's TIME_ZONE,
    Europe/Rome on the server, whatever the zone of the process is."""
    settings.TIME_ZONE = zone
    device(boss)
    all_well(folder, clock)
    put_backup(remote, clock - 36 * H)
    assert watch().startswith("0 problems")
    assert push.calls == []
    summary = JobRun.objects.get(name="watch_backups").summary
    assert summary == (
        f"newest backup sharelo-2026-12-27.dump, taken {here}; "
        f"newest copy off the server taken {there}"
    )
    assert summary in page(boss).content.decode()


def test_without_a_remote_there_is_no_alarm_and_the_page_says_so(
    clock, folder, boss, push, monkeypatch, tmp_path_factory
):
    device(boss)
    all_well(folder, clock)
    away = tmp_path_factory.mktemp("stubs")
    monkeypatch.setenv("PATH", f"{stub_bin(away, 'rclone')}:{os.environ['PATH']}")
    monkeypatch.setenv("STUB_LOG", str(away / "calls.log"))
    monkeypatch.setenv("BACKUP_REMOTE", "")
    assert watch().startswith("0 problems")
    assert push.calls == [] and calls(away / "calls.log") == []
    assert "only on this server" in page(boss).content.decode()


def test_an_old_backup_here_and_there_is_one_push(clock, folder, remote, boss, push):
    device(boss)
    all_well(folder, clock)
    old_backup(folder, clock)
    put_backup(remote, clock - 60 * H)
    watch()
    assert push.bodies() == [
        "The newest backup is 36 hours old · The newest backup off the server is 60 hours old"
    ]


def test_the_newest_copy_is_chosen_by_name_and_other_files_are_ignored(clock, folder, remote):
    others = ["sharelo-move-20991231T000000Z.tar", "predeploy.dump", "notes.txt"]
    for name in [*others, "sharelo-9999.dump", "sharelo-2099-01-01.json"]:
        (remote / name).write_text("x")
    assert backup_watch.newest_copy(str(remote)) is None
    put_backup(remote, clock - 28 * H)
    put_backup(remote, clock - 4 * H)
    # A later upload of an older day is not the newest backup.
    older = remote / "sharelo-2026-12-20.dump"
    older.write_text("x")
    os.utime(older, (clock.timestamp(), clock.timestamp()))
    newest = backup_watch.newest_copy(str(remote))
    assert newest == backup_watch.Backup("sharelo-2026-12-27.dump", clock - 4 * H)


# ---- nothing older than the privacy page says (084) ----


def dated(folder: Path, day: datetime.date, name: str = "sharelo-{}.dump") -> str:
    made = name.format(day.isoformat())
    (folder / made).write_text("x")
    return made


def predeploy(folder: Path, at: datetime.datetime) -> str:
    (folder / "predeploy.dump").write_text("x")
    os.utime(folder / "predeploy.dump", (at.timestamp(), at.timestamp()))
    return "predeploy.dump"


def moved(folder: Path, day: datetime.date) -> str:
    return dated(folder, day, f"sharelo-move-{day:%Y%m%d}T010203Z.tar")


@pytest.mark.parametrize("over", [0, 1], ids=["last allowed day", "one day over"])
@pytest.mark.parametrize("what", ["dump here", "predeploy", "move package", "dump there"])
def test_nothing_older_than_the_page_says(clock, folder, remote, boss, push, over, what):
    """14 days here and 90 there, plus the slack: 15 and 92 days are the last allowed ones."""
    device(boss)
    all_well(folder, clock)
    put_backup(remote, clock - 4 * H)
    here, there = clock - (15 + over) * D, clock - (92 + over) * D
    make = {
        "dump here": lambda: dated(folder, here.date()),
        "predeploy": lambda: predeploy(folder, here),
        "move package": lambda: moved(folder, here.date()),
        "dump there": lambda: dated(remote, there.date()),
    }
    name = make[what]()
    watch()
    where, days = ("off the server", 90) if what == "dump there" else ("on this server", 14)
    words = f"{name} is still {where}, but the privacy page says {days} days"
    assert push.bodies() == ([words] if over else [])


@pytest.mark.parametrize(("stamp", "problem"), [("202612121200", False), ("202612111200", True)])
def test_a_database_set_aside_by_a_rollback_is_reported(
    clock, monkeypatch, tmp_path, stamp, problem
):
    name = f"sharelo_failed_ab12cd3_{stamp}"
    monkeypatch.setattr(backup_watch, "_set_aside_databases", lambda: [name, "my_failed_test"])
    found = backup_watch.kept_too_long(tmp_path, "", clock)
    words = f"{name} is still as a database, but the privacy page says 14 days"
    assert found == ([words] if problem else [])


@pytest.mark.serial
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_the_databases_are_really_asked():
    from django.db import connection

    name = "sharelo_failed_0000000_202001010000"
    with connection.cursor() as cursor:
        cursor.execute(f"DROP DATABASE IF EXISTS {name}")
        cursor.execute(f"CREATE DATABASE {name}")
        try:
            assert name in backup_watch._set_aside_databases()
        finally:
            cursor.execute(f"DROP DATABASE {name}")


# ---- the page ----


def page(profile=None):
    client = Client()
    if profile is not None:
        client.force_login(profile.user)
    return client.get("/admin/health/")


def test_page_is_for_superusers_only(boss):
    signed_out = page()
    assert signed_out.status_code == 302 and signed_out["Location"].startswith("/admin/login/")
    ann = auth.register("ann@example.com", PASSWORD, "Ann")
    assert page(ann).status_code == 403
    ann.user.is_staff = True
    ann.user.save()
    assert page(ann).status_code == 403
    response = page(boss)
    assert response.status_code == 200 and "no-store" in response["Cache-Control"]


def states(response) -> dict[str, str]:
    rows = re.findall(r"<td>(\w+)</td>\s*<td[^>]*>(.*?)</td>", response.content.decode(), re.S)
    return {name: state.replace("⚠", "").strip() for name, state in rows}


def test_page_shows_overdue_without_cron(boss):
    """Nothing but the page itself notices that no job runs any more."""
    now = timezone.now()
    record_job_run("run_daily", now - H)
    record_job_run("watch_backups", now - 37 * H, ok=True)
    record_job_run("verify_backup", now - 2 * D, ok=True, summary="OK: 41 tables")
    response = page(boss)
    assert states(response) == {
        "run_daily": "ran",
        "send_notifications": "never ran",
        "watch_backups": "overdue",
        "verify_backup": "OK",
    }
    assert "OK: 41 tables" in response.content.decode()


def test_page_says_when_no_device_gets_the_alarm(boss):
    assert "reaches nobody" in page(boss).content.decode()
    device(boss)
    text = page(boss).content.decode()
    assert "reaches nobody" not in text and "go to 1 device." in text


def test_crontab_runs_check_and_watch():
    lines = (ROOT / "deploy" / "crontab").read_text().splitlines()
    assert "30 7 * * 0 /app/deploy/verify-backup.sh" in lines
    assert "15 8 * * * python manage.py watch_backups" in lines
