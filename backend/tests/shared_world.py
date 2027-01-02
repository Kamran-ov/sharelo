"""Ticket 089: data that many tests of one file start from is built once, not once per test.

    world = shared(World)            # in the test module, in place of a fixture that builds it

    def test_x(world): ...           # a copy of its own, and a database of its own

The data is built in a transaction that stays open. Each test runs in a savepoint inside it
(pytest-django's TestCase opens one) and gets a deep copy of the Python objects, so nothing a test
changes reaches the next one: not a row, not an object, not a receipt file.

One set of data is open at a time. A test that wants another one, another frozen day (044) or none
ends it first, so nobody sees rows they did not ask for. `sort_tests` puts the tests that share
data side by side. A test takes at most one: the database can only hold one start.

Not for a test with `transaction=True`: it commits, so it cannot live inside a transaction.
"""

import copy
import datetime
import inspect
import shutil
import tempfile
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from django.db import connection, transaction

ATTRIBUTE = "_shared_build"


def shared(build: Callable[[], Any]):
    """A fixture whose value is made by `build` once per file (and once per frozen day)."""

    @pytest.fixture
    def fixture(db, _own_receipts_folder):
        from django.conf import settings

        if any(STAGE.folder.iterdir()):
            shutil.copytree(STAGE.folder, settings.RECEIPTS_DIR, dirs_exist_ok=True)
        return copy.deepcopy(STAGE.value)

    setattr(inspect.unwrap(_function(fixture)), ATTRIBUTE, build)
    return fixture


def _function(fixture) -> Callable:
    return getattr(fixture, "_fixture_function", fixture)


def wanted_by(item: pytest.Item) -> tuple[str, Callable] | None:
    """The shared data this test uses, as (fixture name, build)."""
    found = {}
    for name, defs in item._fixtureinfo.name2fixturedefs.items():
        build = getattr(inspect.unwrap(defs[-1].func), ATTRIBUTE, None)
        if build is not None:
            found[name] = build
    if len(found) > 1:
        raise pytest.UsageError(f"{item.nodeid} uses {sorted(found)}: a test takes one shared()")
    return next(iter(found.items()), None)


def _day(item: pytest.Item) -> datetime.date | None:
    callspec = getattr(item, "callspec", None)
    return callspec.params.get("calendar_today") if callspec else None


def sort_tests(items: list[pytest.Item]) -> None:
    """Tests of one file with the same data side by side; files and everything else keep their
    order (also pytest-django's, which puts `transaction=True` last)."""
    first: dict[tuple, int] = {}
    order = {}
    for place, item in enumerate(items):
        wanted = wanted_by(item)
        key = (item.path, wanted[0], _day(item)) if wanted else place
        order[item] = first.setdefault(key, place)
    items.sort(key=order.__getitem__)  # stable


class Stage:
    """The data that is open now. Only `tests/conftest.py` enters and leaves it."""

    def __init__(self) -> None:
        self.key: tuple | None = None
        self.value: Any = None
        self.folder = Path()
        self._open = ExitStack()

    def enter(self, item: pytest.Item, *, transactional: bool, wanted=None) -> None:
        wanted = wanted or wanted_by(item)
        if wanted and transactional:
            self.leave()
            raise pytest.UsageError(
                f"{item.nodeid}: shared() data and transaction=True do not go together"
            )
        key = (item.path, wanted[0], _day(item)) if wanted else None
        if key == self.key and not self._lost():
            return
        self.leave()
        if key:
            self._build(wanted[1], _day(item))
            self.key = key

    def leave(self) -> None:
        self.key = self.value = None
        opened, self._open = self._open, ExitStack()
        opened.close()

    def leave_if_lost(self) -> None:
        """After each test. Inside a transaction Django keeps a closed connection, and the next test
        on this worker may be one without a database: nobody would put it right before that."""
        if self._lost():
            self.leave()

    def _lost(self) -> bool:
        """A test closed the connection: the transaction and the data in it are gone."""
        raw = connection.connection
        return self.key is not None and (raw is None or raw.closed or connection.needs_rollback)

    def _build(self, build: Callable[[], Any], day: datetime.date | None) -> None:
        from tests.conftest import at_noon

        folder = Path(tempfile.mkdtemp(prefix="sharelo-shared-"))
        self._open.callback(shutil.rmtree, folder, ignore_errors=True)
        self.folder = folder / "receipts"
        self.folder.mkdir()
        self._open.callback(_roll_back, _begin())
        with around_a_build(self.folder), at_noon(day):
            self.value = build()


def _begin() -> transaction.Atomic:
    atomic = transaction.atomic()
    atomic._from_testcase = True  # as TestCase does: atomic(durable=True) may run inside
    atomic.__enter__()
    return atomic


def _roll_back(atomic: transaction.Atomic) -> None:
    if connection.in_atomic_block:
        connection.needs_rollback = True
        atomic.__exit__(None, None, None)
    connection.run_on_commit = []


def around_a_build(folder: Path) -> ExitStack:
    """What tests/conftest.py gives every test, for a build, which runs before those fixtures."""
    from django.test import override_settings

    from ledger.services import rate_sources
    from tests.conftest import no_download

    stack = ExitStack()
    stack.enter_context(override_settings(RECEIPTS_DIR=folder))
    stack.enter_context(mock.patch.dict("os.environ", RECEIPTS_DIR=str(folder)))
    stack.enter_context(mock.patch.object(rate_sources, "_open", no_download))
    return stack


STAGE = Stage()


@pytest.fixture(scope="session")
def _stage(django_db_setup, django_db_blocker) -> Iterator[Stage]:
    yield STAGE
    with django_db_blocker.unblock():
        STAGE.leave()  # before the test database is dropped
