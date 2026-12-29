"""Ticket 081: what can still be spent today on a trip.

Bali, EUR, Ann and Bea, 10 to 19 December 2026, everything split equally. The whole group's
budget is 1,000.00. Flight 300.00 on 20 November and hotel 200.00 on 10 December are paid in
advance, so 500.00 are left for ten days: the plan is 50.00 a day.
"""

import datetime
from decimal import Decimal

import pytest
import time_machine
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from ledger.models import ExchangeRate, Expense, Group, GroupKind, Member, TripBudget
from ledger.services import analytics, categories, expenses, groups, trips
from ledger.services.analytics import Lens
from tests.export_kit import export_text
from tests.insights_world import InsightsWorld, cat, make_profile
from tests.interleave import sweep

pytestmark = pytest.mark.django_db
D = datetime.date
FLIGHT, HOTEL = 30000, 20000
# Per day, cents, from the 10th on.
SPENT = dict(
    zip(range(10, 20), (4000, 6500, 3500, 7200, 1800, 6100, 4000, 10000, 2000, 6000), strict=True)
)


def dec(day: int) -> D:
    return D(2026, 12, day)


FIRST, LAST = dec(10), dec(19)


def noon(day: D) -> datetime.datetime:
    return datetime.datetime.combine(day, datetime.time(12), tzinfo=datetime.UTC)


def client(profile) -> APIClient:
    c = APIClient()
    c.force_login(profile.user)
    return c


class Bali:
    def __init__(self):
        self.a, self.b = make_profile("Ann"), make_profile("Bea")
        self.home = groups.create_group(self.a, "Home", "EUR", as_main=True)
        groups.join_group_by_token(self.home.share_token, "Bea", profile=self.b, as_main=True)
        self.group = groups.create_group(self.a, "Bali", "EUR")
        groups.join_group_by_token(self.group.share_token, "Bea", profile=self.b)
        groups.set_kind(self.group, GroupKind.TRIP)
        self.ann, self.bea = (
            Member.objects.get(group=self.group, profile=p) for p in (self.a, self.b)
        )
        self.dining, self.groceries = (
            cat("Food and drink", "Dining out"),
            cat("Food and drink", "Groceries"),
        )
        self.plane, self.hotel = cat("Transportation", "Plane"), cat("Transportation", "Hotel")
        self.url = f"/api/groups/{self.group.id}/trip/"

    def spend(self, cents, day, category=None, *, description="Lunch", who=None):
        return InsightsWorld.spend(
            self.group,
            self.ann,
            cents,
            category or self.dining,
            day,
            who or [self.ann, self.bea],
            description,
        )

    def plan(self, budget: int | None = 100000, start=FIRST, end=LAST) -> "Bali":
        trips.set_dates(self.group, {"start_date": start, "end_date": end})
        if budget is not None:
            trips.create_budget(self.group, budget, self.a, personal=False)
        return self

    def prepaid(self) -> "Bali":
        self.spend(FLIGHT, D(2026, 11, 20), self.plane, description="Flight")
        self.spend(HOTEL, dec(10), self.hotel, description="Hotel")
        return self

    def until(self, day: int) -> "Bali":
        """Everything recorded up to that day."""
        for d, cents in SPENT.items():
            if d <= day:
                self.spend(cents, dec(d))
        return self

    def ask(self, day: D, viewer=None) -> dict:
        with time_machine.travel(noon(day), tick=False):
            r = client(viewer or self.a).get(self.url)
        assert r.status_code == 200, r.content
        return r.json()

    def row(self, day: D, viewer=None, person=None) -> dict:
        """The card of `day` when the phone's date is that day."""
        view = next(v for v in self.ask(day, viewer)["views"] if v["person_id"] == person)
        return next(d for d in view["days"] if d["date"] == day.isoformat())


@pytest.fixture
def bali():
    return Bali()


def figures(row: dict) -> tuple:
    return (
        row["state"],
        row["can_spend_cents"],
        row["over_cents"],
        row["coming_days_cents"],
        row["plan_diff_cents"],
        row["average_cents"],
        row["days_left"],
    )


# ---- KEY 1: the figure for today ----


@pytest.mark.parametrize(
    ("day", "recorded_until", "expected"),
    [
        # state, can spend, over, from tomorrow, against the plan, average, days left
        (10, 10, ("ok", 1000, None, 5111, 0, None, 10)),
        (14, 14, ("ok", 3000, None, 5400, -1200, 5300, 6)),
        (17, 17, ("over_today", None, 4367, 3450, 1900, 4729, 3)),
        (19, 18, ("ok", 4900, None, None, -100, 5011, 1)),
        (19, 19, ("over_budget", None, 1100, None, -100, 5011, 1)),
    ],
    ids=["first day", "middle", "over for today", "last day", "over budget"],
)
def test_what_can_be_spent_today(bali, day, recorded_until, expected):
    """KEY 1: the worked example of the plan, digit by digit."""
    bali.plan().prepaid().until(recorded_until)
    row = bali.row(dec(day))
    assert figures(row) == expected
    assert row["phase"] == "running"


def test_an_allowance_is_never_negative(bali):
    """KEY 1: overspent says how much over, on every date and for every budget."""
    bali.plan().prepaid().until(19)
    for budget in (1, 50000, 60000, 90000, 100000, 500000):
        TripBudget.objects.update(amount_cents=budget)
        for day in range(5, 24):
            for view in bali.ask(dec(day))["views"]:
                for row in view["days"]:
                    assert (row["can_spend_cents"] or 0) >= 0
                    assert (row["over_cents"] or 0) >= 0
                    assert (row["coming_days_cents"] or 0) >= 0


# ---- KEY 2: paid in advance ----


@pytest.mark.parametrize("what", ["plane", "hotel"])
def test_a_flight_and_a_hotel_only_change_the_money_left(bali, what):
    """KEY 2: 120.00 for a flight bought today takes 120 ÷ 6 days = 20.00 off today."""
    bali.plan().prepaid().until(14)
    before = bali.row(dec(14))
    bali.spend(12000, dec(14), getattr(bali, what))
    after = bali.row(dec(14))
    assert (before["can_spend_cents"], after["can_spend_cents"]) == (3000, 1000)
    same = ("before_cents", "today_cents", "later_cents", "average_cents", "days_left")
    assert {k: after[k] for k in same} == {k: before[k] for k in same}
    assert before["budget_left_cents"] - after["budget_left_cents"] == 12000


def test_the_same_amount_for_food_is_spent_today(bali):
    """Companion of KEY 2."""
    bali.plan().prepaid().until(14)
    bali.spend(12000, dec(14), bali.groceries)
    row = bali.row(dec(14))
    assert (row["state"], row["over_cents"]) == ("over_today", 9000)


@pytest.mark.parametrize("category", ["dining", "plane", "hotel", "own"])
@pytest.mark.parametrize("day", [9, 10])
def test_in_advance_or_per_day(bali, category, day):
    own = categories.create_category(bali.home.id, "Hotel", bali.dining.parent_id)
    bali.plan(None)
    made = bali.spend(1000, dec(day), own if category == "own" else getattr(bali, category))
    automatic = "before_start" if day == 9 else "category" if category in ("plane", "hotel") else ""

    def reason(per_day):
        Expense.objects.filter(pk=made.pk).update(per_day=per_day)
        (row,) = bali.ask(dec(12))["views"][0]["advance"]["rows"] or [{"reason": ""}]
        return row["reason"]

    assert reason(None) == automatic
    assert reason(True) == ""
    assert reason(False) == "by_hand"


# ---- KEY 3: a private budget ----


def everything_ann_can_ask(bali) -> dict[str, bytes]:
    ann, g = client(bali.a), f"/api/groups/{bali.group.id}/"
    asked = {
        path: ann.get(path)
        for path in (
            bali.url,
            g,
            "/api/groups/",
            f"{g}expenses/",
            f"{g}analytics/",
            f"{g}analytics/people/",
            f"{g}analytics/look-ahead/",
            "/api/home/analytics/",
            "/api/home/analytics/look-ahead/",
            f"/api/groups/{bali.home.id}/budgets/",
            f"/api/groups/{bali.home.id}/budgets/status/",
        )
    }
    assert {r.status_code for r in asked.values()} == {200}
    found = {path: r.content for path, r in asked.items()}
    found["export"] = export_text(ann.get("/api/account/export"))
    return found


def test_a_private_trip_budget_reaches_nobody_else(bali):
    """KEY 3: Ann gets the same bytes from everything, with and without Bea's private budget."""
    with time_machine.travel(noon(dec(14)), tick=False):
        bali.plan().prepaid().until(14)
        before = everything_ann_can_ask(bali)
        secret = trips.create_budget(bali.group, 43210, bali.b, personal=True)
        assert everything_ann_can_ask(bali) == before

        ann = client(bali.a)
        for method, body in (("patch", {"amount_cents": 1}), ("delete", None)):
            real, none = (
                getattr(ann, method)(f"{bali.url}budgets/{i}/", body, format="json")
                for i in (secret.id, 999999)
            )
            assert (real.status_code, real.content) == (404, none.content)
        secret.refresh_from_db()
        assert (secret.amount_cents, secret.deleted_at) == (43210, None)
        # Her own is free to be set: a refusal would say that somebody has one.
        mine = ann.post(f"{bali.url}budgets/", {"amount_cents": 5, "person": "me"}, format="json")
        assert mine.status_code == 201 and b"43210" not in mine.content


def test_the_owner_sees_it_and_decides_who_else_does(bali):
    """Companion of KEY 3."""
    with time_machine.travel(noon(dec(14)), tick=False):
        bali.plan().prepaid().until(14)
        secret = trips.create_budget(bali.group, 43210, bali.b, personal=True)
        ann, bea = client(bali.a), client(bali.b)
        url = f"{bali.url}budgets/{secret.id}/"
        view = next(v for v in bea.get(bali.url).json()["views"] if v["mine"])
        assert view["budget"]["amount_cents"] == 43210

        assert bea.patch(url, {"visible_to_others": True}, format="json").status_code == 200
        shared = next(v for v in ann.get(bali.url).json()["views"] if v["person_id"] == bali.bea.id)
        assert (shared["budget"]["amount_cents"], shared["mine"]) == (43210, False)
        assert shared["person_name"] == "Bea"
        for method, body in (("patch", {"amount_cents": 1}), ("delete", None)):
            r = getattr(ann, method)(url, body, format="json")
            assert (r.status_code, r.json()["code"]) == (403, "not_your_budget")
        secret.refresh_from_db()
        assert (secret.amount_cents, secret.deleted_at) == (43210, None)

        bea.patch(url, {"visible_to_others": False}, format="json")
        assert [v["person_id"] for v in ann.get(bali.url).json()["views"]] == [None, bali.ann.id]
        assert bea.delete(url).status_code == 204
        assert TripBudget.all_objects.get(pk=secret.pk).deleted_at is not None


@pytest.mark.parametrize("how", ["left", "access ended"])
def test_an_owner_who_left_shows_nothing(bali, how):
    bali.plan()
    trips.create_budget(bali.group, 43210, bali.b, personal=True, visible_to_others=True)
    assert len(bali.ask(dec(14))["views"]) == 3
    if how == "left":
        groups.leave_group(bali.group, bali.bea, accept_open_balance=True)
    else:
        # Ann took her place first (ADR 025).
        Member.objects.filter(pk=bali.ann.pk).update(guest_claimed_at=noon(D(2026, 1, 1)))
        bali.ann.refresh_from_db()
        groups.end_access(bali.group, bali.ann, bali.bea.id)
    assert [v["person_id"] for v in bali.ask(dec(14))["views"]] == [None, bali.ann.id]
    assert trips.visible(bali.group, bali.b).filter(owner=bali.b).count() == 0


def test_a_name_taken_over_by_somebody_else_does_not_bring_the_budget(bali):
    bali.plan()
    trips.create_budget(bali.group, 43210, bali.b, personal=True, visible_to_others=True)
    groups.leave_group(bali.group, bali.bea, accept_open_balance=True)
    groups.restore_access(bali.group, bali.ann, bali.bea.id)
    cyd = make_profile("Cyd")
    groups.claim_member(bali.group.share_token, bali.bea.id, [], cyd)
    for viewer in (bali.a, cyd):
        assert all((v["budget"] or {}).get("amount_cents") != 43210 for v in views(bali, viewer))
    # Back with the same account, under any name: it is there again.
    groups.join_group_by_token(bali.group.share_token, "Bea again", profile=bali.b)
    assert any((v["budget"] or {}).get("amount_cents") == 43210 for v in views(bali, bali.b))


def views(bali, viewer) -> list[dict]:
    return bali.ask(dec(14), viewer)["views"]


# ---- figures ----


def test_the_parts_add_up_to_insights(bali):
    """A + B + D + L is the "Spent" of Insights, for everyone and for each person."""
    gus = groups.join_group_by_token(bali.group.share_token, "Gus")
    bali.plan().prepaid().until(16)
    bali.spend(1001, dec(12), who=[bali.ann, bali.bea, gus])  # does not divide by three
    bali.spend(777, dec(13), who=[bali.bea])
    bali.spend(501, dec(25), description="After the end")
    expenses.delete_expense(bali.spend(99999, dec(13)))
    trips.create_budget(bali.group, 5000, bali.b, personal=True, visible_to_others=True)
    found = bali.ask(dec(14))["views"]
    assert [v["person_id"] for v in found] == [None, bali.ann.id, bali.bea.id]
    for view in found:
        lens = Lens(member=view["person_id"])
        total = analytics.spending_total(bali.group, D(2026, 1, 1), D(2026, 12, 31), lens=lens)
        assert total > 0
        for row in view["days"]:
            parts = row["before_cents"] + row["today_cents"] + row["later_cents"]
            assert view["advance"]["cents"] + parts == row["total_cents"] == total


@pytest.mark.parametrize("budget", [100, 1000, 9999, 100001])
def test_the_shares_never_add_up_to_more_than_is_left(bali, budget):
    """Spending exactly the share every day is never over and leaves nothing after the last."""
    bali.plan(budget)
    for day in range(10, 20):
        can = bali.row(dec(day))["can_spend_cents"]
        if can:
            bali.spend(can, dec(day))
        row = bali.row(dec(day))
        assert (row["state"], row["can_spend_cents"]) == ("ok", 0)
    assert row["budget_left_cents"] == 0


def test_an_expense_for_a_later_day_is_not_offered_again(bali):
    bali.plan().prepaid().until(14)
    bali.spend(6000, dec(17), description="Boat tour")
    row = bali.row(dec(14))
    assert (row["can_spend_cents"], row["later_cents"]) == (2000, 6000)
    # On its day it is spent then, and nowhere else.
    on_the_day = bali.row(dec(17))
    assert (on_the_day["today_cents"], on_the_day["later_cents"]) == (6000, 0)


@pytest.mark.parametrize(
    ("start", "end", "budget", "day", "expected"),
    [
        # phase, to go, left, state, coming days, budget left
        (None, None, 60000, 14, ("none", None, None, "ok", None, 10000)),
        (10, None, 60000, 14, ("open", None, None, "ok", None, 10000)),
        (10, None, None, 14, ("open", None, None, None, None, None)),
        (10, 19, 60000, 9, ("before", 1, None, "ok", 1000, 10000)),
        (10, 19, 40000, 9, ("before", 1, None, "over_budget", None, 0)),
        (10, 19, 60000, 10, ("running", None, 10, "ok", 1111, 10000)),
        (10, 19, 40000, 10, ("running", None, 10, "over_budget", None, 0)),
        (10, 19, 60000, 19, ("running", None, 1, "ok", None, 10000)),
        (10, 19, 60000, 20, ("after", None, None, "ok", None, 10000)),
        (14, 14, 60000, 14, ("running", None, 1, "ok", None, 10000)),
        (10, 19, None, 14, ("running", None, 6, None, None, None)),
    ],
)
def test_phases(bali, start, end, budget, day, expected):
    bali.prepaid()  # 500.00
    bali.plan(budget, start and dec(start), end and dec(end))
    row = bali.row(dec(day))
    keys = ("phase", "days_to_go", "days_left", "state", "coming_days_cents", "budget_left_cents")
    assert tuple(row[k] for k in keys) == expected


def test_nothing_set_means_no_card(bali):
    bali.prepaid()
    nothing = {
        "currency": "EUR",
        "start_date": None,
        "end_date": None,
        "finished_from": None,
        "views": [],
    }
    assert bali.ask(dec(14)) == nothing
    bali.plan()
    assert bali.ask(dec(14))["views"]
    groups.set_kind(bali.group, GroupKind.OTHER)  # hidden, not deleted
    assert bali.ask(dec(14)) == nothing
    groups.set_kind(bali.group, GroupKind.TRIP)
    assert bali.ask(dec(14))["views"][0]["budget"]["amount_cents"] == 100000


def foreign(bali, currency, cents, day):
    made = bali.spend(cents, dec(day))
    Expense.objects.filter(pk=made.pk).update(original_currency=currency)


def test_the_second_currency(bali):
    """Paid in most often within three days, converted at the newest stored rate."""
    bali.plan(80000)
    for day, value in ((13, 15000), (14, 16000)):
        ExchangeRate.objects.create(date=dec(day), currency="IDR", rate_to_eur=Decimal(value))
    ExchangeRate.objects.create(date=dec(14), currency="USD", rate_to_eur=Decimal("1.25"))

    def local(day=14):
        return bali.row(dec(day))["local"]

    assert local() is None  # nothing recorded
    bali.spend(5000, dec(12))
    assert local() is None  # the group's own currency
    foreign(bali, "USD", 100, 11)  # one day too old
    foreign(bali, "USD", 100, 12)
    foreign(bali, "USD", 100, 14)
    shown = bali.row(dec(14))["can_spend_cents"]
    assert local() == {"currency": "USD", "cents": round(shown * 5 / 4)}
    foreign(bali, "IDR", 101, 13)
    foreign(bali, "IDR", 101, 14)  # two and two: the larger sum
    shown = bali.row(dec(14))["can_spend_cents"]
    assert local() == {"currency": "IDR", "cents": shown * 16000}


def test_a_missing_rate_leaves_the_card_without_the_second_line(bali):
    bali.plan()
    foreign(bali, "IDR", 1000, 14)
    row = bali.row(dec(14))
    assert (row["local"], row["can_spend_cents"]) == (None, 100000 // 6 - 1000)


# ---- whose today ----


@pytest.mark.parametrize("clock", ["00:30", "11:30", "23:30"])
def test_the_rows_cover_every_date_on_earth(bali, clock):
    bali.plan()
    now = datetime.datetime.fromisoformat(f"2026-12-14T{clock}+00:00")
    offered = [d["date"] for d in trips.report(bali.group, bali.ann, now)["views"][0]["days"]]
    assert offered == sorted(set(offered)) and len(offered) <= 17
    for hours in range(-12, 15):
        here = now.astimezone(datetime.timezone(datetime.timedelta(hours=hours))).date()
        # Two weeks without a connection, too.
        assert {here, here + datetime.timedelta(days=14)} <= set(offered)


def test_each_date_has_its_own_figure(bali):
    """23:30 in Rome is the 29th in Bangkok: both days are in one answer, and they differ."""
    bali.plan().prepaid().until(14)
    now = datetime.datetime(2026, 12, 14, 22, 30, tzinfo=datetime.UTC)
    days = {d["date"]: d for d in trips.report(bali.group, bali.ann, now)["views"][0]["days"]}
    rome, bangkok = days[dec(14)], days[dec(15)]
    assert (rome["can_spend_cents"], bangkok["can_spend_cents"]) == (3000, 5400)
    assert (rome["days_left"], bangkok["days_left"]) == (6, 5)


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_an_expense_saved_during_the_read_is_in_all_figures_or_in_none():
    bali = Bali().plan().prepaid().until(14)

    def fresh():
        Expense.objects.filter(description="During").update(deleted_at=noon(dec(14)))
        return lambda: bali.spend(1200, dec(14), description="During")

    def read():
        # Read again each time: a member that remembers its profile saves a statement.
        return trips.report(bali.group, Member.objects.get(pk=bali.ann.pk), noon(dec(14)))

    steps = sweep(read, fresh)
    assert [s.position for s in steps if s.is_mixed] == []


# ---- writing ----


def test_dates_and_their_refusals(bali):
    ann = client(bali.a)

    def patch(**body):
        r = ann.patch(bali.url, body, format="json")
        bali.group.refresh_from_db()
        stored = tuple(d and d.isoformat() for d in (bali.group.trip_start, bali.group.trip_end))
        return (r.status_code, r.json().get("code"), *stored)

    first, last = "2026-12-10", "2026-12-19"
    assert patch(end_date=last) == (400, "trip_needs_start", None, None)
    assert patch(start_date=last, end_date=first) == (400, "invalid_range", None, None)
    assert patch() == (400, "invalid_request", None, None)
    assert patch(start_date=first) == (200, None, first, None)
    assert patch(end_date="2026-12-09") == (400, "invalid_range", first, None)
    assert patch(end_date=last) == (200, None, first, last)
    assert patch(start_date=None) == (400, "trip_needs_start", first, last)
    assert patch(end_date=first) == (200, None, first, first)  # one day
    assert patch(start_date=None, end_date=None) == (200, None, None, None)
    groups.set_kind(bali.group, GroupKind.OTHER)
    assert patch(start_date=first) == (400, "not_a_trip", None, None)


def test_budgets_and_their_refusals(bali):
    ann = client(bali.a)

    def post(**body):
        r = ann.post(f"{bali.url}budgets/", body, format="json")
        return r.status_code, r.json().get("code")

    assert post(amount_cents=0) == (400, "invalid_amount")
    assert post(amount_cents=1.5) == (400, "invalid_request")
    assert post(amount_cents=500, visible_to_others=True) == (400, "not_personal")
    assert post(amount_cents=500) == (201, None)
    assert post(amount_cents=600) == (409, "budget_exists")
    assert post(amount_cents=700, person="me") == (201, None)
    assert post(amount_cents=800, person="me") == (409, "budget_exists")
    group_budget = TripBudget.objects.get(owner=None)
    url = f"{bali.url}budgets/{group_budget.id}/"
    assert client(bali.b).patch(url, {"amount_cents": 0}, format="json").status_code == 400
    # Any member with an account changes the whole group's.
    assert client(bali.b).patch(url, {"amount_cents": 900}, format="json").status_code == 200
    assert client(bali.b).delete(url).status_code == 204
    assert post(amount_cents=600) == (201, None)  # free again; the old row stays
    assert TripBudget.all_objects.filter(owner=None).count() == 2
    groups.set_kind(bali.group, GroupKind.HOME)
    TripBudget.objects.all().delete()
    assert post(amount_cents=600) == (400, "not_a_trip")


def test_a_guest_sees_the_groups_budget_and_sets_nothing(bali, world):
    groups.set_kind(world.rome, GroupKind.TRIP)
    ann = world.member(world.a, world.rome)
    trips.set_dates(world.rome, {"start_date": dec(10)})
    trips.create_budget(world.rome, 5000, world.a, personal=False)
    trips.create_budget(world.rome, 7000, world.a, personal=True)
    guest, url = world.guest_client(), f"/api/groups/{world.rome.id}/trip/"
    seen = guest.get(url).json()["views"]
    assert [(v["person_id"], v["budget"] and v["budget"]["amount_cents"]) for v in seen] == [
        (None, 5000),
        (world.gus.id, None),
    ]
    for method, tail, body in (
        ("patch", "", {"start_date": None}),
        ("post", "budgets/", {"amount_cents": 1, "person": "me"}),
        ("delete", f"budgets/{TripBudget.objects.get(owner=None).id}/", None),
    ):
        assert getattr(guest, method)(url + tail, body, format="json").status_code == 401
    assert TripBudget.objects.count() == 2 and ann.profile_id == world.a.id


def test_a_solo_trip_has_a_personal_budget_only(bali):
    alone = groups.create_group(bali.a, "Oslo", "EUR")
    groups.set_kind(alone, GroupKind.TRIP)
    with pytest.raises(Exception) as refused:
        trips.create_budget(alone, 5000, bali.a, personal=False)
    assert refused.value.code == "solo_group"
    trips.create_budget(alone, 5000, bali.a, personal=True)
    me = Member.objects.get(group=alone)
    assert [v["person_id"] for v in trips.report(alone, me)["views"]] == [me.id]
    # Somebody joins: they do not see it.
    groups.join_group_by_token(alone.share_token, "Bea", profile=bali.b)
    bea = Member.objects.get(group=alone, profile=bali.b)
    assert trips.report(alone, bea)["views"] == []


def test_the_database_refuses_what_the_service_refuses(bali):
    def refused(write) -> str:
        with pytest.raises(IntegrityError) as exc, transaction.atomic():
            write()
        return exc.value.__cause__.diag.constraint_name

    group = Group.objects.filter(pk=bali.group.pk)
    assert refused(lambda: group.update(trip_end=dec(1))) == "group_trip_end_after_start"
    assert (
        refused(lambda: group.update(trip_start=dec(2), trip_end=dec(1)))
        == "group_trip_end_after_start"
    )
    group.update(trip_start=dec(1), trip_end=dec(1))

    def make(**extra):
        return TripBudget.objects.create(**{"group": bali.group, "amount_cents": 1, **extra})

    assert refused(lambda: make(amount_cents=0)) == "trip_budget_amount_positive"
    assert refused(lambda: make(visible_to_others=True)) == "trip_budget_only_personal_is_shared"
    make()
    assert refused(make) == "uniq_live_group_trip_budget"
    make(owner=bali.a, visible_to_others=True)
    assert refused(lambda: make(owner=bali.a)) == "uniq_live_personal_trip_budget"
    make(owner=bali.b)


def test_the_choice_on_an_expense(bali):
    """Set, kept by other edits, taken back; "by hand" shows up in the card."""
    bali.plan()
    ann, base = client(bali.a), f"/api/groups/{bali.group.id}/expenses/"
    body = {
        "description": "Dive course",
        "amount_cents": 9000,
        "date": "2026-12-12",
        "category": bali.dining.id,
        "payer_member": bali.ann.id,
        "preset": "equal",
    }
    assert ann.post(base, body, format="json").json()["per_day"] is None
    made = ann.post(base, {**body, "per_day": False}, format="json").json()
    assert made["per_day"] is False
    url = f"{base}{made['id']}/"
    assert ann.patch(url, {"amount_cents": 8000}, format="json").json()["per_day"] is False
    assert ann.patch(url, {"per_day": "no"}, format="json").status_code == 400
    assert ann.patch(url, {"per_day": True}, format="json").json()["per_day"] is True
    assert ann.patch(url, {"per_day": None}, format="json").json()["per_day"] is None


# Every file that may name the TripBudget table, and why it cannot show a private one.
READERS = {
    "ledger/services/trips.py": "`visible` is defined here",
    "ledger/services/groups.py": "purge of a solo group",
    "accounts/services/export.py": "the whole group's and my own",
}


def test_every_reader_of_the_trip_budgets_is_known():
    import ast

    from tests.source_scan import backend_sources

    found = {
        s.path
        for s in backend_sources()
        if not s.is_migration
        and any(isinstance(n, ast.Name) and n.id == "TripBudget" for n in ast.walk(s.tree))
    }
    assert found == set(READERS)


def test_the_export_holds_my_trip_budgets_and_no_shared_one(bali):
    bali.plan(7654321)
    trips.create_budget(bali.group, 3456789, bali.a, personal=True)
    trips.create_budget(bali.group, 1234567, bali.b, personal=True, visible_to_others=True)
    text = export_text(client(bali.a).get("/api/account/export"))
    assert b"7654321" in text and b"3456789" in text and b"1234567" not in text
    assert b'"start_date": "2026-12-10"' in text
