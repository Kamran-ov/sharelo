"""By day (ticket 051 §1): a group's spending per day over its whole span, rows only when the
span is at most `insights.DAY_CARD_MAX_DAYS` days. Group analytics only; Home has no By day."""

import datetime

import pytest

from ledger.models import Category, Group
from ledger.services import analytics, groups, insights
from ledger.services.expenses import create_expense_from_preset, delete_expense
from ledger.services.insights import DAY_CARD_MAX_DAYS, Scope, div_half_even

pytestmark = pytest.mark.django_db

D = datetime.date
DAY0 = D(2026, 10, 1)


def spend(world, group: Group, cents: int, day: datetime.date, category: str = "Groceries"):
    payer = world.member(world.a, group)
    return create_expense_from_preset(
        group,
        preset="equal",
        payer_id=payer.id,
        member_ids=None,
        description="x",
        amount_cents=cents,
        currency=group.currency,
        date=day,
        category=Category.objects.get(name=category),
    )


def by_day(client, group: Group, **query):
    return client.get(f"/api/groups/{group.id}/analytics/", {"by": "day", **query})


def test_by_day_rows_only_when_expenses_span_at_most_60_days(world, api_a):
    spend(world, world.rome, 1000, DAY0)
    spend(world, world.rome, 2000, DAY0 + datetime.timedelta(days=DAY_CARD_MAX_DAYS - 1))
    body = by_day(api_a, world.rome).json()
    assert DAY_CARD_MAX_DAYS == 60
    assert body["days"] == 60
    assert len(body["rows"]) == 60
    assert body["per_day_cents"] == div_half_even(3000, 60)

    spend(world, world.rome, 500, DAY0 + datetime.timedelta(days=DAY_CARD_MAX_DAYS))
    body = by_day(api_a, world.rome).json()
    assert body["days"] == 61
    assert body["rows"] == []
    assert body["per_day_cents"] is None
    assert body["tallest"] == []
    # No rows, but the span did spend: the total is the real one, never a plausible 0.
    assert body["total_cents"] == 3500


def test_home_analytics_refuses_by_day(world, api_a):
    # Guard (green before 051 too): Home has no By-day card.
    res = api_a.get("/api/home/analytics/", {"by": "day"})
    assert (res.status_code, res.json()["code"]) == (400, "invalid_by")


def test_by_day_rows_sum_to_the_group_total_over_the_span(world, api_a):
    spend(world, world.rome, 1234, DAY0)
    spend(world, world.rome, 999, DAY0 + datetime.timedelta(days=4), "Dining out")
    spend(world, world.rome, 1001, DAY0 + datetime.timedelta(days=9))
    body = by_day(api_a, world.rome).json()
    total = analytics.spending_total(world.rome, D(2026, 10, 1), D(2026, 10, 10))
    assert sum(r["cents"] for r in body["rows"]) == total == body["total_cents"] == 3234
    assert (body["from"], body["to"]) == ("2026-10-01", "2026-10-10")


def test_by_day_counts_days_inclusively_and_includes_zero_days(world, api_a):
    spend(world, world.rome, 1000, D(2026, 10, 31))
    spend(world, world.rome, 600, D(2026, 11, 2))
    # from/to are ignored: the card is the whole span, across the month boundary.
    body = by_day(api_a, world.rome, **{"from": "2026-11-01", "to": "2026-11-30"}).json()
    assert body["days"] == 3
    assert [(r["key"], r["cents"]) for r in body["rows"]] == [
        ("2026-10-31", 1000),
        ("2026-11-01", 0),
        ("2026-11-02", 600),
    ]
    assert (body["from"], body["to"]) == ("2026-10-31", "2026-11-02")


def test_by_day_ignores_deleted_expenses(world, api_a):
    spend(world, world.rome, 1000, DAY0)
    late = spend(world, world.rome, 700, DAY0 + datetime.timedelta(days=80))
    assert by_day(api_a, world.rome).json()["rows"] == []  # 81 days: no rows

    delete_expense(late)
    body = by_day(api_a, world.rome).json()
    assert body["days"] == 1
    assert body["rows"] == [{"key": "2026-10-01", "label": "2026-10-01", "cents": 1000}]

    solo = groups.create_group(world.a, "Only deleted", "EUR")
    delete_expense(spend(world, solo, 500, DAY0))
    span = insights.days(solo)
    assert (span.first, span.last, span.days, span.rows) == (None, None, 0, [])


def test_by_day_tallest_days_are_the_three_largest_and_never_zero_days(world, api_a):
    spend(world, world.rome, 500, D(2026, 10, 1))
    spend(world, world.rome, 900, D(2026, 10, 3))
    spend(world, world.rome, 500, D(2026, 10, 4))
    spend(world, world.rome, 900, D(2026, 10, 6))
    spend(world, world.rome, 100, D(2026, 10, 7))
    body = by_day(api_a, world.rome).json()
    # Ties go to the earlier date.
    assert body["tallest"] == ["2026-10-03", "2026-10-06", "2026-10-01"]

    trip = groups.create_group(world.a, "Short", "EUR")
    spend(world, trip, 300, D(2026, 10, 1))
    spend(world, trip, 200, D(2026, 10, 5))
    body = by_day(api_a, trip).json()
    assert body["tallest"] == ["2026-10-01", "2026-10-05"]  # zero days are never listed


def test_by_day_per_day_is_total_over_days_half_even(world, api_a):
    spend(world, world.rome, 101, D(2026, 10, 1))
    spend(world, world.rome, 100, D(2026, 10, 2))
    body = by_day(api_a, world.rome).json()
    assert body["per_day_cents"] == 100  # 201 / 2 = 100.5 → 100 (even)

    spend(world, world.rome, 2, D(2026, 10, 2))
    body = by_day(api_a, world.rome).json()
    assert body["per_day_cents"] == 102  # 203 / 2 = 101.5 → 102 (even)


def test_by_day_of_a_group_without_expenses_is_empty(world, api_a):
    res = by_day(api_a, world.rome)
    assert res.status_code == 200
    assert res.json() == {
        "currency": "EUR",
        "from": None,
        "to": None,
        "rows": [],
        "total_cents": 0,
        "projection_cents": None,
        "per_month_cents": None,
        "days": 0,
        "per_day_cents": None,
        "tallest": [],
    }


def test_by_day_refuses_compare(world, api_a):
    spend(world, world.rome, 1000, DAY0)
    assert by_day(api_a, world.rome).status_code == 200
    res = by_day(api_a, world.rome, compare="prev")
    assert (res.status_code, res.json()["code"]) == (400, "invalid_compare")


def test_by_day_refuses_category(world, api_a):
    spend(world, world.rome, 1000, DAY0)
    assert by_day(api_a, world.rome).status_code == 200
    parent = Category.objects.get(name="Groceries").parent_id
    res = by_day(api_a, world.rome, category=parent)
    assert (res.status_code, res.json()["code"]) == (400, "invalid_category")


def test_guest_member_reads_group_by_day(world):
    spend(world, world.rome, 900, DAY0)
    res = by_day(world.guest_client(), world.rome)
    assert res.status_code == 200
    assert res.json()["rows"][0]["cents"] == 900


def test_group_analytics_equal_the_group_service_numbers(world, api_a):
    """The cards the group-scope Insights page reads, on a trip group (guest Gus included)."""
    spend(world, world.rome, 9000, D(2026, 10, 2), "Dining out")
    spend(world, world.rome, 3001, D(2026, 10, 3))
    spend(world, world.rome, 1500, D(2026, 11, 4), "Taxi")
    rome = world.rome
    f, t = D(2026, 10, 1), D(2026, 11, 30)
    rng = {"from": f.isoformat(), "to": t.isoformat()}

    def rows(by: str, **extra) -> dict:
        res = api_a.get(f"/api/groups/{rome.id}/analytics/", {"by": by, **rng, **extra})
        assert res.status_code == 200, res.content
        return res.json()

    category = rows("category")
    assert {int(r["key"]): r["cents"] for r in category["rows"]} == (
        analytics.spending_by_category(rome, f, t, level=1)
    )
    assert category["total_cents"] == analytics.spending_total(rome, f, t) == 13501

    month = rows("month")
    assert {r["key"]: r["cents"] for r in month["rows"]} == analytics.spending_by_month(rome, f, t)

    fixed, flexible = insights.fixed_flexible(Scope(rome, home=False), f, t)
    assert {r["key"]: r["cents"] for r in rows("fixed_flexible")["rows"]} == {
        "fixed": fixed,
        "flexible": flexible,
    }

    nested = rows("member_category", level="2")
    expected = analytics.spending_by_member_and_category(rome, f, t, level=2)
    assert {
        int(r["key"]): {int(c["key"]): c["cents"] for c in r["rows"]} for r in nested["rows"]
    } == expected
    assert world.gus.id in expected
