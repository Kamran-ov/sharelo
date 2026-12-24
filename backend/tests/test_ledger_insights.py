import inspect

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from ledger.errors import LedgerError
from ledger.models import ExchangeRate, Expense
from ledger.services import analytics, home, insights, merchants
from ledger.services.expenses import delete_expense
from ledger.services.groups import create_group, set_link_active
from ledger.services.insights import Scope
from tests.insights_world import NOV, OCT, TOKYO_DAY, YEAR, D, InsightsWorld
from tests.shops_world import NOV as SHOPS_NOV
from tests.shops_world import ShopsWorld

pytestmark = [pytest.mark.django_db, pytest.mark.calendar_matrix]  # 044 class 20


@pytest.fixture
def w():
    return InsightsWorld()


# ---- fixed vs flexible ----


def test_recurring_rule_expense_counts_as_fixed_and_pair_sums_to_total(w):
    """KEY: the rent is rule-created; counting it as flexible (filter removed or inverted) fails."""
    group = Scope(w.home, home=False)
    fixed, flexible = insights.fixed_flexible(group, *NOV)
    assert (fixed, flexible) == (100000, 30000 + 3000 + 6000)
    assert fixed + flexible == insights.total(group, *NOV)

    home_scope = Scope(w.home, home=True, viewer=w.a)
    fixed, flexible = insights.fixed_flexible(home_scope, *NOV)
    assert (fixed, flexible) == (100000 + 6, 30000 + 2000 + 6000 + 7)
    assert fixed + flexible == insights.total(home_scope, *NOV) == 138013


def test_fixed_flexible_sums_to_total_with_foreign_trip_cells(w):
    """Tokyo has a rule-created and a manual 1040 JPY expense in ONE (date, member, category)
    cell: the cell converts to 13, the rule part alone to 6 (6.5 half-even), so flexible = 7,
    which is NOT the manual part converted on its own (also 6.5 → 6). The pair still sums."""
    scope = Scope(w.home, home=True, viewer=w.a)
    day = (TOKYO_DAY, TOKYO_DAY)
    assert insights.fixed_flexible(scope, *day) == (6, 7)
    assert insights.total(scope, *day) == 13
    assert (
        home.home_total(w.home, *day, recurring=False, viewer=w.a) == 6
    )  # independent: differs from 7


def test_fixed_flexible_in_spread_mode_equals_lines_mode(w):
    lines = insights.fixed_flexible(Scope(w.home, home=True, viewer=w.a), *NOV)
    spread = insights.fixed_flexible(Scope(w.home, home=True, trips="spread", viewer=w.a), *NOV)
    assert lines == spread


# ---- comparison ----


def test_compare_prev_returns_previous_month_totals_and_differences():
    assert insights.compare_range(*NOV, "prev") == OCT
    assert insights.compare_range(D(2026, 1, 1), D(2026, 1, 31), "prev") == (
        D(2025, 12, 1),
        D(2025, 12, 31),
    )


def test_compare_last_year_returns_same_month_one_year_earlier():
    assert insights.compare_range(*NOV, "last_year") == (D(2025, 11, 1), D(2025, 11, 30))
    assert insights.compare_range(D(2028, 2, 1), D(2028, 2, 29), "last_year") == (
        D(2027, 2, 1),
        D(2027, 2, 28),
    )


def test_compare_year_prev_and_last_year_are_previous_year():
    last = (D(2025, 1, 1), D(2025, 12, 31))
    assert insights.compare_range(*YEAR, "prev") == last
    assert insights.compare_range(*YEAR, "last_year") == last


def test_compare_on_free_range_is_invalid_compare():
    with pytest.raises(LedgerError) as exc:
        insights.compare_range(D(2026, 11, 2), D(2026, 11, 30), "prev")
    assert exc.value.code == "invalid_compare"
    with pytest.raises(LedgerError):
        insights.compare_range(*NOV, "yesterday")


def test_differences_include_keys_on_either_side_only():
    out = insights.differences({"a": 5, "b": 3}, {"b": 4, "c": 2})
    assert {k: (v.cents, v.compare_cents, v.diff_cents) for k, v in out.items()} == {
        "a": (5, 0, 5),
        "b": (3, 4, -1),
        "c": (0, 2, -2),
    }


# ---- projection ----


def test_div_half_even_rounds_ties_to_even():
    assert [insights.div_half_even(n, 2) for n in (1, 3, 5, -1)] == [0, 2, 2, 0]
    assert insights.div_half_even(10, 3) == 3
    assert insights.div_half_even(11, 3) == 4


def test_projection_day_28_of_30_is_total_over_28_times_30_half_even():
    # A tie needs (total * 30) % 28 == 14: 7 → 7.5 → 8 (7 is odd); 21 → 22.5 → 22 (even).
    today = D(2026, 11, 28)
    assert insights.projection(7, *NOV, today) == 8
    assert insights.projection(21, *NOV, today) == 22  # half-up would give 23
    assert insights.projection(138013, *NOV, today) == insights.div_half_even(138013 * 30, 28)
    assert insights.projection(138013, *NOV, today) == 147871


def test_projection_is_null_for_past_and_future_month():
    assert insights.projection(1000, *OCT, D(2026, 11, 28)) is None
    assert insights.projection(1000, *NOV, D(2026, 10, 28)) is None
    assert insights.projection(1000, D(2026, 11, 2), D(2026, 11, 30), D(2026, 11, 28)) is None


def test_projection_is_set_for_current_month():
    assert insights.projection(1000, *NOV, D(2026, 11, 30)) == 1000
    assert insights.projection(1000, *NOV, D(2026, 11, 1)) == 30000


def test_year_projection_and_per_month_for_current_year():
    today = D(2026, 11, 28)  # day 332 of 365, month 11
    assert insights.projection(332, *YEAR, today) == 365
    assert insights.per_month(1100, *YEAR, today) == 100


def test_per_month_is_total_over_12_for_past_year():
    assert insights.per_month(1206, D(2025, 1, 1), D(2025, 12, 31), D(2026, 11, 28)) == 100
    assert insights.per_month(1206, *NOV, D(2026, 11, 28)) is None


# ---- years ----


def test_years_cover_every_year_with_data_beyond_five_years(w):
    date_from, date_to, totals = insights.years(
        Scope(w.home, home=True, viewer=w.a), D(2026, 11, 28)
    )
    assert (date_from, date_to) == (D(2020, 1, 1), D(2026, 12, 31))
    assert totals == {
        "2020": 1000,
        "2025": 225000,
        "2026": 124000 + 138013 + 8000,
    }


def test_years_sum_equals_month_totals(w):
    scope = Scope(w.home, home=True, viewer=w.a)
    date_from, date_to, totals = insights.years(scope, D(2026, 11, 28))
    months = home.home_spending_by_month(w.home, date_from, date_to, viewer=w.a)
    assert sum(totals.values()) == sum(months.values())


def test_group_years_count_guest_shares(w):
    _, _, totals = insights.years(Scope(w.home, home=False), D(2026, 11, 28))
    assert totals["2026"] == 124000 + 139000


# ---- trips ----


def test_trip_days_are_inclusive_and_per_day_half_even(w):
    lines = insights.trips(w.home, *YEAR, viewer=w.a)
    rome = next(t for t in lines if t.group_id == w.rome.id)
    assert (rome.first, rome.last, rome.days) == (D(2026, 7, 1), D(2026, 7, 5), 5)
    assert (rome.cents, rome.per_day_cents) == (8000, 1600)
    tokyo = next(t for t in lines if t.group_id == w.tokyo.id)
    assert (tokyo.days, tokyo.cents, tokyo.per_day_cents) == (1, 13, 13)
    assert [t.group_id for t in lines] == [w.rome.id, w.tokyo.id]  # by first date


def test_trip_per_day_tie_rounds_half_even(w):
    """501 / 2 days = 250.5: half-even gives 250 (floor 250 is even), half-up would give 251."""
    bari = create_group(w.a, "Bari", "EUR")
    b_ann = w.member(bari, w.a)
    w.spend(bari, b_ann, 300, w.taxi, D(2026, 8, 1), preset="personal")
    w.spend(bari, b_ann, 201, w.taxi, D(2026, 8, 2), preset="personal")
    line = next(t for t in insights.trips(w.home, *YEAR, viewer=w.a) if t.group_id == bari.id)
    assert (line.cents, line.days, line.per_day_cents) == (501, 2, 250)


def test_trips_exclude_guest_shares_and_unlinked_and_inactive_groups(w):
    lines = insights.trips(w.home, *YEAR, viewer=w.a)
    assert {t.group_id for t in lines} == {w.rome.id, w.tokyo.id}  # Lone never
    assert next(t for t in lines if t.group_id == w.rome.id).cents == 8000  # Tim's 3000 out
    set_link_active(w.b, w.rome, False)
    rome = next(t for t in insights.trips(w.home, *YEAR, viewer=w.a) if t.group_id == w.rome.id)
    assert rome.cents == 3000 + 1000  # Bea's shares left with her link
    set_link_active(w.a, w.tokyo, False)
    assert w.tokyo.id not in {t.group_id for t in insights.trips(w.home, *YEAR, viewer=w.a)}


def test_insights_exclude_home_guest_shares(w):
    assert insights.total(Scope(w.home, home=True, viewer=w.a), *NOV) == 138013
    assert insights.total(Scope(w.home, home=False), *NOV) == 100000 + 30000 + 3000 + 6000


# ---- category filter ----


def test_category_filter_level2_lists_only_children_and_sums_to_parent(w):
    level1 = home.home_spending_by_category(w.home, *NOV, "spread", viewer=w.a)
    children = home.home_spending_by_category(
        w.home, *NOV, "spread", 2, category=w.food.id, viewer=w.a
    )
    assert set(children) == {w.groceries.id, w.dining.id}
    assert sum(children.values()) == level1[w.food.id] == 38013


def test_category_filter_in_lines_mode_leaves_trips_out(w):
    lines = home.home_spending_by_category(w.home, *NOV, "lines", viewer=w.a)
    children = home.home_spending_by_category(
        w.home, *NOV, "lines", 2, category=w.food.id, viewer=w.a
    )
    assert sum(children.values()) == lines[w.food.id] == 38000


def test_category_filter_month_trend_sums_to_category_total(w):
    span = (D(2026, 6, 1), D(2026, 11, 30))
    months = home.home_spending_by_month(w.home, *span, "spread", category=w.food.id, viewer=w.a)
    assert months == {"2026-07": 6000, "2026-10": 20000, "2026-11": 38013}
    total = home.home_spending_by_category(w.home, *span, "spread", viewer=w.a)[w.food.id]
    assert sum(months.values()) == total


def test_unfiltered_home_figures_unchanged(w):
    """The threaded filters default to None: the 022 numbers are the same calls as before."""
    assert sum(home.home_spending_by_member(w.home, *NOV, viewer=w.a).values()) == 138013
    assert home.home_total(w.home, *NOV, viewer=w.a) == 138013
    assert analytics.spending_total(w.home, *NOV) == 139000


# ---- top expenses ----


def test_top_expenses_ordered_by_our_share_and_respect_trips_mode(w):
    lines = home.home_top_expenses(w.home, *YEAR, "lines", category=w.food.id, viewer=w.a)
    assert [(e.description, e.cents) for e in lines] == [
        ("Market", 30000),
        ("x", 20000),
        ("Pizza", 6000),
    ]
    spread = home.home_top_expenses(
        w.home, *YEAR, "spread", category=w.food.id, limit=10, viewer=w.a
    )
    assert ("x", 6000) in [(e.description, e.cents) for e in spread]  # Rome dining, Tim out
    assert [e.cents for e in spread] == sorted((e.cents for e in spread), reverse=True)


def test_top_expenses_of_one_trip(w):
    found = home.home_top_expenses(w.home, *YEAR, only_group_id=w.tokyo.id, viewer=w.a)
    assert [e.cents for e in found] == [6, 6]  # each converted alone at its date
    with pytest.raises(LedgerError) as exc:
        home.home_top_expenses(w.home, *YEAR, only_group_id=w.lone.id, viewer=w.a)
    assert exc.value.code == "trip_not_linked"


def test_deleted_expense_excluded_from_insights(w):
    delete_expense(Expense.objects.get(description="Pizza"))
    assert insights.total(Scope(w.home, home=True, viewer=w.a), *NOV) == 138013 - 6000


# ---- query counts ----


def _more_tokyo(w, days: int):
    t_ann = w.member(w.tokyo, w.a)
    for i in range(days):
        day = D(2026, 11, 11) + (D(2026, 11, 2) - D(2026, 11, 1)) * i
        ExchangeRate.objects.update_or_create(
            date=day, currency="JPY", defaults={"rate_to_eur": 150 + i}
        )
        for _ in range(3):
            w.spend(w.tokyo, t_ann, 1000, w.groceries, day, preset="personal")


def _queries(call) -> int:
    with CaptureQueriesContext(connection) as ctx:
        call()
    return len(ctx.captured_queries)


def test_insights_query_count_is_bounded_per_linked_trip(w):
    """Each Home read = a constant + per linked trip one cell aggregate + one rate query.

    Measured at N=1 (Rome; Tokyo's link off) and N=2 (Rome + Tokyo, JPY): the step must be the
    plan's per-trip term, so a query that grows per trip beyond it (an N+1 over linked groups)
    fails. Repeated after 30 more Tokyo expenses on 10 new dates: the counts must not move.
    """
    scope = Scope(w.home, home=True, viewer=w.a)
    calls = {  # name: (call, count at N=1, per-trip step)
        "total": (lambda: insights.total(scope, *NOV), 3, 2),
        "fixed_flexible": (lambda: insights.fixed_flexible(scope, *NOV), 6, 4),  # two reads
        "trips": (lambda: insights.trips(w.home, *YEAR, viewer=w.a), 2, 2),
        "years": (lambda: insights.years(scope, D(2026, 11, 28)), 5, 2),
        "top": (lambda: home.home_top_expenses(w.home, *YEAR, "spread", viewer=w.a), 3, 2),
    }
    for _ in range(2):
        set_link_active(w.a, w.tokyo, False)
        one = {name: _queries(call) for name, (call, _, _) in calls.items()}
        set_link_active(w.a, w.tokyo, True)
        two = {name: _queries(call) for name, (call, _, _) in calls.items()}
        assert one == {name: base for name, (_, base, _) in calls.items()}
        assert {k: two[k] - one[k] for k in calls} == {k: step for k, (_, _, step) in calls.items()}
        _more_tokyo(w, days=10)


def test_group_insights_query_count_is_constant(w, django_assert_max_num_queries):
    group = Scope(w.home, home=False)
    for _ in range(2):
        with django_assert_max_num_queries(2):
            insights.fixed_flexible(group, *NOV)
        with django_assert_max_num_queries(2):
            insights.years(group, D(2026, 11, 28))
        with django_assert_max_num_queries(1):
            analytics.top_expenses(w.home, *YEAR)
        for i in range(10):
            w.spend(w.home, w.ann, 100 + i, w.taxi, D(2026, 11, 20))


def test_insights_module_has_no_float_or_decimal():
    source = inspect.getsource(insights)
    for word in ("float", "Decimal", "/ 100", "round("):
        assert word not in source


# ---- top shops (ticket 031) ----


def _shops(world, date_from=None, date_to=None, **kw):
    f, t = (date_from, date_to) if date_from else SHOPS_NOV
    return insights.top_merchants(world.home, f, t, profiles_only=True, **kw)


def test_top_shops_group_bank_spellings_as_one_shop():
    """ "ESSELUNGA SPA 4417" and "Esselunga 0921" are one shop: one row, two visits."""
    s = ShopsWorld()
    rows = {m.key: m for m in _shops(s)}
    assert rows["esselunga"].count == 2
    assert rows["esselunga"].cents == 6000 + 4000
    assert len([k for k in rows if k.startswith("esselunga")]) == 1


def test_top_shops_label_is_remembered_description():
    assert _shops(ShopsWorld())[0].label == "Esselunga"


def test_top_shops_label_without_memory_is_newest_description():
    assert _shops(ShopsWorld(remember=False))[0].label == "Esselunga 0921"


def test_forgotten_memory_falls_back_to_newest_description():
    s = ShopsWorld()
    merchants.forget(merchants.lookup(s.home, "Esselunga"))
    assert _shops(s)[0].label == "Esselunga 0921"


def test_top_shops_count_only_manual_and_bank_expenses():
    s = ShopsWorld()
    rows = {m.key: (m.cents, m.count) for m in _shops(s)}
    # the splitwise Esselunga, the guest-only one and the recurring rent are not visits
    assert rows == {"esselunga": (10000, 2), "bar mario": (1500, 1)}


def test_top_shops_are_top_five_by_our_share():
    s = ShopsWorld()
    for i, cents in enumerate((1400, 1600, 900, 1500)):
        s.spend(f"Shop {chr(65 + i)}", cents, D(2026, 11, 20))
    found = _shops(s)
    assert [m.key for m in found] == ["esselunga", "shop b", "bar mario", "shop d", "shop a"]
    assert [m.cents for m in found] == [10000, 1600, 1500, 1500, 1400]


def test_top_shops_respect_the_period():
    s = ShopsWorld()
    s.spend("Late shop", 700, D(2026, 12, 1))
    s.spend("Last day shop", 800, D(2026, 11, 30))
    keys = [m.key for m in _shops(s)]
    assert "late shop" not in keys and "last day shop" in keys


def test_keyless_expense_is_not_a_shop():
    s = ShopsWorld()
    blank = s.spend("tmp", 2500, D(2026, 11, 20))
    Expense.objects.filter(pk=blank.pk).update(description="")  # e.g. an import with no text
    s.spend("4417", 2400, D(2026, 11, 21))  # all digits: the key falls back to the text
    keys = [m.key for m in _shops(s)]
    assert "" not in keys
    assert "4417" in keys


def test_top_shops_query_count_is_constant():
    s = ShopsWorld()

    def count():
        with CaptureQueriesContext(connection) as ctx:
            _shops(s)
        return len(ctx.captured_queries)

    first = count()
    for i in range(3):
        s.spend(f"More {chr(65 + i)}", 100, D(2026, 11, 22))
    assert count() == first == 2  # expenses, memories of the found keys


def test_top_shops_count_a_mapped_bank_expense():
    """042: a row from a user-mapped bank (source `bank`) is a shop visit like Revolut's."""
    s = ShopsWorld()
    s.spend("Bar Mario 1", 700, D(2026, 11, 14), source="bank", external_id="bk:1:abc")
    rows = {m.key: (m.cents, m.count) for m in _shops(s)}
    assert rows["bar mario"] == (2200, 2)
