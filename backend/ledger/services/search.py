"""Expense search and filters with a total of the results (032).

One filter function for the group list and the Home-wide list, so both mean the same thing by
every parameter. Dates are `Expense.date` (the group's day), never a datetime. Amounts are
integer cents. "Our share" is the household's owed share (the viewer's Home profiles), the
figure Insights shows; a guest, or a profile without Home, counts only its own member.
"""

import datetime
from collections.abc import Callable
from dataclasses import dataclass, replace

from django.db.models import (
    Case,
    Count,
    F,
    IntegerField,
    Max,
    Min,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.expressions import BaseExpression
from django.db.models.functions import Coalesce, TruncMonth

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import (
    Expense,
    ExpensePayer,
    ExpenseSplit,
    Group,
    Member,
    Receipt,
    Source,
    SplitType,
)
from ledger.search import Fold, SearchText
from ledger.services import analytics, home, insights, rates
from ledger.services.analytics import Kind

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
    split_types: tuple[str, ...] = ()  # 057: any of these split types
    # 063: the filters behind an Insights number. `share_of` is a person, as `payer` is.
    share_of: int | None = None
    kind: Kind = "all"
    group: int | None = None  # Home list only: one of the viewer's counted groups
    has_receipt: bool = False  # 070; the page's own address says `receipt=1`
    our_paid: bool = False  # Home list only: paid (at least in part) by the household

    def __post_init__(self) -> None:
        for t in self.split_types:
            if t not in SplitType.values:
                raise LedgerError(
                    "invalid_parameter",
                    f"split_type={t!r}: one of {', '.join(SplitType.values)}",
                )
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


def split_types_param(raw: str | None) -> tuple[str, ...]:
    """`split_type=equal,personal` (057); blank parts are ignored, so an empty value is no
    filter. Unknown values are refused by `ExpenseFilters`."""
    if raw is None:
        return ()
    return tuple(dict.fromkeys(p.strip() for p in raw.split(",") if p.strip()))


@dataclass(frozen=True)
class Summary:
    count: int
    total_cents: int
    our_share_cents: int
    # 057: lowest and highest amount over the rows matching every filter EXCEPT the amount
    # range, in the list's currency (what the Amount column shows); None when no row matches.
    amount_min_cents: int | None = None
    amount_max_cents: int | None = None
    # 063: what the person in `share_of` owes / the person in `payer` paid / the household paid
    # over the filtered set; None when that filter is not set.
    share_of_cents: int | None = None
    payer_cents: int | None = None
    our_paid_cents: int | None = None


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
    if amounts:
        qs = amount_filter(qs, f)
    if f.source is not None:
        qs = qs.filter(source__in=SOURCES[f.source])
    if f.split_types:
        qs = qs.filter(split_type__in=f.split_types)
    if f.has_receipt:
        qs = qs.filter(id__in=Receipt.objects.filter(expense__isnull=False).values("expense_id"))
    return analytics.of_kind(qs, f.kind, "pk")


def amount_filter(qs: QuerySet[Expense], f: ExpenseFilters) -> QuerySet[Expense]:
    """The amount range on `amount_cents`: the group-currency amount, never the original."""
    within = amount_q(f)
    return qs if within is None else qs.filter(within)


def payer_filter(qs: QuerySet[Expense], member_ids: QuerySet | list[int]) -> QuerySet[Expense]:
    paid = ExpensePayer.objects.filter(member_id__in=member_ids, paid_cents__gt=0)
    return qs.filter(id__in=paid.values("expense_id"))


def share_filter(qs: QuerySet[Expense], members: QuerySet[Member]) -> QuerySet[Expense]:
    """Expenses in which one of these members has a share > 0 (063)."""
    owed = ExpenseSplit.objects.filter(member_id__in=members.values("id"), owed_cents__gt=0)
    return qs.filter(id__in=owed.values("expense_id"))


def check_member(group: Group, name: str, member_id: int) -> None:
    if not Member.objects.filter(group=group, pk=member_id).exists():
        raise LedgerError("invalid_member", f"{name}={member_id}: not a member of this group")


def member_cents(qs: QuerySet[Expense], measure: analytics.Measure, member_id: int) -> int:
    """What one member owes or paid over the filtered set of a group's list."""
    rows = analytics.rows_of(measure).filter(
        member_id=member_id, expense_id__in=qs.order_by().values("id")
    )
    return rows.aggregate(total=Sum("cents"))["total"] or 0


def household(main_group_id: int | None, me: Member | None) -> Q:
    """Members counted in "our share": the members whose profile has a member in the viewer's
    main group (the household), plus the viewer's own member (a guest has only that)."""
    us = Q(pk__in=[]) if me is None else Q(pk=me.pk)
    if main_group_id is not None:
        home_profiles = Member.objects.filter(group_id=main_group_id, profile__isnull=False)
        us |= Q(profile_id__in=home_profiles.values("profile_id"))
    return us


def amount_q(f: ExpenseFilters) -> Q | None:
    """The amount range as a condition on `amount_cents` (None = no range)."""
    q = Q()
    if f.min_cents is not None:
        q &= Q(amount_cents__gte=f.min_cents)
    if f.max_cents is not None:
        q &= Q(amount_cents__lte=f.max_cents)
    return q or None


def _counted(qs: QuerySet[Expense], within: Q | None) -> dict:
    """One aggregate over the set before the amount range: count and total of the rows inside
    the range, and the bounds (Min/Max) of all of them (057)."""
    return qs.order_by().aggregate(
        n=Count("id", filter=within),
        total=Sum("amount_cents", filter=within),
        lo=Min("amount_cents"),
        hi=Max("amount_cents"),
    )


def summary(
    qs: QuerySet[Expense],
    us: Q,
    unbounded: QuerySet[Expense] | None = None,
    within: Q | None = None,
) -> Summary:
    """Count and total over the whole filtered set (personal rows included, as month totals)
    in one aggregate, and the household's owed share in one more. With `unbounded` (the same
    set before the amount range `within`) that one aggregate also gives the range's bounds."""
    agg = _counted(qs if unbounded is None else unbounded, within)
    owed = (
        ExpenseSplit.objects.filter(
            expense_id__in=qs.order_by().values("id"),
            member_id__in=Member.objects.filter(us).values("id"),
        ).aggregate(total=Sum("owed_cents"))["total"]
        or 0
    )
    bounds = (agg["lo"], agg["hi"]) if unbounded is not None else (None, None)
    return Summary(agg["n"], agg["total"] or 0, owed, *bounds)


# --- one group's list --------------------------------------------------------------------


@dataclass
class GroupResult:
    summary: Summary
    rows: list[Expense]
    matched: QuerySet[Expense]  # every matching expense, not only this page


def group_search(
    group: Group,
    f: ExpenseFilters,
    page: int,
    page_size: int,
    rows_of: Callable[[QuerySet[Expense]], QuerySet[Expense]],
    sort: str = "-date",
    *,
    me: Member | None,
    main_group_id: int | None,
) -> GroupResult:
    """One group's filtered list. The list and its export (072) both read it here, so a file
    can never mean something else by a filter than the screen it was made from."""
    unbounded = filter_expenses(Expense.objects.filter(group=group), f, amounts=False)
    if f.payer is not None:
        check_member(group, "payer", f.payer)
        unbounded = payer_filter(unbounded, [f.payer])
    if f.share_of is not None:
        check_member(group, "share_of", f.share_of)
        unbounded = share_filter(unbounded, Member.objects.filter(pk=f.share_of))
    qs = amount_filter(unbounded, f)
    found = summary(qs, household(main_group_id, me), unbounded, amount_q(f))
    if f.share_of is not None:
        found = replace(found, share_of_cents=member_cents(qs, "spent", f.share_of))
    if f.payer is not None:
        found = replace(found, payer_cents=member_cents(qs, "paid", f.payer))
    if page > 1 and (page - 1) * page_size >= found.count:
        raise LedgerError("not_found", "no such page")
    ordered = order_rows(rows_of(qs), sort, me.id if me else None)
    return GroupResult(found, list(ordered[(page - 1) * page_size : page * page_size]), qs)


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


SORT_COLUMNS = ("date", "amount", "description", "category", "payer", "share", "split", "source")
SORTS = tuple(s for c in SORT_COLUMNS for s in (f"-{c}", c))
# 057: on Home the Paid by and My share cells are blank for linked-trip rows.
HOME_SORTS = tuple(s for s in SORTS if s.lstrip("-") not in ("payer", "share"))


def _sort_keys(column: str, me_id: int | None) -> tuple[list[BaseExpression], dict]:
    """What each column sorts by (ascending) and the annotations those keys need. Text folds
    through `sharelo_fold` (lower + unaccent) first, then the raw text, so "Émile" sorts as
    "emile", before "Zoe"."""
    if column == "description":
        return [Fold(F("description")), F("description")], {}
    if column == "category":
        # The label "Parent › Child": a level-1 category is its own parent and comes first.
        child = Case(
            When(category__parent__isnull=True, then=Value("")),
            default=Fold(F("category__name")),
        )
        return [Fold(Coalesce(F("category__parent__name"), F("category__name"))), child], {}
    if column == "payer":
        payers = ExpensePayer.objects.filter(expense=OuterRef("pk"))
        n = payers.order_by().values("expense").annotate(n=Count("id")).values("n")
        top = payers.order_by("-paid_cents", "member_id").values("member__display_name")[:1]
        several = Case(
            When(n_payers__gt=1, then=Value(1)), default=Value(0), output_field=IntegerField()
        )
        # "Several people" after every single payer (ascending).
        keys = [several, Fold(F("payer_name")), F("payer_name")]
        return keys, {"n_payers": Subquery(n), "payer_name": Subquery(top)}
    if column == "share":
        mine = ExpenseSplit.objects.filter(expense=OuterRef("pk"), member_id=me_id)
        owed = Coalesce(Subquery(mine.values("owed_cents")[:1]), Value(0))
        return [F("my_owed")], {"my_owed": owed}
    field = {"date": "date", "amount": "amount_cents", "split": "split_type", "source": "source"}
    return [F(field[column])], {}


def order_rows(
    qs: QuerySet[Expense], sort: str = "-date", me_id: int | None = None
) -> QuerySet[Expense]:
    """The list order (053, every column 057): ties by id in the same direction, so pages never
    overlap. `me_id` is the viewer's member, for `share`."""
    if sort not in SORTS:
        raise LedgerError("invalid_parameter", f"sort={sort}: one of {', '.join(SORTS)}")
    desc = sort.startswith("-")
    keys, annotations = _sort_keys(sort.lstrip("-"), me_id)
    if annotations:
        qs = qs.annotate(**annotations)
    keys = [*keys, F("id")]
    return qs.order_by(*[k.desc() if desc else k.asc() for k in keys])


def home_search(
    main_group: Group,
    f: ExpenseFilters,
    page: int,
    page_size: int,
    rows_of: Callable[[QuerySet[Expense]], QuerySet[Expense]],
    sort: str = "-date",
    *,
    viewer: Profile,
) -> HomeResult:
    """Main group plus every contributing linked sub-group, amounts in Home's currency.

    Each foreign row is converted once at its own date (half-even); `total_cents` is the sum of
    those per-row amounts. `our_share_cents` is the main group's profile members' owed share
    plus each trip's linked profiles' share converted per (date, member, category) cell, exactly
    as Insights (`home.cell_rows`), so it equals the `trips=spread` total to the cent.
    With `share_of`, `payer` or `our_paid` the summary also carries that person's (the
    household's) owed or paid cents over the same cells (063).
    Queries: constant, plus one rates read per distinct foreign currency.
    """
    links = home._links(main_group, viewer)
    trip_profiles: dict[int, list[int]] = {}
    currency_of: dict[int, str] = {main_group.id: main_group.currency}
    names: dict[int, str] = {main_group.id: main_group.name}
    for group_id, name, currency, profile_id in links:
        trip_profiles.setdefault(group_id, []).append(profile_id)
        currency_of[group_id] = currency
        names[group_id] = name
    if f.group is not None:
        if f.group not in currency_of:
            raise LedgerError("invalid_group", f"group={f.group}: not a group counted in Home")
        currency_of = {f.group: currency_of[f.group]}
        trip_profiles = {g: p for g, p in trip_profiles.items() if g == f.group}
    group_ids = list(currency_of)
    foreign = [g for g in group_ids if currency_of[g] != main_group.currency]

    qs = filter_expenses(Expense.objects.filter(group_id__in=group_ids), f, amounts=False)
    # Whose rows count is Insights' rule: a household profile in the main group, and in a trip
    # only the profiles that linked it. The person filters use the same members, so the list
    # never shows a row its figure leaves out.
    counted = _counted_members(main_group, trip_profiles)
    if f.payer is not None:
        qs = payer_filter(qs, counted.filter(profile_id=f.payer).values("id"))
    if f.our_paid:
        qs = payer_filter(qs, counted.values("id"))
    if f.share_of is not None:
        qs = share_filter(qs, counted.filter(profile_id=f.share_of))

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
    # 057: one aggregate on the local rows before the range: their count/total inside it and the
    # bounds; the foreign rows' bounds come from `converted` (the Home amount).
    agg = _counted(qs.exclude(group_id__in=foreign), amount_q(f))
    lows = [c for c in (agg["lo"], *converted.values()) if c is not None]
    highs = [c for c in (agg["hi"], *converted.values()) if c is not None]
    bounds = (min(lows) if lows else None, max(highs) if highs else None)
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
    count = agg["n"] + len(converted)
    total = (agg["total"] or 0) + sum(converted.values())

    def cents_of(measure: analytics.Measure, profile: int | None = None) -> int:
        members = counted if profile is None else counted.filter(profile_id=profile)
        rows = analytics.rows_of(measure).filter(
            member_id__in=members.values("id"), expense_id__in=qs.order_by().values("id")
        )
        return _cells_total(rows, main_group.currency, currency_of, converters)

    our_share = cents_of("spent")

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
        summary=Summary(
            count,
            total,
            our_share,
            *bounds,
            share_of_cents=None if f.share_of is None else cents_of("spent", f.share_of),
            payer_cents=None if f.payer is None else cents_of("paid", f.payer),
            our_paid_cents=cents_of("paid") if f.our_paid else None,
        ),
        rows=rows,
        home_cents=home_cents,
        group_names=names,
        month_totals=month_totals,
        count=count,
        page=page,
    )


def _counted_members(main_group: Group, trip_profiles: dict[int, list[int]]) -> QuerySet[Member]:
    """Main group: members with a profile (Insights' `profiles_only`). Each trip: only the
    profiles that linked it."""
    counted = Q(group_id=main_group.id, profile__isnull=False)
    for group_id, profile_ids in trip_profiles.items():
        counted |= Q(group_id=group_id, profile_id__in=profile_ids)
    return Member.objects.filter(counted)


def _cells_total(
    rows: analytics.Rows,
    to: str,
    currency_of: dict[int, str],
    converters: dict[str, Callable[[datetime.date, int], int]],
) -> int:
    """The rows summed per Insights cell, each cell converted at its own date."""
    total = 0
    for day, _member, _profile, _cat, _parent, cents, _personal, group_id in home.cell_rows(
        rows, "expense__group_id"
    ):
        cur = currency_of[group_id]
        total += cents if cur == to else converters[cur](day, cents)
    return total
