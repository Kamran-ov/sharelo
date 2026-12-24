"""Insights figures (ticket 027): comparison, fixed vs flexible, projection, years, trips.

Every amount is integer cents read from `analytics` (one group) or `home` (main group plus
linked trips), so an Insights figure is built from the same numbers as the 022 reports. The
only arithmetic here is subtraction and one integer half-even division (`div_half_even`).
"""

import calendar
import datetime
from collections.abc import Hashable, Mapping
from dataclasses import dataclass
from typing import Literal

from django.db.models import Max, Min, QuerySet

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import Expense, ExpenseSplit, Group, GroupKind, MerchantMemory, Source
from ledger.services import analytics, home, merchants
from ledger.services.analytics import EVERYONE, Lens

PeriodKind = Literal["month", "year", "range"]
COMPARE = ("prev", "last_year")


@dataclass(frozen=True)
class Scope:
    """One group's own spending (`home=False`) or the viewer's Home (`home=True`), through a
    lens (063). Home without a viewer is refused: it would show groups the viewer is not in."""

    group: Group
    home: bool
    trips: home.Trips = "lines"
    viewer: Profile | None = None
    lens: Lens = EVERYONE

    def __post_init__(self) -> None:
        if self.home and self.viewer is None:
            raise ValueError("a Home scope needs its viewer")

    @property
    def home_viewer(self) -> Profile:
        assert self.viewer is not None  # __post_init__
        return self.viewer


def div_half_even(numerator: int, denominator: int) -> int:
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    q, r = divmod(numerator, denominator)
    if 2 * r > denominator or (2 * r == denominator and q % 2 == 1):
        q += 1
    return q


def _month_end(year: int, month: int) -> datetime.date:
    return datetime.date(year, month, calendar.monthrange(year, month)[1])


def period_kind(date_from: datetime.date, date_to: datetime.date) -> PeriodKind:
    if date_from.day == 1 and date_to == _month_end(date_from.year, date_from.month):
        return "month"
    if (date_from.month, date_from.day) == (1, 1) and date_to == datetime.date(
        date_from.year, 12, 31
    ):
        return "year"
    return "range"


def compare_range(
    date_from: datetime.date, date_to: datetime.date, mode: str
) -> tuple[datetime.date, datetime.date]:
    """`prev`: the previous calendar month/year; `last_year`: the same month/year a year earlier."""
    if mode not in COMPARE:
        raise LedgerError("invalid_compare", f"compare={mode!r}; one of {', '.join(COMPARE)}")
    kind = period_kind(date_from, date_to)
    if kind == "range":
        raise LedgerError("invalid_compare", "compare needs a whole calendar month or year")
    if date_from.year == datetime.MINYEAR and (kind == "year" or mode == "last_year"):
        raise LedgerError("invalid_compare", "no earlier period")
    if kind == "year" or mode == "last_year":
        year = date_from.year - 1
        if kind == "year":
            return datetime.date(year, 1, 1), datetime.date(year, 12, 31)
        return datetime.date(year, date_from.month, 1), _month_end(year, date_from.month)
    if date_from == datetime.date.min:
        raise LedgerError("invalid_compare", "no earlier period")
    prev_last = date_from - datetime.timedelta(days=1)
    return prev_last.replace(day=1), prev_last


def is_current(date_from: datetime.date, date_to: datetime.date, today: datetime.date) -> bool:
    return period_kind(date_from, date_to) != "range" and date_from <= today <= date_to


def projection(
    total: int, date_from: datetime.date, date_to: datetime.date, today: datetime.date
) -> int | None:
    """`total / days_elapsed * days_in_period`, half-even; only for the current month or year."""
    if not is_current(date_from, date_to, today):
        return None
    elapsed = (today - date_from).days + 1
    days = (date_to - date_from).days + 1
    return div_half_even(total * days, elapsed)


def per_month(
    total: int, date_from: datetime.date, date_to: datetime.date, today: datetime.date
) -> int | None:
    """Year periods only: total over the months elapsed (12 for a past year), half-even."""
    if period_kind(date_from, date_to) != "year" or date_from > today:
        return None
    months = today.month if is_current(date_from, date_to, today) else 12
    return div_half_even(total, months)


def total(
    scope: Scope,
    date_from: datetime.date,
    date_to: datetime.date,
    *,
    category: int | None = None,
    recurring: bool | None = None,
) -> int:
    if scope.home:
        return home.home_total(
            scope.group,
            date_from,
            date_to,
            scope.trips,
            viewer=scope.home_viewer,
            category=category,
            recurring=recurring,
            lens=scope.lens,
        )
    return analytics.spending_total(
        scope.group, date_from, date_to, category=category, recurring=recurring, lens=scope.lens
    )


def fixed_flexible(
    scope: Scope,
    date_from: datetime.date,
    date_to: datetime.date,
    *,
    category: int | None = None,
) -> tuple[int, int]:
    """(fixed, flexible): fixed = spending from rule-created expenses; flexible = the rest.

    Flexible is the total minus fixed, so the pair sums to the total by construction. In Home a
    foreign trip cell that mixes rule-created and manual expenses is converted twice (whole cell
    for the total, rule part alone for fixed); see `home.home_total`.
    """
    whole = total(scope, date_from, date_to, category=category)
    fixed = total(scope, date_from, date_to, category=category, recurring=True)
    return fixed, whole - fixed


@dataclass(frozen=True)
class TripLine:
    group_id: int
    name: str
    cents: int
    first: datetime.date
    last: datetime.date
    days: int
    per_day_cents: int


def trips(
    main_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    *,
    viewer: Profile,
    lens: Lens = EVERYONE,
) -> list[TripLine]:
    """Per linked trip with Home spending in the range; days counted inclusively."""
    out = []
    for t in home.home_trip_totals(main_group, date_from, date_to, viewer=viewer, lens=lens):
        days = (t.last - t.first).days + 1
        out.append(
            TripLine(
                t.group_id, t.name, t.cents, t.first, t.last, days, div_half_even(t.cents, days)
            )
        )
    return out


def trip_kind_ids(group_ids: list[int]) -> set[int]:
    """Which of these groups are trips by `kind` (056), not other linked groups."""
    trips_only = Group.objects.filter(pk__in=group_ids, kind=GroupKind.TRIP)
    return set(trips_only.values_list("id", flat=True))


# The By-day card (051) shows a group whose expenses span at most this many days, counted
# inclusively; a longer span is not a trip and gets no rows. The one place the rule lives.
DAY_CARD_MAX_DAYS = 60


@dataclass(frozen=True)
class DaySpan:
    first: datetime.date | None
    last: datetime.date | None
    days: int
    rows: list[tuple[datetime.date, int]]
    per_day_cents: int | None
    # The span's real total in every case: a span over the limit has no rows but did spend.
    total_cents: int = 0


def expense_span(group: Group) -> tuple[datetime.date, datetime.date] | None:
    """First and last live expense date of the group; None when it has none. One query."""
    found = Expense.objects.filter(group=group).aggregate(first=Min("date"), last=Max("date"))
    if found["first"] is None:
        return None
    return found["first"], found["last"]


def last_expense_date(
    scope: Scope, date_from: datetime.date, date_to: datetime.date
) -> datetime.date | None:
    """Last live expense date in the range over every group the scope counts."""
    ids = [scope.group.id]
    if scope.home:
        ids += [t.group_id for t in home.linked_trips(scope.group, viewer=scope.home_viewer)]
    found = Expense.objects.filter(group_id__in=ids, date__gte=date_from, date__lte=date_to)
    return found.aggregate(last=Max("date"))["last"]


def days(group: Group, lens: Lens = EVERYONE) -> DaySpan:
    """The group's whole span, one row per day first..last with zero days included (so the
    tallest days and the average are honest), when it spans at most `DAY_CARD_MAX_DAYS`.
    The span is always the group's; a lens changes the amounts only (063)."""
    span = expense_span(group)
    if span is None:
        return DaySpan(None, None, 0, [], None)
    first, last = span
    count = (last - first).days + 1
    if count > DAY_CARD_MAX_DAYS:
        total = analytics.spending_total(group, first, last, lens=lens)
        return DaySpan(first, last, count, [], None, total)
    spent = analytics.spending_by_day(group, first, last, lens)
    rows = [
        (day, spent.get(day, 0))
        for day in (first + datetime.timedelta(days=i) for i in range(count))
    ]
    total = sum(c for _, c in rows)
    return DaySpan(first, last, count, rows, div_half_even(total, count), total)


def years(
    scope: Scope, today: datetime.date
) -> tuple[datetime.date, datetime.date, dict[str, int]]:
    """Totals per calendar year, from the year of the first live expense to today's year.

    Exempt from the 5-year range limit: the Splitwise history alone spans six calendar years.
    Years without spending are left out, as months are.
    """
    if scope.home:
        first = home.home_first_date(scope.group, viewer=scope.home_viewer)
    else:
        first = analytics.first_expense_date([scope.group.id])
    date_to = datetime.date(today.year, 12, 31)
    date_from = datetime.date(first.year if first else today.year, 1, 1)
    if first is None:
        return date_from, date_to, {}
    if scope.home:
        months = home.home_spending_by_month(
            scope.group, date_from, date_to, viewer=scope.home_viewer, lens=scope.lens
        )
    else:
        months = analytics.spending_by_month(scope.group, date_from, date_to, lens=scope.lens)
    result: dict[str, int] = {}
    for month, cents in months.items():
        result[month[:4]] = result.get(month[:4], 0) + cents
    return date_from, date_to, {y: c for y, c in sorted(result.items()) if c}


@dataclass(frozen=True)
class Change:
    cents: int
    compare_cents: int
    diff_cents: int


def differences(
    current: Mapping[Hashable, int], previous: Mapping[Hashable, int]
) -> dict[Hashable, Change]:
    """Per key over both periods; a key on one side only counts 0 on the other."""
    keys = list(current) + [k for k in previous if k not in current]
    out = {}
    for key in keys:
        now, then = current.get(key, 0), previous.get(key, 0)
        out[key] = Change(now, then, now - then)
    return out


# Shop visits: what was bought by hand or came from a bank file. Splitwise history and
# rule-created expenses are not shop visits (the latter are the subscriptions card).
SHOP_SOURCES = (Source.MANUAL, Source.REVOLUT, Source.WISE, Source.BANK)


@dataclass(frozen=True)
class MerchantLine:
    key: str
    label: str
    cents: int
    count: int


def merchant_expense_ids(expenses: QuerySet[Expense], key: str) -> QuerySet:
    """Ids of the expenses Top shops (Home) counts as visits of `key`: shop sources, a share
    > 0 for a member with a profile, same `merchant_key` (the stored, indexed column since
    032). The one place this predicate lives; returned as a subquery, not a list."""
    shared = ExpenseSplit.objects.filter(member__profile__isnull=False, owed_cents__gt=0)
    return (
        expenses.filter(
            source__in=SHOP_SOURCES, merchant_key=key, id__in=shared.values("expense_id")
        )
        .order_by()
        .values("id")
    )


def top_merchants(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    *,
    profiles_only: bool,
    limit: int | None = 5,
    lens: Lens = EVERYONE,
) -> list[MerchantLine]:
    """Shops ranked by the counted members' owed share, grouped by `merchant_key`.

    Every shop-source expense with a counted share > 0 is one visit. The label is the shop's
    live remembered description, else the newest expense's description. A blank description
    has the key "" and is left out: it names no shop and cannot be linked (`merchant=` is
    refused). Two queries: the expenses and the memories of the found keys. With `paid` a visit
    still needs a counted share > 0 (what `merchant=` on the list matches); only the cents are
    the payers' (063).
    """
    found = analytics.top_expenses(
        group,
        date_from,
        date_to,
        profiles_only,
        sources=SHOP_SOURCES,
        limit=None,
        lens=lens,
        household_visits=profiles_only and lens.measure == "paid",
    )
    cents: dict[str, int] = {}
    count: dict[str, int] = {}
    newest: dict[str, analytics.TopExpense] = {}
    for e in found:
        key = merchants.merchant_key(e.description)
        if not key:
            continue
        cents[key] = cents.get(key, 0) + e.cents
        count[key] = count.get(key, 0) + 1
        seen = newest.get(key)
        if seen is None or (e.date, e.expense_id) > (seen.date, seen.expense_id):
            newest[key] = e
    ranked = sorted(cents, key=lambda k: (-cents[k], k))[:limit]
    remembered = dict(
        MerchantMemory.objects.filter(group=group, merchant_key__in=ranked).values_list(
            "merchant_key", "description"
        )
    )
    return [
        MerchantLine(k, remembered.get(k) or newest[k].description, cents[k], count[k])
        for k in ranked
    ]
