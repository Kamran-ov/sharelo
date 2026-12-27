"""Turns what a page shows into tables for `sharelo/spreadsheet.py` (072). Read only.

Rows, order and figures come from the functions behind the pages: `search.group_search`,
`search.home_search`, `people.people_report`, `year_review.year_review`. Nothing is filtered or
converted here, so a file cannot say something else than its page.
"""

import contextlib
import datetime
import re
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from django.db import connection, transaction
from django.db.models import Prefetch, QuerySet

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import Expense, ExpensePayer, ExpenseSplit, Group, Member, Settlement
from ledger.services import categories, groups, search
from ledger.services.search import ExpenseFilters, Summary
from sharelo.spreadsheet import Column, Sheet, Table, digits

# Far above any real list; keeps one request from filling the small server.
MAX_ROWS = 50_000

# The words of the table on the page (frontend/src/lib/expenseRows.ts).
SPLIT_LABELS = {
    "equal": "Equal",
    "personal": "Personal",
    "full_for_other": "Full for other",
    "percentage": "Percent",
    "exact": "Exact",
    "shares": "Shares",
}
SOURCE_LABELS = {
    "manual": "Manual",
    "bank": "Bank",
    "revolut": "Revolut",
    "wise": "Wise",
    "splitwise": "Splitwise",
    "recurring": "Recurring",
}


@contextlib.contextmanager
def one_moment() -> Iterator[None]:
    """Every read inside sees the same state: an edit in between cannot give a row whose shares
    do not add up to its amount."""
    outermost = not connection.in_atomic_block
    with transaction.atomic():
        if outermost:  # Postgres refuses it once the transaction has read something
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        yield


def file_name(name: str, day: datetime.date, extension: str, part: str = "") -> str:
    """`sharelo-rome-trip-2026-12-27.xlsx`; a name without a Latin letter or digit is left out."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60].strip("-") or "expenses"
    return "-".join(p for p in ("sharelo", slug, part, day.isoformat()) if p) + f".{extension}"


# ---- the expenses ----


@dataclass
class Person:
    """One share column: a member, or in Home one person with all their members."""

    header: str
    members: set[int]


@dataclass
class Listing:
    currency: str
    home: int | None  # the main group's id on the Home list, None for one group's list
    solo: bool
    group_names: dict[int, str]
    group_currency: dict[int, str]
    summary: Summary
    figures: list[tuple[str, int]]  # the person figures of the result line
    rows: list[Expense]
    home_cents: dict[int, int]
    members: dict[int, Member]
    date_from: datetime.date | None
    date_to: datetime.date | None


def _rows_of(qs: QuerySet[Expense]) -> QuerySet[Expense]:
    return qs.prefetch_related(
        Prefetch("payers", queryset=ExpensePayer.objects.order_by("member_id")),
        Prefetch("splits", queryset=ExpenseSplit.objects.order_by("member_id")),
    )


def _check_size(count: int) -> None:
    if count > MAX_ROWS:
        raise LedgerError(
            "export_too_large", f"{count} expenses, at most {MAX_ROWS}. Choose a shorter period."
        )


def _figures(f: ExpenseFilters, s: Summary, name_of: Callable[[int], str]) -> list[tuple[str, int]]:
    out = []
    if f.share_of is not None and s.share_of_cents is not None:
        out.append((f"Share of {name_of(f.share_of)}", s.share_of_cents))
    if f.payer is not None and s.payer_cents is not None:
        out.append((f"Paid by {name_of(f.payer)}", s.payer_cents))
    if s.our_paid_cents is not None:
        out.append(("Paid by us", s.our_paid_cents))
    return out


def group_listing(
    group: Group, f: ExpenseFilters, sort: str, *, me: Member | None, main_group_id: int | None
) -> Listing:
    found = search.group_search(group, f, 1, 50, _rows_of, sort, me=me, main_group_id=main_group_id)
    _check_size(found.summary.count)
    members = {m.id: m for m in Member.objects.filter(group=group).order_by("id")}
    return Listing(
        currency=group.currency,
        home=None,
        solo=groups.is_solo(group),
        group_names={group.id: group.name},
        group_currency={group.id: group.currency},
        summary=found.summary,
        figures=_figures(f, found.summary, lambda m: members[m].display_name),
        rows=found.rows,
        home_cents={},
        members=members,
        date_from=f.date_from,
        date_to=f.date_to,
    )


def home_listing(main_group: Group, f: ExpenseFilters, sort: str, *, viewer: Profile) -> Listing:
    found = search.home_search(main_group, f, 1, MAX_ROWS, _rows_of, sort, viewer=viewer)
    _check_size(found.count)
    ids = [f.group] if f.group is not None else list(found.group_names)
    listed = Group.objects.filter(pk__in=ids)
    members = {
        m.id: m for m in Member.objects.filter(group_id__in={*ids, main_group.id}).order_by("id")
    }
    household = {
        m.profile_id: m.display_name
        for m in members.values()
        if m.group_id == main_group.id and m.profile_id is not None
    }
    return Listing(
        currency=found.currency,
        home=main_group.id,
        solo=False,
        group_names={g: found.group_names[g] for g in ids},
        group_currency={g.id: g.currency for g in listed},
        summary=found.summary,
        figures=_figures(f, found.summary, lambda p: household[p]),
        rows=found.rows,
        home_cents=found.home_cents,
        members=members,
        date_from=f.date_from,
        date_to=f.date_to,
    )


def _home_people(x: Listing, used: set[int]) -> list[Person]:
    """The household under its main-group names; then everybody else in `used`, one column per
    account (a guest: per membership), named after the newest membership in the listed groups."""
    household: dict[int, Person] = {}
    others: dict[Any, Person] = {}
    for m in x.members.values():
        if m.group_id == x.home and m.profile_id is not None:
            household[m.profile_id] = Person(m.display_name, set())
    for m in x.members.values():  # ascending ids: the last name written is the newest
        if m.profile_id in household:
            household[m.profile_id].members.add(m.id)
        elif m.group_id in x.group_names:
            key = ("profile", m.profile_id) if m.profile_id is not None else ("member", m.id)
            person = others.setdefault(key, Person("", set()))
            person.members.add(m.id)
            person.header = f"{m.display_name} ({x.group_names[m.group_id]})"
    return [*household.values(), *(p for p in others.values() if p.members & used)]


def _settlements(x: Listing) -> list[Settlement]:
    """The payments of the listed groups in the list's dates. The other filters are about
    expenses and say nothing about a payment."""
    if x.solo:
        return []
    rows = Settlement.objects.filter(group_id__in=list(x.group_names))
    if x.date_from:
        rows = rows.filter(date__gte=x.date_from)
    if x.date_to:
        rows = rows.filter(date__lte=x.date_to)
    return list(rows.order_by("-date", "-id"))


def _paid_by(x: Listing, e: Expense) -> str:
    payers = [p for p in e.payers.all() if p.paid_cents]
    if len(payers) == 1:
        return x.members[payers[0].member_id].display_name
    return " + ".join(
        f"{x.members[p.member_id].display_name} {digits(p.paid_cents)}" for p in payers
    )


def _amounts(people: list[Person], by_member: dict[int, int]) -> list[int | None]:
    """One cell per person; empty for somebody who has no part in the row."""
    values = list(by_member.values())
    return [values[i] if i < len(values) else None for i, _ in enumerate(people)]


def _expense_table(
    x: Listing, people: list[Person], payments: list[Settlement] | None = None
) -> Table:
    """`payments` given = a CSV that includes them: a Type column, one Paid column per person,
    and the payments after the last expense."""
    mixed = payments is not None
    labels = categories.labels({e.category_id for e in x.rows})
    columns = [
        *([Column("Type")] if mixed else []),
        Column("Date", "date", 12),
        Column("Description", width=32),
        Column("Category", width=20),
        Column("Sub-category", width=20),
        *([Column("Group", width=18)] if x.home else []),
        Column("Amount", "cents"),
        Column("Currency", width=10),
        *([Column(f"Amount in {x.currency}", "cents", 16)] if x.home else []),
        Column("Original amount", "cents", 16),
        Column("Original currency", width=16),
        Column("Rate", "rate"),
        Column("Paid by", width=18),
        Column("Split"),
        *([Column(f"Paid: {p.header}", "cents") for p in people] if mixed else []),
        *(Column(p.header, "cents") for p in people),
        Column("Notes", width=32),
        Column("Source", width=12),
    ]
    rows: list[list[Any]] = []
    for e in x.rows:
        foreign = e.original_currency != e.currency
        paid = {p.member_id: p.paid_cents for p in e.payers.all() if p.paid_cents}
        owed = {s.member_id: s.owed_cents for s in e.splits.all() if s.owed_cents}
        rows.append(
            [
                *(["expense"] if mixed else []),
                e.date,
                e.description,
                *labels[e.category_id],
                *([x.group_names[e.group_id]] if x.home else []),
                e.amount_cents,
                e.currency,
                *([x.home_cents[e.id]] if x.home else []),
                e.original_amount_cents if foreign else None,
                e.original_currency if foreign else None,
                e.rate_used if foreign else None,
                _paid_by(x, e),
                SPLIT_LABELS.get(e.split_type, e.split_type),
                *(_amounts(people, paid) if mixed else []),
                *_amounts(people, owed),
                e.notes,
                SOURCE_LABELS.get(e.source, e.source),
            ]
        )
    for s in payments or []:
        sender, receiver = x.members[s.from_member_id], x.members[s.to_member_id]
        rows.append(
            [
                "payment",
                s.date,
                f"{sender.display_name} paid {receiver.display_name}",
                None,
                None,
                *([x.group_names[s.group_id]] if x.home else []),
                s.amount_cents,
                s.currency,
                *([None] if x.home else []),
                None,
                None,
                None,
                sender.display_name,
                None,
                *_amounts(people, {s.from_member_id: s.amount_cents}),
                *_amounts(people, {s.to_member_id: s.amount_cents}),
                s.notes,
                SOURCE_LABELS.get(s.source, s.source),
            ]
        )
    return Table("Expenses", columns, rows)


def _payment_table(x: Listing, payments: list[Settlement]) -> Table:
    columns = [
        Column("Date", "date", 12),
        *([Column("Group", width=18)] if x.home else []),
        Column("From", width=18),
        Column("To", width=18),
        Column("Amount", "cents"),
        Column("Currency", width=10),
        Column("Notes", width=32),
    ]
    rows = [
        [
            s.date,
            *([x.group_names[s.group_id]] if x.home else []),
            x.members[s.from_member_id].display_name,
            x.members[s.to_member_id].display_name,
            s.amount_cents,
            s.currency,
            s.notes,
        ]
        for s in payments
    ]
    return Table("Payments", columns, rows)


def _total_tables(x: Listing, people: list[Person]) -> list[Table]:
    """The result line of the page, then what the exported rows add up to."""
    s = x.summary
    ours = "My spending" if x.solo else "Our share"
    result = Table(
        "Result",
        [Column("Expenses", "count", 24)]
        + [Column(h, "cents", 24) for h in ("Total", ours, *(name for name, _ in x.figures))]
        + [Column("Currency", width=10)],
        [[s.count, s.total_cents, s.our_share_cents, *(c for _, c in x.figures), x.currency]],
    )
    labels = categories.labels({e.category_id for e in x.rows})
    main: dict[str, int] = {}
    sub: dict[tuple[str, str], int] = {}
    paid: dict[tuple[int, str], int] = {}
    owed: dict[tuple[int, str], int] = {}
    person_of = {m: i for i, p in enumerate(people) for m in p.members}
    for e in x.rows:
        cents = x.home_cents[e.id] if x.home else e.amount_cents
        parent, child = labels[e.category_id]
        main[parent] = main.get(parent, 0) + cents
        key = (parent, child or "")
        sub[key] = sub.get(key, 0) + cents
        for sums, amounts in (
            (paid, ((p.member_id, p.paid_cents) for p in e.payers.all())),
            (owed, ((o.member_id, o.owed_cents) for o in e.splits.all())),
        ):
            for member_id, part in amounts:
                if part:
                    who = (person_of[member_id], e.currency)
                    sums[who] = sums.get(who, 0) + part
    who_order = sorted(paid.keys() | owed.keys())
    return [
        result,
        Table(
            "Per category",
            [Column("Category"), Column("Amount", "cents"), Column("Currency")],
            [[n, c, x.currency] for n, c in sorted(main.items(), key=lambda i: (-i[1], i[0]))],
        ),
        Table(
            "Per sub-category",
            [Column("Category"), Column("Sub-category"), Column("Amount", "cents")]
            + [Column("Currency")],
            [
                [p, c or None, cents, x.currency]
                for (p, c), cents in sorted(sub.items(), key=lambda i: (-i[1], i[0]))
            ],
        ),
        Table(
            "Per person",
            [Column("Person"), Column("Paid", "cents"), Column("Share", "cents")]
            + [Column("Currency")],
            [
                [people[i].header, paid.get((i, cur), 0), owed.get((i, cur), 0), cur]
                for i, cur in who_order
            ],
        ),
    ]


def _people(
    x: Listing, *, payers: bool = False, payments: Iterable[Settlement] = ()
) -> list[Person]:
    """The columns: every member of a group; in Home the household and whoever has a share in
    the rows, or a part in what is asked for besides."""
    if not x.home:
        return [Person(m.display_name, {m.id}) for m in x.members.values()]
    used = {s.member_id for e in x.rows for s in e.splits.all() if s.owed_cents}
    if payers:
        used |= {p.member_id for e in x.rows for p in e.payers.all() if p.paid_cents}
    used |= {m for s in payments for m in (s.from_member_id, s.to_member_id)}
    return _home_people(x, used)


def expense_sheets(x: Listing) -> list[Sheet]:
    """XLSX: Expenses, Totals and Payments (none in a solo group)."""
    totals = _total_tables(x, _people(x, payers=True))
    expenses = Sheet("Expenses", [_expense_table(x, _people(x))])
    if x.solo:
        return [expenses, Sheet("Totals", totals)]
    payments = _settlements(x)
    note = Table(
        "Payments (only the date filter is applied)",
        [Column("Payments", "count")],
        [[len(payments)]],
    )
    return [
        expenses,
        Sheet("Totals", [*totals, note]),
        Sheet("Payments", [_payment_table(x, payments)]),
    ]


def expense_csv(x: Listing, *, payments: bool) -> list[Table]:
    if not payments:
        return [_expense_table(x, _people(x))]
    settled = _settlements(x)
    return [_expense_table(x, _people(x, payers=True, payments=settled), settled)]


# ---- Compare people ----


def _month_keys(date_from: datetime.date, date_to: datetime.date) -> list[str]:
    first, last = date_from.year * 12 + date_from.month - 1, date_to.year * 12 + date_to.month - 1
    return [f"{n // 12:04d}-{n % 12 + 1:02d}" for n in range(first, last + 1)]


def people_sheets(report: dict, inside: dict | None, over: dict, kind: str) -> list[Sheet]:
    """The three cards of the page: `report` for the period, `inside` when a category is open,
    `over` for the range of the chart."""
    cur = report["currency"]
    people = report["people"]
    names = {p["person"]: p["label"] for p in people}
    order = list(names)

    def per_person(row: dict) -> list[int]:
        cents = {c["person"]: c["cents"] for c in row["people"]}
        return [cents.get(p, 0) for p in order]

    # The page hides the part its switch leaves out.
    parts = {
        "all": [
            ("Spent", "spent_cents"),
            ("Shared", "shared_cents"),
            ("Personal", "personal_cents"),
        ],
        "shared": [("Shared", "shared_cents")],
        "personal": [("Personal", "personal_cents")],
    }[kind]
    parts = [*parts, ("Paid", "paid_cents")]
    person_columns = [Column(f"{n} ({cur})", "cents", 18) for n in names.values()]
    shown = inside or report
    pair = shown["pair"]
    title = "Categories"
    if inside:
        opened = next((r["label"] for r in report["categories"] if r["key"] == inside["open"]), "")
        title = f"Categories in {opened}" if opened else title
    difference = (
        [Column(f"{names[pair['a']]} − {names[pair['b']]} ({cur})", "cents", 22)] if pair else []
    )
    if over["over_time"]["unit"] == "month":
        found = {r["key"]: r for r in over["over_time"]["rows"]}
        keys = _month_keys(over["from"], over["to"])
        time_rows = [[k, *per_person(found.get(k, {"people": []}))] for k in keys]
    else:
        time_rows = [[r["key"], *per_person(r)] for r in over["over_time"]["rows"]]
    tables = [
        Table(
            "People",
            [Column("Person", width=20)] + [Column(f"{h} ({cur})", "cents", 16) for h, _ in parts],
            [[p["label"], *(p[key] for _, key in parts)] for p in people],
        ),
        Table(
            title,
            [Column("Category", width=24), *person_columns, Column(f"Total ({cur})", "cents", 16)]
            + difference,
            [
                [r["label"], *per_person(r), r["cents"], *([r["diff_cents"]] if pair else [])]
                for r in shown["categories"]
            ],
        ),
        Table(
            "Over time",
            [Column(over["over_time"]["unit"].capitalize()), *person_columns],
            time_rows,
        ),
    ]
    return [
        Sheet(n, [t]) for n, t in zip(("People", "Categories", "Over time"), tables, strict=True)
    ]


# ---- Year in review ----


def year_sheets(r: dict) -> list[Sheet]:
    """Every figure of the page; the year before appears exactly when the page compares with it."""
    cur = r["currency"]

    def money(header: str) -> Column:
        return Column(f"{header} ({cur})", "cents", 20)

    compare, active = r["compare"], r["subscriptions"]
    facts: list[tuple[Column, Any]] = [
        (Column("Year", "count"), r["year"]),
        (Column("Until", "date", 12), r["until"]),
        (money("Total"), r["total_cents"]),
    ]
    if r["per_month_cents"] is not None:
        facts.append((money("Average per month"), r["per_month_cents"]))
    if compare:
        until = f" until {compare['to']}" if r["running"] else ""
        facts.append((money(f"{r['year'] - 1}{until}"), compare["total_cents"]))
        facts.append((money("Difference"), compare["diff_cents"]))
    facts.append((money("Recurring"), r["fixed_cents"]))
    facts.append((money("Everything else"), r["flexible_cents"]))
    if active:
        facts.append((money("Active rules per year"), active["per_year_cents"]))
    shops = {s["key"]: s for s in [*r["shops_by_money"], *r["shops_by_visits"]]}
    name = Column("Category", width=24)
    tables = [
        Table("Year", [c for c, _ in facts], [[v for _, v in facts]]),
        Table(
            "Months",
            [Column("Month"), money("Amount")],
            [[m["key"], m["cents"]] for m in r["months"]],
        ),
        Table(
            "Categories",
            [name, money("Amount")],
            [[c["label"], c["cents"]] for c in r["categories"]],
        ),
        Table(
            "Changes",
            [name, money(str(r["year"])), money(str(r["year"] - 1)), money("Difference")],
            [
                [c["label"], c["cents"], c["compare_cents"], c["diff_cents"]]
                for c in [*r["grew"], *r["shrank"]]
            ],
        ),
        Table(
            "People",
            [Column("Person", width=20), money("Spent"), money("Shared"), money("Personal")],
            [
                [p["label"], p["spent_cents"], p["shared_cents"], p["personal_cents"]]
                for p in r["people"]
            ],
        ),
        Table(
            "Trips",
            [Column("Trip", width=24), Column("Days", "count"), money("Amount"), money("Per day")],
            [[t["label"], t["days"], t["cents"], t["per_day_cents"]] for t in r["trips"]],
        ),
        Table(
            "Shops",
            [Column("Shop", width=24), Column("Visits", "count"), money("Amount")],
            [[s["label"], s["count"], s["cents"]] for s in shops.values()],
        ),
        Table(
            "Biggest expenses",
            [Column("Date", "date", 12), Column("Description", width=32), name, money("Amount")],
            [[e["date"], e["label"], e["category"], e["cents"]] for e in r["top_expenses"]],
        ),
    ]
    return [Sheet(t.title, [t]) for t in tables if t.rows]
