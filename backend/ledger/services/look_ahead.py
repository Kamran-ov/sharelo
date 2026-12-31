"""Look ahead (ticket 080, ADR 035): what is still to come this month, and where it will end.

Expected end = spent + known + everyday, three integers. Nothing is stored and nothing reads the
clock: callers pass `today`.

- **Spent** is Insights' own total of the month (`insights.total`), future dates included.
- **Known** are the payments not recorded yet: rule dates from the rule's cursor on, and the next
  dates of tracked payments. They are built as `home.Cell`s, one per occurrence and member, so a
  person, a category or Paid filters them exactly as it filters real spending.
- **Everyday** is what the last full months cost a day without recurring payments, trips and
  one-off purchases, for the days after today.

A payment is in one of the parts, never in two. A row waiting in bank review is no expense yet, so
it is in Known, and only for the person who uploaded it: nobody else may learn that it exists.
"""

import calendar
import datetime
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from ledger.models import (
    AnswerStatus,
    Category,
    Expense,
    ExpensePayer,
    ExpenseSplit,
    Group,
    Member,
    RecurringRule,
    SubscriptionAnswer,
)
from ledger.services import analytics, home, insights, rates, recurring, subscriptions, tracked
from ledger.services import recurring_finder as finder
from ledger.services.analytics import EVERYONE, Lens
from ledger.services.home import Cell
from ledger.services.insights import Scope, div_half_even
from ledger.services.merchants import merchant_key
from ledger.services.one_moment import one_moment
from ledger.services.sharing import needs_ended
from ledger.services.splits import split_for_preset, split_shares

BASIS_MONTHS = 3
NEEDED_MONTHS = 2
# One-off: at least this part of an average month, and nothing half as large in another month.
ONE_OFF_PERCENT = 20
UPCOMING_DAYS = 30


def month_start(day: datetime.date) -> datetime.date:
    return day.replace(day=1)


def month_end(day: datetime.date) -> datetime.date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def _month_before(month: datetime.date) -> datetime.date:
    return month_start(month - datetime.timedelta(days=1))


def _matches(lens: Lens, cell: Cell) -> bool:
    """The part of a lens a cell can answer; Spent or Paid was decided when it was built."""
    return (
        (lens.member is None or cell.member_id == lens.member)
        and (lens.profile is None or cell.profile_id == lens.profile)
        and (lens.kind == "all" or cell.personal == (lens.kind == "personal"))
    )


# ---- known ----


@dataclass(frozen=True)
class Planned:
    """One payment that is not recorded yet, on one date."""

    label: str
    date: datetime.date
    rule_id: int | None  # exactly one of the two ids is set
    tracked_id: int | None
    group_id: int
    group_name: str
    in_review: bool
    cells: tuple[Cell, ...]

    @property
    def cents(self) -> int:
        return sum(c.cents for c in self.cells)

    @property
    def key(self) -> str:
        which = f"rule:{self.rule_id}" if self.rule_id is not None else f"tracked:{self.tracked_id}"
        return f"{which}:{self.date.isoformat()}"

    def state(self, today: datetime.date) -> str:
        if self.in_review:
            return "in_review"
        return "late" if self.date < today else "due"


@dataclass
class _People:
    """The members of the groups in scope: who counts, who left, who may see waiting rows."""

    everyone: dict[int, list[tuple[int, int | None]]] = field(default_factory=dict)
    counted: dict[int, dict[int, int | None]] = field(default_factory=dict)  # member → profile
    ended: dict[int, dict[int, Member]] = field(default_factory=dict)


def _people(scope: Scope, group_ids: Collection[int]) -> _People:
    linked = subscriptions._counted_members(scope)
    out = _People()
    for m in Member.objects.filter(group_id__in=list(group_ids)).order_by("id"):
        out.everyone.setdefault(m.group_id, []).append((m.id, m.profile_id))
        if m.access_ended_at is not None:
            out.ended.setdefault(m.group_id, {})[m.id] = m
        if not scope.home:
            counts = True
        elif m.group_id == scope.group.id:
            counts = m.profile_id is not None
        else:
            counts = m.profile_id in (linked.get(m.group_id) or ())
        if counts:
            out.counted.setdefault(m.group_id, {})[m.id] = m.profile_id
    return out


class _Builder:
    """Turns the shares of one payment into cells of the scope, converted at today's rate."""

    def __init__(self, scope: Scope, people: _People, today: datetime.date) -> None:
        self.scope, self.people, self.today = scope, people, today
        self._rates: dict[str, Decimal] = {}

    def _to_main(self, cents: int, currency: str) -> int:
        main = self.scope.group.currency
        if currency == main or not cents:
            return cents
        if currency not in self._rates:
            self._rates[currency] = rates.rate(self.today, currency, main)
        return rates.convert_with_rate(cents, self._rates[currency])

    def cells(
        self,
        group: Group,
        date: datetime.date,
        category: Category,
        owed: dict[int, int],
        paid: dict[int, int],
    ) -> tuple[Cell, ...]:
        personal = sum(c > 0 for c in owed.values()) == 1
        amounts = paid if self.scope.lens.measure == "paid" else owed
        counted = self.people.counted.get(group.id, {})
        made = (
            Cell(
                group.id,
                date,
                member,
                counted[member],
                category.id,
                category.parent_id,
                self._to_main(cents, group.currency),
                personal,
            )
            for member, cents in sorted(amounts.items())
            if member in counted
        )
        return tuple(c for c in made if c.cents and _matches(self.scope.lens, c))


def _rule_dates(rule: RecurringRule, end: datetime.date) -> Iterable[datetime.date]:
    """From the cursor, so a date that is recorded or skipped never comes back."""
    last = end if rule.end_date is None else min(end, rule.end_date)
    date = rule.next_date
    while date <= last:
        yield date
        date = recurring.next_occurrence(date, rule)


def _already_entered(
    rules: list[RecurringRule],
    dates: list[tuple[RecurringRule, datetime.date]],
    not_these: Collection[int],
) -> set[tuple[int, datetime.date]]:
    """The rule dates somebody entered by hand or from a bank file: same shop, within the
    tolerance of ADR 023, at most one and a half times the amount. One expense, one date."""
    if not dates:
        return set()
    keys = {r.id: {merchant_key(r.description)} - {""} for r in rules}
    for answer in SubscriptionAnswer.objects.filter(status=AnswerStatus.RULE, rule_id__in=keys):
        keys[answer.rule_id].add(answer.merchant_key)
    margin = datetime.timedelta(days=max(c.day_tolerance for c in finder.CADENCES.values()))
    entered = (
        Expense.objects.filter(
            group_id__in={r.group_id for r, _ in dates},
            recurring_rule__isnull=True,
            merchant_key__in=set().union(*keys.values()),
            date__gte=min(d for _, d in dates) - margin,
            date__lte=max(d for _, d in dates) + margin,
        )
        .exclude(pk__in=list(not_these))
        .order_by("id")
        .values_list("id", "group_id", "merchant_key", "date", "amount_cents")
    )
    pairs = []
    for pk, group_id, key, day, cents in entered:
        for rule, date in dates:
            off = abs((day - date).days)
            if (
                group_id == rule.group_id
                and key in keys[rule.id]
                and off <= finder.CADENCES[rule.frequency].day_tolerance
                and finder._near(cents, rule.amount_cents)
            ):
                pairs.append((off, abs(cents - rule.amount_cents), rule.id, date, pk))
    done: set[tuple[int, datetime.date]] = set()
    used: set[int] = set()
    for _, _, rule_id, date, pk in sorted(pairs):
        if pk not in used and (rule_id, date) not in done:
            used.add(pk)
            done.add((rule_id, date))
    return done


def _planned_rules(
    build: _Builder,
    rules: list[RecurringRule],
    start: datetime.date,
    end: datetime.date,
    not_these: Collection[int],
) -> list[Planned]:
    people = build.people
    # The daily job pauses a rule that needs somebody whose access ended, so it records nothing.
    running = [r for r in rules if needs_ended(r, people.ended.get(r.group_id, {})) is None]
    dates = [(r, d) for r in running for d in _rule_dates(r, end) if d >= start]
    entered = _already_entered(running, dates, not_these)
    out = []
    for rule, date in dates:
        if (rule.id, date) in entered:
            continue
        ended = people.ended.get(rule.group_id, {})
        members = [m for m, _ in people.everyone[rule.group_id] if m not in ended]
        owed = split_for_preset(
            rule.split_type, rule.amount_cents, members, rule.payer_id, rule.split_params
        )
        paid = {rule.payer_id: rule.amount_cents}
        cells = build.cells(rule.group, date, rule.category, owed, paid)
        out.append(
            Planned(
                rule.description,
                date,
                rule.id,
                None,
                rule.group_id,
                rule.group.name,
                False,
                cells,
            )
        )
    return out


def _amounts(model: Any, column: str, ids: Collection[int]) -> dict[int, dict[int, int]]:
    out: dict[int, dict[int, int]] = {}
    rows = model.objects.filter(expense_id__in=list(ids)).values_list(
        "expense_id", "member_id", column
    )
    for expense_id, member_id, cents in rows:
        out.setdefault(expense_id, {})[member_id] = cents
    return out


def _planned_tracked(
    build: _Builder,
    items: list[tuple[tracked.Tracked, finder.Series]],
    waiting: dict[int, tracked.Waiting],
    start: datetime.date,
    end: datetime.date,
) -> list[Planned]:
    """Amount and shares of the newest payment: a recorded one as it is, a waiting one by its own
    amount, divided like the newest recorded one."""
    newest = [t.series.newest.id for t, _ in items if t.series is not None]
    owed, paid = (
        _amounts(ExpenseSplit, "owed_cents", newest),
        _amounts(ExpensePayer, "paid_cents", newest),
    )
    categories = {
        e.id: e.category
        for e in Expense.objects.filter(pk__in=newest).select_related("category").only("category")
    }
    out = []
    for item, series in items:
        assert item.series is not None  # `tracked.scheduled` leaves the others out
        recorded = item.series.newest
        group = item.answer.group

        def parts(
            payment: finder.Payment, recorded: finder.Payment = recorded
        ) -> tuple[dict[int, int], dict[int, int]]:
            row = waiting.get(payment.id)
            if row is None or row.group_cents is None:
                return owed[recorded.id], paid[recorded.id]
            weights = {m: c for m, c in owed[recorded.id].items() if c > 0}
            return split_shares(row.group_cents, weights), {row.uploader: row.group_cents}

        found = [(p.date, p, True) for p in series.payments if p.id in waiting]
        found += [(d, series.newest, False) for d in finder.dates_until(series, end)]
        for date, payment, in_review in found:
            if not start <= date <= end:
                continue
            cells = build.cells(group, date, categories[recorded.id], *parts(payment))
            out.append(
                Planned(
                    item.label,
                    date,
                    None,
                    item.answer.id,
                    group.id,
                    group.name,
                    in_review,
                    cells,
                )
            )
    return out


def planned(
    scope: Scope, today: datetime.date, end: datetime.date, me: Member | None
) -> list[Planned]:
    """Every payment not recorded yet from the 1st of this month to `end`, through the scope's
    lens. `me`: whose waiting bank rows count in a group; in Home it is the viewer."""
    start = month_start(today)
    linked = subscriptions._counted_members(scope) if scope.home else {}
    group_ids = [scope.group.id, *linked]
    # From the 1st: a rule that ended this week may still have a date the job has not recorded.
    active = subscriptions.active_rules(group_ids, start)
    if scope.home:
        mine = Member.objects.filter(group_id__in=group_ids, profile=scope.viewer)
        uploaders = {m.group_id: m for m in mine}
    else:
        uploaders = {me.group_id: me} if me is not None else {}
    # Whether a rule stands for a tracked payment is asked of the rules active today, as the
    # yearly total asks it.
    now_active = [r for r in active if r.end_date is None or r.end_date >= today]
    items, waiting = tracked.scheduled(group_ids, now_active, today, uploaders)
    if not active and not items:
        return []
    build = _Builder(scope, _people(scope, group_ids), today)
    theirs = {p.id for t, _ in items if t.series is not None for p in t.series.payments}
    out = _planned_rules(build, active, start, end, theirs)
    out += _planned_tracked(build, items, waiting, start, end)
    return sorted((p for p in out if p.cells), key=lambda p: (p.date, p.label.casefold(), p.key))


# ---- everyday ----


@dataclass(frozen=True)
class LeftOut:
    expense_id: int
    label: str
    date: datetime.date
    cents: int


@dataclass(frozen=True)
class _Row:
    expense_id: int
    cell: Cell


@dataclass(frozen=True)
class Estimate:
    cents: int
    spread_cents: int
    months: list[datetime.date]


def _full_months(first: datetime.date | None, today: datetime.date) -> list[datetime.date]:
    """The last full months, oldest first. The month of the first spending is not a full one."""
    out: list[datetime.date] = []
    month = month_start(today)
    for _ in range(BASIS_MONTHS):
        month = _month_before(month)
        if first is None or month <= first:
            break
        out.insert(0, month)
    return out if len(out) >= NEEDED_MONTHS else []


def one_offs(amounts: dict[int, tuple[datetime.date, int]], months: int) -> set[int]:
    """Expense id → (month, cents): those that are at least `ONE_OFF_PERCENT` of an average month
    while no other month has one at least half as large. Yes or no per expense, so people and
    categories still add up."""
    whole = sum(cents for _, cents in amounts.values())
    largest: dict[datetime.date, int] = {}
    for month, cents in amounts.values():
        largest[month] = max(cents, largest.get(month, 0))
    return {
        pk
        for pk, (month, cents) in amounts.items()
        if cents * 100 * months >= whole * ONE_OFF_PERCENT
        and cents > 0
        and not any(2 * top >= cents for other, top in largest.items() if other != month)
    }


class Everyday:
    """The basis months of a scope, read once. What is recurring, a trip or a one-off is decided
    for the whole scope, never for one person or one budget, so all of them leave out the same."""

    def __init__(self, scope: Scope, today: datetime.date) -> None:
        self.scope, self.today = scope, today
        self.days_left = (month_end(today) - today).days
        self.rows: list[_Row] = []
        self.one_offs: set[int] = set()
        self.unanswered: list[tuple[int, tracked.Suggestion]] = []
        self._firsts: dict[Lens, datetime.date | None] = {}
        self._labels: dict[int, str] = {}
        everyone = Lens()
        self.scope_months = self.months(everyone)
        if not self.scope_months:
            return
        whole = self._read(everyone)
        lens = scope.lens
        keys = {
            key
            for key in Expense.objects.filter(pk__in={r.expense_id for r in whole})
            .values_list("merchant_key", flat=True)
            .distinct()
            if key
        }
        group_ids = {r.cell.group_id for r in whole}
        rules = subscriptions.active_rules(group_ids, today)
        ids, found = tracked.recurring_payments(group_ids, keys, rules, today)
        amounts: dict[int, tuple[datetime.date, int]] = {}
        for r in whole:
            if r.expense_id not in ids:
                before = amounts.get(r.expense_id, (None, 0))[1]
                amounts[r.expense_id] = (month_start(r.cell.date), before + r.cell.cents)
        self.one_offs = one_offs(amounts, len(self.scope_months))
        seen = whole if lens.measure == "spent" else self._read(Lens(measure=lens.measure))
        seen = [r for r in seen if _matches(lens, r.cell)]
        self.rows = [r for r in seen if r.expense_id not in ids]
        mine = {r.expense_id for r in seen}
        self.unanswered = [(g, s) for g, s in found if any(p.id in mine for p in s.series.payments)]

    def months(self, lens: Lens) -> list[datetime.date]:
        """The full months of this person: counted from their own first spending."""
        if lens not in self._firsts:
            self._firsts[lens] = analytics.first_spending_date(
                self.scope.group, lens, profiles_only=self.scope.home
            )
        return _full_months(self._firsts[lens], self.today)

    def _read(self, lens: Lens) -> list[_Row]:
        """Per expense and member, without what a rule recorded. Each is converted on its own at
        its date: an estimate, so it need not equal Insights' cells to the cent."""
        scope = self.scope
        start = self.scope_months[0]
        end = month_start(self.today) - datetime.timedelta(days=1)

        def rows(group: Group, profiles: list[int] | None) -> list[tuple]:
            found = analytics.rows_in_range(
                group, start, end, None, scope.home, recurring=False, lens=lens
            )
            if profiles is not None:
                found = found.filter(member__profile_id__in=profiles)
            return home.cell_rows(found, "expense_id")

        out = [
            _Row(expense_id, Cell(scope.group.id, *cell))
            for *cell, expense_id in rows(scope.group, None)
        ]
        if not scope.home:
            return out
        linked: dict[int, tuple[str, list[int]]] = {}
        for group_id, _, currency, profile_id in home._links(scope.group, scope.home_viewer):
            linked.setdefault(group_id, (currency, []))[1].append(profile_id)
        trips = insights.trip_kind_ids(list(linked))
        for group_id, (currency, profiles) in linked.items():
            if group_id in trips:
                continue
            found = rows(Group(pk=group_id), profiles)
            if not found:
                continue
            days = [r[0] for r in found]
            to_main = rates.range_converter(currency, scope.group.currency, min(days), max(days))
            for day, member, profile, category, parent, cents, personal, expense_id in found:
                cell = Cell(
                    group_id, day, member, profile, category, parent, to_main(day, cents), personal
                )
                out.append(_Row(expense_id, cell))
        return out

    def estimate(
        self, months: list[datetime.date], keep: Callable[[Cell], bool] = lambda c: True
    ) -> Estimate | None:
        """For the days after today. The spread is how far one month alone would be from it, and
        never more than the estimate, so the range starts at what is spent and known."""
        if not months:
            return None
        spent = dict.fromkeys(months, 0)
        for r in self.rows:
            month = month_start(r.cell.date)
            if month in spent and r.expense_id not in self.one_offs and keep(r.cell):
                spent[month] += r.cell.cents
        length = {m: month_end(m).day for m in months}
        left = self.days_left
        cents = max(0, div_half_even(sum(spent.values()) * left, sum(length.values())))
        alone = [div_half_even(spent[m] * left, length[m]) for m in months]
        return Estimate(cents, min(cents, max(abs(a - cents) for a in alone)), months)

    def left_out(self, months: list[datetime.date]) -> list[LeftOut]:
        cents: dict[int, int] = {}
        dates: dict[int, datetime.date] = {}
        for r in self.rows:
            if r.expense_id in self.one_offs and month_start(r.cell.date) in months:
                cents[r.expense_id] = cents.get(r.expense_id, 0) + r.cell.cents
                dates[r.expense_id] = r.cell.date
        labels = dict(Expense.objects.filter(pk__in=cents).values_list("id", "description"))
        rows = [LeftOut(pk, labels[pk], dates[pk], c) for pk, c in cents.items()]
        return sorted(rows, key=lambda r: (r.date, r.expense_id))


# ---- the card ----


def _usual_month(scope: Scope, months: list[datetime.date]) -> int | None:
    """The middle one of the months' totals as Insights shows them; of two, their average."""
    if not months:
        return None
    totals = sorted(insights.total(scope, m, month_end(m)) for m in months)
    if len(totals) % 2:
        return totals[len(totals) // 2]
    half = len(totals) // 2
    return div_half_even(totals[half - 1] + totals[half], 2)


def planned_row(p: Planned, today: datetime.date) -> dict[str, Any]:
    return {
        "key": p.key,
        "label": p.label,
        "date": p.date,
        "cents": p.cents,
        "rule_id": p.rule_id,
        "tracked_id": p.tracked_id,
        "group_id": p.group_id,
        "group_name": p.group_name,
        "state": p.state(today),
    }


def report(scope: Scope, today: datetime.date, me: Member | None) -> dict[str, Any]:
    """The running month of one scope, all from one moment: the daily job moving a payment from
    Known to Spent is never seen in both or in neither."""
    start, end = month_start(today), month_end(today)
    with one_moment():
        spent = insights.total(scope, start, end)
        later = insights.total(scope, today + datetime.timedelta(days=1), end) if today < end else 0
        known = planned(scope, today, end, me)
        everyday = Everyday(scope, today)
        months = everyday.months(scope.lens)
        estimate = everyday.estimate(months)
        left_out = everyday.left_out(months)
        usual = _usual_month(scope, months)
        names = dict(
            Group.objects.filter(pk__in={g for g, _ in everyday.unanswered}).values_list(
                "id", "name"
            )
        )
    known_cents = sum(p.cents for p in known)
    middle = spent + known_cents + (estimate.cents if estimate else 0)
    return {
        "currency": scope.group.currency,
        "today": today,
        "from": start,
        "to": end,
        "spent_cents": spent,
        "dated_later_cents": later,
        "known": {"total_cents": known_cents, "rows": [planned_row(p, today) for p in known]},
        "known_end_cents": spent + known_cents,
        "estimate": estimate
        and {
            "cents": estimate.cents,
            "months": [f"{m:%Y-%m}" for m in estimate.months],
            "days_left": everyday.days_left,
            "left_out": [r.__dict__ for r in left_out],
        },
        "expected": estimate
        and {
            "cents": middle,
            "low_cents": middle - estimate.spread_cents,
            "high_cents": middle + estimate.spread_cents,
        },
        "usual_month_cents": usual,
        "unanswered": [
            {"label": s.label, "group_id": g, "group_name": names[g]}
            for g, s in everyday.unanswered
        ],
    }


def upcoming(group: Group, me: Member, today: datetime.date) -> dict[str, Any]:
    """The Recurring page's list: whole amounts of the group, today and the 29 days after it."""
    end = today + datetime.timedelta(days=UPCOMING_DAYS - 1)
    with one_moment():
        found = planned(Scope(group, home=False), today, end, me)
    return {
        "currency": group.currency,
        "today": today,
        "to": end,
        "total_cents": sum(p.cents for p in found),
        "rows": [planned_row(p, today) for p in found],
    }


# ---- budgets ----


class BudgetForecast:
    """Known and everyday of the viewer's Home, trips spread, read once for every budget."""

    def __init__(self, group: Group, viewer: Any, today: datetime.date) -> None:
        scope = Scope(group, home=True, trips="spread", viewer=viewer, lens=EVERYONE)
        self.known = [c for p in planned(scope, today, month_end(today), None) for c in p.cells]
        self.everyday = Everyday(scope, today)

    def still(self, categories: set[int], person: int | None) -> tuple[int, bool]:
        """(cents still to come, whether an everyday estimate is in them)."""

        def keep(c: Cell) -> bool:
            return c.category_id in categories and (person is None or c.profile_id == person)

        known = sum(c.cents for c in self.known if keep(c))
        estimate = self.everyday.estimate(self.everyday.months(Lens(profile=person)), keep)
        return known + (estimate.cents if estimate else 0), estimate is not None
