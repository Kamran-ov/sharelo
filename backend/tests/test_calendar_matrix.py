"""Ticket 044 class 20: the calendar matrix really freezes "today", and catches a test that
depends on the real calendar. The Sunday→Monday crossing moves the clock explicitly."""

import datetime
import zoneinfo

import pytest
import time_machine
from django.core.management import call_command
from django.utils import timezone

from accounts.models import NotificationSent, Profile
from tests.conftest import CALENDAR_DAYS
from tests.push_stub import device
from tests.test_notifications import Household

ROME = zoneinfo.ZoneInfo("Europe/Rome")


def test_calendar_matrix_covers_the_seven_days():
    assert [d.isoformat() for d in CALENDAR_DAYS] == [
        "2026-01-01",
        "2026-02-28",
        "2028-02-29",
        "2026-03-01",
        "2026-03-31",
        "2026-12-31",
        "2026-11-29",
    ]
    assert CALENDAR_DAYS[-1].weekday() == 6  # a Sunday


@pytest.mark.calendar_matrix
def test_a_marked_test_sees_the_frozen_day_everywhere(calendar_today):
    assert timezone.localdate() == calendar_today
    assert datetime.date.today() == calendar_today
    assert timezone.localtime().hour == 12
    first, second = timezone.now(), timezone.now()
    assert first == second  # tick=False: two reads never straddle a boundary


PLANTED = """
import datetime
import pytest


@pytest.mark.calendar_matrix
def test_written_in_november(calendar_today):
    # The real-calendar bug: a fixture month hard-coded to "now".
    assert datetime.date.today().month == 11
"""


def test_the_matrix_turns_a_real_calendar_test_red(pytester):
    pytester.makeconftest(
        "from tests.conftest import pytest_generate_tests, _frozen_calendar_today  # noqa\n"
    )
    pytester.makeini("[pytest]\nmarkers =\n    calendar_matrix: 044\n")
    pytester.makepyfile(test_planted=PLANTED)
    result = pytester.runpytest_inprocess(
        "-p", "no:cacheprovider", "-p", "no:xdist", "-p", "no:django"
    )
    result.assert_outcomes(passed=1, failed=6)  # only the Sunday 29 November passes


@pytest.mark.django_db
def test_weekly_pass_across_sunday_midnight(push, settings):
    """Sunday 23:59:59 Rome sends no weekly summary; one second into Monday sends it once."""
    from ledger.services import notifications

    settings.TIME_ZONE = "Europe/Rome"
    h = Household()
    device(h.a, "ann")
    Profile.objects.filter(pk=h.a.pk).update(notify_weekly=True)
    sunday = datetime.datetime(2026, 11, 29, 23, 59, 59, tzinfo=ROME)
    with time_machine.travel(sunday, tick=False) as traveller:
        call_command("send_notifications")
        assert not NotificationSent.objects.filter(key__startswith="weekly:").exists()
        traveller.move_to(datetime.datetime(2026, 11, 30, 0, 0, 1, tzinfo=ROME))
        assert timezone.localdate() == datetime.date(2026, 11, 30)
        call_command("send_notifications")
        assert list(NotificationSent.objects.values_list("key", flat=True)) == ["weekly:2026-W48"]
        call_command("send_notifications")
        assert NotificationSent.objects.count() == 1
    assert [p["title"] for p in push.payloads()] == ["Your week in Home"]
    assert notifications.week_before(datetime.date(2026, 11, 30))[1] == datetime.date(2026, 11, 29)
