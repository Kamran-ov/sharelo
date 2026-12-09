"""Expense search and filters with a total of the results (032).

One filter function for the group list and the Home-wide list, so both mean the same thing by
every parameter. Dates are `Expense.date` (the group's day), never a datetime. Amounts are
integer cents. "Our share" is the household's owed share (the viewer's Home profiles), the
figure Insights shows; a guest, or a profile without Home, counts only its own member.
"""

import datetime
from collections.abc import Callable
from dataclasses import dataclass

from django.db.models import Count, Q, QuerySet, Sum, Value
from django.db.models.functions import TruncMonth

from ledger.errors import LedgerError
from ledger.models import Expense, ExpensePayer, ExpenseSplit, Group, Member, Source
from ledger.search import Fold, SearchText
from ledger.services import home, insights, rates

MAX_TOKENS = 10
SOURCES: dict[str, tuple[str, ...]] = {
    "manual": (Source.MANUAL,),
    "bank": (Source.REVOLUT, Source.WISE, Source.BANK),
    "splitwise": (Source.SPLITWISE,),
    "recurring": (Source.RECURRING,),
}


@dataclass(frozen=True)
class ExpenseFilters:
    q: tuple[str, ...] = ()
    category: int | None = None
    merchant: str | None = None
    payer: int | None = None  # a member id (group list) or a profile id (Home list)
    member: int | None = None
    date_from: datetime.date | None = None
    date_to: datetime.date | None = None
    min_cents: int | None = None
    max_cents: int | None = None
    source: str | None = None

    def __post_init__(self) -> None:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise LedgerError("invalid_range", "from is after to")
        if (
            self.min_cents is not None
            and self.max_cents is not None
            and self.min_cents > self.max_cents
        ):
            raise LedgerError("invalid_range", "min_amount is above max_amount")
        if self.source is not None and self.source not in SOURCES:
            raise LedgerError("invalid_source", f"source={self.source!r}")
        if len(self.q) > MAX_TOKENS:
            raise LedgerError("invalid_request", f"at most {MAX_TOKENS} search words")


def tokens(text: str) -> tuple[str, ...]:
    """Search words; a text of only spaces is refused (it would silently match everything)."""
    words = tuple(text.split())
    if not words:
        raise LedgerError("invalid_request", "q is blank")
    return words


@dataclass(frozen=True)
class Summary:
    count: int
    total_cents: int
    our_share_cents: int


def filter_expenses(
    qs: QuerySet[Expense], f: ExpenseFilters, *, amounts: bool = True
) -> QuerySet[Expense]:
    """Every filter ANDed. `amounts=False` leaves min/max to the caller (Home converts)."""
    if f.q:
        qs = qs.annotate(search_text=SearchText())
        for word in f.q:
            qs = qs.filter(search_text__contains=Fold(Value(word)))
    if f.category is not None:
        qs = qs.filter(Q(category_id=f.category) | Q(category__parent_id=f.category))
    if f.merchant is not None:
        qs = qs.filter(pk__in=insights.merchant_expense_ids(qs, f.merchant))
    if f.member is not None:
        qs = qs.filter(
            Q(id__in=ExpensePayer.objects.filter(member_id=f.member).values("expense_id"))
            | Q(id__in=ExpenseSplit.objects.filter(member_id=f.member).values("expense_id"))
        )
    if f.date_from is not None:
        qs = qs.filter(date__gte=f.date_from)
    if f.date_to is not None:
        qs = qs.filter(date__lte=f.date_to)
    if amounts and f.min_cents is not None:
        qs = qs.filter(amount_cents__gte=f.min_cents)
    if amounts and f.max_cents is not None:
        qs = qs.filter(amount_cents__lte=f.max_cents)
    if f.source is not None:
        qs = qs.filter(source__in=SOURCES[f.source])
    return qs


def payer_filter(qs: QuerySet[Expense], member_ids: QuerySet | list[int]) -> QuerySet[Expense]:
    paid = ExpensePayer.objects.filter(member_id__in=member_ids, paid_cents__gt=0)
    return qs.filter(id__in=paid.values("expense_id"))


def check_payer(group: Group, member_id: int) -> None:
    if not Member.objects.filter(group=group, pk=member_id).exists():
        raise LedgerError("invalid_member", f"payer={member_id}: not a member of this group")


def household(main_group_id: int | None, me: Member | None) -> Q:
    """Members counted in "our share": the members whose profile has a member in the viewer's
    main group (the household), plus the viewer's own member (a guest has only that)."""
    us = Q(pk__in=[]) if me is None else Q(pk=me.pk)
    if main_group_id is not None:
        home_profiles = Member.objects.filter(group_id=main_group_id, profile__isnull=False)
        us |= Q(profile_id__in=home_profiles.values("profile_id"))
    return us


def summary(qs: QuerySet[Expense], us: Q) -> Summary:
    """Count and total over the whole filtered set (personal rows included, as month totals)
    in one aggregate, and the household's owed share in one more."""
    agg = qs.order_by().aggregate(n=Count("id"), total=Sum("amount_cents"))
    owed = (
        ExpenseSplit.objects.filter(
            expense_id__in=qs.order_by().values("id"),
            member_id__in=Member.objects.filter(us).values("id"),
        ).aggregate(total=Sum("owed_cents"))["total"]
        or 0
    )
    return Summary(agg["n"], agg["total"] or 0, owed)


# --- Home-wide search ------------------------------------------------------------------


@dataclass
class HomeResult:
    currency: str
    summary: Summary
    rows: list[Expense]
    home_cents: dict[int, int]  # expense id -> amount in Home's currency
    group_names: dict[int, str]
    month_totals: dict[str, int]
    count: int = 0
    page: int = 1


def _months_of(rows: list[Expense]) -> set[str]:
    return {r.date.strftime("%Y-%m") for r in rows}


SORTS = ("-date", "date", "-amount", "amount")
_ORDER = {
    "-date": ("-date", "-id"),
    "date": ("date", "id"),
    "-amount": ("-amount_cents", "-id"),
    "amount": ("amount_cents", "id"),
}


def order_rows(qs: QuerySet[Expense], sort: str = "-date") -> QuerySet[Expense]:
    """The list order (053): ties by id in the same direction, so pages never overlap."""
    if sort not in _ORDER:
        raise LedgerError("invalid_parameter", f"sort={sort}: one of {', '.join(SORTS)}")
    return qs.order_by(*_ORDER[sort])


def home_search(
    main_group: Group,
    f: ExpenseFilters,
    page: int,
    page_size: int,
    rows_of: Callable[[QuerySet[Expense]], QuerySet[Expense]],
    sort: str = "-date",
) -> HomeResult:
    """Main group plus every contributing linked sub-group, amounts in Home's currency.

    Each foreign row is converted once at its own date (half-even); `total_cents` is the sum of
    those per-row amounts. `our_share_cents` is the main group's profile members' owed share
    plus each trip's linked profiles' share converted per (date, member, category) cell, exactly
    as Insights (`home.cell_rows`), so it equals the `trips=spread` total to the cent.
    Queries: constant, plus one rates read per distinct foreign currency.
    """
    links = home._links(main_group)
    trip_profiles: dict[int, list[int]] = {}
    currency_of: dict[int, str] = {main_group.id: main_group.currency}
    names: dict[int, str] = {main_group.id: main_group.name}
    for group_id, name, currency, profile_id in links:
        trip_profiles.setdefault(group_id, []).append(profile_id)
        currency_of[group_id] = currency
        names[group_id] = name
    group_ids = list(currency_of)
    foreign = [g for g in group_ids if currency_of[g] != main_group.currency]

    qs = filter_expenses(Expense.objects.filter(group_id__in=group_ids), f, amounts=False)
    if f.payer is not None:
        payers = Member.objects.filter(group_id__in=group_ids, profile_id=f.payer)
        qs = payer_filter(qs, payers.values("id"))

    # Foreign rows: one read across every foreign group, converted in Python.
    found = list(
        qs.filter(group_id__in=foreign)
        .order_by()
        .values_list("id", "group_id", "date", "amount_cents")
    )
    converters: dict[str, Callable[[datetime.date, int], int]] = {}
    for cur in sorted({currency_of[g] for _, g, _, _ in found}):
        days = [d for _, g, d, _ in found if currency_of[g] == cur]
        converters[cur] = rates.range_converter(cur, main_group.currency, min(days), max(days))
    converted = {pk: converters[currency_of[g]](day, cents) for pk, g, day, cents in found}
    if f.min_cents is not None or f.max_cents is not None:
        lo = f.min_cents if f.min_cents is not None else 0
        hi = f.max_cents
        converted = {pk: c for pk, c in converted.items() if c >= lo and (hi is None or c <= hi)}
        same = Q(amount_cents__gte=lo)
        if hi is not None:
            same &= Q(amount_cents__lte=hi)
        qs = qs.filter((~Q(group_id__in=foreign) & same) | Q(pk__in=list(converted)))
    foreign_day = {pk: day for pk, _, day, _ in found}

    local = qs.exclude(group_id__in=foreign).order_by()
    agg = local.aggregate(n=Count("id"), total=Sum("amount_cents"))
    count = agg["n"] + len(converted)
    total = (agg["total"] or 0) + sum(converted.values())

    our_share = _home_our_share(main_group, qs, trip_profiles, currency_of, converters)

    if page > 1 and (page - 1) * page_size >= count:
        raise LedgerError("not_found", "no such page")
    window = slice((page - 1) * page_size, page * page_size)
    if sort in ("-amount", "amount"):
        # 053: by the Home amount. Foreign rows are already converted above; local rows add one
        # (id, cents) read. Sorted in Python over (home cents, id), so a trip in another
        # currency sorts by what it cost in the Home currency, never by its own digits.
        cents = dict(local.values_list("id", "amount_cents"))
        cents.update(converted)
        ordered = sorted(cents, key=lambda pk: (cents[pk], pk), reverse=sort == "-amount")
        page_ids = ordered[window]
        by_id = {r.id: r for r in rows_of(qs).filter(pk__in=page_ids)}
        rows = [by_id[pk] for pk in page_ids]
    else:
        rows = list(order_rows(rows_of(qs), sort)[window])
    months = _months_of(rows)
    month_totals: dict[str, int] = {}
    if months:
        local_months = (
            local.filter(date__gte=min(r.date for r in rows).replace(day=1))
            .annotate(month=TruncMonth("date"))
            .values("month")
            .annotate(total=Sum("amount_cents"))
        )
        for row in local_months:
            key = row["month"].strftime("%Y-%m")
            if key in months:
                month_totals[key] = row["total"]
        for pk, cents in converted.items():
            key = foreign_day[pk].strftime("%Y-%m")
            if key in months:
                month_totals[key] = month_totals.get(key, 0) + cents
    home_cents = {r.id: converted[r.id] if r.id in converted else r.amount_cents for r in rows}
    return HomeResult(
        currency=main_group.currency,
        summary=Summary(count, total, our_share),
        rows=rows,
        home_cents=home_cents,
        group_names=names,
        month_totals=month_totals,
        count=count,
        page=page,
    )


def _home_our_share(
    main_group: Group,
    qs: QuerySet[Expense],
    trip_profiles: dict[int, list[int]],
    currency_of: dict[int, str],
    converters: dict[str, Callable[[datetime.date, int], int]],
) -> int:
    """Main group: members with a profile (Insights' `profiles_only`). Each trip: only the
    profiles that linked it, per Insights cell, converted at the cell's date."""
    counted = Q(expense__group_id=main_group.id, member__profile__isnull=False)
    for group_id, profile_ids in trip_profiles.items():
        counted |= Q(expense__group_id=group_id, member__profile_id__in=profile_ids)
    splits = ExpenseSplit.objects.filter(counted, expense_id__in=qs.order_by().values("id"))
    total = 0
    for day, _member, _profile, _cat, _parent, cents, group_id in home.cell_rows(
        splits, "expense__group_id"
    ):
        cur = currency_of[group_id]
        total += cents if cur == main_group.currency else converters[cur](day, cents)
    return total
