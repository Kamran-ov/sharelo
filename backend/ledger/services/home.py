"""Home analytics: the main group's spending plus every linked sub-group, in Home's currency.

Home belongs to its `viewer` (063, ADR 021): a sub-group counts only when the viewer is a member
of it and has it actively linked, so a group only the partner is in never changes the viewer's
figures and is never named. Every public function requires `viewer=`.

Who contributes: a profile that has a Member in the main group, whose `main_group` it is (051),
AND an active `GroupLink` from a sub-group the viewer counts into it. Only that profile's own
Member in the sub-group counts, so trip guests, inactive links, and members whose link points at
another main group never appear here.
Settlements are never queried: a Move-to-Home pair is not spending.

Rounding rule (cell level): each sub-group is read as cells of (expense date, member, category,
personal or shared), and every cell is converted once at its own date's rate, half-even. All
figures here (by member, category at either level and in either trip mode, month, trip line,
breakdown) are Python sums of those same converted cells, so they agree to the cent. Converting
a whole day at once would give a different cent on some days; that is deliberately not done.

Query cost depends on the number N of linked sub-groups only: three constant queries (the
main-group `analytics` call, Home members with a profile, active links) plus per sub-group one
cell aggregate and at most one rate query. A missing rate raises `LedgerError(no_rate)`.
"""

import dataclasses
import datetime
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Literal

from django.db.models import BooleanField, Case, Sum, Value, When

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import Group, GroupLink, Member
from ledger.services import analytics, rates
from ledger.services.analytics import EVERYONE, Lens, Rows

Trips = Literal["lines", "spread"]
CategoryKey = int | tuple[str, int]


@dataclass(frozen=True)
class LinkedTrip:
    group_id: int
    name: str
    currency: str


@dataclass(frozen=True)
class Cell:
    group_id: int
    date: datetime.date
    member_id: int
    profile_id: int | None
    category_id: int
    parent_id: int | None
    cents: int  # already in the main group's currency
    personal: bool  # exactly one member has a share in its expenses (063)

    def category(self, level: int) -> int:
        return (self.parent_id or self.category_id) if level == 1 else self.category_id


def _check_trips(trips: str) -> None:
    if trips not in ("lines", "spread"):
        raise LedgerError("invalid_trips", f"trips={trips!r}")


def _check_level(level: int) -> None:
    if level not in (1, 2):
        raise LedgerError("invalid_level", f"level={level}")


def _links(main_group: Group, viewer: Profile) -> list[tuple[int, str, str, int]]:
    """(sub_group_id, name, currency, profile_id) of every contributing active link, in the
    groups the viewer is a member of and has linked here (the privacy rule of 063)."""
    mine = GroupLink.objects.filter(
        profile=viewer,
        main_group=main_group,
        active=True,
        sub_group__members__profile=viewer,
    )
    home_profiles = Member.objects.filter(group=main_group, profile__isnull=False).values(
        "profile_id"
    )
    return list(
        # profile__main_group: a link left pointing at a group that is no longer the person's
        # Home (051) must never feed it.
        GroupLink.objects.filter(
            main_group=main_group,
            active=True,
            profile_id__in=home_profiles,
            profile__main_group=main_group,
            sub_group_id__in=mine.values("sub_group_id"),
        )
        .order_by("sub_group_id", "profile_id")
        .values_list("sub_group_id", "sub_group__name", "sub_group__currency", "profile_id")
    )


def linked_trips(main_group: Group, *, viewer: Profile) -> list[LinkedTrip]:
    seen: dict[int, LinkedTrip] = {}
    for group_id, name, currency, _ in _links(main_group, viewer):
        seen.setdefault(group_id, LinkedTrip(group_id, name, currency))
    return list(seen.values())


_CELL = (
    "expense__date",
    "member_id",
    "member__profile_id",
    "expense__category_id",
    "expense__category__parent_id",
)


def cell_rows(rows: Rows, *extra: str) -> list[tuple]:
    """(date, member, profile, category, parent, cents, personal, *extra) per Insights cell: the
    one grouping every Home conversion uses. Personal and Shared are separate cells, so the two
    always add up to Spent and a list filtered by one equals its figure (063). `extra` fields
    must be fixed by the member (e.g. its group), so they never split a cell. Used by the trip
    cells and the Home search (032)."""
    keys = (*_CELL, "personal", *extra)
    return list(
        rows.annotate(n_sharers=analytics.sharers("expense_id"))
        .annotate(
            personal=Case(
                When(n_sharers=1, then=Value(True)),
                default=Value(False),
                output_field=BooleanField(),
            )
        )
        .values(*keys)
        .annotate(total=Sum("cents"))
        .values_list(*_CELL, "total", "personal", *extra)
    )


def own_cells(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    *,
    profiles_only: bool,
    category: int | None = None,
    lens: Lens = EVERYONE,
    on_time: bool = False,
) -> list[Cell]:
    """One group's own cells in its own currency: no conversion, so no rounding."""
    rows = analytics.rows_in_range(
        group,
        date_from,
        date_to,
        None,
        profiles_only,
        category=category,
        lens=lens,
        on_time=on_time,
    )
    return [Cell(group.id, *row) for row in cell_rows(rows)]


# Trip cells already read inside a `one_read_per_trip` block; None outside one.
_reads: ContextVar[dict | None] = ContextVar("home_trip_reads", default=None)


@contextmanager
def one_read_per_trip() -> Iterator[None]:
    """Inside the block a trip read is reused by every later one it contains (065: a report of
    many figures would otherwise read and convert each trip once per figure).

    Reuse changes no cent: a cell is converted once at its own date's rate, whatever the range
    asked for, so a narrower range is a subset of the cells already read, and one person's cells
    are the subset with their profile. Nothing outlives the block."""
    token = _reads.set({})
    try:
        yield
    finally:
        _reads.reset(token)


def trip_cells(
    main_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    only_group_id: int | None = None,
    *,
    viewer: Profile,
    category: int | None = None,
    recurring: bool | None = None,
    lens: Lens = EVERYONE,
    on_time: bool = False,
) -> tuple[list[Cell], list[LinkedTrip]]:
    def read() -> tuple[list[Cell], list[LinkedTrip]]:
        return _read_trip_cells(
            main_group,
            date_from,
            date_to,
            only_group_id,
            viewer=viewer,
            category=category,
            recurring=recurring,
            lens=lens,
            on_time=on_time,
        )

    reads = _reads.get()
    if reads is None:
        return read()
    same = (main_group.id, viewer.id, only_group_id, category, recurring, on_time)
    everyone = dataclasses.replace(lens, profile=None)
    for kept_lens in (lens, everyone):
        for f, t, cells, trips in reads.get((*same, kept_lens), []):
            if f <= date_from and date_to <= t:
                inside = [
                    c
                    for c in cells
                    if date_from <= c.date <= date_to
                    and (lens.profile is None or c.profile_id == lens.profile)
                ]
                return inside, trips
    cells, trips = read()
    reads.setdefault((*same, lens), []).append((date_from, date_to, cells, trips))
    return cells, trips


def _read_trip_cells(
    main_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    only_group_id: int | None = None,
    *,
    viewer: Profile,
    category: int | None = None,
    recurring: bool | None = None,
    lens: Lens = EVERYONE,
    on_time: bool = False,
) -> tuple[list[Cell], list[LinkedTrip]]:
    by_group: dict[int, list[int]] = {}
    trips: dict[int, LinkedTrip] = {}
    for group_id, name, currency, profile_id in _links(main_group, viewer):
        if only_group_id is not None and group_id != only_group_id:
            continue
        by_group.setdefault(group_id, []).append(profile_id)
        trips.setdefault(group_id, LinkedTrip(group_id, name, currency))

    cells: list[Cell] = []
    for group_id, profile_ids in by_group.items():
        trip = trips[group_id]
        rows = cell_rows(
            analytics.rows_in_range(
                Group(pk=group_id),
                date_from,
                date_to,
                None,
                category=category,
                recurring=recurring,
                lens=lens,
                on_time=on_time,
            ).filter(member__profile_id__in=profile_ids)
        )
        if not rows:
            continue
        days = [r[0] for r in rows]
        to_main = rates.range_converter(trip.currency, main_group.currency, min(days), max(days))
        for day, member_id, profile_id, category_id, parent_id, total, personal in rows:
            cells.append(
                Cell(
                    group_id,
                    day,
                    member_id,
                    profile_id,
                    category_id,
                    parent_id,
                    to_main(day, total),
                    personal,
                )
            )
    return cells, list(trips.values())


def home_cells(
    main_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    *,
    viewer: Profile,
    on_time: bool = False,
) -> list[Cell]:
    """Every cell of the viewer's Home with trips spread: summed per category they are
    `home_spending_by_category(..., "spread")`, and per person the same with that person's lens.
    For callers that need many such sums from one read (071: budgets)."""
    own = own_cells(main_group, date_from, date_to, profiles_only=True, on_time=on_time)
    trips, _ = trip_cells(main_group, date_from, date_to, viewer=viewer, on_time=on_time)
    return own + trips


def _filtered_cells(
    main_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    trips: Trips,
    *,
    viewer: Profile,
    category: int | None,
    recurring: bool | None,
    lens: Lens,
) -> list[Cell]:
    """Trip cells for a filtered read. In `lines` mode a trip is its own line, never part of a
    category, so a `category`-filtered figure leaves trips out (it then matches the category's
    bar, which in `lines` mode is the main group's part only)."""
    if category is not None and trips == "lines":
        return []
    cells, _ = trip_cells(
        main_group,
        date_from,
        date_to,
        viewer=viewer,
        category=category,
        recurring=recurring,
        lens=lens,
    )
    return cells


def home_spending_by_member(
    main_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    trips: Trips = "lines",
    *,
    viewer: Profile,
    category: int | None = None,
    recurring: bool | None = None,
    lens: Lens = EVERYONE,
) -> dict[int, int]:
    _check_trips(trips)
    filters = {"category": category, "recurring": recurring, "lens": lens}
    result = analytics.spending_by_member(
        main_group, date_from, date_to, profiles_only=True, **filters
    )
    cells = _filtered_cells(main_group, date_from, date_to, trips, viewer=viewer, **filters)
    if not cells:
        return result
    home_member = dict(
        Member.objects.filter(group=main_group, profile__isnull=False).values_list(
            "profile_id", "id"
        )
    )
    for cell in cells:
        result[home_member[cell.profile_id]] += cell.cents
    return result


def home_spending_by_category(
    main_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    trips: Trips = "lines",
    level: int = 1,
    *,
    viewer: Profile,
    category: int | None = None,
    recurring: bool | None = None,
    lens: Lens = EVERYONE,
) -> dict[CategoryKey, int]:
    _check_trips(trips)
    _check_level(level)
    filters = {"category": category, "recurring": recurring, "lens": lens}
    result: dict[CategoryKey, int] = dict(
        analytics.spending_by_category(
            main_group, date_from, date_to, level=level, profiles_only=True, **filters
        )
    )
    cells = _filtered_cells(main_group, date_from, date_to, trips, viewer=viewer, **filters)
    for cell in cells:
        key: CategoryKey = ("trip", cell.group_id) if trips == "lines" else cell.category(level)
        result[key] = result.get(key, 0) + cell.cents
    return result


def home_spending_by_month(
    main_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    trips: Trips = "lines",
    *,
    viewer: Profile,
    category: int | None = None,
    recurring: bool | None = None,
    lens: Lens = EVERYONE,
) -> dict[str, int]:
    _check_trips(trips)
    filters = {"category": category, "recurring": recurring, "lens": lens}
    result = dict(
        analytics.spending_by_month(main_group, date_from, date_to, profiles_only=True, **filters)
    )
    cells = _filtered_cells(main_group, date_from, date_to, trips, viewer=viewer, **filters)
    for cell in cells:
        month = cell.date.strftime("%Y-%m")
        result[month] = result.get(month, 0) + cell.cents
    return result


def home_trip_breakdown(
    main_group: Group,
    trip_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    level: int = 1,
    *,
    viewer: Profile,
    lens: Lens = EVERYONE,
) -> dict[int, dict[int, int]]:
    _check_level(level)
    cells, trips = trip_cells(
        main_group, date_from, date_to, only_group_id=trip_group.id, viewer=viewer, lens=lens
    )
    if not trips:
        raise LedgerError("trip_not_linked", f"group {trip_group.id} is not linked")
    result: dict[int, dict[int, int]] = {}
    for cell in cells:
        by_category = result.setdefault(cell.member_id, {})
        key = cell.category(level)
        by_category[key] = by_category.get(key, 0) + cell.cents
    return result


def home_total(
    main_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    trips: Trips = "lines",
    *,
    viewer: Profile,
    category: int | None = None,
    recurring: bool | None = None,
    lens: Lens = EVERYONE,
) -> int:
    """Sum of the same converted cells as every other Home figure (so it equals their sums).

    With `recurring` the read keeps only that part of each cell's expenses, and that part is
    converted on its own: where a foreign trip has a rule-created and a manual expense on the
    same (date, member, category), `home_total(recurring=True)` rounds the rule part alone.
    Callers derive the other part as total minus this one, so the pair always sums to the total.
    """
    _check_trips(trips)
    filters = {"category": category, "recurring": recurring, "lens": lens}
    total = analytics.spending_total(main_group, date_from, date_to, profiles_only=True, **filters)
    cells = _filtered_cells(main_group, date_from, date_to, trips, viewer=viewer, **filters)
    return total + sum(cell.cents for cell in cells)


@dataclass(frozen=True)
class TripTotal:
    group_id: int
    name: str
    cents: int
    first: datetime.date
    last: datetime.date


def home_trip_totals(
    main_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    *,
    viewer: Profile,
    lens: Lens = EVERYONE,
) -> list[TripTotal]:
    """Per linked trip with Home spending in the range: its cells' sum and first/last cell date.

    With a lens only `cents` follow it: the dates stay the trip's, so "per day" does not depend
    on which days one person happened to pay (063)."""
    cells, trips = trip_cells(main_group, date_from, date_to, viewer=viewer)
    counted = cells
    if lens != EVERYONE:
        counted, _ = trip_cells(main_group, date_from, date_to, viewer=viewer, lens=lens)
    out = []
    for trip in trips:
        days = [c.date for c in cells if c.group_id == trip.group_id]
        cents = [c.cents for c in counted if c.group_id == trip.group_id]
        if not days or not cents or (lens != EVERYONE and not sum(cents)):
            continue
        out.append(TripTotal(trip.group_id, trip.name, sum(cents), min(days), max(days)))
    return sorted(out, key=lambda t: (t.first, t.group_id))


def home_first_date(main_group: Group, *, viewer: Profile) -> datetime.date | None:
    """Earliest live expense date in Home or any contributing linked trip (one query + links)."""
    group_ids = [main_group.id, *(t.group_id for t in linked_trips(main_group, viewer=viewer))]
    return analytics.first_expense_date(group_ids)


def home_top_expenses(
    main_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    trips: Trips = "lines",
    *,
    category: int | None = None,
    only_group_id: int | None = None,
    limit: int = 3,
    viewer: Profile,
    lens: Lens = EVERYONE,
) -> list[analytics.TopExpense]:
    """Biggest single expenses by the Home profiles' owed share, in Home's currency.

    Each trip expense is converted once at its own date, half-even. These are per-expense
    conversions, not cells, so they need not sum to a category figure (they are not a total).
    `only_group_id` reads that one linked trip and nothing of the main group (trip drill-down);
    otherwise trip expenses appear only with `trips="spread"` (in `lines` a trip is one line).
    """
    _check_trips(trips)
    found: list[analytics.TopExpense] = []
    if only_group_id is None:
        found += analytics.top_expenses(
            main_group,
            date_from,
            date_to,
            profiles_only=True,
            category=category,
            limit=limit,
            lens=lens,
        )
    if only_group_id is not None or trips == "spread":
        by_group: dict[int, list[int]] = {}
        currency: dict[int, str] = {}
        for group_id, _, cur, profile_id in _links(main_group, viewer):
            if only_group_id is not None and group_id != only_group_id:
                continue
            by_group.setdefault(group_id, []).append(profile_id)
            currency[group_id] = cur
        if only_group_id is not None and not by_group:
            raise LedgerError("trip_not_linked", f"group {only_group_id} is not linked")
        for group_id, profile_ids in by_group.items():
            rows = analytics.top_expenses(
                Group(pk=group_id),
                date_from,
                date_to,
                category=category,
                profile_ids=profile_ids,
                limit=None,
                lens=lens,
            )
            if not rows:
                continue
            days = [r.date for r in rows]
            to_main = rates.range_converter(
                currency[group_id], main_group.currency, min(days), max(days)
            )
            found += [r.with_cents(to_main(r.date, r.cents)) for r in rows]
    return analytics.rank_top(found, limit)
