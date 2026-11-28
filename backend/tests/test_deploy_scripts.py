"""deploy/*.sh driven as real processes (ticket 024).

Backups use the real pg_dump/pg_restore against Postgres. Auto-deploy uses real throwaway git
repositories (a bare origin and a clone as the server checkout), so fetch, rev-parse and the
rollback checkout are real; only `docker` and `curl` are stubs that log their argv.
"""

import datetime
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
import yaml
from django.db import connection

from ledger.models import Category, Group, Member
from ledger.services.balances import record_settlement
from ledger.services.expenses import create_expense

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy"
BACKEND = ROOT / "backend"
SCRIPTS = sorted(DEPLOY.glob("*.sh"))

# Every name a script reads from the process env before .env: none may leak in from the runner.
LEAKY = {"SHARELO_HOST", "AUTODEPLOY", "DEPLOY_BRANCH", "SHARELO_DIR", "SHARELO_LOCK_HELD"}
LEAKY |= {"BACKUP_REMOTE", "BACKUP_DIR", "BACKUP_KEEP", "STATE_DIR", "LOG_FILE", "E2E"}

STUB = r"""#!/bin/sh
# Test stub: logs its argv; fails when FAIL_<NAME> (a regex) matches the arguments, at most
# FAIL_<NAME>_TIMES times (0 = always), with exit STUB_EXIT_<NAME> (default 1).
name=$(basename "$0" | tr a-z- A-Z_)
echo "$(basename "$0") $*" >>"$STUB_LOG"
eval "pat=\${FAIL_${name}:-}"
[ -n "$pat" ] || exit 0
printf '%s\n' "$*" | grep -Eq -- "$pat" || exit 0
count_file="$STUB_LOG.$name.count"
n=$(( $(cat "$count_file" 2>/dev/null || echo 0) + 1 ))
echo "$n" >"$count_file"
eval "times=\${FAIL_${name}_TIMES:-0}"
if [ "$times" -gt 0 ] && [ "$n" -gt "$times" ]; then exit 0; fi
eval "code=\${STUB_EXIT_${name}:-1}"
exit "$code"
"""


def clean_env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in LEAKY}
    return {**env, **extra}


def stub_bin(tmp_path: Path, *names: str) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name in names:
        path = bin_dir / name
        path.write_text(STUB)
        path.chmod(0o755)
    return bin_dir


def with_stubs(bin_dir: Path, env: dict[str, str], log: Path) -> dict[str, str]:
    return {**env, "PATH": f"{bin_dir}:{env['PATH']}", "STUB_LOG": str(log)}


def run_script(name: str, *args: str, env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(DEPLOY / name), *args], env=env, capture_output=True, text=True, timeout=120
    )


def calls(log: Path) -> list[str]:
    return log.read_text().splitlines() if log.exists() else []


def db_url(name: str) -> str:
    s = connection.settings_dict
    port = s.get("PORT") or 5432
    return f"postgres://{s['USER']}:{s['PASSWORD']}@{s['HOST'] or 'localhost'}:{port}/{name}"


def source_url() -> str:
    return db_url(connection.settings_dict["NAME"])


# ---------------------------------------------------------------- backup and restore


@pytest.fixture
def fresh_db():
    """An empty sibling database, dropped afterwards; the pytest database is never dropped."""
    name = f"{connection.settings_dict['NAME']}_restore"
    admin = db_url(connection.settings_dict["NAME"])
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{name}"')
    yield db_url(name)
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def seed_group() -> Group:
    group = Group.objects.create(name="Rome", currency="EUR")
    ann, ben, cy = (Member.objects.create(group=group, display_name=n) for n in ("A", "B", "C"))
    cat = Category.objects.get(name="Groceries")
    day = datetime.date(2026, 10, 1)
    for i, (payer, amount) in enumerate([(ann, 3000), (ben, 1200), (ann, 999), (cy, 450)]):
        third = amount // 3
        create_expense(
            group,
            description=f"e{i}",
            amount_cents=amount,
            currency="EUR",
            date=day,
            category=cat,
            payers={payer.id: amount},
            splits={ann.id: amount - 2 * third, ben.id: third, cy.id: third},
            split_type="equal",
        )
    create_expense(
        group,
        description="foreign",
        amount_cents=909,
        currency="EUR",
        date=day,
        category=cat,
        payers={ben.id: 909},
        splits={ann.id: 909},
        split_type="full_for_other",
        original_amount_cents=1000,
        original_currency="USD",
        rate_used=Decimal("0.90900000"),
    )
    record_settlement(group, ben, ann, 700, day)
    return group


FIGURES = (
    "import django, json; django.setup()\n"
    "from ledger.models import Expense, Group\n"
    "from ledger.services.balances import net_balances\n"
    "g = Group.objects.filter(id={gid}).first()\n"
    "nets = {{str(k): v for k, v in net_balances(g).items()}} if g else {{}}\n"
    "print(json.dumps({{'expenses': Expense.objects.count(), 'nets': nets}}))\n"
)


def figures(url: str, group_id: int) -> dict:
    """Expense count and net balances as the app computes them, against any database."""
    result = subprocess.run(
        [sys.executable, "-c", FIGURES.format(gid=group_id)],
        cwd=BACKEND,
        env=clean_env(DJANGO_SETTINGS_MODULE="sharelo.settings", DATABASE_URL=url),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def backup(tmp_path: Path, **extra: str) -> subprocess.CompletedProcess:
    env = clean_env(DATABASE_URL=source_url(), BACKUP_DIR=str(tmp_path / "backups"), **extra)
    return run_script("backup.sh", env=env)


def dumps(tmp_path: Path) -> list[str]:
    return sorted(p.name for p in (tmp_path / "backups").iterdir())


def today() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d")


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
    assert dumps(tmp_path) == [f"sharelo-{today()}.dump"]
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
    assert dumps(tmp_path) == [f"sharelo-{today()}.dump"]


@pytest.mark.django_db
def test_backup_copies_to_remote_when_set(tmp_path):
    log = tmp_path / "calls.log"
    env = with_stubs(stub_bin(tmp_path, "rclone"), clean_env(), log)
    result = backup(tmp_path, PATH=env["PATH"], STUB_LOG=str(log), BACKUP_REMOTE="r2:x")
    assert result.returncode == 0, result.stderr
    file = tmp_path / "backups" / f"sharelo-{today()}.dump"
    assert calls(log) == [f"rclone copy {file} r2:x"]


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
    assert dumps(tmp_path) == sorted([*names[-13:], f"sharelo-{today()}.dump", "notes.txt"])


@pytest.mark.django_db
def test_backup_keeps_all_when_fewer_than_14(tmp_path):
    names = old_dumps(tmp_path, 3)
    assert backup(tmp_path).returncode == 0
    assert dumps(tmp_path) == sorted([*names, f"sharelo-{today()}.dump", "notes.txt"])


def test_backup_refuses_empty_database_url(tmp_path):
    env = clean_env(DATABASE_URL="", BACKUP_DIR=str(tmp_path / "backups"))
    result = run_script("backup.sh", env=env)
    assert result.returncode == 2
    assert "DATABASE_URL" in result.stderr


# ---------------------------------------------------------------- auto-deploy


GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.test",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.test",
}


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=clean_env(**GIT_IDENTITY),
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout.strip()


class Server:
    """A bare origin, a seed clone that pushes releases, and the server's own checkout."""

    def __init__(self, tmp_path: Path):
        self.tmp = tmp_path
        self.origin = tmp_path / "origin.git"
        self.seed = tmp_path / "seed"
        self.dir = tmp_path / "server"
        self.state = tmp_path / "state"
        self.log_file = tmp_path / "log" / "deploy.log"
        self.calls = tmp_path / "calls.log"
        git("init", "-q", "--bare", "-b", "main", str(self.origin), cwd=tmp_path)
        git("clone", "-q", str(self.origin), str(self.seed), cwd=tmp_path)
        self.push("first release")
        git("clone", "-q", str(self.origin), str(self.dir), cwd=tmp_path)
        self.write_env(AUTODEPLOY="1")
        self.bin = stub_bin(tmp_path, "docker", "curl")

    def push(self, message: str) -> str:
        (self.seed / "release.txt").write_text(message)
        git("add", "release.txt", cwd=self.seed)
        git("commit", "-q", "-m", message, cwd=self.seed)
        git("push", "-q", "origin", "HEAD:main", cwd=self.seed)
        return git("rev-parse", "HEAD", cwd=self.seed)

    def write_env(self, **values: str) -> None:
        lines = ["SHARELO_HOST=sharelo.example.test", *(f"{k}={v}" for k, v in values.items())]
        (self.dir / ".env").write_text("\n".join(lines) + "\n")

    def head(self) -> str:
        return git("rev-parse", "HEAD", cwd=self.dir)

    def env(self, **extra: str) -> dict[str, str]:
        base = clean_env(
            SHARELO_DIR=str(self.dir),
            STATE_DIR=str(self.state),
            LOG_FILE=str(self.log_file),
            STUB_EXIT_CURL="22",
            **GIT_IDENTITY,
            **extra,
        )
        return with_stubs(self.bin, base, self.calls)

    def autodeploy(self, **extra: str) -> subprocess.CompletedProcess:
        return run_script("autodeploy.sh", env=self.env(**extra))

    def log(self) -> str:
        return self.log_file.read_text() if self.log_file.exists() else ""

    def calls_list(self) -> list[str]:
        return calls(self.calls)


@pytest.fixture
def server(tmp_path):
    return Server(tmp_path)


BACKUP_CALL = "exec -T cron /app/deploy/backup.sh"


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
    assert any("curl" in c and "https://sharelo.example.test/api/me" in c for c in trace)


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
    old = server.head()
    new = server.push("second release")

    result = server.autodeploy(FAIL_DOCKER="backup.sh")

    assert result.returncode == 1
    assert server.head() == old
    assert not any(" build" in c for c in server.calls_list())
    assert f"backup failed (exit 1); deploy of {new[:7]} skipped" in server.log()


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


def compose_config(tmp_path: Path, *files: str, **env: str) -> subprocess.CompletedProcess:
    assert shutil.which("docker"), "docker (CLI with the compose plugin) is required"
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("")
    args = [a for f in files for a in ("-f", f)]
    cmd = ["docker", "compose", "--env-file", str(empty_env), *args, "config", "--format", "json"]
    base = {k: v for k, v in os.environ.items() if k not in {"SECRET_KEY", "TUNNEL_TOKEN"}}
    return subprocess.run(
        cmd, cwd=ROOT, env={**base, **env}, capture_output=True, text=True, timeout=120
    )


SERVER_FILES = ("compose.prod.yml", "deploy/compose.server.yml")
SERVER_ENV = {"SECRET_KEY": "x", "SHARELO_HOST": "s.example.test", "TUNNEL_TOKEN": "tok-123"}


def server_config(tmp_path: Path) -> dict:
    result = compose_config(tmp_path, *SERVER_FILES, **SERVER_ENV)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["services"]


def test_server_compose_publishes_no_host_port(tmp_path):
    services = server_config(tmp_path)
    assert {"db", "backend", "cron", "cloudflared"} <= set(services)
    assert {name: s.get("ports") for name, s in services.items() if s.get("ports")} == {}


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
    assert "COPY deploy/backup.sh deploy/restore.sh /app/deploy/" in cron_stage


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
