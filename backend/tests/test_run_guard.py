"""Ticket 037: a second test run refuses to start while another one holds its databases."""

import os
import re
import subprocess
import sys
import types
from pathlib import Path

import psycopg
import pytest
from django.db import connection

import conftest as root_conftest
from sharelo import run_guard

BACKEND = Path(__file__).resolve().parents[1]


def _pytest_subprocess(test_database: str, **env: str) -> subprocess.CompletedProcess:
    """A second pytest run that only collects: without the guard it exits 0 and touches no
    database, so the KEY test's red proof is safe."""
    environ = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_XDIST")}
    environ.pop(run_guard.ALLOW_ENV, None)
    environ.update({"TEST_DATABASE_NAME": test_database, **env})
    return subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
        + ["tests/test_db.py"],
        cwd=BACKEND,
        env=environ,
        capture_output=True,
        text=True,
        timeout=120,
    )


@pytest.mark.django_db
def test_second_pytest_run_refuses_while_this_run_holds_the_test_database():
    held = connection.settings_dict["NAME"]
    connection.ensure_connection()
    done = _pytest_subprocess(held)
    output = done.stdout + done.stderr
    assert done.returncode == 4, output
    assert "held by" in output
    assert held in output


def test_second_pytest_run_starts_when_its_test_database_is_free():
    done = _pytest_subprocess(f"test_sharelo_guard_free_{os.getpid()}")
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.django_db
def test_escape_hatch_lets_a_second_run_start():
    held = connection.settings_dict["NAME"]
    connection.ensure_connection()
    done = _pytest_subprocess(held, **{run_guard.ALLOW_ENV: "1"})
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.django_db
def test_guard_counts_xdist_worker_databases_as_held():
    name = connection.settings_dict["NAME"]
    connection.ensure_connection()
    pid = connection.connection.info.backend_pid
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    db = {**connection.settings_dict, "TEST": {}}
    if worker:
        # This worker's database is <base>_<gwN>; the base itself has no session.
        assert name.endswith(f"_{worker}")
        db["NAME"] = name[: -len(f"_{worker}")].removeprefix("test_")
    else:
        db["NAME"] = name.removeprefix("test_")
    exact, pattern = run_guard.pytest_names(db)
    with run_guard.admin_connect(connection.settings_dict) as conn:
        found = run_guard.holders(conn, exact, pattern)
    assert pid in {h.pid for h in found}


class _Conn:
    def __init__(self, rows):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, *args):
        return types.SimpleNamespace(fetchall=lambda: self.rows)


def _session(worker: bool):
    config = types.SimpleNamespace()
    if worker:
        config.workerinput = {"workerid": "gw0"}
    return types.SimpleNamespace(config=config)


def _never(db):
    raise AssertionError("an xdist worker must not query pg_stat_activity")


def test_guard_counts_only_client_sessions():
    """047: autovacuum workers sit on a database the run just wrote (usename NULL); counting them
    refused a free database at random (test_e2e_prepare_recreates_worker_databases_when_free on
    CI). Background workers cannot be started on demand here, so the filter is pinned in the
    query; test_e2e_prepare_refuses_while_a_worker_database_has_sessions keeps the client case."""
    assert "backend_type = 'client backend'" in run_guard.HOLDERS_SQL


def test_guard_does_not_run_on_xdist_workers(monkeypatch):
    monkeypatch.delenv(run_guard.ALLOW_ENV, raising=False)
    monkeypatch.setattr(run_guard, "admin_connect", _never)
    assert root_conftest.pytest_sessionstart(_session(worker=True)) is None


def test_guard_runs_on_the_controller(monkeypatch):
    monkeypatch.delenv(run_guard.ALLOW_ENV, raising=False)
    row = (4242, "test_sharelo", "sharelo", "pytest", "local", "2026-11-29 10:00")
    monkeypatch.setattr(run_guard, "admin_connect", lambda db: _Conn([row]))
    with pytest.raises(pytest.exit.Exception) as exited:
        root_conftest.pytest_sessionstart(_session(worker=False))
    assert exited.value.returncode == 4
    assert "4242" in str(exited.value)


def test_guard_fails_closed_when_postgres_is_unreachable(monkeypatch):
    monkeypatch.delenv(run_guard.ALLOW_ENV, raising=False)

    def unreachable(db):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(run_guard, "admin_connect", unreachable)
    with pytest.raises(pytest.exit.Exception) as exited:
        root_conftest.pytest_sessionstart(_session(worker=False))
    assert exited.value.returncode == 4
    assert "could not reach Postgres" in str(exited.value)


def test_refusal_names_the_other_run_and_the_escape_hatch():
    found = [
        run_guard.Holder(101, "test_sharelo_gw0", "sharelo", "pytest-xdist", "local", "t0"),
        run_guard.Holder(202, "test_sharelo", "sharelo", "laptop-run", "10.0.0.2", "t1"),
    ]
    message = run_guard.refusal(found, "pytest run")
    for part in ("101", "202", "laptop-run", "test_sharelo_gw0", "test_sharelo", "held by 2"):
        assert part in message
    assert f"{run_guard.ALLOW_ENV}=1" in message


def test_names_cover_the_base_and_its_clones_only():
    exact, pattern = run_guard.pytest_names({"NAME": "sharelo", "TEST": {}})
    assert exact == ["test_sharelo"]
    assert re.match(pattern, "test_sharelo_gw12")
    assert not re.match(pattern, "test_sharelo_gw")
    assert not re.match(pattern, "test_sharelo_other_gw1")
    exact, pattern = run_guard.e2e_names("sharelo_e2e")
    assert exact == ["sharelo_e2e"]
    assert re.match(pattern, "sharelo_w3_e2e")
    assert not re.match(pattern, "sharelo_e2e_w3")
