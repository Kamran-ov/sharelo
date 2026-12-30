"""Ticket 089: data built once for a file (tests/shared_world.py) is new for each test."""

import datetime
import shutil

import pytest
from django.conf import settings
from django.db import connection
from django.utils import timezone

from ledger.models import Group
from tests.shared_world import STAGE, shared

pytestmark = pytest.mark.django_db

BUILDS = []


class Small:
    def __init__(self):
        BUILDS.append(timezone.localdate())
        self.group = Group.objects.create(name="Shared", currency="EUR")
        self.words = ["one"]
        folder = settings.RECEIPTS_DIR
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "receipt.jpg").write_text("picture")


small = shared(Small)
other = shared(lambda: Group.objects.create(name="Other", currency="EUR"))


# Both tests check that everything is as built and then change it all, so whichever runs second
# fails if anything was left. The third time the test fails in the middle.
@pytest.mark.parametrize("turn", ["first", "second", "fails", "after a failure"])
def test_a_change_in_one_test_is_not_seen_by_the_next(small, turn, request):
    """KEY."""
    assert [g.name for g in Group.objects.all()] == ["Shared"]
    assert (small.group.name, small.words) == ("Shared", ["one"])
    receipt = settings.RECEIPTS_DIR / "receipt.jpg"
    assert receipt.read_text() == "picture"

    small.group.name = "Changed"
    small.group.save()
    small.words.append("two")
    Group.objects.create(name="New", currency="EUR")
    receipt.write_text("changed")
    if turn == "fails":
        request.applymarker(pytest.mark.xfail(strict=True))
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM no_such_table")  # leaves the transaction broken


@pytest.mark.parametrize("_", range(3))
def test_the_next_test_of_the_file_does_not_build_it_again(small, request, _):
    built = len(BUILDS)
    STAGE.enter(request.node, transactional=False)  # what happens before each test
    assert len(BUILDS) == built and STAGE.value is not small


def test_another_set_of_data_replaces_it(other):
    assert [g.name for g in Group.objects.all()] == ["Other"]


def test_shared_data_is_gone_for_a_test_that_does_not_ask():
    assert not Group.objects.exists()
    assert STAGE.key is None


def test_a_lost_connection_builds_it_again(small, request):
    connection.close()  # as a command under test may do; the data went with it
    # Django cannot roll back what is gone; the next test must still find its data.


def test_after_a_lost_connection(small):
    assert Group.objects.get().name == "Shared"


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_a_transaction_test_is_refused(request):
    with pytest.raises(pytest.UsageError, match="transaction=True"):
        STAGE.enter(request.node, transactional=True, wanted=("x", Small))
    assert not Group.objects.exists()


@pytest.mark.calendar_matrix
def test_a_frozen_day_has_data_built_on_that_day(small, calendar_today):
    assert BUILDS[-1] == calendar_today == timezone.localdate()
    assert small.group.created_at.date() == calendar_today


def test_the_clock_runs_again_after_the_matrix(small):
    assert BUILDS[-1] >= datetime.date(2026, 12, 30)
    assert shutil.disk_usage("/")  # the folder of the build is not the test's
    assert STAGE.folder not in settings.RECEIPTS_DIR.parents
