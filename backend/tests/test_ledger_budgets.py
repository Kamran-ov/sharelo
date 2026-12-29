"""Ticket 029: monthly budgets per category — limits, spent, state, history."""

import datetime
import pathlib
import re
from unittest import mock

import pytest
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from ledger.errors import LedgerError
from ledger.models import Budget, BudgetLimit, Expense, GroupLink
from ledger.services import analytics_report, insights
from ledger.services.budgets import (
    budget_status,
    budgets_for_month,
    create_budget,
    delete_budget,
    parse_month,
    update_budget,
)
from ledger.services.groups import create_group
from tests.insights_world import NOV, TOKYO_DAY, InsightsWorld, cat, make_profile
from tests.test_look_ahead import House

D = datetime.date
NOV_1 = D(2026, 11, 1)
DEC_1 = D(2026, 12, 1)
OCT_1 = D(2026, 10, 1)
NOV_5 = D(2026, 11, 5)
AFTER = D(2027, 1, 15)  # a "today" after November: no expected end

pytestmark = [pytest.mark.django_db, pytest.mark.calendar_matrix]  # 044 class 20


@pytest.fixture
def w():
    return InsightsWorld()


class Solo:
    """One profile, one Home, personal Groceries expenses: spent is exactly what we add."""

    def __init__(self):
        self.p = make_profile("Solo")
        self.home = create_group(self.p, "Home", "EUR", as_main=True)
        self.me = self.home.members.get()
        self.groceries = cat("Food and drink", "Groceries")

    def spend(self, cents: int, day: D = NOV_5, category=None) -> Expense:
        return InsightsWorld.spend(self.home, self.me, cents, category or self.groceries, day)

    def status(self, month: D = NOV_1, today: D = AFTER):
        rows = budget_status(self.home, month, today, viewer=self.p)
        return {r.category_id: r for r in rows}


@pytest.fixture
def solo():
    return Solo()


# --- state ---------------------------------------------------------------------------------


def test_budget_state_boundaries_at_80_and_100_percent(solo):
    create_budget(solo.home, solo.groceries, 40000, solo.p, NOV_1)
    solo.spend(31999)
    row = solo.status()[solo.groceries.id]
    assert (row.spent_cents, row.state) == (31999, "ok")
    solo.spend(1)  # 32000 = exactly 80.00 %
    row = solo.status()[solo.groceries.id]
    assert (row.spent_cents, row.percent_tenths, row.state) == (32000, 800, "warning")
    solo.spend(8000)  # 40000 = exactly 100.00 %
    row = solo.status()[solo.groceries.id]
    assert (row.spent_cents, row.percent_tenths, row.state) == (40000, 1000, "warning")
    assert (row.remaining_cents, row.over_by_cents) == (0, 0)
    solo.spend(1)  # one cent over
    row = solo.status()[solo.groceries.id]
    assert (row.spent_cents, row.state, row.over_by_cents) == (40001, "over", 1)


def test_ticket_example_groceries_78_then_80_7_then_over_by_2310(solo):
    create_budget(solo.home, solo.groceries, 40000, solo.p, NOV_1)
    solo.spend(31280)
    row = solo.status()[solo.groceries.id]
    assert (row.percent_tenths, row.state) == (782, "ok")
    solo.spend(1000)
    row = solo.status()[solo.groceries.id]
    assert (row.percent_tenths, row.state) == (807, "warning")
    solo.spend(42310 - 32280)
    row = solo.status()[solo.groceries.id]
    assert (row.spent_cents, row.state, row.over_by_cents, row.remaining_cents) == (
        42310,
        "over",
        2310,
        -2310,
    )


def test_percent_is_floored_so_just_under_80_never_reads_80(solo):
    create_budget(solo.home, solo.groceries, 40000, solo.p, NOV_1)
    solo.spend(31999)  # 79.9975 %
    row = solo.status()[solo.groceries.id]
    assert (row.percent_tenths, row.state) == (799, "ok")


# --- what counts ---------------------------------------------------------------------------


def test_level1_budget_counts_its_children(w):
    create_budget(w.home, w.food, 50000, w.a, NOV_1)
    create_budget(w.home, w.groceries, 40000, w.a, NOV_1)
    rows = {r.category_id: r for r in budget_status(w.home, NOV_1, AFTER, viewer=w.a)}
    # Groceries 30000 + 2000 (Ann+Bea of 3000) + Tokyo 13; Food and drink adds Pizza 6000.
    assert rows[w.groceries.id].spent_cents == 32013
    assert rows[w.food.id].spent_cents == 38013
    assert (rows[w.food.id].level, rows[w.groceries.id].level) == (1, 2)
    assert rows[w.groceries.id].category_label == "Food and drink › Groceries"


def test_trip_expense_in_category_counts_and_guest_share_does_not(w):
    create_budget(w.home, w.food, 50000, w.a, D(2026, 7, 1))
    july = {r.category_id: r for r in budget_status(w.home, D(2026, 7, 1), AFTER, viewer=w.a)}
    # Rome dinner 9000 three ways: Ann + Bea 6000 count, guest Tim's 3000 does not.
    assert july[w.food.id].spent_cents == 6000
    nov = {r.category_id: r for r in budget_status(w.home, NOV_1, AFTER, viewer=w.a)}
    # Home guest Gus's 1000 of the 3000 groceries is out.
    assert nov[w.food.id].spent_cents == 30000 + 2000 + 13 + 6000


def test_inactive_link_trip_does_not_count(w):
    create_budget(w.home, w.groceries, 40000, w.a, NOV_1)
    GroupLink.objects.filter(sub_group=w.tokyo).update(active=False)
    rows = {r.category_id: r for r in budget_status(w.home, NOV_1, AFTER, viewer=w.a)}
    assert rows[w.groceries.id].spent_cents == 32000


def test_foreign_trip_expense_counts_converted(w):
    create_budget(w.home, w.groceries, 40000, w.a, NOV_1)
    Expense.objects.filter(group=w.home, date__gte=NOV_1).update(deleted_at=timezone.now())
    rows = {r.category_id: r for r in budget_status(w.home, NOV_1, AFTER, viewer=w.a)}
    assert rows[w.groceries.id].spent_cents == 13  # 2080 JPY cents at 160 JPY/EUR, one cell
    assert TOKYO_DAY.month == 11


def test_budget_spent_equals_insights_category_bar(w):
    create_budget(w.home, w.food, 50000, w.a, NOV_1)
    create_budget(w.home, w.groceries, 40000, w.a, NOV_1)
    create_budget(w.home, w.home_cat, 90000, w.a, NOV_1)
    rows = {r.category_id: r.spent_cents for r in budget_status(w.home, NOV_1, AFTER, viewer=w.a)}
    for level, ids in ((1, (w.food.id, w.home_cat.id)), (2, (w.groceries.id,))):
        report = analytics_report.home_report(w.home, *NOV, "category", "spread", level, viewer=w.a)
        bars = {r["key"]: r["cents"] for r in report["rows"]}
        for category_id in ids:
            assert rows[category_id] == bars[str(category_id)]


def test_soft_deleted_expense_does_not_count(solo):
    create_budget(solo.home, solo.groceries, 40000, solo.p, NOV_1)
    solo.spend(1000)
    gone = solo.spend(5000)
    Expense.objects.filter(pk=gone.pk).update(deleted_at=timezone.now())
    assert solo.status()[solo.groceries.id].spent_cents == 1000


# --- limit history -------------------------------------------------------------------------


def test_limit_change_in_december_does_not_change_november(solo):
    budget = create_budget(solo.home, solo.groceries, 40000, solo.p, NOV_1)
    update_budget(budget, 30000, D(2026, 12, 3))
    assert solo.status(NOV_1)[solo.groceries.id].limit_cents == 40000
    assert solo.status(DEC_1)[solo.groceries.id].limit_cents == 30000


def test_limit_change_applies_to_the_month_it_is_made(solo):
    budget = create_budget(solo.home, solo.groceries, 40000, solo.p, OCT_1)
    update_budget(budget, 45000, D(2026, 11, 20))
    assert solo.status(OCT_1)[solo.groceries.id].limit_cents == 40000
    assert solo.status(NOV_1)[solo.groceries.id].limit_cents == 45000
    assert solo.status(D(2027, 3, 1))[solo.groceries.id].limit_cents == 45000


def test_two_edits_in_one_month_keep_one_limit_row(solo):
    budget = create_budget(solo.home, solo.groceries, 40000, solo.p, OCT_1)
    update_budget(budget, 45000, D(2026, 11, 2))
    update_budget(budget, 47000, D(2026, 11, 28))
    assert list(
        BudgetLimit.objects.filter(budget=budget)
        .order_by("valid_from")
        .values_list("valid_from", "amount_cents")
    ) == [(OCT_1, 40000), (NOV_1, 47000)]


def test_budget_created_in_december_is_absent_in_november(solo):
    create_budget(solo.home, solo.groceries, 40000, solo.p, D(2026, 12, 2))
    assert solo.status(NOV_1) == {}
    assert solo.groceries.id in solo.status(DEC_1)


def test_deleted_budget_shows_in_earlier_months_only(solo):
    budget = create_budget(solo.home, solo.groceries, 40000, solo.p, OCT_1)
    delete_budget(budget, datetime.datetime(2026, 12, 10, 12, tzinfo=datetime.UTC))
    assert solo.groceries.id in solo.status(NOV_1)
    assert solo.status(DEC_1) == {}
    assert not Budget.objects.filter(pk=budget.pk).exists()
    assert Budget.all_objects.filter(pk=budget.pk).exists()


def test_deleted_budget_can_be_created_again(solo):
    old = create_budget(solo.home, solo.groceries, 40000, solo.p, OCT_1)
    delete_budget(old, datetime.datetime(2026, 11, 10, 12, tzinfo=datetime.UTC))
    new = create_budget(solo.home, solo.groceries, 20000, solo.p, D(2026, 11, 10))
    assert new.pk != old.pk
    assert solo.status(OCT_1)[solo.groceries.id].limit_cents == 40000
    assert solo.status(NOV_1)[solo.groceries.id].limit_cents == 20000
    assert len(budgets_for_month(solo.home, NOV_1)) == 1


def test_edit_and_delete_at_utc_month_end_land_in_rome_month(solo, settings):
    settings.TIME_ZONE = "Europe/Rome"  # the server's zone (ticket 025)
    budget = create_budget(solo.home, solo.groceries, 40000, solo.p, OCT_1)
    late = datetime.datetime(2026, 11, 30, 23, 30, tzinfo=datetime.UTC)  # 1 Dec 00:30 in Rome
    with mock.patch("django.utils.timezone.now", return_value=late):
        update_budget(budget, 30000)
        delete_budget(budget)
    assert list(budget.limits.order_by("valid_from").values_list("valid_from", flat=True)) == [
        OCT_1,
        DEC_1,
    ]
    november = solo.status(NOV_1)
    assert solo.groceries.id in november, "deleted on 1 Dec Rome time: November still shows it"
    assert november[solo.groceries.id].limit_cents == 40000
    assert solo.status(DEC_1) == {}


# --- expected end (080) --------------------------------------------------------------------


def ahead(world, viewer=None):
    today = D(2026, 12, 15)
    rows = budget_status(
        world.home, today.replace(day=1), today, viewer=viewer or world.a, ahead=True
    )
    return {(r.category_id, r.person_id): r for r in rows}


def test_a_one_off_in_the_budgets_category_does_not_lift_its_expected_end():
    """9100 of Furniture in three months and a sofa of 90000: 3000 + 9100 × 16 / 91 = 4600. With
    the sofa it would be 3000 + 99100 × 16 / 91 = 20424, over the limit."""
    h = House().worked_example()
    h.spend(3000, D(2026, 12, 7), "Stool", category=h.furniture)
    create_budget(h.home, h.furniture, 10000, h.a, D(2026, 12, 1))
    row = ahead(h)[(h.furniture.id, None)]
    assert (row.spent_cents, row.projected_cents) == (3000, 4600)
    assert (row.projected_over, row.projected_estimated) == (False, True)

    # The same sofa bought this month counts in full.
    Expense.objects.filter(description="Sofa").update(date=D(2026, 12, 10))
    row = ahead(h)[(h.furniture.id, None)]
    assert (row.spent_cents, row.projected_cents, row.projected_over) == (93000, 94600, True)


def test_the_expected_end_is_spent_known_and_everyday_of_the_category_and_its_children():
    h = House().worked_example()
    create_budget(h.home, h.groceries, 60000, h.a, D(2026, 12, 1))
    create_budget(h.home, h.groceries.parent, 90000, h.a, D(2026, 12, 1))
    rows = ahead(h)
    # Everyday groceries 235900 in 91 days; Netflix (1799) is filed under Groceries here.
    expected = 38000 + 1799 + insights.div_half_even(235900 * 16, 91)
    for category, over in ((h.groceries, True), (h.groceries.parent, False)):
        row = rows[(category.id, None)]
        assert (row.projected_cents, row.projected_over) == (expected, over)
    assert expected == 81276


def test_without_an_estimate_the_expected_end_is_at_least_spent_and_known():
    h = House()
    h.spend(1000, D(2026, 12, 2), "Market")
    h.rule("Vegetable box", 5000, 20, D(2026, 12, 20), category=h.groceries)
    create_budget(h.home, h.groceries, 5999, h.a, D(2026, 12, 1))
    row = ahead(h)[(h.groceries.id, None)]
    assert (row.projected_cents, row.projected_over, row.projected_estimated) == (6000, True, False)


def test_a_personal_budget_expects_its_owners_part():
    h = House().worked_example()
    create_budget(h.home, h.groceries, 40000, h.a, D(2026, 12, 1), personal=True)
    row = ahead(h)[(h.groceries.id, h.a.id)]
    assert row.projected_cents == 19000 + 900 + insights.div_half_even(117950 * 16, 91)


def test_a_shared_personal_budget_is_expected_through_the_viewers_home():
    """A rule in a trip only Bea is in counts in her figure and is not revealed by Ann's."""
    h = House().worked_example()
    create_budget(
        h.home, h.dining, 5000, h.b, D(2026, 12, 1), personal=True, visible_to_others=True
    )
    key = (h.dining.id, h.b.id)
    assert ahead(h, h.a)[key].projected_cents == ahead(h, h.b)[key].projected_cents == 0
    secret = create_group(h.b, "Secret trip", "EUR")
    h.rule("Dinner club", 7000, 20, D(2026, 12, 20), group=secret, category=h.dining)
    assert ahead(h, h.a)[key].projected_cents == 0
    bea = ahead(h, h.b)[key]
    assert (bea.projected_cents, bea.projected_over) == (7000, True)


def test_expected_end_is_null_for_other_months_and_when_not_asked_for(solo):
    create_budget(solo.home, solo.groceries, 40000, solo.p, NOV_1)
    solo.spend(39000)

    def row(month, today, asked):
        (found,) = budget_status(solo.home, month, today, viewer=solo.p, ahead=asked)
        return found.projected_cents, found.projected_over, found.projected_estimated

    today = D(2026, 11, 20)
    assert row(NOV_1, today, True) == (39000, False, False)
    assert row(NOV_1, today, False) == (None, False, False)
    assert row(NOV_1, D(2026, 12, 1), True) == (None, False, False)
    assert row(DEC_1, today, True) == (None, False, False)


# --- refusals and their successes ----------------------------------------------------------


@pytest.mark.parametrize("amount", [0, -100])
def test_amount_zero_or_negative_is_invalid_amount(solo, amount):
    with pytest.raises(LedgerError) as err:
        create_budget(solo.home, solo.groceries, amount, solo.p, NOV_1)
    assert err.value.code == "invalid_amount"
    budget = create_budget(solo.home, solo.groceries, 100, solo.p, NOV_1)
    with pytest.raises(LedgerError) as err:
        update_budget(budget, amount, NOV_1)
    assert err.value.code == "invalid_amount"


def test_positive_amount_creates_budget(solo):
    budget = create_budget(solo.home, solo.groceries, 1, solo.p, D(2026, 11, 17))
    assert budget.created_by == solo.p
    assert list(budget.limits.values_list("valid_from", "amount_cents")) == [(NOV_1, 1)]


def test_second_live_budget_on_category_is_budget_exists(solo):
    create_budget(solo.home, solo.groceries, 40000, solo.p, NOV_1)
    with pytest.raises(LedgerError) as err:
        create_budget(solo.home, solo.groceries, 30000, solo.p, NOV_1)
    assert err.value.code == "budget_exists"
    other = create_budget(solo.home, cat("Food and drink", "Dining out"), 30000, solo.p, NOV_1)
    assert other.pk


def test_budget_on_non_main_group_is_refused(w):
    with pytest.raises(LedgerError) as err:
        create_budget(w.rome, w.groceries, 40000, w.a, NOV_1)
    assert err.value.code == "not_main_group"
    with pytest.raises(LedgerError) as err:
        create_budget(w.home, w.groceries, 40000, w.d, NOV_1)  # Dee's Home is Lone
    assert err.value.code == "not_main_group"
    assert create_budget(w.home, w.groceries, 40000, w.b, NOV_1).pk  # Bea shares Home


def test_budget_db_constraints_refuse_bad_rows(solo):
    budget = create_budget(solo.home, solo.groceries, 40000, solo.p, NOV_1)
    for bad in (
        {"valid_from": D(2026, 12, 2), "amount_cents": 100},
        {"valid_from": DEC_1, "amount_cents": 0},
        {"valid_from": NOV_1, "amount_cents": 100},  # second row for the same month
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            BudgetLimit.objects.create(budget=budget, **bad)
    with pytest.raises(IntegrityError), transaction.atomic():
        Budget.objects.create(group=solo.home, category=solo.groceries)
    assert BudgetLimit.objects.create(budget=budget, valid_from=DEC_1, amount_cents=1).pk


def test_month_text_is_parsed_or_invalid_month():
    assert parse_month("2026-11") == NOV_1
    for bad in ("2026-13", "2026-1", "nov", "2026-11-01", ""):
        with pytest.raises(LedgerError) as err:
            parse_month(bad)
        assert err.value.code == "invalid_month"


# --- cost ----------------------------------------------------------------------------------


def _count(fn) -> int:
    with CaptureQueriesContext(connection) as ctx:
        fn()
    return len(ctx.captured_queries)


def test_status_query_count_is_flat(w):
    GroupLink.objects.filter(sub_group=w.tokyo).update(active=False)
    create_budget(w.home, w.food, 50000, w.a, NOV_1)

    def run():
        budget_status(w.home, NOV_1, AFTER, viewer=w.a)

    one_budget_n1 = _count(run)
    for category in (w.groceries, w.home_cat, w.transport, w.taxi):
        create_budget(w.home, category, 50000, w.a, NOV_1)
    five_budgets_n1 = _count(run)
    GroupLink.objects.filter(sub_group=w.tokyo).update(active=True)
    five_budgets_n2 = _count(run)
    tokyo_ann = w.member(w.tokyo, w.a)
    for i in range(30):
        w.spend(w.tokyo, tokyo_ann, 1000 + i, w.groceries, TOKYO_DAY, preset="personal")
        w.spend(w.home, w.ann, 500 + i, w.groceries, D(2026, 11, 1 + i % 28), [w.ann, w.bea])
    more_expenses_n2 = _count(run)
    # budgets + limits (2) + children of level-1 budgets (1) + Home read: main group (1),
    # links (1), per trip one cell aggregate and, when it has cells, one rate query. N=1 is
    # Rome, which has no November cells, so it costs its aggregate only.
    assert one_budget_n1 == five_budgets_n1 == 6
    assert five_budgets_n2 == more_expenses_n2 == 8
    assert five_budgets_n2 - five_budgets_n1 == 2  # one cell aggregate + one rate query per trip


def test_budgets_module_has_no_float_or_decimal():
    source = (pathlib.Path(__file__).parents[1] / "ledger/services/budgets.py").read_text()
    code = "\n".join(line.split("#")[0] for line in source.splitlines())
    assert not re.search(r"\bfloat\b|\bDecimal\b|/ 100\b|\bround\(", code)
