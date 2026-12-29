"""Shared by the tests that run deploy/*.sh as real processes (024, 068): stubs for docker, curl
and friends that log their arguments, a clean environment, a throwaway server checkout."""

import datetime
import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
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
LEAKY |= {"BACKUP_PREDEPLOY", "HC_BACKUP_URL", "HC_DEPLOY_URL", "HC_DAILY_URL", "HC_MAX_TIME"}
LEAKY |= {"RCLONE_CONFIG", "VERIFY_DB", "VERIFY_LOG", "HOST_BACKUP_DIR"}
LEAKY |= {"REGISTRATION_OPEN", "TIME_ZONE", "TRUST_CF_HEADER", "GOOGLE_CLIENT_ID"}

STUB = r"""#!/bin/sh
# Test stub: logs its argv; fails when FAIL_<NAME> (a regex) matches the arguments, at most
# FAIL_<NAME>_TIMES times (0 = always), with exit STUB_EXIT_<NAME> (default 1).
# STUB_REPLIES: a file of "regex<TAB>first file<TAB>later file" lines; the first line whose
# regex matches the arguments prints its first file on the first match, the later file after.
name=$(basename "$0" | tr a-z- A-Z_)
echo "$(basename "$0") $*" >>"$STUB_LOG"
if [ -n "${STUB_REPLIES:-}" ] && [ -f "$STUB_REPLIES" ]; then
  hit=$(printf '%s\n' "$*" | awk -F'\t' \
    'NR==FNR {args=$0; next} args ~ $1 {print FNR "\t" $2 "\t" $3; exit}' - "$STUB_REPLIES")
  if [ -n "$hit" ]; then
    line=$(printf '%s' "$hit" | cut -f1)
    first=$(printf '%s' "$hit" | cut -f2)
    later=$(printf '%s' "$hit" | cut -f3)
    seen="$STUB_LOG.reply.$line"
    k=$(( $(cat "$seen" 2>/dev/null || echo 0) + 1 ))
    echo "$k" >"$seen"
    if [ "$k" -gt 1 ] && [ -n "$later" ]; then cat "$later"; else cat "$first"; fi
  fi
fi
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


def todays_pair() -> list[str]:
    """What one good backup leaves: the dump and the figures taken with it (068)."""
    return [f"sharelo-{today()}.dump", f"sharelo-{today()}.json"]


def today() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d")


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

    def replies(self, **answers: tuple[str, ...]) -> dict[str, str]:
        """Docker stub answers, keyed: migrations=(before, after), marker=(sha,), cron_state."""
        patterns = {
            "cron_state": r"ps -a --format \{\{\.State\}\} cron$",
            "migrations": r"exec -T db psql .*django_migrations",
            "marker": r"run --rm --no-deps cron cat /var/backups/sharelo/predeploy\.sha",
        }
        lines = []
        for key, texts in answers.items():
            files = []
            for i, text in enumerate(texts):
                f = self.tmp / f"reply-{key}-{i}.txt"
                f.write_text(text)
                files.append(str(f))
            lines.append("\t".join([patterns[key], *files]))
        path = self.tmp / "replies.tsv"
        path.write_text("\n".join(lines) + "\n")
        return {"STUB_REPLIES": str(path)}

    def autodeploy(self, **extra: str) -> subprocess.CompletedProcess:
        return run_script("autodeploy.sh", env=self.env(**extra))

    def log(self) -> str:
        return self.log_file.read_text() if self.log_file.exists() else ""

    def calls_list(self) -> list[str]:
        return calls(self.calls)


@pytest.fixture
def server(tmp_path):
    return Server(tmp_path)
