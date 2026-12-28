"""Ticket 068: deploy/move-out.sh and move-in.sh as real processes in a throwaway checkout;
`docker` and `curl` are stubs. The same scripts run with real containers in CI
(scripts/move-rehearsal.sh)."""

import hashlib
import io
import os
import re
import subprocess
import tarfile
from pathlib import Path

import pytest

from tests.deploy_helpers import DEPLOY, ROOT, backup, clean_env, git, run_script, stub_bin
from tests.deploy_helpers import calls as logged
from tests.deploy_helpers import with_stubs as stubbed

SECRETS = {"SECRET_KEY": "marker-secret-key", "TUNNEL_TOKEN": "marker-tunnel-token"}
SECRETS |= {"VAPID_PRIVATE_KEY": "marker-vapid", "BREVO_API_KEY": "marker-brevo"}
RUNNING = "db\nbackend\ncron\ncloudflared\n"
NAME = "sharelo-2026-12-25"


class Mover:
    def __init__(self, server, tmp_path: Path):
        self.server = server
        self.tmp = tmp_path
        self.backups = tmp_path / "host-backups"
        self.backups.mkdir()
        self.hold = server.state / "move-hold"
        self.answers = {"--status running --services": RUNNING, "FROM pg_tables": "0\n"}
        self.answers["du -sb"] = "0\t/var/lib/sharelo-receipts\n"
        said = f"backup: /var/backups/sharelo/{NAME}.dump (4 bytes)\n"
        self.answers["cron /app/deploy/backup\\.sh"] = said
        server.write_env(AUTODEPLOY="1", **SECRETS)
        (self.backups / f"{NAME}.dump").write_bytes(b"dump")
        (self.backups / f"{NAME}.json").write_text("{}")

    def run(self, script: str, *args: str, **extra: str) -> subprocess.CompletedProcess:
        lines = []
        for i, (pattern, text) in enumerate(self.answers.items()):
            reply = self.tmp / f"answer-{i}.txt"
            reply.write_text(text)
            lines.append(f"{pattern}\t{reply}")
        table = self.tmp / "answers.tsv"
        table.write_text("\n".join(lines) + "\n")
        env = self.server.env(HOST_BACKUP_DIR=str(self.backups), STUB_REPLIES=str(table), **extra)
        env.pop("SECRET_KEY", None)  # the runner's own; the scripts read .env
        return run_script(script, *args, env=env)

    def out(self, *args: str, **extra: str):
        return self.run("move-out.sh", *args, **extra)

    def into(self, *args: str, **extra: str):
        return self.run("move-in.sh", *args, **extra)

    def steps(self) -> list[str]:
        """The docker calls that change something, shortened to what they do."""
        words = {
            r"stop cloudflared backend cron$": "stop",
            r"cron /app/deploy/backup\.sh$": "backup",
            r"verify-backup\.sh --exact": "exact check",
            r"verify-backup\.sh --in-place": "check",
            r"restore\.sh": "restore",
            r"manage\.py migrate": "migrate",
            r" up -d --wait db$": "start db",
            r" up -d backend$": "start backend",
            r" up -d$": "start all",
            r" build$": "build",
        }
        found = []
        for call in self.server.calls_list():
            if call.startswith("docker"):
                found += [name for pattern, name in words.items() if re.search(pattern, call)]
        return found

    def package(self) -> Path:
        (path,) = self.backups.glob("sharelo-move-*.tar")
        return path


@pytest.fixture
def mover(server, tmp_path) -> Mover:
    return Mover(server, tmp_path)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---- move out ----


def test_move_out_order(mover):
    result = mover.out()
    assert result.returncode == 0, result.stdout + result.stderr
    assert mover.steps() == ["stop", "backup", "exact check"]  # and never started again
    assert mover.hold.read_text() == "out\n"
    assert f"sha256: {sha(mover.package())}" in result.stdout
    assert mover.package().stat().st_mode & 0o777 == 0o600


def test_package_holds_dump_figures_and_commit(mover):
    assert mover.out().returncode == 0
    with tarfile.open(mover.package()) as tar:
        assert sorted(tar.getnames()) == ["move.txt", f"{NAME}.dump", f"{NAME}.json"]
        text = tar.extractfile("move.txt").read().decode()
    assert text == f"format=2\ncommit={mover.server.head()}\nname={NAME}\n"


@pytest.mark.parametrize("step", ["backup.sh", "verify-backup.sh", "pack"])
def test_move_out_starts_everything_again_when_a_step_fails(mover, step):
    extra = {"FAIL_DOCKER": re.escape(step)}
    if step == "pack":
        extra = {}
        (mover.backups / f"{NAME}.json").unlink()
    result = mover.out(**extra)
    assert result.returncode != 0
    assert mover.steps()[-1] == "start all" and "stop" in mover.steps()
    assert not mover.hold.exists()
    assert list(mover.backups.glob("sharelo-move-*")) == []
    assert "starting the app on this server again" in result.stderr


@pytest.mark.parametrize(
    ("running", "words"),
    [("backend\ncron\n", "db container is not"), ("db\nbackend\n", "cron container is not")],
)
def test_move_out_checks_before_it_stops_anything(mover, running, words):
    mover.answers["--status running --services"] = running
    result = mover.out()
    assert result.returncode == 1 and words in result.stderr
    assert mover.steps() == [] and not mover.hold.exists()


def test_undo_brings_the_old_server_back(mover):
    assert mover.out().returncode == 0
    assert mover.out("--undo").returncode == 0
    assert mover.steps()[-1] == "start all" and not mover.hold.exists()


def test_undo_does_nothing_on_a_server_that_was_not_moved(mover):
    result = mover.out("--undo")
    assert result.returncode == 1 and "nothing to undo" in result.stderr
    assert mover.steps() == []


def test_a_second_move_out_is_refused(mover):
    assert mover.out().returncode == 0
    before = mover.steps()
    assert mover.out().returncode == 1
    assert mover.steps() == before and mover.hold.exists()


@pytest.mark.django_db
def test_package_holds_no_secret(mover, tmp_path):
    """A real dump: the marker values of .env and rclone.conf are nowhere in the package."""
    assert backup(tmp_path).returncode == 0
    (real,) = (tmp_path / "backups").glob("*.dump")
    (mover.backups / f"{NAME}.dump").write_bytes(real.read_bytes())
    (mover.backups / f"{NAME}.json").write_bytes(real.with_suffix(".json").read_bytes())
    (mover.backups / "rclone.conf").write_text("secret_access_key = marker-rclone")
    assert mover.out().returncode == 0

    raw = mover.package().read_bytes()
    unpacked = tmp_path / "unpacked"
    with tarfile.open(mover.package()) as tar:
        tar.extractall(unpacked, filter="data")
    sql = subprocess.run(
        ["pg_restore", "--file", "-", str(unpacked / f"{NAME}.dump")],
        capture_output=True,
        check=True,
    ).stdout
    assert b"ledger_expense" in sql  # it was really unpacked
    contents = [raw, sql, *(p.read_bytes() for p in unpacked.iterdir())]
    for marker in [*SECRETS.values(), "marker-rclone"]:
        assert not any(marker.encode() in content for content in contents), marker


# ---- the hold ----


@pytest.mark.parametrize("state", ["out", "prepared", "restored"])
def test_autodeploy_update_and_registration_do_nothing_while_held(mover, state):
    mover.server.state.mkdir(exist_ok=True)
    mover.hold.write_text(f"{state}\n")
    mover.server.push("a new release")
    assert mover.run("autodeploy.sh").returncode == 0
    assert mover.run("update.sh").returncode == 1
    result = mover.run("registration.sh", "open")
    assert result.returncode == 1
    assert ("--undo" if state == "out" else "move-server.md") in result.stderr
    assert mover.server.calls_list() == []
    assert "REGISTRATION_OPEN" not in (mover.server.dir / ".env").read_text()


# ---- move in ----


RECEIPTS = {f"receipts/{'0' * 8}-0000-0000-0000-{n:012d}.jpg": b"photo %d" % n for n in (1, 2)}


@pytest.mark.parametrize("count", [0, 2])
def test_package_holds_exactly_the_receipts_the_backup_names(mover, count):
    (mover.backups / "receipts").mkdir()
    named = dict(list(RECEIPTS.items())[:count])
    for name, data in {**RECEIPTS, "receipts/unnamed.txt": b"x"}.items():
        (mover.backups / name).write_bytes(data)
    listed = "".join(f"{Path(n).name}\n" for n in named)
    mover.answers["receipt_files list"] = listed
    result = mover.out()
    assert result.returncode == 0, result.stderr
    with tarfile.open(mover.package()) as tar:
        got = {m.name: tar.extractfile(m).read() for m in tar if m.name.startswith("receipts")}
    assert got == named


@pytest.mark.parametrize("line", ["../rclone.conf", "receipts/x.jpg", "Pulling cron"])
def test_a_list_with_another_name_in_it_is_refused(mover, line):
    (mover.backups / "rclone.conf").write_text("secret")
    mover.answers["receipt_files list"] = f"{line}\n"
    result = mover.out()
    assert result.returncode == 1 and "not readable" in result.stderr
    assert mover.steps()[-1] == "start all" and not mover.hold.exists()


@pytest.mark.parametrize(("size", "code"), [("0", 0), (str(10**18), 1), ("", 1)])
def test_move_out_counts_the_receipt_files_in_the_free_space(mover, size, code):
    mover.answers["du -sb"] = f"{size}\t/var/lib/sharelo-receipts\n"
    result = mover.out()
    assert result.returncode == code, result.stderr
    if code:
        assert mover.steps() == []


def test_move_in_puts_the_receipts_in_place_before_the_check(mover):
    path = make_package(mover, number=2, more=RECEIPTS)
    result = mover.into(str(path), sha(path))
    assert result.returncode == 0, result.stderr
    for name, data in RECEIPTS.items():
        assert (mover.backups / "move-in" / name).read_bytes() == data
    ran = [c for c in mover.server.calls_list() if " cron " in c]
    assert [
        w for c in ran for w in ("restore.sh", "receipt_files restore", "--in-place") if w in c
    ][:3] == ["restore.sh", "receipt_files restore", "--in-place"]


def test_move_in_starts_nothing_when_a_receipt_is_missing(mover):
    path = make_package(mover, number=2)
    result = mover.into(str(path), sha(path), FAIL_DOCKER="receipt_files restore")
    assert result.returncode == 1 and "receipt files are not complete" in result.stderr
    assert mover.steps() == ["start db", "restore"]


def make_package(
    mover, commit: str | None = None, extra: str = "", number: int = 1, more: dict | None = None
) -> Path:
    path = mover.tmp / "arrived.tar"
    move = f"format={number}\ncommit={commit or mover.server.head()}\nname={NAME}\n{extra}"
    with tarfile.open(path, "w") as tar:
        for name, data in {
            f"{NAME}.dump": b"dump",
            f"{NAME}.json": b"{}",
            "move.txt": move.encode(),
            **(more or {}),
        }.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


def test_prepare_builds_and_starts_nothing(mover):
    result = mover.into("--prepare")
    assert result.returncode == 0, result.stderr
    assert mover.steps() == ["build"] and mover.hold.read_text() == "prepared\n"


def test_prepare_refuses_a_server_that_already_runs(mover):
    (mover.server.dir / ".release.env").write_text("SHARELO_COMMIT=x\n")
    result = mover.into("--prepare")
    assert result.returncode == 1 and "already started" in result.stderr
    assert not mover.hold.exists()


def test_move_in_order(mover):
    path = make_package(mover)
    result = mover.into(str(path), sha(path))
    assert result.returncode == 0, result.stdout + result.stderr
    assert mover.steps() == ["start db", "restore", "check", "migrate", "start backend"]
    started = [c for c in mover.server.calls_list() if " up " in c]
    assert not any("cloudflared" in c or c.endswith(("cron", " up -d")) for c in started)
    assert mover.hold.read_text() == "restored\n"
    assert (mover.backups / "move-in" / f"{NAME}.dump").read_bytes() == b"dump"
    assert mover.server.head()[:7] in (mover.server.dir / ".release.env").read_text()


def test_move_in_builds_the_version_of_the_package(mover):
    old = mover.server.head()
    mover.server.push("newer release")
    git("pull", "-q", cwd=mover.server.dir)
    assert mover.server.head() != old
    path = make_package(mover, commit=old)
    assert mover.into(str(path), sha(path)).returncode == 0
    assert mover.server.head() == old
    assert mover.steps()[:3] == ["start db", "build", "restore"]


def test_move_in_refuses_a_wrong_sha256(mover):
    path = make_package(mover)
    result = mover.into(str(path), "0" * 64)
    assert result.returncode == 1 and "SHA-256" in result.stderr
    assert mover.server.calls_list() == []


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"SECRET_KEY": ""}, "SECRET_KEY is empty"),
        ({"TUNNEL_TOKEN": ""}, "TUNNEL_TOKEN is empty"),
        ({"SHARELO_HOST": "sharelo.example.com"}, "SHARELO_HOST is empty or the example"),
    ],
)
def test_move_in_refuses_a_missing_or_example_value(mover, change, words):
    # The last line of a key wins, as in Compose.
    mover.server.write_env(**{**SECRETS, **change})
    path = make_package(mover)
    result = mover.into(str(path), sha(path))
    assert result.returncode == 1 and words in result.stderr
    assert mover.server.calls_list() == []


def test_move_in_refuses_a_database_with_tables(mover):
    mover.answers["FROM pg_tables"] = "41\n"
    path = make_package(mover)
    result = mover.into(str(path), sha(path))
    assert result.returncode == 1 and "already has 41 tables" in result.stderr
    assert mover.steps() == ["start db"]


def test_move_in_refuses_a_package_naming_other_files(mover):
    path = make_package(mover, commit="main; reboot")
    result = mover.into(str(path), sha(path))
    assert result.returncode == 1 and "does not say what it holds" in result.stderr
    assert mover.server.calls_list() == []


def test_move_in_stops_before_migrate_when_the_check_fails(mover):
    path = make_package(mover)
    result = mover.into(str(path), sha(path), FAIL_DOCKER="--in-place")
    assert result.returncode == 1 and "nothing was started" in result.stderr
    assert mover.steps() == ["start db", "restore", "check"]
    assert mover.hold.read_text() == "prepared\n"  # so --go-live is refused too
    assert mover.into("--go-live").returncode == 1


# ---- go live ----


def restored(mover) -> Mover:
    mover.server.state.mkdir(exist_ok=True)
    mover.hold.write_text("restored\n")
    return mover


def test_go_live_starts_the_tunnel_after_530(mover):
    restored(mover).answers["http_code"] = "530"
    result = mover.into("--go-live")
    assert result.returncode == 0, result.stdout + result.stderr
    assert mover.steps() == ["start all"] and not mover.hold.exists()


@pytest.mark.parametrize("code", ["200", "301", "404", "502", "503"])
def test_go_live_refuses_while_the_old_server_answers(mover, code):
    """502 too: a tunnel that is connected while its app is stopped answers that."""
    restored(mover).answers["http_code"] = code
    result = mover.into("--go-live")
    assert result.returncode == 1 and f"answered {code}, not 530" in result.stderr
    assert mover.steps() == [] and mover.hold.exists()


def test_go_live_refuses_when_nothing_answers(mover):
    result = restored(mover).into("--go-live", FAIL_CURL="http_code")
    assert result.returncode == 1 and "does not answer at all" in result.stderr
    assert mover.steps() == [] and mover.hold.exists()


# ---- rehearsal and guide ----


@pytest.mark.parametrize("half", ["out", "in"])
def test_move_rehearsal_refuses_outside_ci(tmp_path, half):
    log = tmp_path / "calls.log"
    env = stubbed(stub_bin(tmp_path, "docker", "sudo"), clean_env(), log)
    env.pop("CI", None)
    script = ROOT / "scripts" / "move-rehearsal.sh"
    result = subprocess.run([str(script), half], env=env, capture_output=True, text=True)
    assert result.returncode == 2 and "runs only in CI" in result.stderr
    assert logged(log) == []


@pytest.mark.reads_docs
def test_guide_names_every_secret_that_is_not_in_the_package():
    guide = (ROOT / "docs" / "move-server.md").read_text()
    example = (DEPLOY / "env.server.example").read_text()
    empty = re.findall(r"^([A-Z_]+)=$", example, re.M)
    assert {"SECRET_KEY", "TUNNEL_TOKEN", "VAPID_PRIVATE_KEY"} <= set(empty)
    for name in [*empty, "rclone.conf"]:
        assert f"`{name}`" in guide, name


@pytest.mark.reads_docs
def test_guide_commands_exist():
    guide = (ROOT / "docs" / "move-server.md").read_text()
    for script in set(re.findall(r"deploy/([a-z-]+\.sh)", guide)):
        assert os.access(DEPLOY / script, os.X_OK), script
    for flag in ("--undo", "--prepare", "--go-live"):
        assert flag in guide
