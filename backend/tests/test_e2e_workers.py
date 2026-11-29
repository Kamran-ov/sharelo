"""Ticket 034: one database per Playwright worker, derived by one rule under the `_e2e` guard."""

import os
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg
import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from psycopg import sql

from sharelo.e2e import is_e2e_database, parse_worker, worker_database_name

BACKEND = Path(__file__).resolve().parents[1]


def test_worker_database_name_keeps_the_e2e_suffix():
    assert worker_database_name("sharelo_e2e", 0) == "sharelo_w0_e2e"
    assert worker_database_name("sharelo_e2e", 11) == "sharelo_w11_e2e"


def test_every_worker_database_passes_the_unchanged_guard():
    assert all(is_e2e_database(worker_database_name("sharelo_e2e", n)) for n in range(16))


def test_worker_name_from_a_non_e2e_base_is_refused():
    with pytest.raises(ImproperlyConfigured):
        worker_database_name("sharelo", 0)
    with pytest.raises(ImproperlyConfigured):
        worker_database_name("sharelo_e2e", -1)


def _server_db(cfg: dict) -> psycopg.Connection:
    return psycopg.connect(
        dbname="postgres",
        user=cfg["USER"],
        password=cfg["PASSWORD"],
        host=cfg["HOST"],
        port=cfg["PORT"],
        autocommit=True,
    )


def _url(cfg: dict, name: str) -> str:
    host, port = cfg["HOST"] or "localhost", cfg["PORT"] or 5432
    return f"postgres://{cfg['USER']}:{cfg['PASSWORD']}@{host}:{port}/{name}"


def _manage(cfg: dict, base: str, *args: str, worker: str | None = None):
    env = {
        **{k: v for k, v in os.environ.items() if k != "E2E_WORKER"},
        "DJANGO_SETTINGS_MODULE": "sharelo.settings",
        "E2E": "1",
        "SECRET_KEY": "test-only-not-a-secret",
        "E2E_MAIL_DIR": "/tmp/sharelo-e2e-mail-test",
        "DATABASE_URL": _url(cfg, base),
    }
    env.pop("ALLOWED_HOSTS", None)
    if worker is not None:
        env["E2E_WORKER"] = worker
    return subprocess.run(
        [sys.executable, "manage.py", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


def _scalar(cfg: dict, name: str, query: str):
    with psycopg.connect(_url(cfg, name)) as conn:
        return conn.execute(query).fetchone()[0]


@pytest.fixture(scope="module")
def prepared(django_db_blocker):
    """A throwaway base `*_e2e` database with two worker clones; dropped afterwards."""
    with django_db_blocker.unblock():
        cfg = dict(connection.settings_dict)
    base = f"t034_{uuid.uuid4().hex[:8]}_e2e"
    workers = [worker_database_name(base, n) for n in range(2)]
    try:
        done = _manage(cfg, base, "e2e_prepare", "--workers", "2")
        assert done.returncode == 0, done.stderr
        yield cfg, base, workers
    finally:
        with _server_db(cfg) as conn:
            for name in [*workers, base]:
                conn.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
                )


def test_e2e_prepare_workers_clones_migrated_databases(prepared):
    cfg, base, workers = prepared
    applied = "SELECT count(*) FROM django_migrations"
    expected = _scalar(cfg, base, applied)
    assert expected > 0
    assert [_scalar(cfg, w, applied) for w in workers] == [expected, expected]


def test_e2e_worker_env_selects_the_worker_database(prepared):
    cfg, base, workers = prepared
    done = _manage(
        cfg,
        base,
        "shell",
        "-c",
        "from django.db import connection; print(connection.settings_dict['NAME'])",
        worker="1",
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip().splitlines()[-1] == workers[1]


@pytest.mark.parametrize("raw", ["-1", "one", "1.5", " 1"])
def test_e2e_worker_env_must_be_a_non_negative_integer(prepared, raw):
    cfg, base, _ = prepared
    done = _manage(cfg, base, "check", worker=raw)
    assert done.returncode != 0
    assert "E2E_WORKER must be a non-negative integer" in done.stderr
    with pytest.raises(ImproperlyConfigured):
        parse_worker(raw)


def test_e2e_reset_worker_resets_only_that_worker_database(prepared):
    cfg, base, workers = prepared
    for n in ("0", "1"):
        assert _manage(cfg, base, "e2e_reset", "--worker", n).returncode == 0
    with psycopg.connect(_url(cfg, workers[0]), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO auth_user (password, is_superuser, username, first_name, last_name,"
            " email, is_staff, is_active, date_joined)"
            " VALUES ('x', false, 'only-w0', '', '', '', false, true, now())"
        )
    done = _manage(cfg, base, "e2e_reset", "--worker", "1")
    assert done.returncode == 0, done.stderr
    users = "SELECT count(*) FROM auth_user"
    only_w0 = "SELECT count(*) FROM auth_user WHERE username = 'only-w0'"
    assert _scalar(cfg, workers[0], only_w0) == 1
    assert _scalar(cfg, workers[1], users) == 2  # the fixture's Alice and Bea, nothing else


@pytest.fixture
def e2e_on(monkeypatch, settings):
    monkeypatch.setenv("E2E", "1")
    settings.E2E = True


@pytest.mark.django_db
def test_e2e_reset_worker_refuses_a_non_e2e_base(e2e_on, django_user_model):
    # The test database (test_sharelo…) is the non-_e2e base here.
    keep = django_user_model.objects.create_user("keep", "keep@example.com", "x-y-z-123456")
    with pytest.raises(CommandError, match="_e2e"):
        call_command("e2e_reset", "--worker", "0")
    assert django_user_model.objects.filter(pk=keep.pk).exists()


# Plain django_db: the databases are made on a separate autocommit connection, and a
# transaction=True test without serialized_rollback would break the serialized_rollback tests.
@pytest.mark.django_db
def test_e2e_prepare_workers_refuses_a_non_e2e_base(e2e_on, monkeypatch):
    cfg = dict(connection.settings_dict)
    base = cfg["NAME"]
    assert not is_e2e_database(base)
    # The name a naive derivation would pick; it must survive with its row.
    survivor = f"{base}_w0_e2e"
    with _server_db(cfg) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(survivor)))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(survivor)))
    try:
        with psycopg.connect(_url(cfg, survivor), autocommit=True) as conn:
            conn.execute("CREATE TABLE keep (v int)")
            conn.execute("INSERT INTO keep VALUES (1)")
        statements: list[str] = []
        real_connect = psycopg.connect

        def spy(*args, **kwargs):
            statements.append("connect")
            return real_connect(*args, **kwargs)

        monkeypatch.setattr(psycopg, "connect", spy)
        with pytest.raises(CommandError, match="_e2e"):
            call_command("e2e_prepare", "--workers", "2")
        monkeypatch.setattr(psycopg, "connect", real_connect)
        assert statements == []  # refused before any server connection, so before any DROP
        assert _scalar(cfg, survivor, "SELECT count(*) FROM keep") == 1
    finally:
        with _server_db(cfg) as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(survivor))
            )


def test_e2e_prepare_refuses_while_a_worker_database_has_sessions(prepared):
    """037: a second `make e2e` must not DROP … WITH (FORCE) the first run's databases."""
    cfg, base, workers = prepared
    with psycopg.connect(_url(cfg, workers[0]), autocommit=True) as held:
        held.execute("CREATE TABLE still_here (v int)")
        done = _manage(cfg, base, "e2e_prepare", "--workers", "2")
        assert done.returncode != 0
        assert "held by" in done.stderr
        assert workers[0] in done.stderr
        assert "SHARELO_ALLOW_CONCURRENT_TESTS=1" in done.stderr
    # Not dropped and not recreated: the table made on the held connection survives.
    assert _scalar(cfg, workers[0], "SELECT count(*) FROM still_here") == 0


def test_e2e_prepare_recreates_worker_databases_when_free(prepared):
    cfg, base, workers = prepared
    with psycopg.connect(_url(cfg, workers[1]), autocommit=True) as conn:
        conn.execute("CREATE TABLE gone_after_prepare (v int)")
    done = _manage(cfg, base, "e2e_prepare", "--workers", "2")
    assert done.returncode == 0, done.stderr
    gone = "SELECT count(*) FROM pg_tables WHERE tablename = 'gone_after_prepare'"
    assert _scalar(cfg, workers[1], gone) == 0
