"""Ticket 031: subscriptions per year (`services/subscriptions.py`).

Fixture (the ticket's): Home EUR with Ann (profile) and the flatmate Flo (a placeholder, no
profile, so never "us"). Rent 950.00 monthly, Netflix 17.99 monthly, insurance 240.00 yearly,
each 50/50 Ann/Flo → our shares 5,700.00 + 107.94 + 120.00 = 5,927.94 per year.
"""

import datetime
from unittest import mock

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from ledger.errors import LedgerError
from ledger.models import ExchangeRate
from ledger.services import subscriptions
from ledger.services.groups import create_group, join_group_by_token, set_link_active
from ledger.services.insights import Scope
from ledger.services.recurring import create_rule, delete_rule, pause_rule, resume_rule
from tests.home_viewer import viewer_of
from tests.insights_world import D, cat, make_profile

pytestmark = [pytest.mark.django_db, pytest.mark.calendar_matrix]  # 044 class 20

TODAY = D(2026, 11, 28)


def half(a, b) -> dict:
    return {"basis_points": {str(a.id): 5000, str(b.id): 5000}}


class World:
    def __init__(self):
        self.rent_cat = cat("Home", "Rent")
        self.a = make_profile("Ann")
        self.home = create_group(self.a, "Home", "EUR", as_main=True)
        self.ann = self.home.members.get(profile=self.a)
        self.flo = join_group_by_token(self.home.share_token, "Flo")
        self.rent = self.rule("Rent", 95000)
        self.netflix = self.rule("Netflix", 1799)
        self.insurance = self.rule("Insurance", 24000, frequency="yearly", month=3)

    def rule(self, description, cents, *, group=None, payer=None, split=None, **over):
        group = group or self.home
        fields = {
            "description": description,
            "amount_cents": cents,
            "payer": payer or self.ann,
            "split_type": "percentage",
            "split_params": half(self.ann, self.flo),
            "category": self.rent_cat,
            "frequency": "monthly",
            "day_of_month": 1,
            "start_date": D(2026, 1, 1),
        }
        if split is not None:
            fields["split_type"], fields["split_params"] = split
        fields.update(over)
        return create_rule(group, **fields)


@pytest.fixture
def w():
    return World()


def lines(scope_group, home=True, today=TODAY) -> dict[str, int]:
    found = subscriptions.subscriptions(
        Scope(scope_group, home=home, viewer=viewer_of(scope_group) if home else None), today
    )
    return {line.description: line.cents for line in found}


def test_paused_rule_does_not_count_in_subscriptions(w):
    """KEY: a paused rule must not count; removing `paused=False` makes the total 616794."""
    gym = w.rule("Gym", 4000)
    pause_rule(gym)
    found = lines(w.home)
    assert found == {"Rent": 570000, "Insurance": 12000, "Netflix": 10794}
    assert sum(found.values()) == 592794

    resume_rule(gym, TODAY)
    found = lines(w.home)
    assert found["Gym"] == 24000
    assert sum(found.values()) == 616794


def test_subscriptions_are_sorted_by_cost(w):
    found = subscriptions.subscriptions(Scope(w.home, home=True, viewer=w.a), TODAY)
    assert [line.description for line in found] == ["Rent", "Insurance", "Netflix"]
    assert found[0].frequency == "monthly" and found[1].frequency == "yearly"
    assert found[0].group_id == w.home.id and found[0].rule_id == w.rent.id


def test_yearly_share_splits_the_yearly_amount(w):
    """17.99 × 12 = 215.88 split once: 107.94 each, not 9.00/8.99 × 12 = 108.00 / 107.88."""
    shares = subscriptions.yearly_shares(w.netflix, [w.ann.id, w.flo.id])
    assert shares == {w.ann.id: 10794, w.flo.id: 10794}
    assert lines(w.home)["Netflix"] == 10794


def test_ended_and_deleted_rules_do_not_count(w):
    w.rule("Ended", 1000, end_date=TODAY - datetime.timedelta(days=1))
    w.rule("Ends today", 2000, end_date=TODAY)
    delete_rule(w.rule("Deleted", 3000))
    found = lines(w.home)
    assert "Ended" not in found and "Deleted" not in found
    assert found["Ends today"] == 12000


def test_future_start_rule_counts(w):
    w.rule("Gym from next month", 4000, start_date=D(2026, 12, 1))
    assert lines(w.home)["Gym from next month"] == 24000


def test_exact_split_scales_by_occurrences(w):
    w.rule("Phone", 1000, split=("exact", {"cents": {str(w.ann.id): 600, str(w.flo.id): 400}}))
    shares = subscriptions.yearly_shares(
        w.home.recurring_rules.get(description="Phone"), [w.ann.id, w.flo.id]
    )
    assert shares == {w.ann.id: 7200, w.flo.id: 4800}
    assert lines(w.home)["Phone"] == 7200


def test_personal_rule_counts_fully_for_profile_and_not_for_guest(w):
    w.rule("Ann's gym", 3000, split=("personal", {}))
    w.rule("Flo's gym", 3000, payer=w.flo, split=("personal", {}))
    found = lines(w.home)
    assert found["Ann's gym"] == 36000
    assert "Flo's gym" not in found  # our share is 0: left out


def test_guest_share_never_counts_in_home_subscriptions(w):
    home_lines = lines(w.home)
    assert home_lines["Rent"] == 570000  # Flo's half is not ours
    group_lines = lines(w.home, home=False)  # a group's own figures count every member
    assert group_lines["Rent"] == 1140000


def _usd_trip(w, rate="1.25"):
    trip = create_group(w.a, "NYC", "USD")
    ExchangeRate.objects.create(date=TODAY, currency="USD", rate_to_eur=rate)
    return trip


def test_linked_trip_rule_counts_converted_at_today_rate(w):
    trip = _usd_trip(w)
    t_ann = trip.members.get(profile=w.a)
    w.rule("Locker", 1000, group=trip, payer=t_ann, split=("personal", {}))
    # 12000 USD cents at 1.25 USD per EUR → 9600 EUR cents
    assert lines(w.home)["Locker"] == 9600

    set_link_active(w.a, trip, active=False)
    assert "Locker" not in lines(w.home)


def test_trip_linked_by_both_partners_is_one_line_with_both_shares(w):
    b = make_profile("Bea")
    join_group_by_token(w.home.share_token, "Bea", profile=b, as_main=True)
    trip = _usd_trip(w, rate="2")
    t_ann = trip.members.get(profile=w.a)
    t_bea = join_group_by_token(trip.share_token, "Bea", profile=b)
    guest = join_group_by_token(trip.share_token, "Tim")
    split = {"basis_points": {str(t_ann.id): 5000, str(t_bea.id): 2500, str(guest.id): 2500}}
    w.rule("Hotel", 1001, group=trip, payer=t_ann, split=("percentage", split))
    # yearly 12012 → 6006 / 3003 / 3003 (Tim is a guest). Ours 9009 USD cents converted ONCE
    # at 2 USD/EUR → 4504.5 → 4504 (half-even). Two lines, or one conversion per partner,
    # would give 3003 + 1502 = 4505.
    found = subscriptions.subscriptions(Scope(w.home, home=True, viewer=w.a), TODAY)
    hotel = [line for line in found if line.description == "Hotel"]
    assert len(hotel) == 1 and hotel[0].cents == 4504

    set_link_active(b, trip, active=False)
    assert lines(w.home)["Hotel"] == 3003  # Ann's 6006 alone


def test_foreign_rule_without_rate_is_no_rate(w):
    trip = create_group(w.a, "NYC", "USD")
    t_ann = trip.members.get(profile=w.a)
    w.rule("Locker", 1000, group=trip, payer=t_ann, split=("personal", {}))
    ExchangeRate.objects.create(
        date=TODAY - datetime.timedelta(days=8), currency="USD", rate_to_eur=1
    )
    with pytest.raises(LedgerError) as exc:
        lines(w.home)
    assert exc.value.code == "no_rate"

    ExchangeRate.objects.create(
        date=TODAY - datetime.timedelta(days=7), currency="USD", rate_to_eur=1
    )
    assert lines(w.home)["Locker"] == 12000


def test_per_month_total_is_half_even_over_twelve(w):
    """592794 / 12 = 49399.5 (odd floor → 49400) and 30 / 12 = 2.5 (even floor → 2):
    the second case is the one half-up (3) fails."""
    client = APIClient()
    client.force_login(w.a.user)
    with mock.patch("ledger.api.views.today", return_value=TODAY):
        body = client.get("/api/home/analytics/", {"by": "subscriptions"}).json()
    assert (body["total_cents"], body["per_month_cents"]) == (592794, 49400)

    other = make_profile("Oli")
    small = create_group(other, "Small", "EUR", as_main=True)
    payer = small.members.get(profile=other)
    create_rule(
        small,
        description="Tiny",
        amount_cents=30,
        payer=payer,
        split_type="personal",
        split_params={},
        category=w.rent_cat,
        frequency="yearly",
        month=1,
        day_of_month=1,
        start_date=D(2026, 1, 1),
    )
    client.force_login(other.user)
    with mock.patch("ledger.api.views.today", return_value=TODAY):
        body = client.get("/api/home/analytics/", {"by": "subscriptions"}).json()
    assert (body["total_cents"], body["per_month_cents"]) == (30, 2)


def test_end_date_is_compared_with_the_rome_date(w, settings):
    """At 23:30 UTC on 28 Nov it is already 29 Nov in Rome: a rule that ended on the 28th (the
    UTC date) no longer counts, one ending on the 29th does. A UTC "today" counts the first."""
    settings.TIME_ZONE = "Europe/Rome"  # the server's zone (ticket 025)
    w.rule("Ended on the UTC date", 1000, end_date=D(2026, 11, 28))
    w.rule("Ends on the Rome date", 2000, end_date=D(2026, 11, 29))
    late = datetime.datetime(2026, 11, 28, 23, 30, tzinfo=datetime.UTC)
    client = APIClient()
    client.force_login(w.a.user)
    with mock.patch("django.utils.timezone.now", return_value=late):
        assert timezone.localdate() == D(2026, 11, 29)
        body = client.get("/api/home/analytics/", {"by": "subscriptions"}).json()
    labels = {r["label"] for r in body["rows"]}
    assert "Ended on the UTC date" not in labels
    assert "Ends on the Rome date" in labels


def _count(w) -> int:
    scope = Scope(w.home, home=True, viewer=w.a)
    with CaptureQueriesContext(connection) as ctx:
        subscriptions.subscriptions(scope, TODAY)
    return len(ctx.captured_queries)


def test_subscriptions_query_count_does_not_grow_with_rules():
    p = make_profile("Pia")
    home_group = create_group(p, "Home", "EUR", as_main=True)
    payer = home_group.members.get(profile=p)
    rent_cat = cat("Home", "Rent")
    w = type("W", (), {"home": home_group, "a": p})

    def add(group, who, name):
        create_rule(
            group,
            description=name,
            amount_cents=1000,
            payer=who,
            split_type="personal",
            split_params={},
            category=rent_cat,
            frequency="monthly",
            day_of_month=1,
            start_date=D(2026, 1, 1),
        )

    add(home_group, payer, "one")
    one_rule = _count(w)
    add(home_group, payer, "two")
    assert _count(w) == one_rule  # N=1 and N=2 rules: same count

    ExchangeRate.objects.create(date=TODAY, currency="USD", rate_to_eur=1)
    t1 = create_group(p, "T1", "USD")
    add(t1, t1.members.get(profile=p), "t1a")
    add(t1, t1.members.get(profile=p), "t1b")
    one_trip = _count(w)
    t2 = create_group(p, "T2", "USD")
    add(t2, t2.members.get(profile=p), "t2a")
    assert _count(w) == one_trip + 1  # one rate read per foreign sub-group
    assert one_rule == 4  # links, rules, answers (066), members
