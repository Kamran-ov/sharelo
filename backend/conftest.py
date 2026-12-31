"""Rootdir conftest (ticket 037): loaded before any test module, so its session hook runs
before pytest-django creates or drops a test database. Fixtures live in tests/conftest.py."""

import pytest

from sharelo import run_guard

pytest_plugins = ["sharelo.pytest_docs_audit", "sharelo.pytest_times", "pytester"]


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--part", default="", help="only this part of the tests, as 1/2 (089)")


def pytest_configure(config: pytest.Config) -> None:
    from tests import parts

    if text := config.getoption("--part"):
        parts.read(text)  # a wrong one stops the run here, not in a worker


def pytest_sessionstart(session: pytest.Session) -> None:
    # xdist workers share the controller's run; only the controller decides.
    if hasattr(session.config, "workerinput"):
        return
    from django.conf import settings

    db = settings.DATABASES["default"]
    exact, pattern = run_guard.pytest_names(db)
    message = run_guard.check(db, exact, pattern, "pytest run")
    if message:
        pytest.exit(message, returncode=4)
