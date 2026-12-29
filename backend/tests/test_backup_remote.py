"""Ticket 079: the copy of the backups off the server. The real rclone, in the version of the
server, with a folder as the remote; the watch over it is in test_backup_watch.py."""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from tests.deploy_helpers import (
    DEPLOY,
    ROOT,
    backup,
    calls,
    clean_env,
    dumps,
    stub_bin,
    today,
    todays_pair,
    with_stubs,
)
from tests.test_receipt_backups import names, pool, rows  # noqa: F401

INSTALLER = DEPLOY / "install-rclone.sh"

# Runs the real rclone, writes down its arguments, and after a `copy` does something to the remote.
WRAPPER = """#!{python}
import os, pathlib, subprocess, sys
with open({log!r}, "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
code = subprocess.run([{real!r}, *sys.argv[1:]]).returncode
if sys.argv[1] == "copy":
    for path in pathlib.Path({remote!r}).glob({pattern!r}):
        {action}
sys.exit(code)
"""
DAMAGE = (
    "at = path.stat(); raw = bytearray(path.read_bytes()); raw[len(raw) // 2] ^= 1; "
    "path.write_bytes(raw); os.utime(path, ns=(at.st_atime_ns, at.st_mtime_ns))"
)


@pytest.fixture(autouse=True)
def real_rclone() -> str:
    """Never skipped: without the real program these tests would prove nothing."""
    pinned = re.search(r"^version=(\S+)$", INSTALLER.read_text(), re.M).group(1)
    path = shutil.which("rclone")
    assert path, "rclone is missing: run deploy/install-rclone.sh as root"
    out = subprocess.run([path, "version"], capture_output=True, text=True, timeout=30).stdout
    assert out.split("\n")[0] == f"rclone v{pinned}", "run deploy/install-rclone.sh as root"
    return path


@pytest.fixture
def remote(tmp_path) -> Path:
    folder = tmp_path / "offsite"
    folder.mkdir()
    return folder


def wrapped(tmp_path: Path, remote: Path, pattern: str = "none", action: str = "pass") -> dict:
    """The env for backup(): `action` happens to the files `pattern` right after each copy."""
    folder = tmp_path / "wrap"
    folder.mkdir(exist_ok=True)
    fake = folder / "rclone"
    fake.write_text(
        WRAPPER.format(
            python=sys.executable,
            log=str(tmp_path / "rclone.log"),
            real=shutil.which("rclone"),
            remote=str(remote),
            pattern=pattern,
            action=action,
        )
    )
    fake.chmod(0o755)
    return {"PATH": f"{folder}:{os.environ['PATH']}", "BACKUP_REMOTE": str(remote)}


def damage(path: Path) -> None:
    """One byte, with the same size and time: what a plain `rclone copy` does not see."""
    at = path.stat()
    raw = bytearray(path.read_bytes())
    raw[len(raw) // 2] ^= 1
    path.write_bytes(raw)
    os.utime(path, ns=(at.st_atime_ns, at.st_mtime_ns))


# ---- the comparison ----


@pytest.mark.django_db
def test_a_copy_that_differs_is_reported_as_failed(tmp_path, remote):
    """KEY 2."""
    result = backup(tmp_path, **wrapped(tmp_path, remote, "*.dump", DAMAGE))
    assert result.returncode == 1, result.stdout
    name = f"sharelo-{today()}.dump"
    assert f"the copy of {name} at {remote} differs" in result.stderr
    assert f"local copy kept at {tmp_path / 'backups' / name}" in result.stderr
    assert "copied" not in result.stdout
    # The copy really was made, and really is wrong.
    assert (remote / name).read_bytes() != (tmp_path / "backups" / name).read_bytes()


@pytest.mark.django_db
def test_figures_that_differ_are_reported_as_failed(tmp_path, remote):
    result = backup(tmp_path, **wrapped(tmp_path, remote, "*.json", DAMAGE))
    assert result.returncode == 1, result.stdout
    assert f"the copy of sharelo-{today()}.json at {remote} differs" in result.stderr


@pytest.mark.django_db
def test_a_missing_copy_is_reported_as_failed(tmp_path, remote):
    result = backup(tmp_path, **wrapped(tmp_path, remote, "*.dump", "path.unlink()"))
    assert result.returncode == 1, result.stdout
    assert f"the copy of sharelo-{today()}.dump at {remote} is missing" in result.stderr


@pytest.mark.django_db
def test_a_copy_that_cannot_be_read_back_is_reported_as_failed(tmp_path, remote):
    """The remote answers the copy and then is gone: neither the same nor different."""
    wrong = "path.unlink(); path.parent.rmdir(); path.parent.write_text('no folder')"
    result = backup(tmp_path, **wrapped(tmp_path, remote, "*.dump", wrong))
    assert result.returncode == 1, result.stdout
    assert f"at {remote} could not be read back" in result.stderr


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_a_good_copy_says_copied_and_checked(tmp_path, remote, rows, pool):  # noqa: F811
    old = tmp_path / "backups" / "sharelo-2025-01-01.dump"
    old.parent.mkdir()
    old.write_text("old")
    (remote / "sharelo-2024-12-01.dump").write_text("older, only there")

    result = backup(tmp_path, **wrapped(tmp_path, remote))

    assert result.returncode == 0, result.stderr
    assert re.fullmatch(
        rf"backup: \S+/sharelo-{today()}\.dump \(\d+ bytes\), copied and checked: "
        rf"{re.escape(str(remote))}, 3 receipts, 3 new",
        result.stdout.strip().splitlines()[-1],
    )
    assert "ERROR" not in result.stderr
    here = {n: (tmp_path / "backups" / n).read_bytes() for n in todays_pair()}
    there = {p.name: p.read_bytes() for p in remote.iterdir() if p.is_file()}
    assert there == {**here, "sharelo-2024-12-01.dump": b"older, only there"}
    assert names(remote / "receipts") == names(pool) != []
    for name in names(pool):
        assert (remote / "receipts" / name).read_bytes() == (pool / name).read_bytes()
    # Read back in full: today's two files only, never the 14 days or the receipts.
    read_back = [c.split()[-2] for c in calls(tmp_path / "rclone.log") if "--download" in c]
    assert read_back == [str(tmp_path / "backups" / n) for n in todays_pair()]


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_a_damaged_older_copy_with_the_same_size_and_time_is_replaced(
    tmp_path,
    remote,
    rows,  # noqa: F811
    pool,  # noqa: F811
):
    assert backup(tmp_path, BACKUP_REMOTE=str(remote)).returncode == 0
    name = names(pool)[0]
    damage(remote / "receipts" / name)
    assert (remote / "receipts" / name).read_bytes() != (pool / name).read_bytes()
    result = backup(tmp_path, BACKUP_REMOTE=str(remote))
    assert result.returncode == 0, result.stderr
    assert (remote / "receipts" / name).read_bytes() == (pool / name).read_bytes()


# ---- a problem there costs nothing here ----


@pytest.mark.django_db
@pytest.mark.parametrize("how", ["copy fails", "copy differs"])
def test_a_failing_remote_leaves_the_backup_and_its_rotation_alone(tmp_path, remote, how):
    folder = tmp_path / "backups"
    folder.mkdir()
    old = {f"sharelo-2025-01-{d:02d}.dump": f"day {d}" for d in range(1, 17)}
    for name, text in old.items():
        (folder / name).write_text(text)
    env = wrapped(tmp_path, remote, "*.dump", DAMAGE)
    if how == "copy fails":
        env["BACKUP_REMOTE"] = "nowhere:bucket"

    result = backup(tmp_path, **env)

    assert result.returncode == 1
    assert ("rclone copy to nowhere:bucket failed" in result.stderr) == (how == "copy fails")
    kept = sorted(old)[-13:]
    assert dumps(tmp_path) == sorted([*kept, *todays_pair()])
    assert {n: (folder / n).read_text() for n in kept} == {n: old[n] for n in kept}
    dump, figures = (folder / n for n in todays_pair())
    taken = json.loads(figures.read_text())
    assert hashlib.sha256(dump.read_bytes()).hexdigest() in json.dumps(taken)


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_a_receipt_copy_that_differs_fails_the_night_but_not_a_deploy(
    tmp_path,
    remote,
    rows,  # noqa: F811
    pool,  # noqa: F811
):
    env = wrapped(tmp_path, remote, "receipts/*.jpg", DAMAGE)
    words = f"the copy of receipts at {remote}/receipts differs"
    night = backup(tmp_path, **env)
    assert night.returncode == 1
    assert words in night.stderr and "the database backup is fine" in night.stderr
    assert (remote / f"sharelo-{today()}.dump").exists()

    deploy = backup(tmp_path, BACKUP_PREDEPLOY="abc", **env)
    assert deploy.returncode == 0, deploy.stderr
    assert words in deploy.stderr


@pytest.mark.django_db
def test_the_ping_holds_no_line_of_rclone(tmp_path):
    """rclone's own lines name the endpoint, which on R2 holds the account id."""
    config = tmp_path / "rclone.conf"
    config.write_text(
        "[r2]\ntype = s3\nprovider = Cloudflare\naccess_key_id = a\nsecret_access_key = b\n"
        "endpoint = http://127.0.0.1:9\nno_check_bucket = true\n"
    )
    log = tmp_path / "calls.log"
    stubs = with_stubs(stub_bin(tmp_path, "curl"), clean_env(), log)
    result = backup(
        tmp_path,
        PATH=stubs["PATH"],
        STUB_LOG=str(log),
        HC_BACKUP_URL="https://hc.example.test/x",
        BACKUP_REMOTE="r2:bucket",
        RCLONE_CONFIG=str(config),
        RCLONE_RETRIES="1",
        RCLONE_LOW_LEVEL_RETRIES="1",
    )
    assert result.returncode == 1
    assert "127.0.0.1:9" in result.stderr  # the log does say why
    (ping,) = [c for c in calls(log) if c.endswith("/fail")]
    assert "rclone copy to r2:bucket failed; local copy kept at" in ping
    assert "127.0.0.1" not in ping


# ---- one pinned rclone ----


def install(tmp_path: Path, script: Path, arch: str) -> tuple[subprocess.CompletedProcess, list]:
    """The installer with a `curl` that delivers other bytes and a `dpkg` that only writes down."""
    bin_dir = stub_bin(tmp_path, "dpkg")
    curl = bin_dir / "curl"
    curl.write_text(
        '#!/bin/sh\necho "curl $*" >>"$STUB_LOG"\nout=""\n'
        '[ "$1" = "-fsSL" ] && out=$7\nprintf package >"$out"\n'
    )
    curl.chmod(0o755)
    log = tmp_path / "install.log"
    log.unlink(missing_ok=True)
    done = subprocess.run(
        [str(script), arch],
        env=with_stubs(bin_dir, clean_env(), log),
        capture_output=True,
        text=True,
        timeout=60,
    )
    return done, calls(log)


@pytest.mark.parametrize("arch", ["amd64", "arm64", "riscv64"])
def test_install_rclone_refuses_a_wrong_checksum(tmp_path, arch):
    done, called = install(tmp_path, INSTALLER, arch)
    assert done.returncode == 1
    assert "nothing installed" in done.stderr
    assert not any(c.startswith("dpkg") for c in called)
    assert any(c.startswith("curl") for c in called) == (arch != "riscv64")


@pytest.mark.parametrize("arch", ["amd64", "arm64"])
def test_install_rclone_installs_a_right_one(tmp_path, arch):
    right = hashlib.sha256(b"package").hexdigest()
    script = tmp_path / "install-rclone.sh"
    text, changed = re.subn(
        rf"(?m)^sha256_{arch}=\w+$", f"sha256_{arch}={right}", INSTALLER.read_text()
    )
    assert changed == 1
    script.write_text(text)
    script.chmod(0o755)
    done, called = install(tmp_path, script, arch)
    assert done.returncode == 0, done.stderr
    assert f"-linux-{arch}.deb" in called[0]
    assert [c.split()[:2] for c in called[1:]] == [["dpkg", "-i"]]


def test_cron_image_takes_rclone_from_the_script():
    cron = (ROOT / "Dockerfile").read_text().split("FROM app AS cron", 1)[1]
    code = re.sub(r"(?m)^#.*$", "", cron)
    (packages,) = re.findall(r"apt-get install [^&]*postgresql-client-17[^&]*", code)
    assert "rclone" not in packages
    # A RUN of its own: its exit code is the build's.
    assert re.search(r"(?m)^RUN /app/deploy/install-rclone\.sh$", code)
    sums = re.findall(r"(?m)^sha256_(amd64|arm64)=([0-9a-f]{64})$", INSTALLER.read_text())
    assert [arch for arch, _ in sums] == ["amd64", "arm64"]
    assert sums[0][1] != sums[1][1]
    assert INSTALLER.stat().st_mode & stat.S_IXUSR
