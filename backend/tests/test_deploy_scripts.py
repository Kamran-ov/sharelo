"""deploy/*.sh driven as real processes (ticket 024).

Backups use the real pg_dump/pg_restore against Postgres. Auto-deploy uses real throwaway git
repositories (a bare origin and a clone as the server checkout), so fetch, rev-parse and the
rollback checkout are real; only `docker` and `curl` are stubs that log their argv.
"""

import fcntl
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
import yaml

from tests.deploy_helpers import (
    DEPLOY,
    ROOT,
    SCRIPTS,
    backup,
    calls,
    clean_env,
    dumps,
    figures,
    git,
    run_script,
    seed_group,
    source_url,
    stub_bin,
    today,
    todays_pair,
    with_stubs,
)

# ---------------------------------------------------------------- backup and restore


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_backup_then_restore_round_trip_preserves_expenses_and_balances(tmp_path, fresh_db):
    group = seed_group()
    made = backup(tmp_path)
    assert made.returncode == 0, made.stderr
    (dump,) = (tmp_path / "backups").glob("sharelo-*.dump")

    restored_run = run_script("restore.sh", str(dump), env=clean_env(DATABASE_URL=fresh_db))
    assert restored_run.returncode == 0, restored_run.stderr

    seeded = figures(source_url(), group.id)
    restored = figures(fresh_db, group.id)
    assert restored["expenses"] == seeded["expenses"]
    assert restored["nets"] == seeded["nets"]
    assert seeded["expenses"] == 5 and any(seeded["nets"].values())


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_restore_refuses_a_database_that_already_has_tables(tmp_path):
    seed_group()
    assert backup(tmp_path).returncode == 0
    (dump,) = (tmp_path / "backups").glob("sharelo-*.dump")
    before = figures(source_url(), 0)["expenses"]

    result = run_script("restore.sh", str(dump), env=clean_env(DATABASE_URL=source_url()))

    assert result.returncode == 3
    assert "fresh database" in result.stderr
    assert figures(source_url(), 0)["expenses"] == before


@pytest.mark.parametrize("content", [b"", b"not a dump at all\n"])
def test_restore_refuses_an_empty_or_unreadable_file(tmp_path, content):
    path = tmp_path / "bad.dump"
    path.write_bytes(content)
    # No database is touched: the file is refused before any connection.
    env = clean_env(DATABASE_URL="postgres://nobody:x@localhost:1/none")
    result = run_script("restore.sh", str(path), env=env)
    assert result.returncode == 3
    assert "bad.dump" in result.stderr


@pytest.mark.django_db
def test_backup_writes_a_dated_custom_format_dump(tmp_path):
    result = backup(tmp_path)
    assert result.returncode == 0, result.stderr
    assert dumps(tmp_path) == todays_pair()
    listing = subprocess.run(
        ["pg_restore", "--list", str(tmp_path / "backups" / f"sharelo-{today()}.dump")],
        capture_output=True,
        timeout=60,
    )
    assert listing.returncode == 0


def test_backup_fails_when_pg_dump_fails(tmp_path):
    log = tmp_path / "calls.log"
    env = with_stubs(stub_bin(tmp_path, "pg_dump"), clean_env(FAIL_PG_DUMP="."), log)
    env |= {"DATABASE_URL": "postgres://x@localhost/x", "BACKUP_DIR": str(tmp_path / "backups")}
    result = run_script("backup.sh", env=env)
    assert result.returncode != 0
    assert "pg_dump failed" in result.stderr
    assert dumps(tmp_path) == []  # neither a .dump nor a .partial is left behind


@pytest.mark.django_db
def test_backup_fails_when_rclone_copy_fails(tmp_path):
    log = tmp_path / "calls.log"
    env = with_stubs(stub_bin(tmp_path, "rclone"), clean_env(FAIL_RCLONE="."), log)
    stubs = {"PATH": env["PATH"], "STUB_LOG": str(log), "FAIL_RCLONE": "."}
    result = backup(tmp_path, **stubs, BACKUP_REMOTE="r2:x")
    assert result.returncode != 0
    assert "local copy kept" in result.stderr
    assert dumps(tmp_path) == todays_pair()


@pytest.mark.django_db
def test_backup_copies_to_remote_when_set(tmp_path):
    """Exactly today's two files go there; what arrives is in test_backup_remote.py (079)."""
    log = tmp_path / "calls.log"
    env = with_stubs(stub_bin(tmp_path, "rclone"), clean_env(), log)
    result = backup(tmp_path, PATH=env["PATH"], STUB_LOG=str(log), BACKUP_REMOTE="r2:x")
    assert result.returncode == 0, result.stderr
    folder = tmp_path / "backups"
    copied = [c for c in calls(log) if c.startswith("rclone copy ")]
    assert copied == [f"rclone copy --checksum {folder / name} r2:x" for name in todays_pair()]


@pytest.mark.django_db
def test_backup_skips_rclone_when_remote_unset(tmp_path):
    log = tmp_path / "calls.log"
    env = with_stubs(stub_bin(tmp_path, "rclone"), clean_env(), log)
    result = backup(tmp_path, PATH=env["PATH"], STUB_LOG=str(log))
    assert result.returncode == 0, result.stderr
    assert calls(log) == []


def old_dumps(tmp_path: Path, n: int) -> list[str]:
    folder = tmp_path / "backups"
    folder.mkdir()
    names = [f"sharelo-2025-01-{d:02d}.dump" for d in range(1, n + 1)]
    for name in [*names, "notes.txt"]:
        (folder / name).write_text("old")
    return names


@pytest.mark.django_db
def test_backup_keeps_only_the_newest_14_dumps(tmp_path):
    names = old_dumps(tmp_path, 16)
    assert backup(tmp_path).returncode == 0
    # today's dump + the 13 newest old ones; unrelated files are never touched.
    assert dumps(tmp_path) == sorted([*names[-13:], *todays_pair(), "notes.txt"])


@pytest.mark.django_db
def test_backup_keeps_all_when_fewer_than_14(tmp_path):
    names = old_dumps(tmp_path, 3)
    assert backup(tmp_path).returncode == 0
    assert dumps(tmp_path) == sorted([*names, *todays_pair(), "notes.txt"])


def test_backup_refuses_empty_database_url(tmp_path):
    env = clean_env(DATABASE_URL="", BACKUP_DIR=str(tmp_path / "backups"))
    result = run_script("backup.sh", env=env)
    assert result.returncode == 2
    assert "DATABASE_URL" in result.stderr


# ---------------------------------------------------------------- auto-deploy


# The pre-deploy backup also passes -e BACKUP_PREDEPLOY=<sha> (ticket 025).
BACKUP_CALL = "cron /app/deploy/backup.sh"


def index_of(lines: list[str], needle: str) -> int:
    return next(i for i, line in enumerate(lines) if needle in line)


def test_autodeploy_does_nothing_when_no_new_commit(server):
    result = server.autodeploy()
    assert result.returncode == 0, result.stderr
    assert server.calls_list() == []
    assert server.log() == ""


def test_autodeploy_backs_up_then_updates_on_new_commit(server):
    old = server.head()
    new = server.push("second release")

    result = server.autodeploy()

    assert result.returncode == 0, result.stdout + result.stderr
    trace = server.calls_list()
    assert index_of(trace, BACKUP_CALL) < index_of(trace, " build")
    assert server.head() == new
    assert f"SHARELO_COMMIT={new[:7]}" in (server.dir / ".release.env").read_text()
    assert f"deployed {old[:7]}→{new[:7]}" in server.log()
    # 044: the gate queries the database; /api/me without a cookie did not.
    assert any("curl" in c and "https://sharelo.example.test/api/health?db=1" in c for c in trace)


def test_autodeploy_rolls_back_when_the_database_health_check_fails(server):
    """A release that boots but cannot query Postgres answers 503 on ?db=1; curl -f exits 22."""
    old = server.head()
    new = server.push("release without its database")

    result = server.autodeploy(FAIL_CURL=r"/api/health\?db=1$")

    assert result.returncode == 1
    assert server.head() == old
    assert f"rolled back {new[:7]}→{old[:7]}: health check failed" in server.log()


def test_autodeploy_rolls_back_and_logs_reason_when_health_check_fails(server):
    old = server.head()
    new = server.push("broken release")

    result = server.autodeploy(FAIL_CURL=".")

    assert result.returncode == 1
    assert server.head() == old
    assert sum(" build" in c for c in server.calls_list()) == 2  # the new one, then the old one
    assert f"rolled back {new[:7]}→{old[:7]}: health check failed (curl exit 22)" in server.log()
    assert (server.state / "failed-commit").read_text().strip() == new
    assert f"SHARELO_COMMIT={old[:7]}" in (server.dir / ".release.env").read_text()


def test_autodeploy_rolls_back_when_update_fails(server):
    old = server.head()
    new = server.push("does not build")

    result = server.autodeploy(FAIL_DOCKER=" build$", FAIL_DOCKER_TIMES="1")

    assert result.returncode == 1
    assert server.head() == old
    assert f"rolled back {new[:7]}→{old[:7]}: update failed (exit 1)" in server.log()
    assert not any("curl" in c for c in server.calls_list())


def test_autodeploy_logs_when_rollback_also_fails(server):
    old = server.head()
    new = server.push("does not build")

    result = server.autodeploy(FAIL_DOCKER=" build$")

    assert result.returncode == 2
    assert server.head() == old
    assert sum(" build" in c for c in server.calls_list()) == 2
    expected = (
        f"rollback to {old[:7]} FAILED (exit 1) after update failed (exit 1); site may be down"
    )
    assert expected in server.log()
    assert (server.state / "failed-commit").read_text().strip() == new


def test_autodeploy_does_not_retry_a_commit_that_already_failed(server):
    server.push("broken release")
    assert server.autodeploy(FAIL_CURL=".").returncode == 1
    before = len(server.calls_list())

    result = server.autodeploy(FAIL_CURL=".")

    assert result.returncode == 0
    assert len(server.calls_list()) == before


def test_autodeploy_deploys_the_next_commit_after_a_failed_one(server):
    server.push("broken release")
    assert server.autodeploy(FAIL_CURL=".").returncode == 1
    fixed = server.push("fixed release")

    result = server.autodeploy()

    assert result.returncode == 0, result.stderr
    assert server.head() == fixed
    assert not (server.state / "failed-commit").exists()


def test_autodeploy_skips_deploy_when_backup_fails(server):
    """The cron container runs and the backup itself failed: the generic line, unchanged."""
    old = server.head()
    new = server.push("second release")

    result = server.autodeploy(FAIL_DOCKER="backup.sh", **server.replies(cron_state=("running\n",)))

    assert result.returncode == 1
    assert server.head() == old
    assert not any(" build" in c for c in server.calls_list())
    assert f"backup failed (exit 1); deploy of {new[:7]} skipped" in server.log()
    assert "not running" not in server.log()


@pytest.mark.parametrize(
    ("answer", "shown"), [("restarting\n", "restarting"), ("exited\n", "exited"), ("", "missing")]
)
def test_autodeploy_names_a_cron_container_that_is_not_running(server, answer, shown):
    """047: a crash-looping cron fails every exec; the log says so, not just an exit code."""
    old = server.head()
    new = server.push("second release")

    result = server.autodeploy(FAIL_DOCKER="backup.sh", **server.replies(cron_state=(answer,)))

    assert result.returncode == 1
    assert server.head() == old
    assert not any(" build" in c for c in server.calls_list())
    expected = (
        f"backup failed: cron container not running (status {shown}); deploy of {new[:7]} skipped"
    )
    assert expected in server.log()
    assert "backup failed (exit" not in server.log()


def test_autodeploy_reports_unknown_cron_state_when_ps_fails(server):
    new = server.push("second release")

    result = server.autodeploy(FAIL_DOCKER="backup.sh|ps -a")

    assert result.returncode == 1
    assert f"not running (status unknown); deploy of {new[:7]} skipped" in server.log()


def test_autodeploy_asks_cron_state_only_after_a_failed_backup(server):
    server.push("second release")

    assert server.autodeploy().returncode == 0

    assert not any(" ps " in c for c in server.calls_list())


def test_autodeploy_exits_immediately_while_lock_is_held(server):
    old = server.head()
    server.push("second release")
    server.state.mkdir()
    with open(server.state / "autodeploy.lock", "w") as held:
        # flock, not lockf: POSIX record locks do not conflict with flock(1).
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = server.autodeploy()

    assert result.returncode == 0
    assert "another run holds the lock" in server.log()
    assert server.calls_list() == []
    assert server.head() == old
    # Not even fetched: the remote-tracking ref still points at the running commit.
    assert git("rev-parse", "origin/main", cwd=server.dir) == old


def test_update_refuses_while_lock_is_held(server):
    server.state.mkdir()
    with open(server.state / "autodeploy.lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = run_script("update.sh", env=server.env())

    assert result.returncode == 1
    assert "another deploy is running" in result.stderr
    assert server.calls_list() == []


def test_autodeploy_does_nothing_when_disabled(server):
    old = server.head()
    server.push("second release")
    server.write_env(AUTODEPLOY="0")

    result = server.autodeploy()

    assert result.returncode == 0
    assert server.calls_list() == []
    assert server.head() == old
    assert server.log() == ""


def test_autodeploy_logs_failed_fetch(server):
    git("remote", "set-url", "origin", str(server.tmp / "missing.git"), cwd=server.dir)

    result = server.autodeploy()

    assert result.returncode == 1
    assert "fetch failed (exit" in server.log()
    assert server.calls_list() == []


def test_update_never_removes_volumes(server):
    for name in ("update.sh", "autodeploy.sh", "lib.sh"):
        text = (DEPLOY / name).read_text()
        assert not re.search(r"compose\S*.*\b(down|rm)\b|--volumes|\s-v\b|volume rm", text), name
    server.push("second release")
    assert server.autodeploy().returncode == 0
    for call in server.calls_list():
        assert not re.search(r"\b(down|rm)\b.*|--volumes|\s-v\b", call.replace("--rm", "")), call


# ---------------------------------------------------------------- static checks


def shellcheck(*paths: Path) -> subprocess.CompletedProcess:
    binary = shutil.which("shellcheck")
    assert binary, "shellcheck missing: it is in backend/requirements-dev.txt (shellcheck-py)"
    return subprocess.run(
        [binary, "-x", *map(str, paths)], cwd=ROOT, capture_output=True, text=True, timeout=120
    )


def test_deploy_scripts_pass_shellcheck():
    assert {p.name for p in SCRIPTS} >= {
        "backup.sh",
        "restore.sh",
        "update.sh",
        "autodeploy.sh",
        "bootstrap.sh",
    }
    result = shellcheck(*SCRIPTS)
    assert result.returncode == 0, result.stdout


def test_shellcheck_reports_a_bad_script(tmp_path):
    bad = tmp_path / "bad.sh"
    bad.write_text("#!/bin/sh\nrm $1\n")
    result = shellcheck(bad)
    assert result.returncode != 0
    assert "SC2086" in result.stdout


LOOP = re.compile(r"\b(while|until|for|sleep|watch)\b|\btail\s+-f\b")


def loop_lines(text: str) -> list[str]:
    code = (re.sub(r"(^|\s)#.*$", "", line) for line in text.splitlines())
    return [line for line in code if LOOP.search(line)]


def test_deploy_scripts_have_no_unbounded_loops():
    for path in SCRIPTS:
        assert loop_lines(path.read_text()) == [], path.name


def test_loop_check_catches_a_loop():
    assert loop_lines("#!/bin/sh\nwhile true; do :; done\n") == ["while true; do :; done"]
    assert loop_lines("# a comment about a for loop\necho ok\n") == []


def compose_config(
    tmp_path: Path, *files: str, env_text: str = "", **env: str
) -> subprocess.CompletedProcess:
    """`env_text` is the .env file Compose interpolates from (empty unless a test needs one)."""
    assert shutil.which("docker"), "docker (CLI with the compose plugin) is required"
    empty_env = tmp_path / "empty.env"
    empty_env.write_text(env_text)
    args = [a for f in files for a in ("-f", f)]
    cmd = ["docker", "compose", "--env-file", str(empty_env), *args, "config", "--format", "json"]
    base = {k: v for k, v in os.environ.items() if k not in {"SECRET_KEY", "TUNNEL_TOKEN"}}
    return subprocess.run(
        cmd, cwd=ROOT, env={**base, **env}, capture_output=True, text=True, timeout=120
    )


SERVER_FILES = ("compose.prod.yml", "deploy/compose.server.yml")
SERVER_ENV = {"SECRET_KEY": "x", "SHARELO_HOST": "s.example.test", "TUNNEL_TOKEN": "tok-123"}


def server_config(tmp_path: Path, env_text: str = "") -> dict:
    result = compose_config(tmp_path, *SERVER_FILES, env_text=env_text, **SERVER_ENV)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["services"]


def test_server_compose_publishes_no_host_port(tmp_path):
    services = server_config(tmp_path)
    assert {"db", "backend", "cron", "cloudflared"} <= set(services)
    assert {name: s.get("ports") for name, s in services.items() if s.get("ports")} == {}


def test_app_and_cron_share_one_receipts_volume(tmp_path):
    """070: the app writes the files; cron erases them and copies them into the backup."""
    services = server_config(tmp_path)
    for name in ("backend", "cron"):
        folder = services[name]["environment"]["RECEIPTS_DIR"]
        (mount,) = (v for v in services[name]["volumes"] if v["target"] == folder)
        assert (mount["type"], mount["source"]) == ("volume", "receipts"), name
    laptop = compose_config(tmp_path, "compose.prod.yml", SECRET_KEY="x")
    assert set(json.loads(laptop.stdout)["volumes"]) == {"pgdata", "receipts"}


def test_a_slow_upload_does_not_take_a_whole_worker():
    """070: threads in both places that start the server."""
    for name in ("compose.prod.yml", "Dockerfile"):
        text = re.sub(r"[\",]+", " ", (ROOT / name).read_text())
        assert re.search(r"--workers\s+2\s+--worker-class\s+gthread\s+--threads\s+4\s", text), name


def test_laptop_compose_still_publishes_8000(tmp_path):
    result = compose_config(tmp_path, "compose.prod.yml", SECRET_KEY="x")
    assert result.returncode == 0, result.stderr
    ports = json.loads(result.stdout)["services"]["backend"]["ports"]
    assert [(p["target"], p["published"]) for p in ports] == [(8000, "8000")]


def test_cloudflared_reads_tunnel_token_from_env(tmp_path):
    tunnel = server_config(tmp_path)["cloudflared"]
    assert tunnel["environment"]["TUNNEL_TOKEN"] == "tok-123"
    assert tunnel["command"][0] == "tunnel" and tunnel["command"][-1] == "run"
    assert "tok-123" not in " ".join(tunnel["command"])
    assert re.fullmatch(r"cloudflare/cloudflared:\d{4}\.\d+\.\d+", tunnel["image"])


def test_server_compose_refuses_missing_tunnel_token(tmp_path):
    env = {k: v for k, v in SERVER_ENV.items() if k != "TUNNEL_TOKEN"}
    result = compose_config(tmp_path, *SERVER_FILES, **env)
    assert result.returncode != 0
    assert "TUNNEL_TOKEN" in result.stderr


def test_server_compose_derives_hosts_from_sharelo_host(tmp_path):
    services = server_config(tmp_path)
    for name in ("backend", "cron"):
        env = services[name]["environment"]
        assert env["ALLOWED_HOSTS"] == "s.example.test", name
        assert env["CSRF_TRUSTED_ORIGINS"] == "https://s.example.test", name
        assert env["HTTPS"] == "1", name
    assert "/var/backups/sharelo" in [v["target"] for v in services["cron"]["volumes"]]


def test_cron_image_builds_supercronic_per_arch():
    cron_stage = (ROOT / "Dockerfile").read_text().split("FROM app AS cron", 1)[1]
    assert "supercronic-linux-${TARGETARCH}" in cron_stage
    for arch in ("AMD64", "ARM64"):
        match = re.search(rf"ARG SUPERCRONIC_SHA256_{arch}=([0-9a-f]+)\n", cron_stage)
        assert match and len(match.group(1)) == 64, arch
    assert "postgresql-client-17" in cron_stage
    # backup.sh sources hc.sh (025): both must be in the image, with restore.sh.
    assert (
        "COPY deploy/backup.sh deploy/restore.sh deploy/verify-backup.sh deploy/hc.sh /app/deploy/"
        in cron_stage
    )


def test_cron_image_starts_supercronic_by_absolute_path():
    """047: as PID 1 supercronic re-executes argv[0]; a bare name resolves against WORKDIR."""
    cron_stage = (ROOT / "Dockerfile").read_text().split("FROM app AS cron", 1)[1]
    cmds = re.findall(r"^CMD (\[.*\])$", cron_stage, re.M)
    assert len(cmds) == 1
    assert json.loads(cmds[0]) == ["/usr/local/bin/supercronic", "/etc/crontab"]


def test_cron_service_runs_under_init(tmp_path):
    """047: Docker's init is PID 1 on the laptop and the server, so supercronic never is."""
    assert server_config(tmp_path)["cron"].get("init") is True
    laptop = compose_config(tmp_path, "compose.prod.yml", SECRET_KEY="x")
    assert laptop.returncode == 0, laptop.stderr
    assert json.loads(laptop.stdout)["services"]["cron"].get("init") is True


def test_systemd_timer_runs_autodeploy_every_10_minutes():
    timer = (DEPLOY / "systemd" / "sharelo-autodeploy.timer").read_text()
    service = (DEPLOY / "systemd" / "sharelo-autodeploy.service").read_text()
    assert "OnCalendar=*:0/10" in timer
    assert "ExecStart=/opt/sharelo/deploy/autodeploy.sh" in service
    assert re.search(r"TimeoutStartSec=\d+min", service)


def test_server_env_example_names_every_key_compose_requires():
    example = (DEPLOY / "env.server.example").read_text()
    keys = {line.split("=", 1)[0] for line in example.splitlines() if re.match(r"^[A-Z_]+=", line)}
    server = yaml.safe_load((DEPLOY / "compose.server.yml").read_text().replace("!reset []", "[]"))
    required = set(re.findall(r"\$\{(\w+):\?", json.dumps(server)))
    assert required <= keys
    assert {"SECRET_KEY", "SHARELO_HOST", "TUNNEL_TOKEN", "BACKUP_REMOTE", "AUTODEPLOY"} <= keys


# ---------------------------------------------------------------- 025: rollback restores the db

MIGRATIONS_BEFORE = "ledger.0001_initial\nledger.0002_x\n"
MIGRATIONS_AFTER = "ledger.0001_initial\nledger.0002_x\nledger.0003_new\n"
RESTORE_CALL = "run --rm --no-deps cron /app/deploy/restore.sh /var/backups/sharelo/predeploy.dump"


def migrated_release(server, marker: str | None = None, **extra: str):
    """A release whose health check fails after it applied one migration."""
    old = server.head()
    new = server.push("migrating release")
    answers = {"migrations": (MIGRATIONS_BEFORE, MIGRATIONS_AFTER)}
    answers["marker"] = (new if marker is None else marker,)
    result = server.autodeploy(FAIL_CURL=".", **server.replies(**answers), **extra)
    return old, new, result


def test_rollback_restores_predeploy_dump_when_release_applied_migrations(server):
    old, new, result = migrated_release(server)

    trace = server.calls_list()
    assert any(RESTORE_CALL in c for c in trace), "the pre-deploy dump was not restored"
    assert result.returncode == 1, result.stdout + result.stderr
    steps = [
        "stop backend cron",
        f'ALTER DATABASE "sharelo" RENAME TO "sharelo_failed_{new[:7]}_',
        'CREATE DATABASE "sharelo" OWNER "sharelo"',
        RESTORE_CALL,
    ]
    positions = [index_of(trace, step) for step in steps]
    assert positions == sorted(positions)
    builds = [i for i, c in enumerate(trace) if c.endswith(" build")]
    assert len(builds) == 2 and positions[-1] < builds[1]  # restore before the old commit restarts
    assert server.head() == old
    log = server.log()
    assert f"migrations applied by {new[:7]}: ledger.0003_new" in log
    assert "restored predeploy dump" in log
    assert f"rolled back {new[:7]}→{old[:7]}: health check failed (curl exit 22)" in log


def test_rollback_refuses_a_predeploy_dump_from_an_earlier_deploy(server):
    earlier = server.head()  # the backup left the previous deploy's predeploy.dump in place
    old, new, result = migrated_release(server, marker=earlier)

    trace = server.calls_list()
    assert [c for c in trace if "restore.sh" in c] == []
    assert not any("stop backend cron" in c for c in trace)
    assert not any("ALTER DATABASE" in c for c in trace)
    assert result.returncode == 2
    assert server.head() == old  # the code rollback still happened
    assert (
        f"restore skipped: predeploy dump not from this deploy (marker {earlier})" in server.log()
    )
    assert "old code runs on the new schema" in server.log()


def test_rollback_refuses_when_predeploy_marker_missing(server):
    # The cron image of the failed release cannot even run `cat`: same as no marker.
    old, _, result = migrated_release(server, FAIL_DOCKER="predeploy.sha")

    assert result.returncode == 2
    assert not any("restore.sh" in c for c in server.calls_list())
    assert "predeploy dump not from this deploy (marker missing)" in server.log()
    assert server.head() == old


def test_rollback_does_not_restore_when_no_migrations_were_applied(server):
    old = server.head()
    new = server.push("broken release")
    replies = server.replies(migrations=(MIGRATIONS_BEFORE, MIGRATIONS_BEFORE), marker=("x",))

    result = server.autodeploy(FAIL_CURL=".", **replies)

    assert result.returncode == 1
    trace = server.calls_list()
    assert not any("stop backend cron" in c or "ALTER DATABASE" in c for c in trace)
    assert not any("restore.sh" in c or "predeploy.sha" in c for c in trace)
    assert f"no migrations applied by {new[:7]}" in server.log()
    assert server.head() == old


def test_rollback_restores_when_migration_state_is_unknown(server):
    _, new, result = migrated_release(server, FAIL_DOCKER="django_migrations")

    assert result.returncode == 1, result.stdout + result.stderr
    assert any(RESTORE_CALL in c for c in server.calls_list())
    assert f"migration state unknown after {new[:7]} failed" in server.log()


def test_rollback_puts_db_back_when_restore_fails(server):
    old, new, result = migrated_release(server, FAIL_DOCKER="restore.sh")

    assert result.returncode == 2
    trace = server.calls_list()
    put_back = index_of(trace, 'RENAME TO "sharelo"')
    assert index_of(trace, 'DROP DATABASE "sharelo"') < put_back
    assert f'ALTER DATABASE "sharelo_failed_{new[:7]}_' in trace[put_back]
    assert put_back < [i for i, c in enumerate(trace) if c.endswith(" build")][1]
    assert server.head() == old
    assert "restore FAILED: restore.sh failed; live database put back" in server.log()


def test_rollback_skips_restore_when_predeploy_dump_unreadable(server):
    old, _, result = migrated_release(server, FAIL_DOCKER="pg_restore --list")

    assert result.returncode == 2
    assert not any("stop backend cron" in c or "ALTER DATABASE" in c for c in server.calls_list())
    assert "restore skipped: predeploy dump is not a readable archive" in server.log()
    assert server.head() == old


def test_autodeploy_takes_a_predeploy_backup(server):
    new = server.push("second release")
    assert server.autodeploy().returncode == 0
    backup_call = next(c for c in server.calls_list() if BACKUP_CALL in c)
    assert f"exec -T -e BACKUP_PREDEPLOY={new} cron /app/deploy/backup.sh" in backup_call


def test_rollback_db_names_match_compose(tmp_path):
    lib = (DEPLOY / "lib.sh").read_text()
    db_env = server_config(tmp_path)["db"]["environment"]
    assert re.search(rf"^DB_USER={db_env['POSTGRES_USER']}$", lib, re.M)
    assert re.search(rf"^DB_NAME={db_env['POSTGRES_DB']}$", lib, re.M)
    assert re.search(r"^CONTAINER_BACKUP_DIR=/var/backups/sharelo$", lib, re.M)


# ---------------------------------------------------------------- 025: pre-deploy dump


@pytest.mark.django_db
def test_backup_predeploy_writes_predeploy_dump(tmp_path):
    result = backup(tmp_path, BACKUP_PREDEPLOY="abc123full")
    assert result.returncode == 0, result.stderr
    folder = tmp_path / "backups"
    assert (folder / "predeploy.sha").read_text() == "abc123full\n"
    listing = subprocess.run(
        ["pg_restore", "--list", str(folder / "predeploy.dump")], capture_output=True, timeout=60
    )
    assert listing.returncode == 0
    assert dumps(tmp_path) == sorted([*todays_pair(), "predeploy.dump", "predeploy.sha"])


@pytest.mark.django_db
def test_nightly_backup_leaves_predeploy_dump_alone(tmp_path):
    names = old_dumps(tmp_path, 16)
    folder = tmp_path / "backups"
    (folder / "predeploy.dump").write_bytes(b"from the last deploy")
    (folder / "predeploy.sha").write_text("oldsha\n")

    assert backup(tmp_path).returncode == 0

    assert (folder / "predeploy.dump").read_bytes() == b"from the last deploy"
    assert (folder / "predeploy.sha").read_text() == "oldsha\n"
    # Retention counts only dated dumps: predeploy.* are neither counted nor removed.
    expected = [*names[-13:], *todays_pair(), "notes.txt"]
    assert dumps(tmp_path) == sorted([*expected, "predeploy.dump", "predeploy.sha"])


@pytest.mark.django_db
@pytest.mark.parametrize(("days", "stays"), [(13, True), (14, False)])
def test_an_old_predeploy_dump_goes_after_the_days_of_the_privacy_page(tmp_path, days, stays):
    folder = tmp_path / "backups"
    folder.mkdir()
    at = time.time() - days * 24 * 3600 - 60
    for name in ("predeploy.dump", "predeploy.sha", "notes.txt"):
        (folder / name).write_text("x")
        os.utime(folder / name, (at, at))
    assert backup(tmp_path).returncode == 0
    left = {"predeploy.dump", "predeploy.sha"} & set(dumps(tmp_path))
    assert left == ({"predeploy.dump", "predeploy.sha"} if stays else set())
    assert (folder / "notes.txt").exists()


def test_predeploy_backup_removes_old_dump_when_pg_dump_fails(tmp_path):
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / "predeploy.dump").write_bytes(b"from the last deploy")
    (folder / "predeploy.sha").write_text("oldsha\n")
    log = tmp_path / "calls.log"
    env = with_stubs(stub_bin(tmp_path, "pg_dump"), clean_env(FAIL_PG_DUMP="."), log)
    env |= {"DATABASE_URL": "postgres://x@localhost/x", "BACKUP_DIR": str(folder)}

    result = run_script("backup.sh", env={**env, "BACKUP_PREDEPLOY": "newsha"})

    assert result.returncode != 0
    assert dumps(tmp_path) == []


# ---------------------------------------------------------------- 025: healthchecks pings


@pytest.fixture
def hc():
    from tests.hc_stub import PingServer

    server = PingServer()
    yield server
    server.close()


@pytest.mark.django_db
def test_backup_pings_start_and_success(tmp_path, hc):
    result = backup(tmp_path, HC_BACKUP_URL=f"{hc.url}/b")
    assert result.returncode == 0, result.stderr
    assert hc.paths() == ["/b/start", "/b"]
    assert f"sharelo-{today()}.dump" in hc.body("/b")


def test_backup_pings_fail_with_reason(tmp_path, hc):
    log = tmp_path / "calls.log"
    env = with_stubs(stub_bin(tmp_path, "pg_dump"), clean_env(FAIL_PG_DUMP="."), log)
    env |= {
        "DATABASE_URL": "postgres://x@localhost/x",
        "BACKUP_DIR": str(tmp_path / "backups"),
        "HC_BACKUP_URL": f"{hc.url}/b",
    }
    result = run_script("backup.sh", env=env)
    assert result.returncode == 1
    assert hc.paths() == ["/b/start", "/b/fail"]
    assert "pg_dump failed" in hc.body("/b/fail")


def test_backup_pings_fail_when_database_url_missing(tmp_path, hc):
    env = clean_env(DATABASE_URL="", BACKUP_DIR=str(tmp_path / "b"), HC_BACKUP_URL=f"{hc.url}/b")
    result = run_script("backup.sh", env=env)
    assert result.returncode == 2  # the script's own exit code survives the ping trap
    assert hc.body("/b/fail") == "DATABASE_URL is missing or empty"


@pytest.mark.django_db
def test_backup_succeeds_when_ping_url_unreachable(tmp_path):
    from tests.hc_stub import closed_port_url

    result = backup(tmp_path, HC_BACKUP_URL=closed_port_url())
    assert result.returncode == 0, result.stderr
    assert dumps(tmp_path) == todays_pair()
    assert "hc ping failed" in result.stderr


@pytest.mark.django_db
def test_backup_ping_that_hangs_is_bounded(tmp_path):
    from tests.hc_stub import SilentServer

    silent = SilentServer()
    try:
        result = backup(tmp_path, HC_BACKUP_URL=silent.url, HC_MAX_TIME="0.2")
    finally:
        silent.close()
    assert result.returncode == 0, result.stderr
    assert dumps(tmp_path) == todays_pair()


@pytest.mark.django_db
def test_backup_does_not_ping_when_url_empty(tmp_path):
    log = tmp_path / "calls.log"
    env = with_stubs(stub_bin(tmp_path, "curl"), clean_env(), log)
    result = backup(tmp_path, PATH=env["PATH"], STUB_LOG=str(log), HC_BACKUP_URL="")
    assert result.returncode == 0, result.stderr
    assert calls(log) == []


HC = "https://hc.example.test/d"


def pings(server) -> list[str]:
    return [c for c in server.calls_list() if c.startswith("curl") and HC in c]


def test_autodeploy_pings_start_and_success_when_it_deploys(server):
    server.write_env(AUTODEPLOY="1", HC_DEPLOY_URL=HC)
    old = server.head()
    new = server.push("second release")

    assert server.autodeploy().returncode == 0

    sent = pings(server)
    assert [c.rsplit(" ", 1)[1] for c in sent] == [f"{HC}/start", HC]
    assert f"deployed {old[:7]}→{new[:7]}" in sent[1]


def test_autodeploy_pings_fail_on_rollback(server):
    server.write_env(AUTODEPLOY="1", HC_DEPLOY_URL=HC)
    server.push("broken release")

    assert server.autodeploy(FAIL_CURL="api/health").returncode == 1

    sent = pings(server)
    assert sent[-1].endswith(f"{HC}/fail")
    assert "rolled back" in sent[-1] and "health check failed" in sent[-1]


def test_autodeploy_pings_fail_when_backup_fails(server):
    server.write_env(AUTODEPLOY="1", HC_DEPLOY_URL=HC)
    server.push("second release")
    assert server.autodeploy(FAIL_DOCKER="backup.sh").returncode == 1
    assert pings(server)[-1].endswith(f"{HC}/fail") and "backup failed" in pings(server)[-1]


def test_autodeploy_does_not_ping_when_nothing_to_deploy(server):
    server.write_env(AUTODEPLOY="1", HC_DEPLOY_URL=HC)
    assert server.autodeploy().returncode == 0
    assert pings(server) == []


def test_autodeploy_deploy_succeeds_when_ping_fails(server):
    server.write_env(AUTODEPLOY="1", HC_DEPLOY_URL=HC)
    old = server.head()
    new = server.push("second release")

    result = server.autodeploy(FAIL_CURL="hc.example.test")

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"deployed {old[:7]}→{new[:7]}" in server.log()
    assert server.head() == new


# ---------------------------------------------------------------- 025: server compose


def test_server_compose_limits_every_service_log(tmp_path):
    services = server_config(tmp_path)
    for name, service in services.items():
        logging = service.get("logging") or {}
        assert logging.get("driver") == "json-file", name
        assert logging.get("options") == {"max-size": "10m", "max-file": "3"}, name


def test_laptop_compose_logging_unchanged(tmp_path):
    result = compose_config(tmp_path, "compose.prod.yml", SECRET_KEY="x")
    assert result.returncode == 0, result.stderr
    services = json.loads(result.stdout)["services"]
    assert {n: s["logging"] for n, s in services.items() if s.get("logging")} == {}


def test_server_compose_sets_rome_time_zone(tmp_path):
    services = server_config(tmp_path)
    for name in ("backend", "cron"):
        env = services[name]["environment"]
        assert (env["TZ"], env["TIME_ZONE"]) == ("Europe/Rome", "Europe/Rome"), name


def test_server_compose_passes_ping_urls_to_cron(tmp_path):
    env_text = "HC_BACKUP_URL=https://hc-ping.com/b\nHC_DAILY_URL=https://hc-ping.com/d\n"
    cron = server_config(tmp_path, env_text)["cron"]["environment"]
    assert cron["HC_BACKUP_URL"] == "https://hc-ping.com/b"
    assert cron["HC_DAILY_URL"] == "https://hc-ping.com/d"


def test_server_compose_trusts_cf_header(tmp_path):
    assert server_config(tmp_path)["backend"]["environment"]["TRUST_CF_HEADER"] == "1"


def test_laptop_compose_does_not_trust_cf_header(tmp_path):
    result = compose_config(tmp_path, "compose.prod.yml", SECRET_KEY="x")
    assert result.returncode == 0, result.stderr
    assert "TRUST_CF_HEADER" not in json.loads(result.stdout)["services"]["backend"]["environment"]


def test_server_compose_passes_registration_open(tmp_path):
    backend = server_config(tmp_path, "REGISTRATION_OPEN=true\n")["backend"]["environment"]
    assert backend["REGISTRATION_OPEN"] == "true"


def test_server_compose_registration_closed_when_unset(tmp_path):
    assert server_config(tmp_path)["backend"]["environment"]["REGISTRATION_OPEN"] == "false"


def test_server_compose_passes_google_client_id(tmp_path):
    env_text = "GOOGLE_CLIENT_ID=abc.apps.googleusercontent.com\n"
    backend = server_config(tmp_path, env_text)["backend"]["environment"]
    assert backend["GOOGLE_CLIENT_ID"] == "abc.apps.googleusercontent.com"


def test_app_image_installs_tzdata():
    app_stage = (ROOT / "Dockerfile").read_text().split("FROM python:3.12-slim AS app", 1)[1]
    app_stage = app_stage.split("FROM app AS cron", 1)[0]
    assert re.search(r"apt-get install -y --no-install-recommends tzdata", app_stage)


SMOKE = ROOT / "scripts" / "cron-smoke.sh"


def test_cron_smoke_refuses_outside_ci(tmp_path):
    """It creates and bind-mounts /var/backups/sharelo on the host: never outside CI (047)."""
    log = tmp_path / "calls.log"
    env = with_stubs(stub_bin(tmp_path, "docker", "sudo"), clean_env(), log)
    env.pop("CI", None)

    result = subprocess.run([str(SMOKE)], env=env, capture_output=True, text=True, timeout=30)

    assert result.returncode == 2
    assert "runs only in CI" in result.stderr
    assert calls(log) == []
