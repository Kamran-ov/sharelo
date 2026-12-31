"""Budgets per category (tickets 029 and 071): monthly or yearly, the whole group's or one
person's.

Spent is never stored: it is summed from Home's cells (`home.home_cells`, trips spread), the same
ones the Insights category bars sum, so a budget and its bar always agree to the cent. A personal
budget counts its owner's shares only, as Insights does with that person chosen. A level-1 budget
adds up its own key and its children's keys.

A budget is always counted through the VIEWER's Home (ADR 021), also when it is somebody else's:
otherwise a shared budget would reveal a trip the viewer is not in.

A change or a deletion applies from the period it is made in (Rome: `timezone.localdate()` and
`timezone.localtime()`): the month, or for a yearly budget the whole year. Earlier periods keep
showing the budget as it was. What a month carries over is computed from the months before it
and never stored (ADR 029).
"""

import calendar
import datetime
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q, QuerySet
from django.utils import timezone

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import Budget, BudgetLimit, BudgetPeriod, Category, Group, Member
from ledger.services import home, insights, look_ahead
from ledger.services.one_moment import one_moment
from sharelo import params

State = Literal["ok", "warning", "over"]
STATES: tuple[State, ...] = ("ok", "warning", "over")
WARNING_PERCENT = 80
SUGGEST_MONTHS = 6


# ---- periods ----


def month_start(day: datetime.date) -> datetime.date:
    return day.replace(day=1)


def month_end(month: datetime.date) -> datetime.date:
    return month.replace(day=calendar.monthrange(month.year, month.month)[1])


def add_months(month: datetime.date, n: int) -> datetime.date:
    index = month.year * 12 + month.month - 1 + n
    return datetime.date(index // 12, index % 12 + 1, 1)


def parse_month(text: str) -> datetime.date:
    return params.parse_month(text)


def period_start(period: str, day: datetime.date) -> datetime.date:
    return day.replace(month=1, day=1) if period == BudgetPeriod.YEARLY else month_start(day)


def period_end(period: str, start: datetime.date) -> datetime.date:
    return start.replace(month=12, day=31) if period == BudgetPeriod.YEARLY else month_end(start)


# ---- who sees what ----


def visible(group: Group, viewer: Profile) -> QuerySet[Budget]:
    """The one place that says which budgets `viewer` may see, deleted ones included (they show
    in earlier periods): the whole group's, their own, and personal ones whose owner shares them.

    A personal budget exists only while this group is its owner's Home and they are in it.
    """
    people = Member.objects.filter(group=group, profile__main_group=group).values("profile_id")
    return Budget.all_objects.filter(group=group).filter(
        Q(owner=None) | Q(owner_id__in=people) & (Q(owner=viewer) | Q(visible_to_others=True))
    )


def find(group: Group, viewer: Profile, budget_id: int) -> Budget:
    """A live budget the viewer may change. Hidden and unknown ids are the same `not_found`."""
    budget = (
        visible(group, viewer)
        .filter(pk=budget_id, deleted_at__isnull=True)
        .select_related("category__parent")
        .first()
    )
    if budget is None:
        raise LedgerError("not_found")
    if budget.owner_id not in (None, viewer.id):
        raise LedgerError("not_your_budget", "only its owner can change a personal budget")
    return budget


# ---- writing ----


def _check_amount(amount_cents: int) -> None:
    if isinstance(amount_cents, bool) or not isinstance(amount_cents, int) or amount_cents <= 0:
        raise LedgerError("invalid_amount", "a budget is a positive amount in cents")


def _check_main_group(group: Group, profile: Profile) -> None:
    if profile.main_group_id != group.id:
        raise LedgerError("not_main_group", "budgets belong to your main group (Home)")


def _check_carry(period: str, carry_over: bool | None) -> None:
    if carry_over and period != BudgetPeriod.MONTHLY:
        raise LedgerError("carry_over_monthly_only", "only a monthly budget can carry over")


def _check_shared(personal: bool, visible_to_others: bool | None) -> None:
    if visible_to_others is not None and not personal:
        raise LedgerError("not_personal", "a budget of the whole group is seen by everyone in it")


def create_budget(
    group: Group,
    category: Category,
    amount_cents: int,
    profile: Profile,
    today: datetime.date | None = None,
    *,
    period: str = BudgetPeriod.MONTHLY,
    personal: bool = False,
    carry_over: bool = False,
    visible_to_others: bool | None = None,
) -> Budget:
    _check_main_group(group, profile)
    _check_amount(amount_cents)
    if period not in BudgetPeriod.values:
        raise LedgerError("invalid_parameter", f"period={period!r}")
    _check_carry(period, carry_over)
    _check_shared(personal, visible_to_others)
    owner = profile if personal else None
    taken = f"{category.name} already has this budget"
    if Budget.objects.filter(group=group, category=category, period=period, owner=owner).exists():
        raise LedgerError("budget_exists", taken)
    try:
        with transaction.atomic():
            budget = Budget.objects.create(
                group=group,
                category=category,
                created_by=profile,
                period=period,
                owner=owner,
                visible_to_others=bool(visible_to_others),
            )
            BudgetLimit.objects.create(
                budget=budget,
                valid_from=period_start(period, today or timezone.localdate()),
                amount_cents=amount_cents,
                carry_over=carry_over,
            )
    except IntegrityError as exc:  # a concurrent create won the unique live-budget constraint
        raise LedgerError("budget_exists", taken) from exc
    return budget


@transaction.atomic
def update_budget(
    budget: Budget,
    amount_cents: int | None = None,
    today: datetime.date | None = None,
    *,
    carry_over: bool | None = None,
    visible_to_others: bool | None = None,
) -> None:
    """Change what is given. Amount and carry over apply from this period on, and earlier periods
    keep their own row; visibility is not history: it applies to every period at once."""
    if amount_cents is not None:
        _check_amount(amount_cents)
    # Locked, so two edits of different fields at once both survive.
    budget = Budget.all_objects.select_for_update().get(pk=budget.pk)
    _check_carry(budget.period, carry_over)
    _check_shared(budget.owner_id is not None, visible_to_others)
    if visible_to_others is not None:
        budget.visible_to_others = visible_to_others
        budget.save(update_fields=["visible_to_others"])
    if amount_cents is None and carry_over is None:
        return
    start = period_start(budget.period, today or timezone.localdate())
    rows = BudgetLimit.objects.filter(budget=budget)
    now = rows.filter(valid_from__lte=start).order_by("-valid_from").first()
    now = now or rows.order_by("valid_from").get()
    BudgetLimit.objects.update_or_create(
        budget=budget,
        valid_from=start,
        defaults={
            "amount_cents": now.amount_cents if amount_cents is None else amount_cents,
            "carry_over": now.carry_over if carry_over is None else carry_over,
        },
    )


def delete_budget(budget: Budget, now: datetime.datetime | None = None) -> None:
    budget.deleted_at = now or timezone.now()
    budget.save(update_fields=["deleted_at"])


# ---- reading ----


def _deleted_period(budget: Budget) -> datetime.date | None:
    if budget.deleted_at is None:
        return None
    # deleted_at is UTC; the period a deletion applies from is the Rome one it happened in.
    return period_start(budget.period, timezone.localtime(budget.deleted_at).date())


def _row_in(budget: Budget, start: datetime.date) -> BudgetLimit | None:
    """The row with the greatest `valid_from <= start` (prefetched newest first)."""
    for row in budget.limits.all():
        if row.valid_from <= start:
            return row
    return None


@dataclass(frozen=True)
class PeriodBudget:
    budget: Budget
    start: datetime.date
    limit_cents: int
    carry_over: bool

    @property
    def end(self) -> datetime.date:
        return period_end(self.budget.period, self.start)


def live_budgets(
    budgets: QuerySet[Budget], day: datetime.date, periods: Iterable[str] = BudgetPeriod.values
) -> list[PeriodBudget]:
    """Those of `budgets` live in the month and in the year of `day`, with the limit they had
    then (two queries)."""
    rows = (
        budgets.filter(period__in=list(periods))
        .select_related("category__parent")
        .prefetch_related(
            Prefetch(
                "limits",
                queryset=BudgetLimit.objects.filter(valid_from__lte=day).order_by("-valid_from"),
            )
        )
        .order_by("id")
    )
    out = []
    for budget in rows:
        start = period_start(budget.period, day)
        deleted = _deleted_period(budget)
        if deleted is not None and deleted <= start:
            continue
        row = _row_in(budget, start)
        if row is not None:
            out.append(PeriodBudget(budget, start, row.amount_cents, row.carry_over))
    return out


def budgets_for_month(group: Group, month: datetime.date) -> list[PeriodBudget]:
    """The whole group's budgets of a month; a person's are only reachable with a viewer."""
    whole = Budget.all_objects.filter(group=group, owner=None)
    return live_budgets(whole, month_start(month), [BudgetPeriod.MONTHLY])


def label(category: Category) -> str:
    return f"{category.parent.name} › {category.name}" if category.parent else category.name


def names(group: Group, items: Iterable[PeriodBudget]) -> dict[int, str]:
    """Profile id → the name they have in this group, for the owners among `items`."""
    owners = {i.budget.owner_id for i in items} - {None}
    if not owners:
        return {}
    members = Member.objects.filter(group=group, profile_id__in=owners)
    return dict(members.values_list("profile_id", "display_name"))


# ---- spent ----


class _Spent:
    """Home's cells of one range, summed per (month, person, category) once."""

    def __init__(self, cells: list[home.Cell]) -> None:
        self._cents: dict[tuple[datetime.date, int, int], int] = defaultdict(int)
        for c in cells:
            self._cents[(month_start(c.date), c.profile_id, c.category_id)] += c.cents

    def total(
        self, start: datetime.date, end: datetime.date, categories: set[int], person: int | None
    ) -> int:
        """Whole months only: `start` is a 1st and `end` a last day."""
        return sum(
            cents
            for (month, profile, category), cents in self._cents.items()
            if start <= month <= end
            and category in categories
            and (person is None or profile == person)
        )


def _category_keys(categories: Iterable[Category]) -> dict[int, set[int]]:
    """Per budget category: the ids it counts (a level-1 one also its children; ≤ 1 query)."""
    keys = {c.id: {c.id} for c in categories}
    parents = [c.id for c in categories if c.parent_id is None]
    if parents:
        for child, parent in Category.objects.filter(parent_id__in=parents).values_list(
            "id", "parent_id"
        ):
            keys[parent].add(child)
    return keys


def _carry_start(item: PeriodBudget) -> datetime.date:
    """The first month whose rest flows, month by month, into `item`'s month; that month itself
    receives nothing. `item.start` when nothing flows."""
    start = item.start
    for row in item.budget.limits.all():  # newest first
        if not row.carry_over:
            break
        start = min(start, row.valid_from)
    return start


def _carried(item: PeriodBudget, spent: _Spent, keys: set[int]) -> int:
    """What the months before `item` left (+) or overspent (−)."""
    carried = 0
    month = _carry_start(item)
    while month < item.start:
        row = _row_in(item.budget, month)
        assert row is not None  # _carry_start is a row's own month
        used = spent.total(month, month_end(month), keys, item.budget.owner_id)
        carried += row.amount_cents - used
        month = add_months(month, 1)
    return carried


def state_for(spent_cents: int, available_cents: int) -> State:
    """`over` above what is available; `warning` from exactly 80 % up to and including 100 %."""
    if spent_cents > available_cents:
        return "over"
    if spent_cents * 100 >= available_cents * WARNING_PERCENT:
        return "warning"
    return "ok"


@dataclass(frozen=True)
class BudgetStatus:
    budget_id: int
    category_id: int
    category_label: str
    level: int
    period: str
    period_from: datetime.date
    period_to: datetime.date
    person_id: int | None  # null: the whole group's
    person_name: str | None
    mine: bool
    visible_to_others: bool
    carry_over: bool
    limit_cents: int
    # Null when nothing can be carried: carry over is off, or the month before is not finished.
    carried_cents: int | None
    available_cents: int  # limit + carried; what everything below is measured against
    spent_cents: int
    remaining_cents: int
    over_by_cents: int
    percent_tenths: int | None  # null when nothing is available
    state: State
    # The expected end (080): the running month of a monthly budget, only when asked for.
    projected_cents: int | None
    projected_over: bool
    projected_estimated: bool  # False: spent and known only, so "at least"
    # The current year of a yearly budget only.
    year_passed_tenths: int | None
    expected_cents: int | None
    ahead_cents: int | None


def _pace(
    limit: int, spent: int, start: datetime.date, end: datetime.date, today: datetime.date
) -> tuple[int, int, int] | tuple[None, None, None]:
    """(tenths of a percent of the year that passed, expected so far, spent − expected)."""
    if not start <= today <= end:
        return None, None, None
    passed, days = (today - start).days + 1, (end - start).days + 1
    expected = insights.div_half_even(limit * passed, days)
    return passed * 1000 // days, expected, spent - expected


def _status(
    item: PeriodBudget,
    spent_by: _Spent,
    keys: set[int],
    today: datetime.date,
    viewer: Profile,
    people: dict[int, str],
    forecast: look_ahead.BudgetForecast | None,
) -> BudgetStatus:
    budget, category = item.budget, item.budget.category
    start, end = item.start, item.end
    spent = spent_by.total(start, end, keys, budget.owner_id)
    carried = None
    if item.carry_over and start <= today:
        carried = _carried(item, spent_by, keys)
    limit = item.limit_cents
    available = limit + (carried or 0)
    projected, estimated, passed, expected, ahead = None, False, None, None, None
    if budget.period == BudgetPeriod.YEARLY:
        # No expected end: one insurance bill in January would make every month expensive.
        passed, expected, ahead = _pace(limit, spent, start, end, today)
    elif forecast is not None and start <= today <= end:
        still, estimated = forecast.still(keys, budget.owner_id)
        projected = spent + still
    return BudgetStatus(
        budget_id=budget.id,
        category_id=category.id,
        category_label=label(category),
        level=2 if category.parent_id else 1,
        period=budget.period,
        period_from=start,
        period_to=end,
        person_id=budget.owner_id,
        person_name=people.get(budget.owner_id) if budget.owner_id else None,
        mine=budget.owner_id == viewer.id,
        visible_to_others=budget.visible_to_others,
        carry_over=item.carry_over,
        limit_cents=limit,
        carried_cents=carried,
        available_cents=available,
        spent_cents=spent,
        remaining_cents=available - spent,
        over_by_cents=max(0, spent - available),
        percent_tenths=spent * 1000 // available if available > 0 else None,
        state=state_for(spent, available),
        projected_cents=projected,
        projected_over=projected is not None and projected > available,
        projected_estimated=estimated,
        year_passed_tenths=passed,
        expected_cents=expected,
        ahead_cents=ahead,
    )


def _statuses(
    group: Group,
    items: list[PeriodBudget],
    today: datetime.date,
    viewer: Profile,
    on_time: bool = False,
    forecast: look_ahead.BudgetForecast | None = None,
) -> list[BudgetStatus]:
    """One Home read over every period (and carried month) the items need."""
    if not items:
        return []
    date_from = min(_carry_start(i) if i.carry_over else i.start for i in items)
    date_to = max(i.end for i in items)
    spent = _Spent(home.home_cells(group, date_from, date_to, viewer=viewer, on_time=on_time))
    keys = _category_keys([i.budget.category for i in items])
    people = names(group, items)
    rows = [
        _status(i, spent, keys[i.budget.category_id], today, viewer, people, forecast)
        for i in items
    ]
    return sorted(rows, key=lambda s: (s.category_label, s.budget_id))


def budget_status(
    group: Group,
    month: datetime.date,
    today: datetime.date | None = None,
    *,
    viewer: Profile,
    ahead: bool = False,
) -> list[BudgetStatus]:
    """Every budget the viewer may see in `month`, the yearly ones for that month's whole year.

    Spent is the viewer's Home figure (063), so it equals the bar in their Insights; a partner
    who linked a group the viewer is not in can see a higher one for the same budget.

    `ahead` adds the expected end (080). Warnings and the weekly summary do not need it."""
    today = today or timezone.localdate()
    if not ahead or month_start(month) != month_start(today):
        items = live_budgets(visible(group, viewer), month_start(month))
        return _statuses(group, items, today, viewer)
    with one_moment():
        items = live_budgets(visible(group, viewer), month_start(month))
        forecast = _forecast(group, viewer, today) if any(_is_monthly(i) for i in items) else None
        return _statuses(group, items, today, viewer, forecast=forecast)


def _is_monthly(item: PeriodBudget) -> bool:
    return item.budget.period == BudgetPeriod.MONTHLY


def _forecast(
    group: Group, viewer: Profile, today: datetime.date
) -> look_ahead.BudgetForecast | None:
    """None when a planned foreign payment has no rate: what was spent is still true, so the
    budgets are shown without an expected end instead of not at all."""
    try:
        return look_ahead.BudgetForecast(group, viewer, today)
    except LedgerError as exc:
        if exc.code != "no_rate":
            raise
        return None


def year_status(
    group: Group, year: int, today: datetime.date | None = None, *, viewer: Profile
) -> list[BudgetStatus]:
    """The yearly budgets the viewer may see in `year`."""
    items = live_budgets(visible(group, viewer), datetime.date(year, 12, 31), [BudgetPeriod.YEARLY])
    return _statuses(group, items, today or timezone.localdate(), viewer)


# ---- warnings ----


@dataclass(frozen=True)
class Alert:
    """`level` is what may be announced; `status` holds the real figures, as on screen."""

    status: BudgetStatus
    level: State


def concerning(rows: Iterable[BudgetStatus]) -> list[BudgetStatus]:
    """Those the app tells the viewer about unasked: the whole group's and their own. Never a
    partner's, also when it is shared."""
    return [r for r in rows if r.person_id is None or r.mine]


def alerts(
    group: Group, month: datetime.date, today: datetime.date, *, viewer: Profile
) -> list[Alert]:
    """What crossed 80 % or its limit, for the viewer.

    Rows dated in a past month cannot move a budget's current period, except through carry over.
    There they are left out when they were entered after their month had ended (`on_time`), and
    the lower of the two states counts, so an import of old rows never warns, whatever day the
    job runs. A carried overspend alone says nothing either: something has to be spent first.
    """
    rows = concerning(budget_status(group, month, today, viewer=viewer))
    found = {r.budget_id: Alert(r, r.state) for r in rows if r.state != "ok"}
    carried = [r.budget_id for r in rows if r.budget_id in found and r.carry_over]
    if carried:
        items = live_budgets(visible(group, viewer).filter(pk__in=carried), month_start(month))
        for r in _statuses(group, items, today, viewer, on_time=True):
            real = found[r.budget_id]
            level = min(real.level, r.state, key=STATES.index)
            found[r.budget_id] = Alert(real.status, level if real.status.spent_cents else "ok")
    return [a for a in found.values() if a.level != "ok"]


# ---- suggesting a limit ----


@dataclass(frozen=True)
class Suggestion:
    months: list[tuple[datetime.date, int]]
    average_cents: int | None  # a month
    suggested_cents: int | None  # for the period asked for


def suggest(
    group: Group,
    category: Category,
    viewer: Profile,
    today: datetime.date | None = None,
    *,
    personal: bool,
    period: str = BudgetPeriod.MONTHLY,
) -> Suggestion:
    """The average of the last six full months, counted as the budget itself would be.

    Up to and including the month of Home's first expense nothing is "full": that month usually
    starts in the middle. A later month without spending counts as 0."""
    _check_main_group(group, viewer)
    this_month = month_start(today or timezone.localdate())
    first = home.home_first_date(group, viewer=viewer)
    if first is None:
        return Suggestion([], None, None)
    start = max(add_months(this_month, -SUGGEST_MONTHS), add_months(month_start(first), 1))
    if start >= this_month:
        return Suggestion([], None, None)
    last = this_month - datetime.timedelta(days=1)
    spent = _Spent(home.home_cells(group, start, last, viewer=viewer))
    keys = _category_keys([category])[category.id]
    months = []
    month = start
    while month < this_month:
        months.append(
            (month, spent.total(month, month_end(month), keys, viewer.id if personal else None))
        )
        month = add_months(month, 1)
    total = sum(cents for _, cents in months)
    if total <= 0:
        return Suggestion(months, None, None)
    average = insights.div_half_even(total, len(months))
    if period == BudgetPeriod.YEARLY:
        # Divided once: 12 × a rounded average could be six cents off.
        return Suggestion(months, average, insights.div_half_even(total * 12, len(months)))
    return Suggestion(months, average, average)
