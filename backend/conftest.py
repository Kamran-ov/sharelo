"""Rootdir conftest (ticket 037): loaded before any test module, so its session hook runs
before pytest-django creates or drops a test database. Fixtures live in tests/conftest.py."""

import pytest

from sharelo import run_guard

pytest_plugins = ["sharelo.pytest_docs_audit", "pytester"]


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
