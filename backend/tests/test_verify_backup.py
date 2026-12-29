"""Ticket 068: deploy/verify-backup.sh as a real process, with real pg_dump, pg_restore and
Postgres. Tampering happens in a wrapper around pg_restore or psql, never in the script."""

import datetime
import fcntl
import json
import os
import shutil
import subprocess
from pathlib import Path

import psycopg
import pytest
from django.db import connection

from ledger.models import Expense, ExpensePayer, ExpenseSplit, Group, JobRun, Member
from ledger.services import db_figures
from ledger.services.balances import net_balances, record_settlement
from ledger.services.expenses import create_expense, delete_expense, update_expense
from tests.deploy_helpers import (
    backup,
    clean_env,
    db_url,
    dumps,
    run_script,
    seed_group,
    source_url,
    today,
    todays_pair,
)

pytestmark = pytest.mark.django_db(transaction=True, serialized_rollback=True)
GIB = 1024**3


def live_name() -> str:
    return connection.settings_dict["NAME"]


def databases() -> set[str]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT datname FROM pg_database")
        return {name for (name,) in cursor.fetchall() if live_name() in name}


@pytest.fixture(autouse=True)
def _no_leftover_database():
    """A failing test must not leave its temporary database to the next one."""
    yield
    with psycopg.connect(source_url(), autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{live_name()}_verify" WITH (FORCE)')


def wrapper(tmp_path: Path, name: str, script: str) -> dict[str, str]:
    """Puts `script` in front of the real program on PATH; $REAL is the real one."""
    folder = tmp_path / f"wrap-{name}"
    folder.mkdir()
    path = folder / name
    path.write_text(f"#!/bin/bash\nREAL={shutil.which(name)}\n{script}")
    path.chmod(0o755)
    return {"PATH": f"{folder}:{os.environ['PATH']}"}


def psql_says(tmp_path: Path, free: str, size: int) -> dict[str, str]:
    """Answers the two size questions; every other query goes to the real psql."""
    return wrapper(
        tmp_path,
        "psql",
        f"""case "$*" in
  *free_space*) printf '%s\\n' '{free}' ;;
  *pg_database_size*) echo {size} ;;
  *) exec "$REAL" "$@" ;;
esac
""",
    )


def verify(tmp_path: Path, *args: str, **extra: str) -> subprocess.CompletedProcess:
    env = {
        "DATABASE_URL": source_url(),
        "BACKUP_DIR": str(tmp_path / "backups"),
        "VERIFY_LOG": str(tmp_path / "log" / "verify.log"),
        **extra,
    }
    return run_script("verify-backup.sh", *args, env=clean_env(**env))


def last_line(result: subprocess.CompletedProcess) -> str:
    return result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""


def stored() -> JobRun:
    return JobRun.objects.get(name="verify_backup")


@pytest.fixture
def backed_up(tmp_path) -> Group:
    (tmp_path / "log").mkdir()
    group = seed_group()
    made = backup(tmp_path)
    assert made.returncode == 0 and "no figures" not in made.stdout, made.stderr
    return group


def the_dump(tmp_path: Path) -> Path:
    return tmp_path / "backups" / f"sharelo-{today()}.dump"


# ---- KEY and its pair ----


def test_an_expense_missing_from_the_restored_copy_is_reported(tmp_path, backed_up):
    """KEY. Compared with the live database only, this loss would read as 'changed since'."""
    lost = Expense.objects.get(description="e0")
    damaged = wrapper(
        tmp_path,
        "pg_restore",
        f""""$REAL" "$@" || exit
case "$*" in *--dbname*) psql "$DATABASE_URL" -q --set=ON_ERROR_STOP=1 \\
  -c "DELETE FROM ledger_expensepayer WHERE expense_id = {lost.id}" \\
  -c "DELETE FROM ledger_expensesplit WHERE expense_id = {lost.id}" \\
  -c "DELETE FROM ledger_expense WHERE id = {lost.id}" ;;
esac
""",
    )
    before = databases()

    result = verify(tmp_path, **damaged)

    assert result.returncode == 1, result.stdout + result.stderr
    out = result.stdout
    assert "the restored copy is not what was backed up:" in out
    assert "ledger_expense: 5 -> 4 rows FEWER" in out
    assert f"group {backed_up.id} EUR: 5 expenses 6558 -> 4 expenses 3558 cents" in out
    for member in backed_up.members.values_list("id", flat=True):
        assert f"group {backed_up.id} member {member}: balance" in out
    assert last_line(result).startswith("FAILED: the restored copy differs from the backup")
    assert "OK:" not in out
    assert databases() == before
    assert stored().ok is False


def test_an_untouched_backup_is_ok_and_the_temporary_database_is_gone(tmp_path, backed_up):
    before = databases()

    result = verify(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "5 expenses in 1 groups, 3 balances are the same" in last_line(result)
    assert last_line(result).startswith("OK: ")
    assert databases() == before
    assert stored().ok is True and stored().summary == last_line(result)
    log = (tmp_path / "log" / "verify.log").read_text()
    assert result.stdout in log and "Rome" not in log  # ids, never a group's name


# ---- the target ----


def test_check_refuses_the_live_database_as_target(tmp_path, backed_up):
    before = databases(), db_figures.collect()
    result = verify(tmp_path, VERIFY_DB=live_name())
    assert result.returncode == 2
    assert "the target is the live database" in result.stderr
    assert (databases(), db_figures.collect()) == before
    assert not JobRun.objects.filter(name="verify_backup").exists()


@pytest.mark.parametrize(
    "name",
    [
        "sharelo; --",
        'x"; DROP DATABASE sharelo; --_verify',
        "_verify_sharelo",
        "sharelo_verify2",
        "Sharelo_verify",
        "_verify",
        "sharelo\nx_verify",
        "x" * 57 + "_verify",  # 64: Postgres would cut it to another name
    ],
)
def test_check_refuses_a_crafted_target_name(tmp_path, name):
    (tmp_path / "backups").mkdir()  # refused before any backup is looked at
    before = databases()
    result = verify(tmp_path, VERIFY_DB=name)
    assert result.returncode == 2, result.stdout
    assert "the target must" in result.stderr
    assert databases() == before


def test_verify_db_override_is_used(tmp_path, backed_up):
    seen = tmp_path / "seen"
    watch = wrapper(tmp_path, "pg_restore", f'echo "$*" >>{seen}\nexec "$REAL" "$@"\n')
    result = verify(tmp_path, VERIFY_DB=f"{live_name()}_other_verify", **watch)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"/{live_name()}_other_verify" in seen.read_text()


# ---- disk space ----


def test_check_refuses_when_disk_is_too_low(tmp_path, backed_up):
    size = 50_000_000
    need = 2 * size + GIB
    before = databases()
    ran = tmp_path / "ran"
    wrapper(tmp_path, "pg_restore", f"touch {ran}\n")
    psql = psql_says(tmp_path, free=str(need - 1), size=size)

    result = verify(tmp_path, PATH=f"{tmp_path / 'wrap-pg_restore'}:{psql['PATH']}")

    print(result.stdout)
    assert result.returncode == 1
    reason = f"not enough disk space: {need - 1} bytes free, {need} bytes needed"
    assert last_line(result) == f"FAILED: {reason}"
    assert not ran.exists() and databases() == before
    assert (stored().ok, stored().summary) == (False, reason)


def test_check_runs_with_exactly_the_needed_space(tmp_path, backed_up):
    size = 50_000_000
    result = verify(tmp_path, **psql_says(tmp_path, free=str(2 * size + GIB), size=size))
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_large_dump_raises_the_need(tmp_path, backed_up):
    """3 × the dump counts when it is more than 2 × the live database."""
    need = 3 * the_dump(tmp_path).stat().st_size + GIB
    result = verify(tmp_path, **psql_says(tmp_path, free=str(need - 1), size=1))
    assert f"{need} bytes needed" in last_line(result)


def test_check_refuses_when_free_space_is_unreadable(tmp_path, backed_up):
    result = verify(tmp_path, **psql_says(tmp_path, free="", size=1))
    assert result.returncode == 1
    assert last_line(result) == "FAILED: the free disk space could not be read"


def test_the_disk_question_is_one_fixed_string():
    from tests.deploy_helpers import DEPLOY

    lines = [
        line for line in (DEPLOY / "verify-backup.sh").read_text().splitlines() if "PROGRAM" in line
    ]
    assert lines == ["""  -c "COPY free_space FROM PROGRAM 'df -B1 --output=avail .'" \\"""]


# ---- bad files ----


def cut(data: bytes, how: str) -> bytes:
    return {"half": data[: len(data) // 2], "last byte": data[:-1], "empty": b""}[how]


@pytest.mark.parametrize("how", ["half", "last byte", "empty"])
@pytest.mark.parametrize("matching_sha", [False, True])
def test_a_cut_off_backup_is_failed_never_ok(tmp_path, backed_up, how, matching_sha):
    """With a matching SHA-256 only the restore itself can notice: `pg_restore --list` accepts
    half a file, because the table of contents comes first."""
    dump = the_dump(tmp_path)
    dump.write_bytes(cut(dump.read_bytes(), how))
    if matching_sha:
        facts = json.loads(dump.with_suffix(".json").read_text())
        dump.with_suffix(".json").write_text(json.dumps(facts | db_figures.file_facts(dump)))
    before = databases()

    result = verify(tmp_path)

    assert result.returncode == 1
    expected = "the backup does not restore" if matching_sha else "bytes, the backup had"
    assert expected in last_line(result) and last_line(result).startswith("FAILED: ")
    assert "OK:" not in result.stdout
    assert databases() == before and stored().ok is False


def test_a_dump_of_the_same_size_but_other_content_is_failed(tmp_path, backed_up):
    dump = the_dump(tmp_path)
    data = bytearray(dump.read_bytes())
    data[-1] ^= 1
    dump.write_bytes(bytes(data))
    assert "SHA-256" in last_line(verify(tmp_path))


def test_a_backup_without_figures_is_failed_and_says_so(tmp_path, backed_up):
    the_dump(tmp_path).with_suffix(".json").unlink()
    result = verify(tmp_path)
    assert result.returncode == 1
    assert "has no figures file next to it" in last_line(result)


def test_no_backup_at_all_is_failed(tmp_path):
    (tmp_path / "backups").mkdir()
    result = verify(tmp_path)
    assert (result.returncode, last_line(result)) == (1, "FAILED: there is no backup")


def test_the_newest_backup_is_taken_and_a_named_one_wins(tmp_path, backed_up):
    folder = tmp_path / "backups"
    old = folder / "sharelo-2025-01-01.dump"
    shutil.copy(the_dump(tmp_path), old)
    shutil.copy(the_dump(tmp_path).with_suffix(".json"), old.with_suffix(".json"))
    assert verify(tmp_path).stdout.startswith(the_dump(tmp_path).name)
    assert verify(tmp_path, str(old)).stdout.startswith(old.name)


# ---- the temporary database and the lock ----


def test_a_leftover_temporary_database_is_replaced(tmp_path, backed_up):
    name = f"{live_name()}_verify"
    with psycopg.connect(source_url(), autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    with psycopg.connect(db_url(name), autocommit=True) as conn:
        conn.execute("CREATE TABLE ledger_expense (x int)")
    result = verify(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert name not in databases()


def test_second_run_refuses_while_one_runs(tmp_path, backed_up):
    with (tmp_path / "backups" / ".verify.lock").open("w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        result = verify(tmp_path)
    assert result.returncode == 2 and "another check is running" in result.stderr


def test_a_killed_run_counts_as_failed(tmp_path, backed_up):
    """The failure is stored first; killing the script leaves no time to store it afterwards."""
    killer = wrapper(tmp_path, "pg_restore", 'kill -9 "$(ps -o ppid= -p $PPID)"\n')
    assert verify(tmp_path, **killer).returncode != 0
    assert (stored().ok, stored().summary) == (False, "started, not finished")
    # What the killed script had started may live a moment longer and still hold the lock.
    subprocess.run(["flock", "-w", "20", str(tmp_path / "backups" / ".verify.lock"), "true"])
    assert verify(tmp_path).returncode == 0  # and the next run cleans up


# ---- what changed since ----


def test_changes_since_the_backup_are_listed_and_ok(tmp_path, backed_up):
    ann, ben, cy = backed_up.members.order_by("id")
    kwargs = {"split_type": "equal", "category": Expense.objects.first().category}
    create_expense(
        backed_up,
        description="new",
        amount_cents=2000,
        currency="EUR",
        date=datetime.date(2026, 10, 2),
        payers={ann.id: 2000},
        splits={ann.id: 1000, ben.id: 1000},
        **kwargs,
    )
    edited = Expense.objects.get(description="e1")
    update_expense(
        edited,
        description="e1",
        amount_cents=1500,
        currency="EUR",
        date=edited.date,
        payers={ben.id: 1500},
        splits={ann.id: 500, ben.id: 500, cy.id: 500},
        original_amount_cents=None,
        original_currency=None,
        rate_used=None,
        notes="",
        per_day=None,
        **kwargs,
    )
    delete_expense(Expense.objects.get(description="e3"))
    record_settlement(backed_up, cy, ann, 100, datetime.date(2026, 10, 3))

    result = verify(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    out = result.stdout
    assert "changed since the backup (not an error):" in out
    assert "ledger_expense: 5 -> 6 rows\n" in out and "ledger_settlement: 1 -> 2 rows\n" in out
    # 6558 + 2000 new + 300 edited − 450 deleted; a deleted expense keeps its row.
    assert f"group {backed_up.id} EUR: 5 expenses 6558 -> 5 expenses 8408 cents" in out
    assert "FEWER" not in out
    assert last_line(result).startswith("OK: ")


def test_fewer_live_rows_are_marked(tmp_path, backed_up):
    lost = Expense.objects.get(description="e3")
    ExpensePayer.objects.filter(expense=lost).delete()
    ExpenseSplit.objects.filter(expense=lost).delete()
    Expense.objects.filter(pk=lost.pk).delete()
    result = verify(tmp_path)
    assert result.returncode == 0
    assert "ledger_expense: 5 -> 4 rows FEWER" in result.stdout


def test_exact_mode_fails_on_a_change_after_the_backup(tmp_path, backed_up):
    ann, ben, _ = backed_up.members.order_by("id")
    record_settlement(backed_up, ben, ann, 100, datetime.date(2026, 10, 3))
    result = verify(tmp_path, "--exact")
    assert result.returncode == 1
    assert "the live database changed after the backup" in last_line(result)


def test_exact_mode_is_ok_without_a_change_and_writes_nothing(tmp_path, backed_up):
    before = db_figures.collect()
    result = verify(tmp_path, "--exact")
    assert result.returncode == 0, result.stdout + result.stderr
    assert db_figures.collect() == before
    assert not JobRun.objects.exists()


# ---- in place (the new server) ----


@pytest.fixture
def restored(tmp_path, backed_up, fresh_db) -> str:
    done = run_script("restore.sh", str(the_dump(tmp_path)), env=clean_env(DATABASE_URL=fresh_db))
    assert done.returncode == 0, done.stderr
    return fresh_db


def test_in_place_mode_is_ok_after_a_restore(tmp_path, restored):
    before = databases()
    result = verify(tmp_path, "--in-place", str(the_dump(tmp_path)), DATABASE_URL=restored)
    assert result.returncode == 0, result.stdout + result.stderr
    assert last_line(result).startswith("OK: ") and databases() == before


def test_in_place_mode_reports_a_missing_expense(tmp_path, restored):
    with psycopg.connect(restored, autocommit=True) as conn:
        conn.execute("DELETE FROM ledger_settlement")
    result = verify(tmp_path, "--in-place", str(the_dump(tmp_path)), DATABASE_URL=restored)
    assert result.returncode == 1
    assert "ledger_settlement: 1 -> 0 rows FEWER" in result.stdout


# ---- the figures ----


def test_figures_equal_the_app(tmp_path):
    group = seed_group()
    delete_expense(Expense.objects.get(description="e3"))
    figures = db_figures.collect()
    assert {m: net for _, m, net in figures["balances"]} == net_balances(group)
    live = list(Expense.objects.filter(group=group).values_list("amount_cents", flat=True))
    assert figures["expenses"] == [[group.id, "EUR", 4, sum(live)]]
    assert figures["tables"]["ledger_expense"] == 5  # rows, the deleted one included
    assert db_figures.unbalanced_groups(figures) == []


def test_a_group_not_summing_to_zero_is_failed(tmp_path):
    (tmp_path / "log").mkdir()
    group = seed_group()
    ExpensePayer.objects.filter(expense__description="e0").update(paid_cents=2999)
    assert backup(tmp_path).returncode == 0
    result = verify(tmp_path)
    assert result.returncode == 1
    assert last_line(result) == f"FAILED: the balances do not add up to 0 in group {group.id}"


def test_figures_come_from_the_dump_snapshot(tmp_path, fresh_db):
    """A member added between the snapshot and pg_dump's reads is in neither."""
    group = seed_group()
    insert = f"INSERT INTO ledger_member (group_id, display_name) VALUES ({group.id}, 'Late')"
    late = wrapper(
        tmp_path,
        "pg_dump",
        f"""psql "$DATABASE_URL" -q --set=ON_ERROR_STOP=1 -c "{insert}" || exit 9
exec "$REAL" "$@"
""",
    )
    made = backup(tmp_path, **late)
    assert made.returncode == 0 and "no figures" not in made.stdout, made.stderr
    assert Member.objects.filter(display_name="Late").count() == 1
    taken = json.loads(the_dump(tmp_path).with_suffix(".json").read_text())
    assert taken["tables"]["ledger_member"] == 3 and len(taken["balances"]) == 3
    run_script("restore.sh", str(the_dump(tmp_path)), env=clean_env(DATABASE_URL=fresh_db))
    with psycopg.connect(fresh_db) as conn:
        assert conn.execute("SELECT count(*) FROM ledger_member").fetchone() == (3,)


# ---- backup.sh and the figures ----


@pytest.mark.parametrize("exit_code", [1, 3])
def test_backup_is_kept_when_figures_fail(tmp_path, exit_code):
    """Exit 1: the app cannot run at all, pg_dump runs alone. Exit 3: only the figures failed."""
    seed_group()
    script = f'"$REAL" "$@" >/dev/null 2>&1\nexit {exit_code}\n'
    if exit_code == 1:
        script = "exit 1\n"
    result = backup(tmp_path, **wrapper(tmp_path, "python", script))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("no figures")
    assert dumps(tmp_path) == [f"sharelo-{today()}.dump"]
    listing = subprocess.run(["pg_restore", "--list", str(the_dump(tmp_path))], capture_output=True)
    assert listing.returncode == 0


def test_an_old_figures_file_never_stays_beside_a_new_dump(tmp_path, backed_up):
    assert dumps(tmp_path) == todays_pair()
    assert backup(tmp_path, **wrapper(tmp_path, "python", "exit 1\n")).returncode == 0
    assert dumps(tmp_path) == [f"sharelo-{today()}.dump"]


def test_figures_are_pruned_with_their_dump(tmp_path):
    folder = tmp_path / "backups"
    folder.mkdir()
    days = [f"sharelo-2025-01-{d:02d}" for d in range(1, 17)]
    for day in days:
        (folder / f"{day}.dump").write_text("old")
        (folder / f"{day}.json").write_text("{}")
    assert backup(tmp_path).returncode == 0
    kept = [f"{day}.{kind}" for day in days[-13:] for kind in ("dump", "json")]
    assert dumps(tmp_path) == sorted([*kept, *todays_pair()])
