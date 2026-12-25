"""Monthly budgets per category (ticket 029).

Spent is never stored: it is one Home read (`home.home_spending_by_category`, trips spread,
level 2), the same numbers the Insights category bars show, so a budget and its bar always
agree to the cent. A level-1 budget adds up its own key and its children's keys.

A limit change or a deletion applies from the Rome month it is made in (`timezone.localdate()`
and `timezone.localtime()`), so earlier months keep showing the budget as it was.
"""

import calendar
import datetime
from dataclasses import dataclass
from typing import Literal

from django.db import IntegrityError, transaction
from django.db.models import Prefetch
from django.utils import timezone

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import Budget, BudgetLimit, Category, Group
from ledger.services import home, insights
from sharelo import params

State = Literal["ok", "warning", "over"]
WARNING_PERCENT = 80


def month_start(day: datetime.date) -> datetime.date:
    return day.replace(day=1)


def month_end(month: datetime.date) -> datetime.date:
    return month.replace(day=calendar.monthrange(month.year, month.month)[1])


def parse_month(text: str) -> datetime.date:
    return params.parse_month(text)


def state_for(spent_cents: int, limit_cents: int) -> State:
    """`over` above the limit; `warning` from exactly 80 % up to and including 100 %."""
    if spent_cents > limit_cents:
        return "over"
    if spent_cents * 100 >= limit_cents * WARNING_PERCENT:
        return "warning"
    return "ok"


def _check_amount(amount_cents: int) -> None:
    if isinstance(amount_cents, bool) or not isinstance(amount_cents, int) or amount_cents <= 0:
        raise LedgerError("invalid_amount", "a budget is a positive amount in cents")


def _check_main_group(group: Group, profile: Profile) -> None:
    if profile.main_group_id != group.id:
        raise LedgerError("not_main_group", "budgets belong to your main group (Home)")


def create_budget(
    group: Group,
    category: Category,
    amount_cents: int,
    profile: Profile,
    today: datetime.date | None = None,
) -> Budget:
    _check_main_group(group, profile)
    _check_amount(amount_cents)
    month = month_start(today or timezone.localdate())
    if Budget.objects.filter(group=group, category=category).exists():
        raise LedgerError("budget_exists", f"{category.name} already has a budget")
    try:
        with transaction.atomic():
            budget = Budget.objects.create(group=group, category=category, created_by=profile)
            BudgetLimit.objects.create(budget=budget, valid_from=month, amount_cents=amount_cents)
    except IntegrityError as exc:  # a concurrent create won the unique live-budget constraint
        raise LedgerError("budget_exists", f"{category.name} already has a budget") from exc
    return budget


def update_budget(budget: Budget, amount_cents: int, today: datetime.date | None = None) -> None:
    """Set the limit from this Rome month on; earlier months keep their own limit row."""
    _check_amount(amount_cents)
    month = month_start(today or timezone.localdate())
    BudgetLimit.objects.update_or_create(
        budget=budget, valid_from=month, defaults={"amount_cents": amount_cents}
    )


def delete_budget(budget: Budget, now: datetime.datetime | None = None) -> None:
    budget.deleted_at = now or timezone.now()
    budget.save(update_fields=["deleted_at"])


def _deleted_month(budget: Budget) -> datetime.date | None:
    if budget.deleted_at is None:
        return None
    # deleted_at is UTC; the month a deletion applies from is the Rome month it happened in.
    return month_start(timezone.localtime(budget.deleted_at).date())


def _limit_in(budget: Budget, month: datetime.date) -> int | None:
    """The limit with the greatest `valid_from <= month` (limits are prefetched newest first)."""
    for limit in budget.limits.all():
        if limit.valid_from <= month:
            return limit.amount_cents
    return None


@dataclass(frozen=True)
class MonthBudget:
    budget: Budget
    limit_cents: int


def budgets_for_month(group: Group, month: datetime.date) -> list[MonthBudget]:
    """The budgets live in `month` with the limit they had then (two queries)."""
    month = month_start(month)
    rows = (
        Budget.all_objects.filter(group=group)
        .select_related("category__parent")
        .prefetch_related(
            Prefetch(
                "limits",
                queryset=BudgetLimit.objects.filter(valid_from__lte=month).order_by("-valid_from"),
            )
        )
        .order_by("id")
    )
    out = []
    for budget in rows:
        deleted = _deleted_month(budget)
        if deleted is not None and deleted <= month:
            continue
        limit = _limit_in(budget, month)
        if limit is not None:
            out.append(MonthBudget(budget, limit))
    return out


def label(category: Category) -> str:
    return f"{category.parent.name} › {category.name}" if category.parent else category.name


@dataclass(frozen=True)
class BudgetStatus:
    budget_id: int
    category_id: int
    category_label: str
    level: int
    limit_cents: int
    spent_cents: int
    remaining_cents: int
    over_by_cents: int
    percent_tenths: int
    state: State
    projected_cents: int | None
    projected_over: bool


def budget_status(
    group: Group,
    month: datetime.date,
    today: datetime.date | None = None,
    *,
    viewer: Profile,
) -> list[BudgetStatus]:
    """Per budget live in `month`: limit, spent (our shares, Home + linked trips), state.

    Spent is the viewer's Home figure (063), so it equals the bar in their Insights; a partner
    who linked a group the viewer is not in can see a higher one for the same budget."""
    today = today or timezone.localdate()
    month_from = month_start(month)
    month_to = month_end(month_from)
    budgets = budgets_for_month(group, month_from)
    if not budgets:
        return []
    spent_by_category = home.home_spending_by_category(
        group, month_from, month_to, "spread", level=2, viewer=viewer
    )
    parents = [b.budget.category_id for b in budgets if b.budget.category.parent_id is None]
    children: dict[int, list[int]] = {p: [] for p in parents}
    if parents:
        for child_id, parent_id in Category.objects.filter(parent_id__in=parents).values_list(
            "id", "parent_id"
        ):
            children[parent_id].append(child_id)
    out = []
    for item in budgets:
        category = item.budget.category
        keys = [category.id, *children.get(category.id, [])]
        spent = sum(spent_by_category.get(k, 0) for k in keys)
        limit = item.limit_cents
        projected = insights.projection(spent, month_from, month_to, today)
        out.append(
            BudgetStatus(
                budget_id=item.budget.id,
                category_id=category.id,
                category_label=label(category),
                level=2 if category.parent_id else 1,
                limit_cents=limit,
                spent_cents=spent,
                remaining_cents=limit - spent,
                over_by_cents=max(0, spent - limit),
                percent_tenths=spent * 1000 // limit,
                state=state_for(spent, limit),
                projected_cents=projected,
                projected_over=projected is not None and projected > limit,
            )
        )
    return sorted(out, key=lambda s: (s.category_label, s.budget_id))
