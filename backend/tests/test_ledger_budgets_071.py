"""Ticket 071: yearly budgets, personal ones, carry over, suggested limits, warnings."""

import datetime

import pytest
import time_machine
from django.db import connection
from django.test.utils import CaptureQueriesContext

from ledger.errors import LedgerError
from ledger.models import BudgetLimit, Expense
from ledger.services import analytics_report, notifications
from ledger.services.budgets import (
    alerts,
    budget_status,
    create_budget,
    delete_budget,
    suggest,
    update_budget,
    year_status,
)
from ledger.services.groups import create_group
from tests.conftest import ROME
from tests.insights_world import InsightsWorld, cat, make_profile
from tests.people_world import PeopleWorld, nov
from tests.push_stub import device

pytestmark = [pytest.mark.django_db, pytest.mark.calendar_matrix]
D = datetime.date


def at(day: D, hour: int = 12) -> datetime.datetime:
    return datetime.datetime.combine(day, datetime.time(hour), tzinfo=ROME)


class Solo:
    """One profile with one Home: spent is exactly what `spend` adds."""

    def __init__(self):
        self.p = make_profile("Solo")
        self.home = create_group(self.p, "Home", "EUR", as_main=True)
        self.me = self.home.members.get()
        self.groceries = cat("Food and drink", "Groceries")

    def spend(self, cents: int, day: D, entered: D | None = None, category=None) -> Expense:
        """`entered`: the day it was typed or imported; the expense's own day when not said."""
        made = InsightsWorld.spend(self.home, self.me, cents, category or self.groceries, day)
        Expense.objects.filter(pk=made.pk).update(created_at=at(entered or day))
        return made

    def budget(self, cents: int, today: D, **extra):
        return create_budget(self.home, self.groceries, cents, self.p, today, **extra)

    def row(self, day: D, today: D | None = None):
        (row,) = budget_status(self.home, day.replace(day=1), today or day, viewer=self.p)
        return row

    def alerts(self, push, day: D) -> list[str]:
        """What the 08:00 job of that day sends."""
        push.calls.clear()
        notifications.send_budget_alerts(day)
        return push.bodies()


@pytest.fixture
def solo():
    return Solo()


# ---- carry over -----------------------------------------------------------------------------


def three_months(solo):
    """Limit 400.00 with carry over from October: 350.00 spent, then 512.35, then 270.12."""
    budget = solo.budget(40000, D(2026, 10, 3), carry_over=True)
    solo.spend(35000, D(2026, 10, 10))
    solo.spend(51235, D(2026, 11, 10))
    solo.spend(27012, D(2026, 12, 10))
    return budget


def test_carry_over_across_three_months_to_the_cent(solo):
    """KEY 3. October leaves 50.00; November spends 512.35 of 450.00; December starts with
    −62.35, and 270.12 is exactly 80 % of the 337.65 that remain."""
    three_months(solo)
    today = D(2026, 12, 20)
    got = [
        (r.limit_cents, r.carried_cents, r.available_cents, r.spent_cents, r.remaining_cents)
        for r in (solo.row(D(2026, m, 1), today) for m in (10, 11, 12))
    ]
    assert got == [
        (40000, 0, 40000, 35000, 5000),
        (40000, 5000, 45000, 51235, -6235),
        (40000, -6235, 33765, 27012, 6753),
    ]
    december = solo.row(D(2026, 12, 1), today)
    assert (december.percent_tenths, december.state) == (800, "warning")
    assert solo.row(D(2026, 11, 1), today).over_by_cents == 6235


def test_carry_over_starts_with_the_month_it_is_switched_on(solo):
    budget = solo.budget(40000, D(2026, 9, 1))
    solo.spend(10000, D(2026, 9, 10))
    solo.spend(35000, D(2026, 10, 10))
    today = D(2026, 12, 20)
    assert solo.row(D(2026, 12, 1), today).carried_cents is None  # off: nothing to show
    update_budget(budget, None, D(2026, 10, 5), carry_over=True)
    carried = [solo.row(D(2026, m, 1), today).carried_cents for m in (9, 10, 11, 12)]
    # September's 300.00 stay behind; October passes on 50.00, November adds 400.00.
    assert carried == [None, 0, 5000, 45000]


def test_carry_over_switched_off_and_on_again_starts_afresh(solo):
    budget = solo.budget(40000, D(2026, 8, 1), carry_over=True)
    update_budget(budget, None, D(2026, 10, 5), carry_over=False)
    update_budget(budget, None, D(2026, 11, 5), carry_over=True)
    today = D(2026, 12, 20)
    carried = [solo.row(D(2026, m, 1), today).carried_cents for m in (8, 9, 10, 11, 12)]
    assert carried == [0, 40000, None, 0, 40000]


def test_a_limit_change_between_carried_months_counts_from_its_month(solo):
    budget = solo.budget(40000, D(2026, 10, 1), carry_over=True)
    update_budget(budget, 10000, D(2026, 11, 1))
    december = solo.row(D(2026, 12, 1), D(2026, 12, 20))
    assert (december.limit_cents, december.carried_cents) == (10000, 40000 + 10000)
    assert december.carry_over is True  # an amount alone leaves the switch as it was


def test_available_can_be_zero_or_negative(solo):
    solo.budget(40000, D(2026, 11, 1), carry_over=True)
    solo.spend(80000, D(2026, 11, 10))
    today = D(2026, 12, 1)
    zero = solo.row(today)
    assert (zero.available_cents, zero.percent_tenths, zero.state) == (0, None, "warning")
    solo.spend(5000, D(2026, 11, 11))
    below = solo.row(today)
    assert (below.available_cents, below.percent_tenths) == (-5000, None)
    assert (below.state, below.over_by_cents) == ("over", 5000)


def test_a_month_that_has_not_begun_receives_nothing_yet(solo):
    three_months(solo)
    january = solo.row(D(2027, 1, 1), D(2026, 12, 20))
    assert (january.carried_cents, january.available_cents) == (None, 40000)
    assert solo.row(D(2027, 1, 1), D(2027, 1, 1)).carried_cents == 6753


def test_correcting_an_old_expense_corrects_every_later_month(solo):
    three_months(solo)
    today = D(2026, 12, 20)
    Expense.objects.filter(date=D(2026, 10, 10)).update(deleted_at=at(today))
    assert solo.row(D(2026, 11, 1), today).carried_cents == 40000
    assert solo.row(D(2026, 12, 1), today).carried_cents == 40000 + 40000 - 51235


def test_expected_end_is_measured_against_what_is_available(solo):
    solo.budget(40000, D(2026, 11, 1), carry_over=True)
    solo.spend(20000, D(2026, 11, 10))  # 200.00 more in December
    solo.spend(25000, D(2026, 12, 10))
    solo.spend(25000, D(2026, 12, 11))
    today = D(2026, 12, 15)
    (row,) = budget_status(solo.home, D(2026, 12, 1), today, viewer=solo.p, ahead=True)
    # Over the limit of 400.00, inside the 600.00 that are available.
    assert (row.projected_cents, row.available_cents, row.projected_over) == (50000, 60000, False)


# ---- yearly ---------------------------------------------------------------------------------


def yearly(solo, year: int, today: D):
    (row,) = year_status(solo.home, year, today, viewer=solo.p)
    return row


def test_a_yearly_budget_counts_its_calendar_year(solo):
    solo.budget(100000, D(2026, 5, 20), period="yearly")
    for cents, day in (
        (1, D(2025, 12, 31)),
        (10, D(2026, 1, 1)),
        (100, D(2026, 12, 31)),
        (1000, D(2027, 1, 1)),
    ):
        solo.spend(cents, day)
    row = yearly(solo, 2026, D(2026, 6, 1))
    assert row.spent_cents == 110
    assert (row.period_from, row.period_to) == (D(2026, 1, 1), D(2026, 12, 31))
    # The month view shows the same figures, whatever month of the year is open.
    assert solo.row(D(2026, 2, 1), D(2026, 6, 1)) == row
    assert year_status(solo.home, 2025, D(2026, 6, 1), viewer=solo.p) == []


def test_a_yearly_limit_change_or_deletion_applies_to_the_whole_year(solo):
    budget = solo.budget(100000, D(2025, 3, 1), period="yearly")
    update_budget(budget, 120000, D(2026, 5, 10))
    today = D(2026, 6, 1)
    assert [yearly(solo, y, today).limit_cents for y in (2025, 2026)] == [100000, 120000]
    delete_budget(budget, at(D(2026, 6, 1)))
    assert year_status(solo.home, 2026, today, viewer=solo.p) == []
    assert yearly(solo, 2025, today).limit_cents == 100000


def test_a_yearly_budget_made_after_midnight_in_rome_is_next_years(solo, settings):
    settings.TIME_ZONE = "Europe/Rome"
    with time_machine.travel(datetime.datetime(2026, 12, 31, 23, 30, tzinfo=datetime.UTC)):
        budget = create_budget(solo.home, solo.groceries, 100, solo.p, period="yearly")
    assert BudgetLimit.objects.get(budget=budget).valid_from == D(2027, 1, 1)


@pytest.mark.parametrize(
    ("today", "spent", "expected"),
    [
        (D(2026, 1, 1), 0, (2, 1000, -1000)),  # day 1 of 365
        (D(2026, 7, 2), 200000, (501, 183000, 17000)),  # day 183: 170.00 ahead
        (D(2026, 7, 2), 183000, (501, 183000, 0)),
        (D(2026, 12, 31), 200000, (1000, 365000, -165000)),
        (D(2027, 1, 1), 200000, (None, None, None)),  # last year has no pace
        (D(2025, 12, 31), 0, (None, None, None)),  # nor has next year
    ],
)
def test_pace_compares_with_the_part_of_the_year_that_passed(solo, today, spent, expected):
    solo.budget(365000, D(2026, 1, 1), period="yearly")
    if spent:
        solo.spend(spent, D(2026, 1, 1))
    row = yearly(solo, 2026, today)
    assert (row.year_passed_tenths, row.expected_cents, row.ahead_cents) == expected
    assert (row.projected_cents, row.projected_over) == (None, False)


def test_pace_in_a_leap_year(solo):
    solo.budget(366000, D(2028, 1, 1), period="yearly")
    row = yearly(solo, 2028, D(2028, 3, 1))  # 31 + 29 + 1
    assert row.expected_cents == 61000


# ---- one person -----------------------------------------------------------------------------


@pytest.mark.parametrize("level", [1, 2])
@pytest.mark.parametrize("who", ["a", "b"])
def test_personal_spent_equals_insights_with_that_person(level, who):
    from ledger.services.analytics import Lens

    w = PeopleWorld()
    person = getattr(w, who)
    category = w.food if level == 1 else w.groceries
    made = create_budget(w.life, category, 900000, person, nov(1), personal=True)
    (row,) = budget_status(w.life, nov(1), nov(28), viewer=person)
    assert (row.budget_id, row.person_id, row.mine) == (made.id, person.id, True)
    report = analytics_report.home_report(
        w.life,
        nov(1),
        nov(30),
        by="category",
        level=level,
        trips="spread",
        viewer=person,
        lens=Lens(profile=person.id),
    )
    bar = next(r["cents"] for r in report["rows"] if r["key"] == str(category.id))
    assert row.spent_cents == bar > 0


def test_group_and_personal_budgets_share_a_category(solo):
    today = D(2026, 11, 1)
    for period in ("monthly", "yearly"):
        for personal in (False, True):
            solo.budget(100, today, period=period, personal=personal)
            with pytest.raises(LedgerError, match="budget_exists"):
                solo.budget(200, today, period=period, personal=personal)
    assert len(budget_status(solo.home, today, today, viewer=solo.p)) == 4


# ---- refusals (each with its success) ---------------------------------------------------------


def test_only_a_monthly_budget_carries_over(solo):
    today = D(2026, 11, 1)
    with pytest.raises(LedgerError, match="carry_over_monthly_only"):
        solo.budget(100, today, period="yearly", carry_over=True)
    year = solo.budget(100, today, period="yearly")
    with pytest.raises(LedgerError, match="carry_over_monthly_only"):
        update_budget(year, None, today, carry_over=True)
    update_budget(year, 200, today, carry_over=False)  # "off" is what it is
    month = solo.budget(100, today)
    update_budget(month, None, today, carry_over=True)
    assert BudgetLimit.objects.get(budget=month).carry_over is True


def test_only_a_personal_budget_has_a_visibility(solo):
    today = D(2026, 11, 1)
    for value in (True, False):
        with pytest.raises(LedgerError, match="not_personal"):
            solo.budget(100, today, visible_to_others=value)
    whole = solo.budget(100, today)
    with pytest.raises(LedgerError, match="not_personal"):
        update_budget(whole, None, today, visible_to_others=True)
    mine = solo.budget(100, today, personal=True, visible_to_others=True)
    update_budget(mine, None, today, visible_to_others=False)
    mine.refresh_from_db()
    assert mine.visible_to_others is False


# ---- suggesting a limit ---------------------------------------------------------------------


def suggestion(solo, **kw):
    today = D(2026, 12, 20)
    found = suggest(solo.home, solo.groceries, solo.p, today, **{"personal": False, **kw})
    return [(m.month, c) for m, c in found.months], found.average_cents, found.suggested_cents


def test_suggestion_averages_the_last_six_full_months(solo):
    solo.spend(99999, D(2026, 5, 31))  # before the six
    for month, cents in ((6, 10000), (7, 20001), (9, 30000), (10, 5000), (11, 15000)):
        solo.spend(cents, D(2026, month, 15))
    solo.spend(77777, D(2026, 12, 1))  # this month is not full
    months = [(6, 10000), (7, 20001), (8, 0), (9, 30000), (10, 5000), (11, 15000)]
    # 80001 / 6 = 13333.5 → 13334; the year is divided once: 80001 × 12 / 6 = 160002
    assert suggestion(solo) == (months, 13334, 13334)
    assert suggestion(solo, period="yearly") == (months, 13334, 160002)


def test_suggestion_leaves_out_the_month_home_began(solo):
    solo.spend(100, D(2026, 9, 28))
    solo.spend(1000, D(2026, 10, 2))
    solo.spend(3000, D(2026, 11, 2))
    assert suggestion(solo) == ([(10, 1000), (11, 3000)], 2000, 2000)


def test_no_suggestion_without_full_months_or_spending(solo):
    assert suggestion(solo) == ([], None, None)  # no expense at all
    taxi = cat("Transportation", "Taxi")
    solo.spend(100, D(2026, 11, 2), category=taxi)
    assert suggestion(solo) == ([], None, None)  # November is where Home began
    solo.spend(100, D(2026, 9, 2), category=taxi)
    assert suggestion(solo) == ([(10, 0), (11, 0)], None, None)


def test_a_personal_suggestion_counts_my_share_as_insights_does():
    w = PeopleWorld()
    InsightsWorld.spend(w.life, w.ann, 100, w.taxi, D(2026, 10, 1))
    today = D(2026, 12, 3)
    whole = suggest(w.life, w.groceries, w.a, today, personal=False)
    mine = suggest(w.life, w.groceries, w.a, today, personal=True)
    # Groceries of the module docstring: 334+333 and 334+667, Kyoto 6+6 for Ann and 6 for Bea.
    assert whole.suggested_cents == 667 + 1001 + 18
    assert mine.suggested_cents == 334 + 334 + 12


# ---- warnings -------------------------------------------------------------------------------


def test_yearly_and_personal_budgets_warn_once_per_state(solo, push):
    device(solo.p, "phone")
    solo.budget(240000, D(2026, 1, 5), period="yearly", personal=True)
    solo.spend(200000, D(2026, 6, 10))
    name = "Your budget, Food and drink › Groceries"
    assert solo.alerts(push, D(2026, 6, 11)) == [f"{name}: 83% of 2,400.00 for 2026 used"]
    assert solo.alerts(push, D(2026, 6, 12)) == []
    assert solo.alerts(push, D(2026, 11, 12)) == []  # another month, the same year
    solo.spend(50000, D(2026, 11, 12))
    assert solo.alerts(push, D(2026, 11, 13)) == [f"{name} is over budget for 2026 by 100.00"]
    assert solo.alerts(push, D(2026, 11, 14)) == []


def test_straight_past_a_yearly_limit_sends_one(solo, push):
    device(solo.p, "phone")
    solo.budget(1000, D(2026, 1, 5), period="yearly")
    solo.spend(5000, D(2026, 6, 10))
    assert len(solo.alerts(push, D(2026, 6, 11))) == 1
    Expense.objects.update(deleted_at=at(D(2026, 6, 12)))
    solo.spend(900, D(2026, 6, 12))  # back to "almost used"
    assert solo.alerts(push, D(2026, 6, 13)) == []


def import_old_rows(solo, day: D, entered: D, rows: int, cents: int) -> None:
    """Rows as a bank or Splitwise import leaves them: old dates, entered on `entered`."""
    made = solo.spend(cents, day, entered)
    copies = []
    from ledger.models import ExpensePayer, ExpenseSplit

    for i in range(1, rows):
        copies.append(
            Expense(
                group=solo.home,
                description=f"old {i}",
                amount_cents=cents,
                currency="EUR",
                original_amount_cents=cents,
                original_currency="EUR",
                rate_used=1,
                date=day,
                category=solo.groceries,
                split_type="personal",
                source="splitwise",
                external_id=f"{day}-{i}",
            )
        )
    copies = Expense.objects.bulk_create(copies)
    ids = [e.id for e in copies]
    for model, field in ((ExpensePayer, "paid_cents"), (ExpenseSplit, "owed_cents")):
        model.objects.bulk_create(
            [model(expense_id=pk, member=solo.me, **{field: cents}) for pk in ids]
        )
    Expense.objects.filter(pk__in=[made.pk, *ids]).update(created_at=at(entered))


def test_old_rows_send_nothing_and_a_real_crossing_does(solo, push):
    """2,600 old rows, one budget of each kind watching. The real importer: test_budgets_import."""
    device(solo.p, "phone")
    started = D(2026, 9, 1)
    solo.budget(40000, started, carry_over=True)
    solo.budget(40000, started, personal=True)
    solo.spend(20000, D(2026, 12, 2))  # half of December's limit
    solo.budget(900000, D(2025, 1, 1), period="yearly")
    import_old_rows(solo, D(2026, 10, 7), D(2026, 12, 10), 1000, 100)
    import_old_rows(solo, D(2025, 10, 7), D(2026, 12, 10), 1000, 1000)
    assert (solo_carry(solo).carried_cents, solo_carry(solo).state) == (20000, "ok")
    import_old_rows(solo, D(2026, 11, 7), D(2026, 12, 10), 600, 100)
    # The screen is right: the old rows leave −400.00 for December, so it is overspent …
    assert (solo_carry(solo).carried_cents, solo_carry(solo).state) == (-40000, "over")
    assert solo.alerts(push, D(2026, 12, 11)) == []  # … and nobody is woken up for it.

    # One real row that crosses a limit still warns: 300.00 + 20.00 of 400.00, once per budget
    # without old rows in its way; the carried one has 800.00 more to go by its own months.
    solo.spend(12000, D(2026, 12, 11))
    assert solo.alerts(push, D(2026, 12, 12)) == [
        "Your budget, Food and drink › Groceries: 80% of 400.00 used"
    ]


def solo_carry(solo, day: D | None = None):
    day = day or D(2026, 12, 11)
    rows = budget_status(solo.home, day.replace(day=1), day, viewer=solo.p)
    return next(r for r in rows if r.carry_over)


def test_an_import_on_the_last_day_of_a_month_does_not_warn_a_day_later(solo, push):
    """The rule looks at the expense, not at the day the job runs (plan review 1, point 1)."""
    device(solo.p, "phone")
    solo.budget(40000, D(2026, 10, 1), carry_over=True)
    import_old_rows(solo, D(2026, 10, 7), D(2026, 11, 30), 20, 12000)
    solo.spend(100, D(2026, 11, 29))
    solo.spend(100, D(2026, 12, 1))  # so "nothing spent yet" cannot be what keeps it silent
    solo.spend(100, D(2027, 1, 1))
    for day in (D(2026, 11, 30), D(2026, 12, 1), D(2027, 1, 1)):
        assert solo_carry(solo, day).state == "over", day
        assert solo.alerts(push, day) == [], day


@pytest.mark.parametrize(
    ("entered", "late"),
    [
        (datetime.datetime(2026, 11, 30, 22, 59, tzinfo=datetime.UTC), False),  # 23:59 in Rome
        (datetime.datetime(2026, 11, 30, 23, 0, tzinfo=datetime.UTC), True),  # 1 December
    ],
)
def test_a_month_ends_at_midnight_in_rome(solo, push, settings, entered, late):
    settings.TIME_ZONE = "Europe/Rome"
    device(solo.p, "phone")
    solo.budget(40000, D(2026, 11, 1), carry_over=True)
    old = solo.spend(70000, D(2026, 11, 7))
    Expense.objects.filter(pk=old.pk).update(created_at=entered)
    solo.spend(9000, D(2026, 12, 1))  # 90 of 100: a warning, unless the old row came late
    assert len(solo.alerts(push, D(2026, 12, 2))) == (0 if late else 1)


def test_a_real_crossing_after_a_late_import_sends_one_with_the_real_figures(solo, push):
    """The lower of the two states decides; key and figures are those of the real one."""
    from accounts.models import NotificationSent

    device(solo.p, "phone")
    budget = solo.budget(40000, D(2026, 11, 1), carry_over=True)
    solo.spend(40000, D(2026, 11, 7))
    solo.spend(10000, D(2026, 11, 8), entered=D(2026, 12, 3))  # late: carried is −100.00
    solo.spend(28000, D(2026, 12, 3))  # 280 of 300: "almost used"; of 400 without it: fine
    assert (solo_carry(solo).state, solo.alerts(push, D(2026, 12, 4))) == ("warning", [])
    solo.spend(13000, D(2026, 12, 5))  # 410.00: over with and without the late one
    text = (
        "Food and drink › Groceries is over budget by 110.00"
        " (limit 400.00, −100.00 carried from November)"
    )
    assert solo.alerts(push, D(2026, 12, 6)) == [text]
    keys = set(NotificationSent.objects.values_list("key", flat=True))
    assert keys == {f"budget:{budget.id}:2026-12:over", f"budget:{budget.id}:2026-12:warning"}
    assert solo.alerts(push, D(2026, 12, 7)) == []


def test_over_is_announced_once_when_a_late_import_got_there_first(solo, push):
    """The whole sequence in one month: the screen is over because of a late import, the alert
    state follows step by step. One push in total, and it says "over"."""
    from accounts.models import NotificationSent

    device(solo.p, "phone")
    budget = solo.budget(40000, D(2026, 11, 1), carry_over=True)
    solo.spend(40000, D(2026, 11, 7))
    solo.spend(10000, D(2026, 11, 8), entered=D(2026, 12, 3))  # late: carried is −100.00
    solo.spend(33000, D(2026, 12, 4))  # 330 of 300: over; of 400 without the late one: 82 %
    sent = solo.alerts(push, D(2026, 12, 5))
    assert sent == [
        "Food and drink › Groceries is over budget by 30.00"
        " (limit 400.00, −100.00 carried from November)"
    ]
    solo.spend(9000, D(2026, 12, 6))  # 420.00: now over without the late one too
    sent += solo.alerts(push, D(2026, 12, 7))
    sent += solo.alerts(push, D(2026, 12, 8))
    assert len(sent) == 1
    keys = set(NotificationSent.objects.values_list("key", flat=True))
    assert keys == {f"budget:{budget.id}:2026-12:over", f"budget:{budget.id}:2026-12:warning"}


def test_almost_used_then_over_are_two_also_with_a_late_import_between(solo, push):
    """The import alone says nothing, and does not use up the "over" that comes later."""
    device(solo.p, "phone")
    solo.budget(40000, D(2026, 11, 1), carry_over=True)
    solo.spend(40000, D(2026, 11, 7))
    solo.spend(33000, D(2026, 12, 3))
    sent = solo.alerts(push, D(2026, 12, 4))
    solo.spend(10000, D(2026, 11, 8), entered=D(2026, 12, 5))
    sent += solo.alerts(push, D(2026, 12, 6))
    assert sent == ["Food and drink › Groceries: 82% of 400.00 used"]
    solo.spend(9000, D(2026, 12, 7))
    sent += solo.alerts(push, D(2026, 12, 8)) + solo.alerts(push, D(2026, 12, 9))
    assert len(sent) == 2 and "is over budget by 120.00" in sent[1]


@pytest.mark.parametrize("state", ["warning", "over"])
def test_a_claim_from_before_the_deploy_still_counts(solo, push, state):
    """033 wrote `budget:<id>:<YYYY-MM>:<state>`; another key would repeat last week's push."""
    from accounts.models import NotificationSent

    device(solo.p, "phone")
    budget = solo.budget(40000, D(2026, 11, 1))
    solo.spend(33000 if state == "warning" else 41000, D(2026, 11, 7))
    old = NotificationSent.objects.create(
        profile=solo.p, key=f"budget:{budget.id}:2026-11:{state}", created_at=at(D(2026, 11, 8))
    )
    assert solo.alerts(push, D(2026, 11, 9)) == []
    old.delete()
    assert len(solo.alerts(push, D(2026, 11, 10))) == 1


def test_a_late_import_alone_never_turns_almost_used_into_over(solo, push):
    """The other direction: the real state is higher than the alert state, which was sent."""
    device(solo.p, "phone")
    solo.budget(40000, D(2026, 11, 1), carry_over=True)
    solo.spend(40000, D(2026, 11, 7))
    solo.spend(33000, D(2026, 12, 3))
    sent = solo.alerts(push, D(2026, 12, 4))
    assert sent == ["Food and drink › Groceries: 82% of 400.00 used"]
    solo.spend(20000, D(2026, 11, 8), entered=D(2026, 12, 5))
    assert solo_carry(solo).state == "over"
    assert solo.alerts(push, D(2026, 12, 6)) == []


def test_a_carried_overspend_alone_sends_nothing_until_something_is_spent(solo, push):
    device(solo.p, "phone")
    solo.budget(40000, D(2026, 11, 1), carry_over=True)
    solo.spend(85000, D(2026, 11, 7))
    december = solo_carry(solo, D(2026, 12, 1))
    assert (december.available_cents, december.state) == (-5000, "over")
    assert solo.alerts(push, D(2026, 12, 1)) == []
    solo.spend(1240, D(2026, 12, 1))
    assert solo.alerts(push, D(2026, 12, 2)) == [
        "Food and drink › Groceries is over budget by 62.40"
        " (limit 400.00, −450.00 carried from November)"
    ]
    assert solo.alerts(push, D(2026, 12, 3)) == []


# ---- cost -----------------------------------------------------------------------------------


def queries(fn) -> int:
    with CaptureQueriesContext(connection) as ctx:
        fn()
    return len(ctx.captured_queries)


def test_ten_budgets_cost_as_many_queries_as_one():
    w = PeopleWorld()
    day = nov(28)
    create_budget(w.life, w.food, 900000, w.a, nov(1), personal=True, carry_over=True)
    one = queries(lambda: budget_status(w.life, nov(1), day, viewer=w.a))
    for person in (w.a, w.b):
        for category in (w.groceries, w.taxi):
            for period in ("monthly", "yearly"):
                create_budget(
                    w.life,
                    category,
                    900000,
                    person,
                    nov(1),
                    personal=True,
                    period=period,
                    visible_to_others=True,
                )
    create_budget(w.life, w.groceries, 900000, w.a, nov(1), period="yearly")
    ten = queries(lambda: budget_status(w.life, nov(1), day, viewer=w.a))
    # budgets, limits, main group cells, links, Kyoto cells, its rates, children, names
    assert (one, ten) == (8, 8)


def test_three_years_of_carry_over_are_one_read(solo):
    solo.budget(40000, D(2023, 12, 1), carry_over=True)
    for i in range(37):
        solo.spend(39000, D(2023 + (11 + i) // 12, (11 + i) % 12 + 1, 5))
    today = D(2026, 12, 20)
    count = queries(lambda: budget_status(solo.home, D(2026, 12, 1), today, viewer=solo.p))
    assert solo.row(D(2026, 12, 1), today).carried_cents == 36 * 1000
    assert count == 4  # budgets, limits, cells from 1 December 2023 on, links
    # The warnings read a second time, and only when a carried budget is near its limit.
    calm = queries(lambda: alerts(solo.home, D(2026, 12, 1), today, viewer=solo.p))
    solo.spend(40000, D(2026, 12, 6))  # 790.00 of 760.00
    near = queries(lambda: alerts(solo.home, D(2026, 12, 1), today, viewer=solo.p))
    assert (calm, near) == (4, 8)
