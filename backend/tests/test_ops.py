"""Ticket 025: the routine admin commands in docs/ops.md, run against the test database
(the CI "test stack"); docker compose exec itself is not run here (see the REPORT)."""

import re
from io import StringIO
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command, get_commands
from django.core.management.base import CommandError
from rest_framework.test import APIClient

from accounts.models import Profile
from tests.test_deploy_scripts import calls, clean_env, run_script, stub_bin, with_stubs

pytestmark = pytest.mark.reads_docs  # 037: checks the commands documented in docs/ops.md

ROOT = Path(__file__).resolve().parents[2]
OPS = ROOT / "docs" / "ops.md"
User = get_user_model()
PASSWORD = "correct-horse-battery-staple"


def login(email: str, password: str) -> int:
    body = {"email": email, "password": password}
    return APIClient().post("/api/auth/login", body, format="json").status_code


# ---------------------------------------------------------------- create_account


@pytest.mark.django_db
def test_create_account_makes_a_profile_while_registration_closed(settings, monkeypatch):
    settings.REGISTRATION_OPEN = False
    monkeypatch.setenv("SHARELO_PASSWORD", PASSWORD)

    call_command(
        "create_account", "--email", "Kamran@Example.com", "--name", "Kamran", stdout=StringIO()
    )

    profile = Profile.objects.get(user__username="kamran@example.com")
    assert profile.display_name == "Kamran"
    assert not profile.user.is_staff
    assert login("kamran@example.com", PASSWORD) == 200


@pytest.mark.django_db
def test_create_account_superuser_flag_grants_admin(monkeypatch):
    monkeypatch.setenv("SHARELO_PASSWORD", PASSWORD)
    call_command(
        "create_account",
        "--email",
        "k@example.com",
        "--name",
        "K",
        "--superuser",
        stdout=StringIO(),
    )
    user = User.objects.get(username="k@example.com")
    assert user.is_staff and user.is_superuser
    assert Profile.objects.filter(user=user).exists()


@pytest.mark.django_db
def test_create_account_refuses_weak_password(monkeypatch):
    monkeypatch.setenv("SHARELO_PASSWORD", "12345678")
    with pytest.raises(CommandError, match="weak_password"):
        call_command("create_account", "--email", "k@example.com", "--name", "K")
    assert User.objects.count() == 0


@pytest.mark.django_db
def test_create_account_refuses_taken_email(monkeypatch):
    monkeypatch.setenv("SHARELO_PASSWORD", PASSWORD)
    call_command("create_account", "--email", "k@example.com", "--name", "K", stdout=StringIO())
    with pytest.raises(CommandError, match="email_taken"):
        call_command("create_account", "--email", "K@example.com", "--name", "K2")
    assert User.objects.count() == 1


@pytest.mark.django_db
def test_create_account_prompts_twice_and_refuses_a_mismatch(monkeypatch):
    monkeypatch.delenv("SHARELO_PASSWORD", raising=False)
    answers = iter([PASSWORD, "something-else-entirely"])
    monkeypatch.setattr(
        "accounts.management.commands.create_account.getpass.getpass", lambda prompt: next(answers)
    )
    with pytest.raises(CommandError, match="do not match"):
        call_command("create_account", "--email", "k@example.com", "--name", "K")
    assert User.objects.count() == 0


# ---------------------------------------------------------------- changepassword


@pytest.mark.django_db
def test_changepassword_resets_an_account_password(monkeypatch):
    monkeypatch.setenv("SHARELO_PASSWORD", PASSWORD)
    call_command("create_account", "--email", "k@example.com", "--name", "K", stdout=StringIO())
    new = "another-long-passphrase-42"
    monkeypatch.setattr(
        "django.contrib.auth.management.commands.changepassword.getpass.getpass",
        lambda prompt="": new,
    )

    call_command("changepassword", "k@example.com", stdout=StringIO())

    assert login("k@example.com", PASSWORD) == 401
    assert login("k@example.com", new) == 200


# ---------------------------------------------------------------- registration.sh


@pytest.fixture
def checkout(tmp_path):
    (tmp_path / "repo").mkdir()
    env_file = tmp_path / "repo" / ".env"
    env_file.write_text('SECRET_KEY="a b"\nREGISTRATION_OPEN=false\nSHARELO_HOST=s.example.test\n')
    bin_dir = stub_bin(tmp_path, "docker")
    log = tmp_path / "calls.log"
    env = with_stubs(bin_dir, clean_env(SHARELO_DIR=str(tmp_path / "repo")), log)
    return env_file, env, log


def other_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if not line.startswith("REGISTRATION_OPEN=")]


def test_registration_script_opens_and_closes(checkout):
    env_file, env, log = checkout
    before = env_file.read_text()

    opened = run_script("registration.sh", "open", env=env)
    assert opened.returncode == 0, opened.stderr
    text = env_file.read_text()
    assert re.findall(r"^REGISTRATION_OPEN=.*$", text, re.M) == ["REGISTRATION_OPEN=true"]
    assert other_lines(text) == other_lines(before)
    assert calls(log)[-1].endswith("up -d backend")

    closed = run_script("registration.sh", "close", env=env)
    assert closed.returncode == 0, closed.stderr
    assert re.findall(r"^REGISTRATION_OPEN=.*$", env_file.read_text(), re.M) == [
        "REGISTRATION_OPEN=false"
    ]
    assert "registration closed" in closed.stdout
    assert len(calls(log)) == 2


def test_registration_script_adds_the_line_when_missing(checkout):
    env_file, env, _ = checkout
    env_file.write_text("SHARELO_HOST=s.example.test\n")
    assert run_script("registration.sh", "open", env=env).returncode == 0
    assert env_file.read_text() == "SHARELO_HOST=s.example.test\nREGISTRATION_OPEN=true\n"


def test_registration_script_refuses_unknown_argument(checkout):
    env_file, env, log = checkout
    before = env_file.read_text()
    result = run_script("registration.sh", "maybe", env=env)
    assert result.returncode == 2
    assert env_file.read_text() == before
    assert calls(log) == []


# ---------------------------------------------------------------- docs/ops.md


def test_ops_doc_lists_every_ticket_command():
    text = OPS.read_text()
    for needle in (
        "create_account",
        "changepassword",
        "deploy/registration.sh open",
        "deploy/registration.sh close",
        "import_splitwise",
        "check_splitwise",
        "What a clean check prints",
        "Check: 0 DIFF",
        "What to do with a DIFF",
        "SPLITWISE_API_KEY",
        "/app/deploy/backup.sh",
        "Restore",
        "/var/log/sharelo/deploy.log",
        "SHARELO_COMMIT",
        "GOOGLE_CLIENT_ID",
        "healthchecks.io",
        "Telegram",
        "/api/me",
    ):
        assert needle in text, needle
    commands = set(get_commands())
    for name in re.findall(r"manage\.py (\w+)", text):
        assert name in commands, name
    for script in re.findall(r"deploy/(\w+\.sh)", text):
        assert (ROOT / "deploy" / script).exists(), script
    # The Splitwise key is a one-off env var on the command line, never stored in .env.
    assert not re.search(r"SPLITWISE_API_KEY=\S*\s*>>?\s*\S*\.env", text)
    assert "exec -e SPLITWISE_API_KEY" in text


# ---- CI shape (ticket 034): browser e2e runs locally, CI runs `make test` ----

CI = ROOT / ".github" / "workflows" / "ci.yml"
MAKEFILE = ROOT / "Makefile"


def _ci_jobs() -> dict:
    import yaml

    return yaml.safe_load(CI.read_text())["jobs"]


def _runs(job: dict) -> list[str]:
    return [step.get("run", "") for step in job["steps"]]


def test_ci_has_no_e2e_job_and_runs_lint_and_both_suites():
    # 037 split `make test` into parallel jobs; the property is unchanged: no browser e2e in CI,
    # and every code run lints and runs pytest (fresh databases) and vitest.
    jobs = _ci_jobs()
    assert "e2e" not in jobs
    assert "playwright" not in CI.read_text().lower()
    backend, frontend = _runs(jobs["backend-1"]), _runs(jobs["frontend"])
    assert {"make lint-backend", "make test-backend"} <= set(backend)
    assert {"make lint-frontend", "make test-frontend"} <= set(frontend)
    pytest_step = next(s for s in jobs["backend-1"]["steps"] if s.get("run") == "make test-backend")
    assert pytest_step["env"]["PYTEST_DB"] == "--create-db"
    # When each of them runs: test_ci_gate.py (086).


def test_the_backend_jobs_are_the_parts_of_one_suite():
    """089: the same steps, each its own part, and none left out."""
    from sharelo.pytest_docs_audit import load_ci_paths

    jobs, names = _ci_jobs(), load_ci_paths().BACKEND_JOBS
    assert set(names) == {name for name in jobs if name.startswith("backend")}
    assert [jobs[n]["env"]["PART"] for n in names] == [
        f"{number}/{len(names)}" for number in range(1, len(names) + 1)
    ]
    assert [jobs[n]["env"]["COVERAGE_NAME"] for n in names] == [
        f"coverage-{number}" for number in range(1, len(names) + 1)
    ]
    for name in names:
        same = {k: v for k, v in jobs[name].items() if k not in ("env", "if")}
        assert same == {k: v for k, v in jobs[names[0]].items() if k not in ("env", "if")}
        # More minutes are not the answer to a slow suite.
        assert jobs[name]["timeout-minutes"] == 15
    recipe = MAKEFILE.read_text()
    assert recipe.count("$(PYTHON) -m pytest -n auto --dist worksteal") == 1
    assert recipe.count("$(PYTEST_DB) $(PART_ARG)") == 2  # the parallel and the serial pass


@pytest.mark.parametrize("suite", ["backend", "frontend"])
def test_the_guard_for_slow_tests_runs_after_each_suite(suite):
    """089: also when a test failed, and never as a step that may fail."""
    steps = _ci_jobs()["backend-1" if suite == "backend" else suite]["steps"]
    runs = [step.get("run") for step in steps]
    place = runs.index(f"make test-times-{suite}")
    assert place == runs.index(f"make test-{suite}") + 1
    assert steps[place - 1]["env"]["TIMES"] == "1"
    assert steps[place]["if"] == "${{ !cancelled() }}"
    assert "continue-on-error" not in steps[place]
    # No other limit than the one in the script.
    assert not re.search(r"test_times\.py.*--(limit|top)", MAKEFILE.read_text())


def test_make_lint_still_covers_both_halves():
    recipe = re.search(r"^lint:(.*)$", MAKEFILE.read_text(), re.M).group(1)
    assert "lint-backend" in recipe and "lint-frontend" in recipe


def test_ci_test_job_still_runs_lint():
    # Lint moved inside `make test` (034); dropping it from the target would drop it from CI.
    recipe = re.search(r"^test:\n((?:\t.*\n)+)", MAKEFILE.read_text(), re.M).group(1)
    assert re.search(r"\blint\b", recipe)
    assert "test-backend" in recipe and "test-frontend" in recipe
