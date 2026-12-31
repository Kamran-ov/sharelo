"""070: receipt files in the backup, the restore check and a restore. The scripts run as real
processes with real pg_dump, pg_restore and Postgres, as in test_verify_backup.py."""

import datetime
import fcntl
import io
import json
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg
import pytest
from django.conf import settings
from django.db import connection

from ledger.models import Expense, Receipt
from ledger.services import receipt_backup, receipts
from tests.deploy_helpers import (
    BACKEND,
    backup,
    calls,
    clean_env,
    seed_group,
    source_url,
    stub_bin,
    today,
    with_stubs,
)
from tests.receipts_kit import PDF, photo
from tests.test_verify_backup import last_line, stored, verify

pytestmark = pytest.mark.django_db(transaction=True, serialized_rollback=True)


@pytest.fixture(autouse=True)
def _no_leftover_database():
    yield
    with psycopg.connect(source_url(), autocommit=True) as conn:
        name = connection.settings_dict["NAME"]
        conn.execute(f'DROP DATABASE IF EXISTS "{name}_verify" WITH (FORCE)')


def add(expense: Expense, raw: bytes) -> Receipt:
    return receipts.add_receipt(expense.group, expense.id, io.BytesIO(raw), len(raw), uuid.uuid4())[
        0
    ]


@pytest.fixture
def rows(tmp_path) -> list[Receipt]:
    """Three receipts; the last one deleted but not erased yet, so still a backup's business."""
    (tmp_path / "log").mkdir()
    seed_group()
    one, two = Expense.objects.order_by("id")[:2]
    made = [add(one, photo()), add(one, PDF), add(two, photo(120, 90))]
    receipts.remove_receipt(made[2])
    return made


@pytest.fixture
def pool(tmp_path) -> Path:
    return tmp_path / "backups" / "receipts"


def names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.name != ".lock")


def backed_up(tmp_path, **extra):
    made = backup(tmp_path, **extra)
    assert made.returncode == 0, made.stdout + made.stderr
    return made


def manage(*args: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "manage.py", *args],
        cwd=BACKEND,
        env=clean_env(DATABASE_URL=source_url(), **env),
        capture_output=True,
        text=True,
        timeout=60,
    )


# ---- the check ----


def test_a_backup_with_all_its_files_is_ok(tmp_path, rows, pool):
    made = backed_up(tmp_path)
    assert made.stdout.strip().endswith("3 receipts, 3 new")
    assert names(pool) == sorted(r.file_name for r in rows)
    result = verify(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "tables, 3 receipts, 5 expenses in 1 groups, 3 balances are the same" in last_line(
        result
    )


def damage(path: Path, how: str) -> str:
    size = path.stat().st_size
    if how == "missing":
        path.unlink()
        return "missing"
    if how == "cut":
        path.write_bytes(path.read_bytes()[:-1])
        return f"{size - 1} bytes instead of {size}"
    data = bytearray(path.read_bytes())
    data[-1] ^= 1
    path.write_bytes(bytes(data))
    return "the content changed"


@pytest.mark.parametrize("how", ["missing", "cut", "changed"])
@pytest.mark.parametrize("where", ["the backup", "the app's folder"])
def test_the_check_reports_a_missing_receipt_file(tmp_path, rows, pool, where, how):
    backed_up(tmp_path)
    folder = pool if where == "the backup" else settings.RECEIPTS_DIR
    said = damage(folder / rows[1].file_name, how)
    result = verify(tmp_path)
    assert result.returncode == 1
    assert f"receipt files in {where}:\n  receipt {rows[1].pk}: {said}\n" in result.stdout
    assert last_line(result) == f"FAILED: 1 receipt file is missing or damaged in {where}"
    assert stored().ok is False


def test_a_receipt_added_after_the_backup_is_not_an_error(tmp_path, rows):
    backed_up(tmp_path)
    late = add(Expense.objects.order_by("id")[2], photo())
    result = verify(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"receipt {late.pk}: new" in result.stdout
    exact = verify(tmp_path, "--exact")
    assert exact.returncode == 1 and "the live database changed" in last_line(exact)


def test_a_backup_from_before_receipts_counts_as_none(tmp_path, rows):
    Receipt.all_objects.all().delete()
    backed_up(tmp_path)
    file = tmp_path / "backups" / f"sharelo-{today()}.json"
    old = json.loads(file.read_text())
    del old["files"]
    file.write_text(json.dumps(old))
    result = verify(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert " 0 receipts, " in last_line(result)


# ---- the backup ----


def test_a_second_backup_copies_only_what_is_new(tmp_path, rows, pool):
    backed_up(tmp_path)
    before = {p.name: p.stat().st_ino for p in pool.iterdir()}
    add(Expense.objects.first(), photo())
    made = backed_up(tmp_path)
    assert made.stdout.strip().endswith("4 receipts, 1 new")
    assert before.items() <= {p.name: p.stat().st_ino for p in pool.iterdir()}.items()


def older_backup(tmp_path, days: int, named: list[Receipt] | None) -> Path:
    """A backup of an earlier day as the folder shows it; None = one without figures."""
    day = datetime.datetime.now(datetime.UTC).date() - datetime.timedelta(days=days)
    dump = tmp_path / "backups" / f"sharelo-{day}.dump"
    dump.write_bytes(b"x")
    if named is not None:
        files = [[r.pk, r.file_name, r.bytes, r.sha256] for r in named]
        dump.with_suffix(".json").write_text(json.dumps({"files": files}))
    return dump


def erase(row: Receipt) -> None:
    receipts.path_of(row).unlink()
    row.delete()


def test_a_copy_goes_only_when_no_kept_backup_names_it(tmp_path, rows, pool):
    backed_up(tmp_path)
    older_backup(tmp_path, 3, rows)
    erase(rows[0])
    backed_up(tmp_path)
    assert rows[0].file_name in names(pool)  # the older backup still needs it
    for days in range(1, 14):
        older_backup(tmp_path, days, rows[1:])
    backed_up(tmp_path)
    assert names(pool) == sorted(r.file_name for r in rows[1:])


def test_nothing_is_pruned_while_a_backup_has_no_figures(tmp_path, rows, pool):
    backed_up(tmp_path)
    blind = older_backup(tmp_path, 2, None)
    erase(rows[0])
    backed_up(tmp_path)
    assert len(names(pool)) == 3
    blind.unlink()
    backed_up(tmp_path)
    assert len(names(pool)) == 2


def test_a_foreign_file_in_the_folder_is_never_pruned(tmp_path, rows, pool):
    backed_up(tmp_path)
    (pool / "notes.txt").write_text("mine")
    backed_up(tmp_path)
    assert "notes.txt" in names(pool)


def test_a_missing_file_fails_the_nightly_run_but_keeps_the_dump(tmp_path, rows, pool):
    receipts.path_of(rows[0]).unlink()
    made = backup(tmp_path)
    assert made.returncode == 1
    assert f"receipt {rows[0].pk}: missing" in made.stderr
    assert "the database backup is fine" in made.stderr
    assert (tmp_path / "backups" / f"sharelo-{today()}.dump").stat().st_size > 10_000
    assert len(names(pool)) == 2  # the others were copied


def test_a_missing_file_does_not_stop_a_deploy(tmp_path, rows):
    receipts.path_of(rows[0]).unlink()
    made = backup(tmp_path, BACKUP_PREDEPLOY="abc")
    assert made.returncode == 0
    assert "receipt files are missing" in made.stderr
    assert (tmp_path / "backups" / "predeploy.sha").read_text() == "abc\n"


def test_without_figures_every_file_is_copied(tmp_path, rows, pool):
    # As test_verify_backup breaks the figures: the app's own dump fails, pg_dump alone works.
    folder = tmp_path / "wrap"
    folder.mkdir()
    fake = folder / "python"
    fake.write_text(
        f'#!/bin/sh\ncase "$*" in *db_figures*) exit 1 ;; esac\nexec "{sys.executable}" "$@"\n'
    )
    fake.chmod(0o755)
    path = clean_env()["PATH"]
    made = backed_up(tmp_path, PATH=f"{folder}:{path}")
    assert made.stdout.strip().endswith("3 receipts, 3 new, no figures")
    assert len(names(pool)) == 3


def test_copies_go_to_the_remote_and_erased_ones_are_removed_by_name(tmp_path, rows, pool):
    log = tmp_path / "calls"
    env = with_stubs(stub_bin(tmp_path, "rclone"), clean_env(), log)
    env = {k: env[k] for k in ("PATH", "STUB_LOG")} | {"BACKUP_REMOTE": "r2:b"}
    backed_up(tmp_path, **env)
    assert f"rclone copy --checksum {pool} r2:b/receipts" in calls(log)
    assert not any("rclone delete" in c for c in calls(log))
    erase(rows[0])
    backed_up(tmp_path, **env)
    to_erase = tmp_path / "backups" / ".receipts-to-erase"
    assert calls(log)[-1] == f"rclone delete --files-from {to_erase} r2:b/receipts"
    assert not any("sync" in c for c in calls(log))
    assert not to_erase.exists()


def test_a_failed_erase_at_the_remote_is_done_the_next_night(tmp_path, rows, pool):
    """084: the names were known on one night only, so a copy could stay there for ever. The real
    rclone and a folder; the first `delete` fails."""
    remote = tmp_path / "offsite"
    remote.mkdir()
    bad = tmp_path / "bad"
    bad.mkdir()
    real = shutil.which("rclone")
    fake = bad / "rclone"
    fake.write_text(f'#!/bin/sh\n[ "$1" != delete ] || exit 1\nexec {real} "$@"\n')
    fake.chmod(0o755)
    env = {"BACKUP_REMOTE": str(remote)}
    backed_up(tmp_path, **env)
    there = remote / "receipts" / rows[0].file_name
    assert there.is_file()
    erase(rows[0])

    night = backed_up(tmp_path, **env, PATH=f"{bad}:{clean_env()['PATH']}")
    assert "tried again next time" in night.stderr
    assert there.is_file() and rows[0].file_name not in names(pool)

    backed_up(tmp_path, **env)
    assert not there.exists()
    assert (remote / "receipts" / rows[1].file_name).is_file()
    assert not (tmp_path / "backups" / ".receipts-to-erase").exists()


def test_the_backup_holds_the_lock_the_daily_job_needs(tmp_path, rows):
    """Seen from inside: while pg_dump runs, erasing says that a backup is running."""
    folder = tmp_path / "wrap"
    folder.mkdir()
    seen = tmp_path / "seen"
    lock = settings.RECEIPTS_DIR / ".lock"
    fake = folder / "pg_dump"
    real = subprocess.run(["which", "pg_dump"], capture_output=True, text=True).stdout.strip()
    fake.write_text(
        f'#!/bin/sh\nif flock -n "{lock}" true; then echo free; else echo held; fi >"{seen}"\n'
        f'exec "{real}" "$@"\n'
    )
    fake.chmod(0o755)
    backed_up(tmp_path, PATH=f"{folder}:{clean_env()['PATH']}")
    assert seen.read_text() == "held\n"
    with lock.open("w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)  # and given back


def test_a_missing_folder_setting_never_costs_the_dump(tmp_path, rows):
    made = backup(tmp_path, RECEIPTS_DIR="")
    assert made.returncode == 1 and "RECEIPTS_DIR is missing or empty" in made.stderr
    assert (tmp_path / "backups" / f"sharelo-{today()}.dump").exists()


# ---- restore ----


def restore(tmp_path, live: Path) -> subprocess.CompletedProcess:
    figures = tmp_path / "backups" / f"sharelo-{today()}.json"
    folder = tmp_path / "backups" / "receipts"
    return manage(
        "receipt_files", "restore", f"--figures={figures}", f"--folder={folder}",
        RECEIPTS_DIR=str(live),
    )  # fmt: skip


def test_restore_brings_missing_files_and_replaces_none(tmp_path, rows):
    backed_up(tmp_path)
    live = tmp_path / "new-server"
    result = restore(tmp_path, live)
    assert (result.returncode, result.stdout) == (0, "3 receipts, 3 new\n"), result.stderr
    for row in rows:
        assert (live / row.file_name).read_bytes() == receipts.path_of(row).read_bytes()
    (live / rows[0].file_name).unlink()
    (live / rows[1].file_name).write_bytes(b"something else")
    result = restore(tmp_path, live)
    assert result.returncode == 1 and "3 receipts, 1 new" in result.stdout
    assert f"receipt {rows[1].pk}: 14 bytes instead of" in result.stderr
    assert (live / rows[1].file_name).read_bytes() == b"something else"


def test_restore_never_brings_a_damaged_copy(tmp_path, rows, pool):
    backed_up(tmp_path)
    damage(pool / rows[0].file_name, "changed")
    live = tmp_path / "new-server"
    result = restore(tmp_path, live)
    assert result.returncode == 1 and "the content changed" in result.stderr
    assert len(names(live)) == 2


@pytest.mark.parametrize("name", ["../../etc/passwd", "/etc/passwd", ".lock", "a.jpg"])
def test_a_name_that_is_not_ours_is_refused(tmp_path, name):
    figures = tmp_path / "f.json"
    figures.write_text(json.dumps({"files": [[1, name, 1, "x"]]}))
    with pytest.raises(ValueError, match="not a file name"):
        receipt_backup.named_in(figures)


def test_list_prints_exactly_the_named_files(tmp_path, rows):
    backed_up(tmp_path)
    (tmp_path / "backups" / "receipts" / f"{uuid.uuid4()}.jpg").write_bytes(b"older")
    figures = tmp_path / "backups" / f"sharelo-{today()}.json"
    result = manage("receipt_files", "list", f"--figures={figures}")
    assert result.stdout.split() == [r.file_name for r in rows], result.stderr
    assert all(re.fullmatch(r"[0-9a-f-]{36}\.(jpg|pdf)", n) for n in result.stdout.split())
