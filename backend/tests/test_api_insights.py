import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from ledger.api import views
from ledger.models import Category, ExchangeRate
from ledger.services import analytics_report, home, insights
from ledger.services.groups import set_link_active
from ledger.services.insights import Scope
from tests.insights_world import NOV, YEAR, D, InsightsWorld, make_profile
from tests.shops_world import ShopsWorld
from tests.test_ledger_subscriptions import World as SubscriptionsWorld

pytestmark = [pytest.mark.django_db, pytest.mark.calendar_matrix]  # 044 class 20

TODAY = D(2026, 11, 28)
MONTH = {"from": "2026-11-01", "to": "2026-11-30"}


@pytest.fixture
def w(monkeypatch):
    monkeypatch.setattr(views, "today", lambda: TODAY)
    return InsightsWorld()


def login(profile) -> APIClient:
    client = APIClient()
    client.force_login(profile.user)
    return client


def get(w, path, **params):
    response = login(w.a).get(f"/api/{path}", params)
    assert response.status_code == 200, response.json()
    return response.json()


def cents(body, field="cents") -> dict[str, int]:
    return {r["key"]: r[field] for r in body["rows"]}


# ---- compare ----


def test_compare_prev_returns_previous_month_totals_and_differences(w):
    body = get(w, "home/analytics/", **MONTH, compare="prev")
    assert body["total_cents"] == 138013
    assert body["compare"] == {"from": "2026-10-01", "to": "2026-10-31", "total_cents": 124000}
    rows = {r["key"]: (r["cents"], r["compare_cents"], r["diff_cents"]) for r in body["rows"]}
    assert rows == {
        str(w.home_cat.id): (100000, 100000, 0),
        str(w.food.id): (38000, 20000, 18000),
        f"trip:{w.tokyo.id}": (13, 0, 13),
        str(w.transport.id): (0, 4000, -4000),
    }


def test_compare_last_year_returns_same_month_one_year_earlier(w):
    body = get(w, "home/analytics/", **MONTH, compare="last_year")
    assert body["compare"] == {"from": "2025-11-01", "to": "2025-11-30", "total_cents": 125000}
    assert cents(body, "diff_cents")[str(w.food.id)] == 38000 - 25000


def test_compare_includes_categories_only_in_compared_period_as_zero(w):
    body = get(w, "home/analytics/", **MONTH, compare="prev")
    transport = next(r for r in body["rows"] if r["key"] == str(w.transport.id))
    assert (transport["label"], transport["cents"]) == ("Transportation", 0)
    assert body["rows"][-1]["key"] == str(w.transport.id)  # zero rows sort last


def test_biggest_changes_are_top_three_by_absolute_difference(w):
    body = get(w, "home/analytics/", **MONTH, compare="prev")
    assert [(r["key"], r["diff_cents"]) for r in body["changes"]] == [
        (str(w.food.id), 18000),
        (str(w.transport.id), -4000),
        (f"trip:{w.tokyo.id}", 13),
    ]
    year = get(w, "home/analytics/", **{"from": "2026-01-01", "to": "2026-12-31"}, compare="prev")
    assert year["compare"]["total_cents"] == 225000
    assert all(r["diff_cents"] != 0 for r in year["changes"])  # unchanged rows never listed


def test_group_compare_counts_guest_shares(w):
    body = get(w, f"groups/{w.home.id}/analytics/", **MONTH, compare="prev")
    assert body["total_cents"] == 139000
    assert cents(body, "compare_cents")[str(w.food.id)] == 20000


@pytest.mark.parametrize(
    "params",
    [
        {"from": "2026-11-02", "to": "2026-11-30", "compare": "prev"},
        {**MONTH, "compare": "lastyear"},
        {**MONTH, "compare": "prev", "by": "month"},
    ],
)
def test_compare_on_free_range_is_400_invalid_compare(w, params):
    response = login(w.a).get("/api/home/analytics/", params)
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_compare"


def test_compare_on_whole_month_is_200(w):
    assert login(w.a).get("/api/home/analytics/", {**MONTH, "compare": "prev"}).status_code == 200


# ---- fixed vs flexible ----


def test_recurring_rule_expense_counts_as_fixed_in_api(w):
    body = get(w, "home/analytics/", **MONTH, by="fixed_flexible")
    assert cents(body) == {"fixed": 100006, "flexible": 38007}
    assert body["total_cents"] == 138013
    group = get(w, f"groups/{w.home.id}/analytics/", **MONTH, by="fixed_flexible")
    assert cents(group) == {"fixed": 100000, "flexible": 39000}


# ---- projection ----


def test_projection_on_day_28_of_current_month(w):
    body = get(w, "home/analytics/", **MONTH)
    assert body["projection_cents"] == insights.div_half_even(138013 * 30, 28) == 147871
    assert body["per_month_cents"] is None


def test_projection_is_null_for_past_month(w):
    body = get(w, "home/analytics/", **{"from": "2026-10-01", "to": "2026-10-31"})
    assert body["projection_cents"] is None


def test_year_report_has_projection_and_per_month(w):
    body = get(w, "home/analytics/", **{"from": "2026-01-01", "to": "2026-12-31"})
    total = 124000 + 138013 + 8000
    assert body["total_cents"] == total
    assert body["projection_cents"] == insights.div_half_even(total * 365, 332)
    assert body["per_month_cents"] == insights.div_half_even(total, 11)


# ---- years ----


def test_years_cover_every_year_with_data_beyond_five_years(w):
    body = get(w, "home/analytics/", by="year")
    assert (body["from"], body["to"]) == ("2020-01-01", "2026-12-31")
    assert cents(body) == {"2020": 1000, "2025": 225000, "2026": 270013}
    assert body["projection_cents"] == insights.div_half_even(270013 * 365, 332)


def test_range_limit_still_applies_to_other_by(w):
    response = login(w.a).get("/api/home/analytics/", {"from": "2020-01-01", "to": "2026-12-31"})
    assert response.json()["code"] == "range_too_long"


# ---- trips ----


def test_trips_per_linked_trip_with_inclusive_days(w):
    body = get(w, "home/analytics/", by="trip", **{"from": "2026-01-01", "to": "2026-12-31"})
    assert body["rows"][0] == {
        "key": f"trip:{w.rome.id}",
        "label": "Rome",
        "cents": 8000,
        "first": "2026-07-01",
        "last": "2026-07-05",
        "days": 5,
        "per_day_cents": 1600,
    }
    assert [r["key"] for r in body["rows"]] == [f"trip:{w.rome.id}", f"trip:{w.tokyo.id}"]


def test_group_by_trip_is_400_invalid_by(w):
    response = login(w.a).get(f"/api/groups/{w.home.id}/analytics/", {"by": "trip"})
    assert response.json()["code"] == "invalid_by"


def test_home_by_trip_is_200(w):
    assert login(w.a).get("/api/home/analytics/", {"by": "trip"}).status_code == 200


# ---- category screen ----


def test_category_filter_level2_lists_only_children_with_short_labels(w):
    body = get(w, "home/analytics/", **MONTH, level="2", category=str(w.food.id))
    assert {r["label"]: r["cents"] for r in body["rows"]} == {
        "Groceries": 32000,
        "Dining out": 6000,
    }
    assert body["total_cents"] == 38000


def test_category_filter_month_trend(w):
    body = get(
        w,
        "home/analytics/",
        **{"from": "2026-06-01", "to": "2026-11-30"},
        by="month",
        trips="spread",
        category=str(w.food.id),
    )
    assert cents(body) == {"2026-07": 6000, "2026-10": 20000, "2026-11": 38013}


@pytest.mark.parametrize("category", ["child", "999999", "abc"])
def test_child_or_unknown_category_is_400_invalid_category(w, category):
    value = str(w.groceries.id) if category == "child" else category
    response = login(w.a).get("/api/home/analytics/", {**MONTH, "category": value})
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_category"


def test_top_level_category_is_200(w):
    params = {**MONTH, "category": str(Category.objects.get(name="Life").id)}
    body = login(w.a).get("/api/home/analytics/", params).json()
    assert body["rows"] == [] and body["total_cents"] == 0


def test_top_expenses_rows(w):
    body = get(w, "home/analytics/", **MONTH, by="top_expenses", category=str(w.food.id))
    assert [(r["label"], r["cents"], r["category"], r["date"]) for r in body["rows"]] == [
        ("Market", 30000, "Groceries", "2026-11-08"),
        ("Pizza", 6000, "Dining out", "2026-11-18"),
        ("x", 2000, "Groceries", "2026-11-09"),
    ]
    assert "total_cents" not in body


# ---- trip drill-down ----


def test_trip_drilldown_by_category_equals_breakdown_sum(w):
    span = {"from": "2026-01-01", "to": "2026-12-31"}
    body = get(w, f"home/analytics/trip/{w.rome.id}/", **span, by="category")
    breakdown = home.home_trip_breakdown(w.home, w.rome, *YEAR, viewer=w.a)
    assert body["total_cents"] == sum(sum(v.values()) for v in breakdown.values()) == 8000
    assert {r["label"]: r["cents"] for r in body["rows"]} == {
        "Food and drink": 6000,
        "Transportation": 2000,
    }
    top = get(w, f"home/analytics/trip/{w.rome.id}/", **span, by="top_expenses")
    assert [r["cents"] for r in top["rows"]] == [6000, 2000]


def test_trip_drilldown_default_shape_unchanged(w):
    body = get(w, f"home/analytics/trip/{w.rome.id}/", **{"from": "2026-07-01", "to": "2026-07-31"})
    assert all("rows" in r for r in body["rows"])


def test_trip_drilldown_unlinked_is_404(w):
    response = login(w.a).get(f"/api/home/analytics/trip/{w.lone.id}/", {"by": "top_expenses"})
    assert response.status_code == 404


def test_insights_exclude_guest_and_unlinked(w):
    body = get(w, "home/analytics/", **MONTH, by="member")
    assert sum(cents(body).values()) == 138013  # Gus 1000 and Lone 900 never in Home


def test_report_figures_equal_services(w):
    report = analytics_report.home_report(w.home, *NOV, "fixed_flexible", today=TODAY, viewer=w.a)
    assert [r["cents"] for r in report["rows"]] == list(
        insights.fixed_flexible(Scope(w.home, home=True, viewer=w.a), *NOV)
    )


# ---- query counts ----


def _count(client, path, params) -> int:
    with CaptureQueriesContext(connection) as ctx:
        assert client.get(path, params).status_code == 200
    return len(ctx.captured_queries)


def test_insights_api_query_count_bounded(w):
    """Per request (auth and session queries included) at N=1 (Tokyo's link off) and N=2
    linked trips: the step is the per-trip term (2 per Home read: cell aggregate + rate query;
    fixed_flexible reads twice). Compare reads twice too, but Tokyo has no October cells, so its
    second read skips the rate query: +3. Then 30 more Tokyo expenses: nothing moves."""
    client = login(w.a)
    calls = {  # name: (path, params, count at N=1, per-trip step)
        "compare": ("/api/home/analytics/", {**MONTH, "compare": "prev"}, 12, 3),
        "fixed_flexible": ("/api/home/analytics/", {**MONTH, "by": "fixed_flexible"}, 10, 4),
        "year": ("/api/home/analytics/", {"by": "year"}, 9, 2),
        "trip": ("/api/home/analytics/", {"by": "trip"}, 6, 2),
        "top": ("/api/home/analytics/", {**MONTH, "by": "top_expenses", "trips": "spread"}, 7, 2),
        "group compare": (
            f"/api/groups/{w.home.id}/analytics/",
            {**MONTH, "compare": "prev"},
            8,
            0,
        ),
        "group year": (f"/api/groups/{w.home.id}/analytics/", {"by": "year"}, 7, 0),
    }

    def measure() -> dict[str, int]:
        return {k: _count(client, path, params) for k, (path, params, _, _) in calls.items()}

    t_ann = w.member(w.tokyo, w.a)
    for _ in range(2):
        set_link_active(w.a, w.tokyo, False)
        one = measure()
        set_link_active(w.a, w.tokyo, True)
        two = measure()
        assert one == {k: base for k, (_, _, base, _) in calls.items()}
        assert {k: two[k] - one[k] for k in calls} == {k: step for k, (*_, step) in calls.items()}
        for i in range(10):
            day = D(2026, 11, 11 + i)
            ExchangeRate.objects.update_or_create(
                date=day, currency="JPY", defaults={"rate_to_eur": 150 + i}
            )
            for _ in range(3):
                w.spend(w.tokyo, t_ann, 1000, w.groceries, day, preset="personal")


# ---- subscriptions and top shops (ticket 031) ----


@pytest.fixture
def subs(monkeypatch):
    monkeypatch.setattr(views, "today", lambda: TODAY)
    return SubscriptionsWorld()


def _guest(member) -> APIClient:
    client = APIClient()
    session = client.session
    session["guest_member_ids"] = [member.id]
    session.save()
    return client


def test_home_subscriptions_report_rows_and_totals(subs):
    body = login(subs.a).get("/api/home/analytics/", {"by": "subscriptions"}).json()
    assert [(r["key"], r["label"], r["cents"]) for r in body["rows"]] == [
        (f"rule:{subs.rent.id}", "Rent", 570000),
        (f"rule:{subs.insurance.id}", "Insurance", 12000),
        (f"rule:{subs.netflix.id}", "Netflix", 10794),
    ]
    rent = body["rows"][0]
    assert (rent["rule_id"], rent["group_id"], rent["group_name"], rent["frequency"]) == (
        subs.rent.id,
        subs.home.id,
        "Home",
        "monthly",
    )
    assert body["rows"][1]["frequency"] == "yearly"
    assert (body["total_cents"], body["per_month_cents"], body["projection_cents"]) == (
        592794,
        49400,
        None,
    )
    assert body["currency"] == "EUR"


def test_home_subscriptions_access(subs):
    assert _guest(subs.flo).get("/api/home/analytics/", {"by": "subscriptions"}).status_code == 401
    lone = make_profile("Lone")
    assert login(lone).get("/api/home/analytics/", {"by": "subscriptions"}).status_code == 404


@pytest.mark.parametrize(
    "params,code",
    [({"compare": "prev"}, "invalid_compare"), ({"category": "1"}, "invalid_category")],
)
def test_subscriptions_refuse_compare_and_category(subs, params, code):
    category = Category.objects.filter(parent__isnull=True).first()
    if "category" in params:
        params = {"category": str(category.id)}
    res = login(subs.a).get("/api/home/analytics/", {"by": "subscriptions", **params})
    assert res.status_code == 400 and res.json()["code"] == code
    assert login(subs.a).get("/api/home/analytics/", {"by": "subscriptions"}).status_code == 200


@pytest.fixture
def shops(monkeypatch):
    monkeypatch.setattr(views, "today", lambda: TODAY)
    return ShopsWorld()


def test_home_top_merchants_report(shops):
    body = get(shops, "home/analytics/", by="top_merchants", **MONTH)
    assert body["rows"] == [
        {
            "key": "merchant:esselunga",
            "label": "Esselunga",
            "cents": 10000,
            "count": 2,
            "merchant": "esselunga",
        },
        {
            "key": "merchant:bar mario",
            "label": "Bar Mario",
            "cents": 1500,
            "count": 1,
            "merchant": "bar mario",
        },
    ]
    assert "total_cents" not in body


def test_top_merchants_range_limit(shops):
    api = login(shops.a)
    res = api.get(
        "/api/home/analytics/", {"by": "top_merchants", "from": "2020-01-01", "to": "2026-11-30"}
    )
    assert res.status_code == 400 and res.json()["code"] == "range_too_long"
    assert api.get("/api/home/analytics/", {"by": "top_merchants", **MONTH}).status_code == 200


def test_group_analytics_offers_subscriptions_and_top_merchants(subs):
    api = login(subs.a)
    body = api.get(f"/api/groups/{subs.home.id}/analytics/", {"by": "subscriptions"}).json()
    assert body["total_cents"] == 2 * 592794  # a group's own figures count every member
    res = api.get(f"/api/groups/{subs.home.id}/analytics/", {"by": "top_merchants", **MONTH})
    assert res.status_code == 200 and res.json()["rows"] == []
