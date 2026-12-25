import datetime
import zoneinfo

import pytest

from ledger.models import Category, Group, Member
from tests.deploy_helpers import fresh_db, server  # noqa: F401 (fixtures)


@pytest.fixture
def group(db):
    return Group.objects.create(name="Home", currency="EUR")


@pytest.fixture
def members(group):
    return [Member.objects.create(group=group, display_name=n) for n in ("Ann", "Ben", "Cy")]


@pytest.fixture
def category(db):
    return Category.objects.get(name="Groceries")


@pytest.fixture
def day():
    return datetime.date(2026, 10, 1)


@pytest.fixture
def expense_kwargs(members, category, day):
    ann, ben, cy = members
    return {
        "description": "Groceries",
        "amount_cents": 1000,
        "currency": "EUR",
        "date": day,
        "category": category,
        "payers": {ann.id: 1000},
        "splits": {ann.id: 334, ben.id: 333, cy.id: 333},
        "split_type": "equal",
    }


# ---- 044 class 20: the calendar matrix ----

ROME = zoneinfo.ZoneInfo("Europe/Rome")
# Each at 12:00 Rome with the clock stopped, so no test crosses midnight by running slowly. The
# Sunday→Monday crossing has its own test that moves the clock (test_calendar_matrix.py).
CALENDAR_DAYS = (
    datetime.date(2026, 1, 1),  # new year
    datetime.date(2026, 2, 28),  # end of a short February
    datetime.date(2028, 2, 29),  # leap day
    datetime.date(2026, 3, 1),  # the 1st, right after February
    datetime.date(2026, 3, 31),  # a 31-day month's end
    datetime.date(2026, 12, 31),  # new year's eve
    datetime.date(2026, 11, 29),  # a Sunday
)


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if metafunc.definition.get_closest_marker("calendar_matrix") is None:
        return
    metafunc.fixturenames.append("calendar_today")
    metafunc.parametrize(
        "calendar_today", CALENDAR_DAYS, ids=[d.isoformat() for d in CALENDAR_DAYS]
    )


@pytest.fixture(autouse=True)
def _frozen_calendar_today(request):
    if "calendar_today" not in request.fixturenames:
        yield None
        return
    import time_machine
    from django.test import override_settings

    day = request.getfixturevalue("calendar_today")
    noon = datetime.datetime.combine(day, datetime.time(12, 0), tzinfo=ROME)
    # Production runs in Rome (FACTS "Timezone"); settings_test leaves TIME_ZONE at UTC.
    with override_settings(TIME_ZONE="Europe/Rome"), time_machine.travel(noon, tick=False):
        yield day


@pytest.fixture(autouse=True)
def _no_rate_downloads(monkeypatch):
    """049: imports and lookups may download rates; no test reaches the network. A test that
    wants rates stubs `rate_sources._open` (or `rates._download`) itself, after this one."""
    import urllib.error

    from ledger.services import rate_sources

    def refuse(url, timeout, deadline):
        raise urllib.error.URLError(f"network disabled in tests: {url}")

    monkeypatch.setattr(rate_sources, "_open", refuse)


@pytest.fixture(autouse=True)
def _own_receipts_folder(tmp_path, monkeypatch):
    """070: every test has an empty folder of its own, also for the scripts it starts."""
    from django.conf import settings

    monkeypatch.setattr(settings, "RECEIPTS_DIR", tmp_path / "receipts-live")
    monkeypatch.setenv("RECEIPTS_DIR", str(tmp_path / "receipts-live"))


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    from django.core.cache import cache

    cache.clear()


# ---- API world: shared by test_api_*.py ----


class World:
    """A and B share Home and the Rome trip (Gus is a guest there); C is in nothing."""

    def __init__(self):
        from accounts.services.auth import register
        from ledger.services import groups

        self.a = register("a@example.com", "correct-horse-battery-9", "Ann")
        self.b = register("b@example.com", "correct-horse-battery-9", "Bea")
        self.c = register("c@example.com", "correct-horse-battery-9", "Cyd")
        self.home = groups.create_group(self.a, "Home", "EUR", as_main=True)
        groups.join_group_by_token(self.home.share_token, "Bea", self.b, as_main=True)
        self.rome = groups.create_group(self.a, "Rome", "EUR")
        groups.join_group_by_token(self.rome.share_token, "Bea", self.b)
        self.gus = groups.join_group_by_token(self.rome.share_token, "Gus", None)
        self.groceries = Category.objects.get(name="Groceries")

    def member(self, profile, group):
        return Member.objects.get(group=group, profile=profile)

    @staticmethod
    def login(profile):
        from rest_framework.test import APIClient

        client = APIClient()
        client.force_login(profile.user)
        return client

    def guest_client(self):
        from rest_framework.test import APIClient

        client = APIClient()
        session = client.session
        session["guest_member_ids"] = [self.gus.id]
        session.save()
        return client

    def expense_body(self, group, payer_profile, **over):
        body = {
            "description": "Dinner",
            "amount_cents": 5000,
            "date": "2026-10-01",
            "category": self.groceries.id,
            "payer_member": self.member(payer_profile, group).id,
            "preset": "half",
        }
        body.update(over)
        return body


@pytest.fixture
def world(db):
    return World()


@pytest.fixture
def api_a(world):
    return world.login(world.a)


@pytest.fixture
def api_b(world):
    return world.login(world.b)


@pytest.fixture
def api_c(world):
    return world.login(world.c)


# ---- push (033) ----


@pytest.fixture
def push(monkeypatch, settings):
    from accounts.push import webpush
    from tests.push_stub import PushStub

    settings.PUSH_ENABLED = True
    settings.VAPID_PUBLIC_KEY = "BPublicKeyForTests"
    stub = PushStub()
    monkeypatch.setattr(webpush, "_webpush", stub)
    return stub
