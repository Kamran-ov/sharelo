"""Compare people (063): the members of a group, or the household in Home, next to each other.

Every figure is a sum of the cells of `home` (one group: its own cells, unconverted), so the
people add up to the total and Shared + Personal = Spent to the cent. Home always spreads trips
into their real categories here: a trip line cannot be compared by category.

People are listed in member order, never by rank. In Home a person is a profile, shown under the
main group's member name, so two names in two groups are one person.
"""

import datetime
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import Group, Member
from ledger.services import analytics_report, home, insights
from ledger.services.analytics import Kind, Lens
from ledger.services.home import Cell

DIFFERENCES = 5
COLOR_SLOTS = 8


@dataclass(frozen=True)
class Person:
    id: int  # member id in a group, profile id in Home
    label: str
    color_slot: int


def color_slots(group: Group, viewer: Profile | None) -> dict[int, int]:
    """member id → 1…8, computed (never stored). The viewer's household takes the first slots in
    main-group member order, everyone else the free ones in member order, so a person keeps
    their colour in every group of this viewer whatever their rank. Past eight, slots repeat."""
    main_id = viewer.main_group_id if viewer else None
    household: dict[int, int] = {}
    if main_id is not None:
        profiles = (
            Member.objects.filter(group_id=main_id, profile__isnull=False)
            .order_by("id")
            .values_list("profile_id", flat=True)
        )
        household = {p: i for i, p in enumerate(profiles, start=1)}
    members = list(
        Member.objects.filter(group=group).order_by("id").values_list("id", "profile_id")
    )
    slots = {m: household[p] for m, p in members if p in household}
    taken = set(slots.values())
    free = (n for n in range(1, len(members) + len(household) + 1) if n not in taken)
    for member_id, _ in members:
        if member_id not in slots:
            slots[member_id] = next(free)
    return {m: (n - 1) % COLOR_SLOTS + 1 for m, n in slots.items()}


def _people(group: Group, viewer: Profile | None, *, in_home: bool) -> list[Person]:
    slots = color_slots(group, viewer)
    members = Member.objects.filter(group=group).order_by("id")
    if in_home:
        members = members.filter(profile__isnull=False)
    return [Person(m.profile_id if in_home else m.id, m.display_name, slots[m.id]) for m in members]


def _pair(
    people: list[Person], me: int | None, a: int | None, b: int | None
) -> tuple[int, int] | None:
    """The two people compared: as asked, else the viewer and the first other, in member order
    when nobody was named."""
    ids = [p.id for p in people]
    for name, value in (("a", a), ("b", b)):
        if value is not None and value not in ids:
            raise LedgerError("invalid_member", f"{name}={value}: not someone counted here")
    if a is not None and a == b:
        raise LedgerError("invalid_member", "a and b are the same person")
    if len(ids) < 2:
        return None
    if a is None and b is None:
        first = me if me in ids else ids[0]
        other = next(i for i in ids if i != first)
        return (first, other) if ids.index(first) < ids.index(other) else (other, first)
    if a is None:
        a = next(i for i in ids if i != b)
    if b is None:
        b = next(i for i in ids if i != a)
    return a, b


def _sums(cells: Iterable[Cell], key: Callable[[Cell], Any]) -> dict[Any, int]:
    out: dict[Any, int] = {}
    for cell in cells:
        k = key(cell)
        out[k] = out.get(k, 0) + cell.cents
    return out


def people_report(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    *,
    viewer: Profile | None,
    me: int | None,
    in_home: bool,
    kind: Kind = "all",
    category: int | None = None,
    a: int | None = None,
    b: int | None = None,
) -> dict:
    """`me` is the viewer's own person id. `kind` narrows every amount except the Shared and
    Personal parts, which are always both given."""
    analytics_report.check_range(date_from, date_to)
    analytics_report.check_category(category)
    people = _people(group, viewer, in_home=in_home)
    pair = _pair(people, me, a, b)

    def read(f: datetime.date, t: datetime.date, lens: Lens) -> list[Cell]:
        own = home.own_cells(group, f, t, profiles_only=in_home, category=category, lens=lens)
        if not in_home:
            return own
        assert viewer is not None
        trips, _ = home.trip_cells(group, f, t, viewer=viewer, category=category, lens=lens)
        return own + trips

    def person(cell: Cell) -> int:
        who = cell.profile_id if in_home else cell.member_id
        assert who is not None
        return who

    every = read(date_from, date_to, Lens())
    spent = [c for c in every if kind == "all" or c.personal == (kind == "personal")]
    by_person = _sums(spent, person)
    by_part = _sums(every, lambda c: (person(c), c.personal))
    paid = _sums(read(date_from, date_to, Lens(measure="paid", kind=kind)), person)
    level = 1 if category is None else 2
    by_category = _sums(spent, lambda c: (c.category(level), person(c)))

    def split(amounts: dict[tuple[Any, int], int], key: Any) -> list[dict]:
        return [{"person": p.id, "cents": amounts.get((key, p.id), 0)} for p in people]

    category_ids = {c for c, _ in by_category}
    names = analytics_report._category_names(category_ids, level, short=category is not None)
    categories = []
    for category_id in category_ids:
        row = {
            "key": str(category_id),
            "label": names[category_id],
            "cents": sum(by_category.get((category_id, p.id), 0) for p in people),
            "people": split(by_category, category_id),
            "diff_cents": None,
        }
        if pair:
            # a − b: positive reads "a … more than b" (the wording rule of the page).
            row["diff_cents"] = by_category.get((category_id, pair[0]), 0) - by_category.get(
                (category_id, pair[1]), 0
            )
        if row["cents"]:
            categories.append(row)
    categories = analytics_report._by_cents(categories)
    apart = [r for r in categories if r["diff_cents"]]
    apart = sorted(apart, key=lambda r: (-abs(r["diff_cents"]), r["key"]))[:DIFFERENCES]
    differences = [
        {
            "key": r["key"],
            "label": r["label"],
            "a_cents": by_category.get((int(r["key"]), pair[0]), 0),
            "b_cents": by_category.get((int(r["key"]), pair[1]), 0),
            "diff_cents": r["diff_cents"],
        }
        for r in apart
        if pair
    ]

    span = None if in_home else insights.expense_span(group)
    if span and (span[1] - span[0]).days + 1 <= insights.DAY_CARD_MAX_DAYS:
        unit, days = "day", (span[1] - span[0]).days + 1
        amounts = _sums(read(*span, Lens(kind=kind)), lambda c: (c.date.isoformat(), person(c)))
        keys = [(span[0] + datetime.timedelta(days=i)).isoformat() for i in range(days)]
    else:
        unit = "month"
        amounts = _sums(spent, lambda c: (c.date.strftime("%Y-%m"), person(c)))
        keys = sorted({k for k, _ in amounts})

    return {
        "currency": group.currency,
        "from": date_from,
        "to": date_to,
        "total_cents": sum(by_person.values()),
        "people": [
            {
                "person": p.id,
                "label": p.label,
                "color_slot": p.color_slot,
                "spent_cents": by_person.get(p.id, 0),
                "shared_cents": by_part.get((p.id, False), 0),
                "personal_cents": by_part.get((p.id, True), 0),
                "paid_cents": paid.get(p.id, 0),
            }
            for p in people
        ],
        "over_time": {
            "unit": unit,
            "rows": [{"key": k, "people": split(amounts, k)} for k in keys],
        },
        "categories": categories,
        "pair": {"a": pair[0], "b": pair[1]} if pair else None,
        "differences": differences,
    }
