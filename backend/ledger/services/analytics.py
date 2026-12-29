"""Spending analytics, computed on every call from expenses; nothing is stored.

"Spending" is a member's OWED share (`ExpenseSplit.owed_cents`), never what they paid, so a
personal expense counts fully for its owner and a 50/50 dinner counts half per person. A
personal expense already carries a 100% split to its payer, so it needs no special case.
Settlements are never queried: moving money between people is not spending.

A `Lens` (063) narrows any of these figures to one person, to what was PAID instead of owed, or
to Personal or Shared expenses. The default lens is the owed share of everyone. "Paid" is its own
measure and is never called spending.

Date ranges are inclusive on both ends. Soft-deleted expenses are excluded. Category `level=1`
rolls a child into its parent inside the same query; `level=2` keeps the expense's own category.
Every function is a single query.
"""

import dataclasses
import datetime
from collections.abc import Collection
from typing import Literal

from django.db.models import Count, DateField, F, Min, OuterRef, Q, QuerySet, Subquery, Sum
from django.db.models.functions import Coalesce, TruncMonth

from ledger.errors import LedgerError
from ledger.models import Expense, ExpensePayer, ExpenseSplit, Group, Member

Measure = Literal["spent", "paid"]
Kind = Literal["all", "personal", "shared"]
MEASURES = ("spent", "paid")
KINDS = ("all", "personal", "shared")
# Split or payer rows; both carry `cents`, `expense` and `member`.
Rows = QuerySet[ExpenseSplit] | QuerySet[ExpensePayer]


@dataclasses.dataclass(frozen=True)
class Lens:
    """Whose figure and which one. `member` names a person inside one group, `profile` the same
    person across Home's groups; a caller sets at most one of them."""

    member: int | None = None
    profile: int | None = None
    measure: Measure = "spent"
    kind: Kind = "all"

    def __post_init__(self) -> None:
        if self.member is not None and self.profile is not None:
            raise ValueError("a lens names a member or a profile, not both")
        if self.measure not in MEASURES:
            raise LedgerError("invalid_parameter", f"measure={self.measure!r}")
        if self.kind not in KINDS:
            raise LedgerError("invalid_parameter", f"kind={self.kind!r}")


EVERYONE = Lens()


def rows_of(measure: Measure) -> Rows:
    """Every share (spent) or payer row (paid) with its amount as `cents`."""
    if measure == "paid":
        return ExpensePayer.objects.annotate(cents=F("paid_cents"))
    return ExpenseSplit.objects.annotate(cents=F("owed_cents"))


def sharers(expense: str) -> Subquery:
    """How many members have a share > 0 in the expense: 1 = Personal, more = Shared (063).

    Counted from the shares, not read from `split_type`: `full_for_other` is Personal for the
    one who owes it. Guests' shares count too.
    """
    shares = ExpenseSplit.objects.filter(expense=OuterRef(expense), owed_cents__gt=0)
    return Subquery(shares.order_by().values("expense").annotate(n=Count("id")).values("n"))


def of_kind(qs: QuerySet, kind: Kind, expense: str) -> QuerySet:
    if kind == "all":
        return qs
    qs = qs.annotate(n_sharers=sharers(expense))
    return qs.filter(n_sharers=1) if kind == "personal" else qs.filter(n_sharers__gt=1)


def rows_in_range(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    member: Member | None,
    profiles_only: bool = False,
    *,
    category: int | None = None,
    recurring: bool | None = None,
    lens: Lens = EVERYONE,
    on_time: bool = False,
) -> Rows:
    """`on_time` keeps only expenses entered in the month they are dated in, or before it (071:
    budget warnings leave out rows that came in after their month had ended)."""
    _check_member(group, member)
    splits = rows_of(lens.measure).filter(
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
    if on_time:
        # Truncated in the server's zone (Rome): created_at is a moment, the date is a day.
        splits = splits.annotate(
            entered_month=TruncMonth("expense__created_at", output_field=DateField()),
            dated_month=TruncMonth("expense__date", output_field=DateField()),
        ).filter(entered_month__lte=F("dated_month"))
    if profiles_only:
        # Home analytics: guests and placeholders (no profile) are nobody's spending (FACTS).
        splits = splits.filter(member__profile__isnull=False)
    if lens.member is not None:
        splits = splits.filter(member_id=lens.member)
    if lens.profile is not None:
        splits = splits.filter(member__profile_id=lens.profile)
    splits = of_kind(splits, lens.kind, "expense_id")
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
    lens: Lens = EVERYONE,
) -> dict[int, int]:
    _check_member(group, member)
    # The conditions sit inside the subquery so members with no spending stay in the result as 0.
    owed = (
        rows_in_range(
            group,
            date_from,
            date_to,
            None,
            profiles_only,
            category=category,
            recurring=recurring,
            lens=lens,
        )
        .filter(member_id=OuterRef("pk"))
        .values("member_id")
        .annotate(total=Sum("cents"))
        .values("total")
    )
    members = Member.objects.filter(group=group)
    if profiles_only:
        members = members.filter(profile__isnull=False)
    if member is not None:
        members = members.filter(pk=member.id)
    if lens.member is not None:
        members = members.filter(pk=lens.member)
    if lens.profile is not None:
        members = members.filter(profile_id=lens.profile)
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
    lens: Lens = EVERYONE,
) -> dict[int, int]:
    rows = (
        rows_in_range(
            group,
            date_from,
            date_to,
            member,
            profiles_only,
            category=category,
            recurring=recurring,
            lens=lens,
        )
        .annotate(cat=_category_key(level))
        .values("cat")
        .annotate(total=Sum("cents"))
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
    lens: Lens = EVERYONE,
) -> dict[str, int]:
    # TruncMonth on a DateField applies no timezone shift: the group's day is the date given.
    rows = (
        rows_in_range(
            group,
            date_from,
            date_to,
            member,
            profiles_only,
            category=category,
            recurring=recurring,
            lens=lens,
        )
        .annotate(month=TruncMonth("expense__date"))
        .values("month")
        .annotate(total=Sum("cents"))
        .values_list("month", "total")
    )
    return {month.strftime("%Y-%m"): total for month, total in rows}


def spending_by_day(
    group: Group, date_from: datetime.date, date_to: datetime.date, lens: Lens = EVERYONE
) -> dict[datetime.date, int]:
    """Owed shares per expense date (every member, like every group report); days without
    spending are left out. The By-day card (051) fills the gaps."""
    rows = (
        rows_in_range(group, date_from, date_to, None, lens=lens)
        .values("expense__date")
        .annotate(total=Sum("cents"))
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
    lens: Lens = EVERYONE,
) -> dict[int, dict[int, int]]:
    rows = (
        rows_in_range(
            group,
            date_from,
            date_to,
            member,
            profiles_only,
            category=category,
            recurring=recurring,
            lens=lens,
        )
        .annotate(cat=_category_key(level))
        .values("member_id", "cat")
        .annotate(total=Sum("cents"))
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
    lens: Lens = EVERYONE,
) -> int:
    total = rows_in_range(
        group,
        date_from,
        date_to,
        member,
        profiles_only,
        category=category,
        recurring=recurring,
        lens=lens,
    ).aggregate(total=Sum("cents"))["total"]
    return total or 0


def _rows_of_groups(group_ids: Collection[int]) -> Rows:
    """`rows_in_range` over all dates for many groups at once (082): everybody's owed shares."""
    return rows_of("spent").filter(
        expense__group_id__in=group_ids, expense__deleted_at__isnull=True
    )


def spending_by_group_and_day(group_ids: Collection[int]) -> dict[int, dict[datetime.date, int]]:
    """`spending_by_day` of many groups in one query, each in its own currency."""
    rows = (
        _rows_of_groups(group_ids)
        .values("expense__group_id", "expense__date")
        .annotate(total=Sum("cents"))
        .values_list("expense__group_id", "expense__date", "total")
    )
    result: dict[int, dict[datetime.date, int]] = {}
    for group_id, date, total in rows:
        result.setdefault(group_id, {})[date] = total
    return result


def sharers_by_group(group_ids: Collection[int]) -> dict[int, dict[int, int]]:
    """group → member → in how many expenses they have a share > 0. Nobody else is listed."""
    rows = (
        _rows_of_groups(group_ids)
        .filter(cents__gt=0)
        .values("expense__group_id", "member_id")
        .annotate(n=Count("expense_id", distinct=True))
        .values_list("expense__group_id", "member_id", "n")
    )
    result: dict[int, dict[int, int]] = {}
    for group_id, member_id, n in rows:
        result.setdefault(group_id, {})[member_id] = n
    return result


def first_spending_date(
    group: Group, lens: Lens = EVERYONE, *, profiles_only: bool = False
) -> datetime.date | None:
    """The first date with a counted amount > 0 through the lens (065: is a year complete?)."""
    rows = rows_in_range(
        group, datetime.date.min, datetime.date.max, None, profiles_only, lens=lens
    ).filter(cents__gt=0)
    return rows.aggregate(first=Min("expense__date"))["first"]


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
    lens: Lens = EVERYONE,
    household_visits: bool = False,
) -> list[TopExpense]:
    """Single expenses ranked by the counted members' owed share (one query).

    `profile_ids` keeps only those profiles' members (a linked trip read for Home).
    """
    splits = rows_in_range(
        group, date_from, date_to, None, profiles_only, category=category, lens=lens
    )
    if profile_ids is not None:
        splits = splits.filter(member__profile_id__in=profile_ids)
    if sources is not None:
        splits = splits.filter(expense__source__in=list(sources))
    if household_visits:
        # Only expenses a profile has a share in, whatever the lens measures: a payment made
        # only for guests is no shop visit (`insights.merchant_expense_ids` agrees).
        ours = ExpenseSplit.objects.filter(
            expense__group=group, member__profile__isnull=False, owed_cents__gt=0
        )
        splits = splits.filter(expense_id__in=ours.values("expense_id"))
    rows = (
        splits.values(
            "expense_id", "expense__description", "expense__date", "expense__category__name"
        )
        .annotate(total=Sum("cents"))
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
