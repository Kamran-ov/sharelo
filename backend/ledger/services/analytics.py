"""Spending analytics, computed on every call from expenses; nothing is stored.

"Spending" is a member's OWED share (`ExpenseSplit.owed_cents`), never what they paid, so a
personal expense counts fully for its owner and a 50/50 dinner counts half per person. A
personal expense already carries a 100% split to its payer, so it needs no special case.
Settlements are never queried: moving money between people is not spending.

Date ranges are inclusive on both ends. Soft-deleted expenses are excluded. Category `level=1`
rolls a child into its parent inside the same query; `level=2` keeps the expense's own category.
Every function is a single query.
"""

import dataclasses
import datetime
from collections.abc import Collection

from django.db.models import F, Min, OuterRef, Q, QuerySet, Subquery, Sum
from django.db.models.functions import Coalesce, TruncMonth

from ledger.errors import LedgerError
from ledger.models import Expense, ExpenseSplit, Group, Member


def _splits_in_range(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    member: Member | None,
    profiles_only: bool = False,
    *,
    category: int | None = None,
    recurring: bool | None = None,
) -> QuerySet[ExpenseSplit]:
    _check_member(group, member)
    splits = ExpenseSplit.objects.filter(
        expense__group=group,
        expense__deleted_at__isnull=True,
        expense__date__gte=date_from,
        expense__date__lte=date_to,
    )
    if category is not None:
        # A level-1 id: the category itself or any of its children.
        splits = splits.filter(
            Q(expense__category_id=category) | Q(expense__category__parent_id=category)
        )
    if recurring is not None:
        splits = splits.filter(expense__recurring_rule__isnull=not recurring)
    if profiles_only:
        # Home analytics: guests and placeholders (no profile) are nobody's spending (FACTS).
        splits = splits.filter(member__profile__isnull=False)
    return splits if member is None else splits.filter(member_id=member.id)


def _check_member(group: Group, member: Member | None) -> None:
    if member is not None and member.group_id != group.id:
        raise LedgerError("member_not_in_group", f"member {member.id} is not in group {group.id}")


def _category_key(level: int):
    if level == 1:
        return Coalesce("expense__category__parent_id", "expense__category_id")
    if level == 2:
        return F("expense__category_id")
    raise LedgerError("invalid_level", f"level={level}")


def spending_by_member(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    member: Member | None = None,
    profiles_only: bool = False,
    *,
    category: int | None = None,
    recurring: bool | None = None,
) -> dict[int, int]:
    _check_member(group, member)
    # The conditions sit inside the subquery so members with no spending stay in the result as 0.
    owed = (
        _splits_in_range(
            group, date_from, date_to, None, profiles_only, category=category, recurring=recurring
        )
        .filter(member_id=OuterRef("pk"))
        .values("member_id")
        .annotate(total=Sum("owed_cents"))
        .values("total")
    )
    members = Member.objects.filter(group=group)
    if profiles_only:
        members = members.filter(profile__isnull=False)
    if member is not None:
        members = members.filter(pk=member.id)
    rows = members.annotate(total=Coalesce(Subquery(owed), 0)).values_list("id", "total")
    return dict(rows)


def spending_by_category(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    member: Member | None = None,
    level: int = 1,
    profiles_only: bool = False,
    *,
    category: int | None = None,
    recurring: bool | None = None,
) -> dict[int, int]:
    rows = (
        _splits_in_range(
            group, date_from, date_to, member, profiles_only, category=category, recurring=recurring
        )
        .annotate(cat=_category_key(level))
        .values("cat")
        .annotate(total=Sum("owed_cents"))
        .values_list("cat", "total")
    )
    return dict(rows)


def spending_by_month(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    member: Member | None = None,
    profiles_only: bool = False,
    *,
    category: int | None = None,
    recurring: bool | None = None,
) -> dict[str, int]:
    # TruncMonth on a DateField applies no timezone shift: the group's day is the date given.
    rows = (
        _splits_in_range(
            group, date_from, date_to, member, profiles_only, category=category, recurring=recurring
        )
        .annotate(month=TruncMonth("expense__date"))
        .values("month")
        .annotate(total=Sum("owed_cents"))
        .values_list("month", "total")
    )
    return {month.strftime("%Y-%m"): total for month, total in rows}


def spending_by_day(
    group: Group, date_from: datetime.date, date_to: datetime.date
) -> dict[datetime.date, int]:
    """Owed shares per expense date (every member, like every group report); days without
    spending are left out. The By-day card (051) fills the gaps."""
    rows = (
        _splits_in_range(group, date_from, date_to, None)
        .values("expense__date")
        .annotate(total=Sum("owed_cents"))
        .values_list("expense__date", "total")
    )
    return dict(rows)


def spending_by_member_and_category(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    member: Member | None = None,
    level: int = 1,
    profiles_only: bool = False,
    *,
    category: int | None = None,
    recurring: bool | None = None,
) -> dict[int, dict[int, int]]:
    rows = (
        _splits_in_range(
            group, date_from, date_to, member, profiles_only, category=category, recurring=recurring
        )
        .annotate(cat=_category_key(level))
        .values("member_id", "cat")
        .annotate(total=Sum("owed_cents"))
        .values_list("member_id", "cat", "total")
    )
    result: dict[int, dict[int, int]] = {}
    for member_id, category_id, total in rows:
        result.setdefault(member_id, {})[category_id] = total
    return result


def spending_total(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    member: Member | None = None,
    profiles_only: bool = False,
    *,
    category: int | None = None,
    recurring: bool | None = None,
) -> int:
    total = _splits_in_range(
        group, date_from, date_to, member, profiles_only, category=category, recurring=recurring
    ).aggregate(total=Sum("owed_cents"))["total"]
    return total or 0


def first_expense_date(group_ids: list[int]) -> datetime.date | None:
    return Expense.objects.filter(group_id__in=group_ids).aggregate(first=Min("date"))["first"]


@dataclasses.dataclass(frozen=True)
class TopExpense:
    expense_id: int
    description: str
    date: datetime.date
    category: str  # the expense's own category name
    cents: int

    def with_cents(self, cents: int) -> "TopExpense":
        return dataclasses.replace(self, cents=cents)


def rank_top(rows: list[TopExpense], limit: int | None) -> list[TopExpense]:
    ranked = sorted(rows, key=lambda r: (-r.cents, -r.date.toordinal(), r.expense_id))
    return ranked if limit is None else ranked[:limit]


def top_expenses(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    profiles_only: bool = False,
    *,
    category: int | None = None,
    profile_ids: list[int] | None = None,
    sources: Collection[str] | None = None,
    limit: int | None = 3,
) -> list[TopExpense]:
    """Single expenses ranked by the counted members' owed share (one query).

    `profile_ids` keeps only those profiles' members (a linked trip read for Home).
    """
    splits = _splits_in_range(group, date_from, date_to, None, profiles_only, category=category)
    if profile_ids is not None:
        splits = splits.filter(member__profile_id__in=profile_ids)
    if sources is not None:
        splits = splits.filter(expense__source__in=list(sources))
    rows = (
        splits.values(
            "expense_id", "expense__description", "expense__date", "expense__category__name"
        )
        .annotate(total=Sum("owed_cents"))
        .filter(total__gt=0)
        .order_by("-total", "-expense__date", "expense_id")
        .values_list(
            "expense_id",
            "expense__description",
            "expense__date",
            "expense__category__name",
            "total",
        )
    )
    if limit is not None:
        rows = rows[:limit]
    return [TopExpense(*row) for row in rows]
