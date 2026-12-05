"""Ticket 025: healthchecks.io pings from run_daily, and "today" in the configured zone."""

import datetime
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from ledger.api import views
from ledger.models import Expense, Group, Member, RecurringRule
from ledger.services.recurring import create_rule
from sharelo import healthchecks
from tests.hc_stub import PingServer, SilentServer, closed_port_url

D = datetime.date
LATE_EVENING_UTC = datetime.datetime(2026, 11, 28, 23, 30, tzinfo=datetime.UTC)


@pytest.fixture
def hc():
    server = PingServer()
    yield server
    server.close()


@pytest.fixture
def no_rates(monkeypatch):
    monkeypatch.setattr("ledger.management.commands.run_daily.fetch_ecb_rates", lambda: 3)


def rule(group, payer, category, **kw):
    fields = {
        "description": "Rent",
        "amount_cents": 1000,
        "payer": payer,
        "split_type": "equal",
        "category": category,
        "frequency": "monthly",
        "day_of_month": 1,
        "start_date": D(2026, 7, 1),
    }
    return create_rule(group, **(fields | kw))


def test_run_daily_pings_start_and_success(settings, hc, no_rates, db):
    settings.HC_DAILY_URL = f"{hc.url}/daily"
    call_command("run_daily", "--today=2026-08-02", stdout=StringIO())
    assert hc.paths() == ["/daily/start", "/daily"]
    assert "rates upserted: 3" in hc.body("/daily")


def test_run_daily_pings_fail_when_a_rule_fails(settings, hc, no_rates, group, members, category):
    settings.HC_DAILY_URL = f"{hc.url}/daily"
    other = Member.objects.create(
        group=Group.objects.create(name="O", currency="EUR"), display_name="Zed"
    )
    broken = rule(group, members[0], category)
    RecurringRule.objects.filter(pk=broken.pk).update(payer=other)

    with pytest.raises(CommandError):
        call_command("run_daily", "--today=2026-08-02", stdout=StringIO())

    assert hc.paths() == ["/daily/start", "/daily/fail"]
    assert f"rule {broken.id}" in hc.body("/daily/fail")


def test_run_daily_pings_fail_when_the_job_raises(settings, hc, no_rates, db, monkeypatch):
    settings.HC_DAILY_URL = f"{hc.url}/daily"

    def boom(today):
        raise RuntimeError("database went away")

    monkeypatch.setattr("ledger.management.commands.run_daily.generate_due", boom)
    with pytest.raises(RuntimeError):
        call_command("run_daily", "--today=2026-08-02", stdout=StringIO())
    assert hc.body("/daily/fail") == "RuntimeError: database went away"


def test_run_daily_succeeds_when_ping_url_unreachable(settings, no_rates, db):
    settings.HC_DAILY_URL = closed_port_url()
    out = StringIO()
    call_command("run_daily", "--today=2026-08-02", stdout=out)
    assert "rules failed: 0" in out.getvalue()


def test_run_daily_does_not_ping_when_url_empty(settings, no_rates, db, monkeypatch):
    settings.HC_DAILY_URL = ""
    sent = []
    monkeypatch.setattr(healthchecks.urllib.request, "urlopen", lambda *a, **k: sent.append(a))
    call_command("run_daily", "--today=2026-08-02", stdout=StringIO())
    assert sent == []


def test_ping_that_hangs_is_bounded(monkeypatch):
    silent = SilentServer()
    monkeypatch.setattr(healthchecks, "TIMEOUT_SECONDS", 1)
    try:
        healthchecks.ping(silent.url, "/start")  # returns: never raises, never hangs
    finally:
        silent.close()


# ---------------------------------------------------------------- "today" in the configured zone


@pytest.fixture
def late_evening(monkeypatch):
    monkeypatch.setattr("django.utils.timezone.now", lambda: LATE_EVENING_UTC)


def test_run_daily_today_follows_configured_time_zone(
    settings, late_evening, no_rates, group, members, category
):
    settings.TIME_ZONE = "Europe/Rome"  # 23:30 UTC on 28 Nov is 00:30 on 29 Nov in Rome
    rule(group, members[0], category, day_of_month=29, start_date=D(2026, 11, 29))

    call_command("run_daily", stdout=StringIO())

    assert list(Expense.objects.values_list("date", flat=True)) == [D(2026, 11, 29)]


def test_run_daily_today_in_utc_does_not_run_tomorrows_rule(
    settings, late_evening, no_rates, group, members, category
):
    settings.TIME_ZONE = "UTC"
    rule(group, members[0], category, day_of_month=29, start_date=D(2026, 11, 29))

    call_command("run_daily", stdout=StringIO())

    assert Expense.objects.count() == 0


def test_api_today_uses_configured_time_zone(settings, late_evening):
    settings.TIME_ZONE = "Europe/Rome"
    assert views.today() == D(2026, 11, 29)
    settings.TIME_ZONE = "UTC"
    assert views.today() == D(2026, 11, 28)
