"""Ticket 082: a finished trip's summary, and the table of the viewer's trips.

The trip is 081's Bali (test_trips.py): 10 to 19 December 2026, budget 1,000.00, flight 300.00 on
20 November, hotel 200.00 on the 10th, 511.00 of daily spending. Ann and Bea share everything
equally; Carl, a guest, shares only the 100.00 on the 17th; Dan has no share in anything.
"""

import datetime
from decimal import Decimal

import pytest
import time_machine
from django.db import connection
from django.test.utils import CaptureQueriesContext

from ledger.models import ExchangeRate, Expense, GroupKind, Member
from ledger.services import analytics, balances, expenses, groups, trip_summary, trips
from tests.insights_world import InsightsWorld, cat, make_profile
from tests.interleave import sweep
from tests.test_trips import SPENT, Bali, client, dec, noon

pytestmark = pytest.mark.django_db
D = datetime.date
DAY = datetime.timedelta(days=1)
AFTER = D(2027, 1, 20)


class Finished(Bali):
    """Bali with all its expenses, and four people."""

    def __init__(self):
        super().__init__()
        self.carl = groups.join_group_by_token(self.group.share_token, "Carl")
        self.dan = groups.join_group_by_token(self.group.share_token, "Dan")
        self.plan().prepaid()
        for day, cents in SPENT.items():
            who = [self.ann, self.bea, self.carl] if day == 17 else None
            self.spend(cents, dec(day), who=who, description=f"Day {day}")
        self.summary_url = f"{self.url}summary/"

    def messy(self) -> "Finished":
        """Everything that could be counted twice or not at all: 67.77 more."""
        self.spend(777, dec(13), who=[self.bea])
        expenses.create_expense_from_preset(
            self.group,
            preset="equal",
            payer_id=self.bea.id,
            member_ids=[self.ann.id, self.bea.id],
            description="Boat",
            currency="EUR",
            date=dec(14),
            category=cat("Entertainment", "Other"),
            amount_cents=1000,
            original_amount_cents=1100,
            original_currency="USD",
            rate_used=Decimal(10) / Decimal(11),
        )
        self.spend(5000, D(2027, 1, 5), self.groceries, description="Late fine")
        expenses.delete_expense(self.spend(99999, dec(13)))
        return self


@pytest.fixture
def bali():
    return Finished()


def get(profile, path: str, **params) -> dict:
    with time_machine.travel(noon(AFTER), tick=False):
        r = client(profile).get(path, params)
    assert r.status_code == 200, r.content
    return r.json()


def summary(bali, viewer=None) -> dict:
    return get(viewer or bali.a, bali.summary_url)


def person(found: dict, member: Member) -> dict:
    return next(p for p in found["people"] if p["person"] == member.id)


# ---- KEY 1: the numbers of Insights ----


def check_against_insights(bali, found: dict) -> None:
    base = f"/api/groups/{bali.group.id}/analytics/"
    span = {"from": found["from"], "to": found["to"]}
    by_category = get(bali.a, base, by="category", **span)
    assert found["total_cents"] == by_category["total_cents"]
    assert found["categories"] == by_category["rows"]

    people = {p["person"]: p for p in get(bali.a, f"{base}people/", **span)["people"]}
    assert [p["person"] for p in found["people"]] == list(people)
    for p in found["people"]:
        same = people[p["person"]]
        assert (p["spent_cents"], p["paid_cents"]) == (same["spent_cents"], same["paid_cents"])
        assert (p["label"], p["color_slot"]) == (same["label"], same["color_slot"])
    assert sum(p["spent_cents"] for p in found["people"]) == found["total_cents"]

    assert found["top_expenses"][:3] == get(bali.a, base, by="top_expenses", **span)["rows"]
    assert len(found["top_expenses"]) == 5

    days = {r["key"]: r["cents"] for r in get(bali.a, base, by="day")["rows"]}
    assert found["top_day"]["cents"] == days[found["top_day"]["date"]]

    card = get(bali.a, bali.url)["views"][0]
    daily = sum(card["days"][0][f"{part}_cents"] for part in ("before", "today", "later"))
    assert (found["advance_cents"], found["on_spot_cents"]) == (card["advance"]["cents"], daily)
    assert found["advance_cents"] + found["on_spot_cents"] == found["total_cents"]


def test_the_summary_equals_insights_for_the_same_dates(bali):
    """KEY 1: literal cents, and every figure against the Insights API."""
    found = summary(bali)
    assert (found["from"], found["to"]) == ("2026-11-20", "2026-12-19")
    assert found["total_cents"] == 101100
    assert (found["advance_cents"], found["on_spot_cents"]) == (50000, 51100)
    assert (found["days"], found["people_count"]) == (10, 3)
    assert (found["per_day_cents"], found["on_spot_per_day_cents"]) == (10110, 5110)
    assert found["per_person_day_cents"] == 3370
    assert [p["spent_cents"] for p in found["people"]] == [48884, 48883, 3333, 0]
    assert found["top_day"] == {"date": "2026-12-10", "cents": 24000, "advance_cents": 20000}
    check_against_insights(bali, found)

    found = summary(bali.messy())
    assert (found["from"], found["to"]) == ("2026-11-20", "2027-01-05")
    assert found["total_cents"] == 101100 + 777 + 1000 + 5000
    assert (found["advance_cents"], found["days"]) == (50000, 10)
    check_against_insights(bali, found)


def test_a_trip_longer_than_the_by_day_card_has_the_same_most_expensive_day(bali):
    trips.set_dates(bali.group, {"end_date": D(2027, 3, 1)})
    bali.spend(70000, D(2027, 2, 20))
    found = summary(bali)
    span = D.fromisoformat(found["from"]), D.fromisoformat(found["to"])
    by_day = analytics.spending_by_day(bali.group, *span)
    assert found["top_day"]["date"] == "2027-02-20"
    assert found["top_day"]["cents"] == by_day[D(2027, 2, 20)] == max(by_day.values())


# ---- KEY 4: budgets ----


def test_a_private_trip_budget_is_not_in_anybody_elses_summary(bali):
    """KEY 4: Ann and a guest get the same bytes with and without Bea's private budget."""
    with time_machine.travel(noon(AFTER), tick=False):
        ann = client(bali.a)
        before = ann.get(bali.summary_url).content
        assert b"101100" in before
        budget = trips.create_budget(bali.group, 43210, bali.b, personal=True)
        assert ann.get(bali.summary_url).content == before
        guest = trip_summary.report(bali.group, bali.carl)
        assert [b["person_id"] for b in guest["budgets"]] == [None]

    mine = next(b for b in summary(bali, bali.b)["budgets"] if b["person_id"] == bali.bea.id)
    assert (mine["amount_cents"], mine["mine"]) == (43210, True)
    trips.update_budget(budget, visible_to_others=True)
    shared = next(b for b in summary(bali)["budgets"] if b["person_id"] == bali.bea.id)
    assert (shared["amount_cents"], shared["mine"], shared["person_name"]) == (43210, False, "Bea")


def test_planned_against_spent(bali):
    trips.create_budget(bali.group, 50000, bali.a, personal=True)
    whole, mine = summary(bali)["budgets"]
    assert whole == {
        "person_id": None,
        "person_name": None,
        "mine": False,
        "amount_cents": 100000,
        "spent_cents": 101100,
        "left_cents": -1100,
    }
    assert (mine["person_id"], mine["mine"]) == (bali.ann.id, True)
    assert (mine["spent_cents"], mine["left_cents"]) == (48884, 1116)


# ---- people and days ----


def test_somebody_in_one_expense_counts_for_every_day_and_a_name_without_a_share_does_not(bali):
    found = summary(bali)
    assert [p["expense_count"] for p in found["people"]] == [12, 12, 1, 0]
    assert (found["expense_count"], found["people_count"]) == (12, 3)
    assert person(found, bali.carl)["per_day_cents"] == 333
    assert person(found, bali.dan)["per_day_cents"] == 0


def test_somebody_who_only_paid_is_listed_and_not_counted(bali):
    InsightsWorld.spend(bali.group, bali.dan, 3000, bali.dining, dec(11), [bali.ann], "Treat")
    found = summary(bali)
    assert found["people_count"] == 3
    assert (person(found, bali.dan)["paid_cents"], person(found, bali.dan)["spent_cents"]) == (
        3000,
        0,
    )


@pytest.mark.parametrize(
    ("total", "days", "people", "per_day", "per_person_day"),
    [
        (101100, 10, 3, 10110, 3370),
        (100, 1, 1, 100, 100),
        (1000, 3, 1, 333, 333),
        (25, 1, 2, 25, 12),  # 12.5: half to even
        (75, 1, 2, 75, 38),  # 37.5
        (0, 5, 0, 0, None),
        (500, None, 1, None, None),
    ],
)
def test_per_person_per_day(total, days, people, per_day, per_person_day):
    found = trip_summary.averages(total, days, people)
    assert found == (per_day, per_person_day)


def solo_trip(name: str, profile, currency="EUR"):
    group = groups.create_group(profile, name, currency)
    groups.set_kind(group, GroupKind.TRIP)
    return group, Member.objects.get(group=group, profile=profile)


def test_a_trip_of_one_person():
    ann = make_profile("Ann")
    group, me = solo_trip("Alps", ann)
    trips.set_dates(group, {"start_date": dec(1), "end_date": dec(4)})
    InsightsWorld.spend(group, me, 1000, cat("Food and drink", "Groceries"), dec(2))
    found = get(ann, f"/api/groups/{group.id}/trip/summary/")
    assert (found["people_count"], found["per_day_cents"], found["per_person_day_cents"]) == (
        1,
        250,
        250,
    )
    assert (found["budgets"], found["settled"]) == ([], True)


PLANE, HOTEL = ("Transportation", "Plane"), ("Transportation", "Hotel")
FOOD = ("Food and drink", "Groceries")


@pytest.mark.parametrize(
    ("start", "end", "rows", "expected"),
    [
        # first, last, days, finished from
        (dec(10), dec(19), [(FOOD, dec(12))], (dec(10), dec(19), 10, dec(20))),
        (dec(10), dec(10), [], (dec(10), dec(10), 1, dec(11))),
        (dec(10), dec(19), [(FOOD, dec(25))], (dec(10), dec(19), 10, dec(20))),
        # Without a last day: the last daily expense; finished two weeks after the last one.
        (dec(10), None, [(FOOD, dec(12)), (FOOD, dec(14))], (dec(10), dec(14), 5, dec(28))),
        (dec(10), None, [(PLANE, D(2026, 9, 1)), (FOOD, dec(9))], (dec(10), dec(10), 1, None)),
        # No dates: a flight three months before is no day of the trip.
        (
            None,
            None,
            [(PLANE, D(2026, 9, 1)), (FOOD, dec(12)), (FOOD, dec(14))],
            (dec(12), dec(14), 3, dec(28)),
        ),
        (
            None,
            None,
            [(FOOD, dec(12)), (HOTEL, dec(16))],
            (dec(12), dec(12), 1, dec(30)),
        ),
        # Only a flight and a hotel: still to come.
        (None, None, [(PLANE, dec(1)), (HOTEL, dec(3))], (dec(1), dec(3), 3, None)),
        (None, None, [], (None, None, None, None)),
        (dec(10), None, [], (dec(10), dec(10), 1, None)),
    ],
)
def test_the_days_of_a_trip_and_when_it_is_finished(start, end, rows, expected):
    ann = make_profile("Ann")
    group, me = solo_trip("Trip", ann)
    if start:
        trips.set_dates(group, {"start_date": start, "end_date": end})
    for category, day in rows:
        InsightsWorld.spend(group, me, 1000, cat(*category), day)
    found = get(ann, f"/api/groups/{group.id}/trip/summary/")
    first, last, days, finished = expected
    assert (found["first"], found["last"], found["days"], found["finished_from"]) == (
        first and first.isoformat(),
        last and last.isoformat(),
        days,
        finished and finished.isoformat(),
    )
    # The card has the same date, also while nothing is set.
    card = get(ann, f"/api/groups/{group.id}/trip/")
    assert card["finished_from"] == found["finished_from"]


def test_a_choice_by_hand_decides_which_days_count():
    ann = make_profile("Ann")
    group, me = solo_trip("Trip", ann)
    InsightsWorld.spend(group, me, 1000, cat(*FOOD), dec(12))
    late = InsightsWorld.spend(group, me, 1000, cat(*FOOD), dec(20))
    Expense.objects.filter(pk=late.pk).update(per_day=False)
    found = get(ann, f"/api/groups/{group.id}/trip/summary/")
    assert (found["last"], found["finished_from"]) == ("2026-12-12", "2027-01-03")


def test_the_most_expensive_day_is_a_day_of_the_trip_and_a_tie_goes_to_the_earlier(bali):
    bali.spend(90000, D(2026, 11, 20))  # before the trip
    bali.spend(90000, D(2027, 1, 5))  # after it
    bali.spend(14000, dec(17))  # 240.00, as the 10th
    assert summary(bali)["top_day"]["date"] == "2026-12-10"
    bali.spend(1, dec(17))
    assert summary(bali)["top_day"] == {"date": "2026-12-17", "cents": 24001, "advance_cents": 0}


def test_settled_follows_the_balances(bali):
    assert summary(bali)["settled"] is False
    nets = balances.net_balances(bali.group)
    for debtor in (bali.bea, bali.carl):
        balances.record_settlement(bali.group, debtor, bali.ann, -nets[debtor.id], dec(20))
    assert summary(bali)["settled"] is True


def test_only_a_trip_has_a_summary(bali):
    groups.set_kind(bali.group, GroupKind.OTHER)
    r = client(bali.a).get(bali.summary_url)
    assert (r.status_code, r.json()["code"]) == (400, "not_a_trip")
    assert client(bali.a).get(bali.url).json()["finished_from"] is None
    assert get(bali.a, COMPARE)["trips"] == []


def test_a_trip_without_expenses():
    ann = make_profile("Ann")
    group, _ = solo_trip("Trip", ann)
    trips.set_dates(group, {"start_date": dec(1), "end_date": dec(4)})
    found = get(ann, f"/api/groups/{group.id}/trip/summary/")
    assert (found["total_cents"], found["expense_count"], found["top_day"]) == (0, 0, None)
    assert (found["people_count"], found["per_person_day_cents"]) == (0, None)


# ---- compare ----

COMPARE = "/api/trips/compare/"


def names(found: dict) -> list[str]:
    return [t["name"] for t in found["trips"]]


def test_trips_of_others_never_appear_in_compare(bali):
    """KEY 3: the same bytes with and without a trip of Bea and Carl, and after leaving one."""
    with time_machine.travel(noon(AFTER), tick=False):
        ann = client(bali.a)
        before = ann.get(COMPARE).content
        assert names(ann.get(COMPARE).json()) == ["Bali"]
        secret, bea = solo_trip("Secret", bali.b)
        groups.join_group_by_token(secret.share_token, "Carl")
        InsightsWorld.spend(secret, bea, 77777, bali.dining, dec(12))
        assert ann.get(COMPARE).content == before
        assert names(client(bali.b).get(COMPARE).json()) == ["Bali", "Secret"]

        groups.join_group_by_token(secret.share_token, "Ann", profile=bali.a)
        assert names(ann.get(COMPARE).json()) == ["Bali", "Secret"]
        groups.leave_group(secret, Member.objects.get(group=secret, profile=bali.a))
        assert ann.get(COMPARE).content == before


def test_a_guest_session_compares_the_trips_it_joined(world):
    for group in (world.rome, world.home):
        groups.set_kind(group, GroupKind.TRIP)
    guest = world.guest_client()
    assert names(guest.get(COMPARE).json()) == ["Rome"]


def test_compare_has_the_figures_of_each_summary(bali):
    bali.messy()
    for n, currency in enumerate(("EUR", "USD", "JPY", "EUR")):
        group, me = solo_trip(f"T{n}", bali.a, currency)
        cyd = groups.join_group_by_token(group.share_token, "Cyd")
        for i in range(n + 1):
            InsightsWorld.spend(group, me, 1000 + 7 * i, bali.dining, dec(1 + 3 * i), [me, cyd])
    found = get(bali.a, COMPARE)["trips"]
    assert len(found) == 5
    for row in found:
        same = get(bali.a, f"/api/groups/{row['group_id']}/trip/summary/")
        for key in (
            "currency",
            "first",
            "last",
            "days",
            "finished_from",
            "people_count",
            "total_cents",
            "per_person_day_cents",
        ):
            assert row[key] == same[key], (row["name"], key)


def test_a_foreign_trip_is_converted_day_by_day(bali):
    for day, rate in ((1, 160), (2, 200)):
        ExchangeRate.objects.create(date=dec(day), currency="JPY", rate_to_eur=rate)
    tokyo, me = solo_trip("Tokyo", bali.a, "JPY")
    InsightsWorld.spend(tokyo, me, 160000, bali.dining, dec(1))
    InsightsWorld.spend(tokyo, me, 300000, bali.dining, dec(2))
    found = get(bali.a, COMPARE)
    row = next(t for t in found["trips"] if t["name"] == "Tokyo")
    assert (found["currency"], row["currency"], row["total_cents"]) == ("EUR", "JPY", 460000)
    # 1,600 at 160 and 3,000 at 200; the whole at one rate would be 28.75 or 23.00.
    assert row["converted"] == {"total_cents": 2500, "per_person_day_cents": 1250}
    own = next(t for t in found["trips"] if t["name"] == "Bali")
    assert own["converted"] == {"total_cents": 101100, "per_person_day_cents": 3370}


def test_a_missing_rate_leaves_the_converted_amount_out(bali):
    group, me = solo_trip("Tokyo", bali.a, "JPY")
    InsightsWorld.spend(group, me, 160000, bali.dining, dec(1))
    row = next(t for t in get(bali.a, COMPARE)["trips"] if t["name"] == "Tokyo")
    assert (row["total_cents"], row["converted"]) == (160000, None)


# ---- reads ----


def count(profile, path: str) -> int:
    c = client(profile)
    c.get(path)
    with CaptureQueriesContext(connection) as ctx:
        assert c.get(path).status_code == 200
    return len(ctx)


def test_the_query_count_does_not_grow(bali):
    few = count(bali.a, bali.summary_url)
    for i in range(30):
        bali.spend(100 + i, dec(10 + i % 9))
    assert count(bali.a, bali.summary_url) == few

    pages = (COMPARE, "/api/groups/")
    one, me = solo_trip("One", bali.a)
    InsightsWorld.spend(one, me, 1000, bali.dining, dec(1))
    before = [count(bali.a, p) for p in pages]
    for i in range(12):
        group, me = solo_trip(f"T{i}", bali.a)
        InsightsWorld.spend(group, me, 1000, bali.dining, dec(1 + i))
    assert [count(bali.a, p) for p in pages] == before


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.parametrize("what", ["summary", "compare"])
def test_one_moment(what):
    """An expense saved during the read is in all figures or in none."""
    bali = Finished()

    def fresh():
        Expense.objects.filter(description="During").update(deleted_at=noon(dec(20)))
        return lambda: bali.spend(1200, dec(19), description="During", who=[bali.dan])

    def read():
        if what == "compare":
            return trip_summary.compare(type(bali.a).objects.get(pk=bali.a.pk), [])
        return trip_summary.report(bali.group, Member.objects.get(pk=bali.ann.pk))

    steps = sweep(read, fresh)
    assert [s.position for s in steps if s.is_mixed] == []


def test_the_summary_does_its_sums_elsewhere():
    """No query and no aggregate of its own: every figure is one that Insights or the card has."""
    import ast

    from tests.source_scan import backend_sources

    source = next(s for s in backend_sources() if s.path == "ledger/services/trip_summary.py")
    used = {n.attr for n in ast.walk(source.tree) if isinstance(n, ast.Attribute)}
    assert not used & {"objects", "all_objects", "aggregate", "annotate"}
