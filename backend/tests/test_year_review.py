"""Ticket 065: Year in review. Every number is Insights' number, and an incomplete year before is
never compared."""

import datetime
import json

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from accounts.services.access import GUEST_KEY
from ledger.api import views
from ledger.models import Expense
from ledger.services import home as home_service
from ledger.services.analytics import Lens
from ledger.services.groups import create_group, join_group_by_token
from tests.people_world import add
from tests.year_world import TODAY, YearWorld

pytestmark = pytest.mark.django_db
D = datetime.date


@pytest.fixture
def w(monkeypatch):
    monkeypatch.setattr(views, "today", lambda: TODAY)
    return YearWorld()


def get(viewer, path, status=200, **params):
    c = APIClient()
    c.force_login(viewer.user)
    res = c.get(f"/api/{path}", params)
    assert res.status_code == status, (path, params, res.content)
    return res.json()


def home(w, year=2026, viewer=None, **params):
    return get(viewer or w.a, "home/analytics/year/", year=year, **params)


def of_group(w, group, year=2026, status=200, **params):
    return get(w.a, f"groups/{group.id}/analytics/year/", status, year=year, **params)


def cents(rows) -> dict:
    return {r["key"]: r["cents"] for r in rows}


# ---- KEY 1 ----

# (scope, year, person) -> total in cents, by hand from the fixture.
TOTALS = {
    ("home", 2026, None): 148701,
    ("home", 2026, "ann"): 72451,
    ("home", 2026, "bea"): 76250,
    ("home", 2025, None): 62000,
    ("home", 2025, "ann"): 35000,
    ("home", 2025, "bea"): 27000,
    ("life", 2026, None): 90701,
    ("life", 2026, "ann"): 42951,
    ("life", 2026, "bea"): 46750,
    ("life", 2025, None): 62000,
    ("life", 2025, "ann"): 35000,
    ("life", 2025, "bea"): 27000,
    ("flat", 2026, None): 41000,
    ("flat", 2026, "ann"): 20500,
}


@pytest.mark.parametrize(("where", "year", "who"), TOTALS)
def test_every_number_equals_insights_for_the_same_year_group_and_person(w, where, year, who):
    group = w.flat if where == "flat" else w.life
    if where == "home":
        base, spread = "home/analytics/", {"trips": "spread"}
        ids = {"ann": w.a.id, "bea": w.b.id}
    else:
        base, spread = f"groups/{group.id}/analytics/", {}
        ids = {"ann": w.f_ann.id if where == "flat" else w.ann.id, "bea": w.bea.id}
    person = {"person": ids[who]} if who else {}
    span = {"from": f"{year}-01-01", "to": f"{year}-12-31"}

    def insights(dates=span, **params):
        return get(w.a, base, **dates, **spread, **person, **params)

    got = get(w.a, f"{base}year/", year=year, **person)
    by_category = insights(by="category")
    assert got["total_cents"] == by_category["total_cents"] == TOTALS[where, year, who]
    assert got["per_month_cents"] == by_category["per_month_cents"]
    assert got["categories"] == [r for r in by_category["rows"] if r["cents"]]
    assert {m["key"]: m["cents"] for m in got["months"] if m["cents"]} == cents(
        insights(by="month")["rows"]
    )
    for name in ("highest", "lowest"):
        if got[name]:
            assert got[name] in got["months"]

    if got["compare"]:
        then = {"from": got["compare"]["from"], "to": got["compare"]["to"]}
        before = insights(then, by="category")
        assert got["compare"]["total_cents"] == before["total_cents"]
        old, new = cents(before["rows"]), cents(by_category["rows"])
        diffs = {k: new.get(k, 0) - old.get(k, 0) for k in {*old, *new}}
        assert got["compare"]["diff_cents"] == sum(diffs.values())
        ups = sorted((d for d in diffs.values() if d > 0), reverse=True)[:3]
        downs = sorted(d for d in diffs.values() if d < 0)[:3]
        assert [r["diff_cents"] for r in got["grew"]] == ups
        assert [r["diff_cents"] for r in got["shrank"]] == downs
        for r in got["grew"] + got["shrank"]:
            assert (r["cents"], r["compare_cents"]) == (new.get(r["key"], 0), old.get(r["key"], 0))
        if year < TODAY.year:
            assert before["total_cents"] == insights(compare="prev")["compare"]["total_cents"]

    people = get(w.a, f"{base}people/", **span)["people"]
    assert got["people"] == [p for p in people if not who or p["person"] == ids[who]]
    if where == "home":
        trips = {r["key"]: r for r in insights(by="trip")["rows"]}
        assert all(r == trips[r["key"]] for r in got["trips"])
    else:
        assert got["trips"] == []
    shops = insights(by="top_merchants")["rows"]
    assert got["shops_by_money"] == shops
    assert all(r in shops for r in got["shops_by_visits"] if r["key"] in cents(shops))
    assert [got["fixed_cents"], got["flexible_cents"]] == [
        r["cents"] for r in insights(by="fixed_flexible")["rows"]
    ]
    rules = insights(by="subscriptions")
    if year == TODAY.year and rules["rows"]:
        assert got["subscriptions"] == {
            "per_year_cents": rules["total_cents"],
            "count": len(rules["rows"]),
        }
    else:
        assert got["subscriptions"] is None
    assert got["top_expenses"][:3] == insights(by="top_expenses")["rows"]


def test_the_figures_insights_does_not_show_are_pinned(w):
    """The linked flat (41000) is no trip: neither listed nor in the trips total."""
    got = home(w)
    assert [(r["label"], r["cents"], r["days"], r["per_day_cents"]) for r in got["trips"]] == [
        ("Rome", 8000, 3, 2667),
        ("Kyoto", 10000, 1, 10000),
    ]
    assert got["trips_total_cents"] == 18000
    assert got["top_trip"] == f"trip:{w.kyoto.id}"
    assert [r["cents"] for r in got["top_expenses"]] == [50001, 40000, 30000, 10000, 6000]
    assert (got["highest"], got["lowest"]) == (
        {"key": "2026-01", "cents": 70500},
        {"key": "2026-04", "cents": 0},
    )


def test_a_linked_flat_is_not_a_trip(w):
    assert "Flat" not in [r["label"] for r in home(w)["trips"]]


def test_a_linked_trip_is_listed(w):
    type(w.flat).objects.filter(pk=w.flat.pk).update(kind="trip")
    got = home(w)
    assert "Flat" in [r["label"] for r in got["trips"]]
    assert got["trips_total_cents"] == 59000


# ---- no comparison when it would mislead ----


def _first_on(w, day):
    """Life with its first expense on `day` of 2025 and one in 2026."""
    Expense.objects.filter(group=w.life, date__lt=D(2026, 1, 1)).delete()
    w.half(day, 77788, w.groceries)


def test_year_before_that_starts_in_february_gives_no_comparison_figures(w):
    _first_on(w, D(2025, 2, 1))
    got = home(w)
    assert got["compare"] is None
    assert got["no_compare"] == {"reason": "starts_later", "first": "2025-02-01"}


def test_year_before_that_starts_on_31_january_is_compared(w):
    _first_on(w, D(2025, 1, 31))
    got = home(w)
    assert got["no_compare"] is None
    assert got["compare"]["total_cents"] == 77788


def test_first_year_has_a_reason_and_no_figures(w):
    got = home(w, 2024)
    assert got["no_compare"] == {"reason": "first_year", "first": "2024-03-14"}
    assert got["compare"] is None and got["total_cents"] == 10000


def _empty_before(w):
    Expense.objects.filter(group=w.life, date__year=2025).delete()


def test_an_empty_year_before_is_not_compared(w):
    _empty_before(w)
    assert home(w)["no_compare"] == {"reason": "empty", "first": "2024-03-14"}


@pytest.mark.parametrize("reason", ["first_year", "starts_later", "empty"])
def test_no_compare_also_drops_grew_and_shrank(w, reason):
    if reason == "first_year":
        Expense.objects.filter(group=w.life, date__lt=D(2026, 1, 1)).delete()
    elif reason == "starts_later":
        _first_on(w, D(2025, 2, 1))
    else:
        _empty_before(w)
    got = home(w)
    assert got["no_compare"]["reason"] == reason
    assert got["grew"] == got["shrank"] == []
    text = json.dumps(got)
    assert "compare_cents" not in text and "diff_cents" not in text
    assert not any(n in text for n in ("77788", "38894"))  # last year's total and its halves


def test_with_a_complete_year_before_grew_and_shrank_are_given(w):
    got = home(w)
    assert got["grew"] and got["shrank"]


def test_an_old_trip_does_not_make_the_household_year_complete(w):
    _first_on(w, D(2025, 6, 1))
    add(w.flat, {w.f_ann: 900}, {w.f_ann: 900}, w.taxi, D(2023, 5, 5), "personal")
    assert home(w)["no_compare"] == {"reason": "starts_later", "first": "2025-06-01"}


def _bea_joins_in_june(w):
    Expense.objects.filter(group=w.life, date__lt=D(2026, 1, 1)).delete()
    w.personal(w.ann, D(2025, 1, 5), 11111, w.groceries)
    w.personal(w.bea, D(2025, 6, 15), 22222, w.groceries)


def test_a_person_who_joined_last_june_is_not_compared(w):
    _bea_joins_in_june(w)
    got = home(w, person=w.b.id)
    assert got["no_compare"] == {"reason": "starts_later", "first": "2025-06-15"}


def test_the_other_person_is(w):
    _bea_joins_in_june(w)
    assert home(w, person=w.a.id)["compare"]["total_cents"] == 11111


# ---- the running year ----


def test_running_year_compares_the_same_days(w):
    got = home(w)
    assert (got["running"], got["until"]) == (True, "2026-12-24")
    assert got["compare"] == {
        "from": "2025-01-01",
        "to": "2025-12-24",
        "total_cents": 32000,
        "diff_cents": 116701,
    }


def test_running_year_on_29_february_compares_until_28_february(w, monkeypatch):
    monkeypatch.setattr(views, "today", lambda: D(2028, 2, 29))
    w.half(D(2027, 1, 5), 10000, w.groceries)
    w.half(D(2027, 2, 28), 600, w.taxi)
    w.half(D(2027, 3, 1), 90000, w.clothing)  # outside the same days
    w.half(D(2028, 1, 5), 12000, w.groceries)
    w.half(D(2028, 2, 29), 400, w.taxi)
    for got in (home(w, 2028), of_group(w, w.life, 2028)):
        assert (got["running"], got["until"]) == (True, "2028-02-29")
        assert got["compare"] == {
            "from": "2027-01-01",
            "to": "2027-02-28",
            "total_cents": 10600,
            "diff_cents": 1800,
        }
        # The same range: the taxi of the 28th counts, the clothes of 1 March do not.
        assert [(r["label"], r["compare_cents"], r["diff_cents"]) for r in got["grew"]] == [
            ("Food and drink", 10000, 2000)
        ]
        assert [(r["label"], r["compare_cents"], r["diff_cents"]) for r in got["shrank"]] == [
            ("Transportation", 600, -200)
        ]


def test_a_past_year_compares_the_whole_year(w):
    w.half(D(2024, 1, 2), 3000, w.groceries)
    got = home(w, 2025)
    assert (got["running"], got["until"]) == (False, "2025-12-31")
    assert (got["compare"]["from"], got["compare"]["to"]) == ("2024-01-01", "2024-12-31")
    assert got["compare"]["diff_cents"] == 62000 - 13000


def test_running_year_category_changes_use_the_same_days(w):
    """The coat of 30 December is not in "the same days": Life did not shrink by it."""
    got = home(w)
    assert [(r["label"], r["diff_cents"]) for r in got["shrank"]] == [("Transportation", -800)]
    assert [(r["label"], r["diff_cents"]) for r in got["grew"]] == [
        ("Home", 50001),
        ("Utilities", 41000),
        ("Food and drink", 21500),
    ]
    life_category = 5000  # the gift: the one change not listed
    assert 50001 + 41000 + 21500 - 800 + life_category == got["compare"]["diff_cents"]


def test_grew_and_shrank_are_three_each_way(w):
    for i, category in enumerate((w.rent, w.power, w.gifts, w.taxi)):
        w.half(D(2025, 5, 1 + i), 900000 + i * 1000, category)
    down = of_group(w, w.life, 2026)["shrank"]
    assert [r["diff_cents"] for r in down] == sorted(r["diff_cents"] for r in down)
    assert len(down) == 3
    assert len(home(w, 2025)["grew"]) == 0  # 2024 starts in March: not compared


def test_until_is_the_last_expense_when_one_is_dated_ahead(w):
    w.half(D(2026, 12, 29), 4400, w.groceries)
    got = home(w)
    assert got["until"] == "2026-12-29"
    assert got["compare"]["to"] == "2025-12-29"


def test_lowest_month_is_never_the_running_one(w, monkeypatch):
    for month in range(1, 12):
        w.half(D(2026, month, 25), 9000 + month, w.groceries)
    got = home(w)
    assert got["months"][11] == {"key": "2026-12", "cents": 0}
    assert got["lowest"]["key"] == "2026-04"  # 9004: every other finished month holds more
    monkeypatch.setattr(views, "today", lambda: D(2026, 2, 3))
    got = home(w)
    assert got["highest"] is got["lowest"] is None  # one finished month


def test_an_empty_month_can_be_the_lowest(w):
    assert of_group(w, w.life)["lowest"] == {"key": "2026-04", "cents": 0}


def test_months_before_the_first_expense_are_not_the_lowest(w):
    assert home(w, 2024)["lowest"] == {"key": "2024-04", "cents": 0}


# ---- shops and recurring ----


def test_shops_by_visits_and_by_money_can_differ(w):
    got = of_group(w, w.life)
    assert got["shops_by_money"][0]["label"] == "Esselunga"
    first = got["shops_by_visits"][0]
    assert (first["label"], first["count"], first["cents"]) == ("Bar Luce", 3, 1500)


def test_shops_and_recurring_of_a_group_that_is_not_the_main_one(w):
    guest = join_group_by_token(w.flat.share_token, "Guy")
    add(w.flat, {guest: 700}, {guest: 700}, w.taxi, D(2026, 4, 4), "personal", "Kiosk")
    Expense.objects.filter(group=w.flat, amount_cents=1000).update(recurring_rule=w.rule)
    got = of_group(w, w.flat)
    assert [(r["label"], r["cents"], r["count"]) for r in got["shops_by_money"]] == [
        ("Power", 41000, 2),
        ("Kiosk", 700, 1),
    ]
    assert (got["fixed_cents"], got["flexible_cents"]) == (1000, 40700)
    assert got["subscriptions"] is None  # the Rent rule is Life's


def test_home_shops_leave_that_group_out(w):
    labels = [r["label"] for r in home(w)["shops_by_visits"]]
    assert "Power" not in labels and "Bar Luce" in labels


# ---- who, when, where ----


def _short_group(w, last):
    group = create_group(w.a, "Short", "EUR")
    me = w.member(group, w.a)
    for day in (D(2026, 1, 1), last):
        add(group, {me: 100}, {me: 100}, w.taxi, day, "personal")
    return group


def test_group_of_60_days_is_refused(w):
    group = _short_group(w, D(2026, 3, 1))
    assert of_group(w, group, status=400)["code"] == "year_review_too_short"


def test_group_of_61_days_is_served(w):
    got = of_group(w, _short_group(w, D(2026, 3, 2)))
    assert got["total_cents"] == 200
    assert got["people"] == []  # one person


def test_default_year_is_the_newest_with_data(w):
    assert get(w.a, "home/analytics/year/")["year"] == 2026
    Expense.objects.filter(date__year=2026).delete()
    got = get(w.a, "home/analytics/year/")
    assert (got["year"], got["years"]) == (2025, [2024, 2025])


def test_the_year_list_does_not_change_with_the_person(w):
    w.personal(w.ann, D(2022, 5, 5), 100, w.taxi)
    got = home(w, 2022, person=w.b.id)
    assert got["years"] == [2022, 2024, 2025, 2026]
    assert got["total_cents"] == 0 and got["top_expenses"] == got["categories"] == []


def test_a_future_year_is_refused(w):
    body = get(w.a, "home/analytics/year/", 400, year=2027)
    assert body["code"] == "invalid_year"


def test_a_person_not_counted_here_is_refused(w):
    assert get(w.a, "home/analytics/year/", 400, person=99999)["code"] == "invalid_member"
    path = f"groups/{w.life.id}/analytics/year/"
    assert get(w.a, path, 400, person=w.f_ann.id)["code"] == "invalid_member"


def test_a_home_without_expenses_has_no_years(w):
    Expense.objects.all().delete()
    got = get(w.a, "home/analytics/year/")
    assert (got["years"], got["year"], got["total_cents"]) == ([], 2026, 0)


def test_a_guest_reviews_the_group_but_has_no_home(w):
    c = APIClient()
    session = c.session
    session[GUEST_KEY] = [w.gus.id]
    session.save()
    res = c.get(f"/api/groups/{w.life.id}/analytics/year/")
    assert res.status_code == 200 and res.json()["total_cents"] == 90701
    assert c.get("/api/home/analytics/year/").status_code == 401


@pytest.mark.parametrize("who", [None, "ann"])
def test_reusing_trip_reads_changes_no_cell(w, who):
    """Every narrower or one-person read inside the block equals a fresh one, without a query."""
    lens = Lens(profile=w.a.id) if who else Lens()
    ranges = [
        (D(2025, 1, 1), D(2026, 12, 31)),
        (D(2026, 1, 1), D(2026, 12, 31)),
        (D(2026, 7, 2), D(2026, 9, 10)),
        (D(2025, 1, 1), D(2025, 12, 24)),
    ]

    def read(f, t, which=lens):
        return home_service.trip_cells(w.life, f, t, viewer=w.a, lens=which)

    fresh = [read(*r) for r in ranges]
    assert len({len(cells) for cells, _ in fresh}) > 1
    with home_service.one_read_per_trip():
        read(*ranges[0], Lens())
        with CaptureQueriesContext(connection) as ctx:
            assert [read(*r) for r in ranges] == fresh
        assert len(ctx.captured_queries) == 0
        # Another measure, or a wider range, is another read.
        assert read(*ranges[0], Lens(measure="paid")) != fresh[0]
        assert read(D(2020, 1, 1), D(2026, 12, 31), Lens())
    with CaptureQueriesContext(connection) as ctx:
        read(*ranges[0])
    assert len(ctx.captured_queries) > 0  # nothing outlives the block


def test_query_count_does_not_grow_with_expenses(w):
    def reads():
        home(w)
        of_group(w, w.life)

    def count() -> int:
        with CaptureQueriesContext(connection) as ctx:
            reads()
        return len(ctx.captured_queries)

    before = count()
    for i in range(280):
        w.half(D(2025 + i % 2, 1 + i % 12, 1 + i % 28), 100 + i, w.groceries, f"Shop {i % 9}")
    assert count() == before
