"""Trip mode (081, ADR 036): what can still be spent today.

A trip is a group of kind `trip` with a first day, a last day and budgets; all of it optional.
Its spending has two parts. **Paid in advance**: flights, accommodation and whatever is dated
before the first day. **Per day**: the rest. An expense can be put in the other part by hand
(`Expense.per_day`). `counts_per_day` is the only place that knows the rule.

All amounts are owed shares from one read through `analytics`, so they are Insights' "Spent" and
the parts add up to it. Nothing is stored but the dates, the choice and the budget's amount.

"Today" is the day where the phone is, which the server cannot know. So `report` answers with one
row per date, for every date it can be somewhere on earth and two weeks more, and the device
takes its own. That also gives an offline phone a right answer after midnight.
"""

import datetime
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Max, Min, Q, QuerySet
from django.utils import timezone

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import Category, Expense, Group, GroupKind, Member, TripBudget
from ledger.services import analytics, groups, rates
from ledger.services.insights import div_half_even
from ledger.services.one_moment import one_moment

# (parent, child) among the default categories, whose names only a migration changes.
IN_ADVANCE = (("Transportation", "Plane"), ("Transportation", "Hotel"))
# The first and the last place on earth to begin a day.
EARLIEST, LATEST = datetime.timedelta(hours=-12), datetime.timedelta(hours=14)
DAYS_AHEAD = 14
LOCAL_DAYS = 3
ADVANCE_ROWS = 20

DAY = datetime.timedelta(days=1)
# Without a last day a trip is over when nothing was bought for this long (082).
FINISHED_AFTER = 14 * DAY


# ---- who sees what ----


def visible(group: Group, viewer: Profile | None) -> QuerySet[TripBudget]:
    """The one place that says which live budgets `viewer` may see: the whole group's, their own,
    and personal ones whose owner shares them. A guest has no account, so `viewer` is None.

    A personal budget exists only while its owner has access to the group."""
    inside = Member.objects.filter(
        group=group, profile__isnull=False, access_ended_at__isnull=True
    ).values("profile_id")
    who = Q(visible_to_others=True)
    if viewer is not None:
        who |= Q(owner=viewer)
    return TripBudget.objects.filter(group=group).filter(
        Q(owner=None) | Q(owner_id__in=inside) & who
    )


def find(group: Group, viewer: Profile, budget_id: int) -> TripBudget:
    """A budget the viewer may change. Hidden and unknown ids are the same `not_found`."""
    budget = visible(group, viewer).filter(pk=budget_id).first()
    if budget is None:
        raise LedgerError("not_found")
    if budget.owner_id not in (None, viewer.id):
        raise LedgerError("not_your_budget", "only its owner can change a personal budget")
    return budget


# ---- writing ----


def require_trip(group: Group) -> None:
    if group.kind != GroupKind.TRIP:
        raise LedgerError("not_a_trip", "only a group of type Trip has dates and a trip budget")


def set_dates(group: Group, changes: dict[str, datetime.date | None]) -> Group:
    """`start_date` and `end_date`; a key that is not given keeps its value."""
    with transaction.atomic():
        # Locked: two people changing one date each must not end up with a start after the end.
        locked = Group.objects.select_for_update().get(pk=group.pk)
        require_trip(locked)
        start = changes.get("start_date", locked.trip_start)
        end = changes.get("end_date", locked.trip_end)
        if end is not None and start is None:
            raise LedgerError("trip_needs_start", "set a start date too")
        if start is not None and end is not None and end < start:
            raise LedgerError("invalid_range", "the trip ends before it starts")
        Group.objects.filter(pk=group.pk).update(trip_start=start, trip_end=end)
    group.trip_start, group.trip_end = start, end
    return group


def _which(personal: bool) -> dict[str, str]:
    """Which of the two budgets a refusal is about: the form shows it at that field (091)."""
    return {"person": "me" if personal else "group"}


def _check_amount(amount_cents: int, personal: bool) -> None:
    if isinstance(amount_cents, bool) or not isinstance(amount_cents, int) or amount_cents <= 0:
        raise LedgerError(
            "invalid_amount", "a budget is a positive amount in cents", _which(personal)
        )


def _check_shared(personal: bool, visible_to_others: bool | None) -> None:
    if visible_to_others is not None and not personal:
        raise LedgerError(
            "not_personal",
            "a budget of the whole group is seen by everyone in it",
            _which(personal),
        )


def create_budget(
    group: Group,
    amount_cents: int,
    profile: Profile,
    *,
    personal: bool,
    visible_to_others: bool | None = None,
    before_others_join: bool = False,
) -> TripBudget:
    require_trip(group)
    _check_amount(amount_cents, personal)
    _check_shared(personal, visible_to_others)
    if not personal and not before_others_join and groups.is_solo(group):
        # Whoever joins later would see an amount that was set by one person for themselves.
        # Not so while creating (091): there the field says that it is for everyone.
        raise LedgerError("solo_group", "you are alone in this group: the budget is yours")
    try:
        with transaction.atomic():
            return TripBudget.objects.create(
                group=group,
                owner=profile if personal else None,
                amount_cents=amount_cents,
                visible_to_others=bool(visible_to_others),
                created_by=profile,
            )
    except IntegrityError as exc:  # only the two unique constraints are left to fail
        raise LedgerError(
            "budget_exists", "this trip already has this budget", _which(personal)
        ) from exc


@transaction.atomic
def create_group_with_trip(
    profile: Profile,
    name: str,
    currency: str,
    *,
    as_main: bool,
    kind: str | None,
    trip: dict[str, Any] | None,
    pantry_on: bool = False,
) -> Group:
    """`POST groups/`: the group, its type and a trip's details, all or nothing (091). `trip` has
    `start_date`, `end_date` and `budgets`; the checks are the ones of the settings."""
    group = groups.create_group(profile, name, currency, as_main)
    if kind is not None:  # after: becoming the main group sets Home
        groups.set_kind(group, kind)
    if pantry_on:
        groups.switch_pantry(group, True)
    if trip is not None:
        require_trip(group)
        set_dates(group, {k: v for k, v in trip.items() if k != "budgets"})
        for budget in trip.get("budgets", ()):
            create_budget(
                group,
                budget["amount_cents"],
                profile,
                personal=budget["person"] == "me",
                visible_to_others=budget.get("visible_to_others"),
                before_others_join=True,
            )
    return group


def update_budget(
    budget: TripBudget,
    *,
    amount_cents: int | None = None,
    visible_to_others: bool | None = None,
) -> None:
    _check_shared(budget.owner_id is not None, visible_to_others)
    changed = {}
    if amount_cents is not None:
        _check_amount(amount_cents, budget.owner_id is not None)
        changed["amount_cents"] = amount_cents
    if visible_to_others is not None:
        changed["visible_to_others"] = visible_to_others
    # Only the given columns, so two edits at once both survive.
    TripBudget.objects.filter(pk=budget.pk).update(**changed)


def delete_budget(budget: TripBudget) -> None:
    TripBudget.objects.filter(pk=budget.pk).update(deleted_at=timezone.now())


# ---- in advance or per day ----


def advance_categories() -> set[int]:
    wanted = Q()
    for parent, child in IN_ADVANCE:
        wanted |= Q(parent__name=parent, name=child)
    return set(Category.objects.filter(wanted, is_default=True).values_list("id", flat=True))


def advance_reason(
    date: datetime.date,
    category_id: int,
    per_day: bool | None,
    start: datetime.date | None,
    advance: Collection[int],
) -> str | None:
    """Why an expense is paid in advance; None = it counts per day. A choice made by hand wins."""
    if per_day is not None:
        return None if per_day else "by_hand"
    if start is not None and date < start:
        return "before_start"
    return "category" if category_id in advance else None


# ---- the days, and when it is over (082, ADR 037) ----


@dataclass(frozen=True)
class Span:
    """First and last day of a trip, and the first date on which it is finished (None: it is not).
    Everything that says "finished" compares a date with `finished_from`."""

    first: datetime.date | None = None
    last: datetime.date | None = None
    finished_from: datetime.date | None = None

    @property
    def days(self) -> int | None:
        if self.first is None or self.last is None:
            return None
        return (self.last - self.first).days + 1


def spans(trips: Iterable[Group]) -> dict[int, Span]:
    """group id → its `Span`, for the groups of kind trip among these. A date that is not set
    comes from the expenses that count per day, or from all when none does."""
    found = [g for g in trips if g.kind == GroupKind.TRIP]
    open_ended = [g.pk for g in found if g.trip_start is None or g.trip_end is None]
    rows: dict[int, list[tuple]] = defaultdict(list)
    if open_ended:
        # The last date decides for all rows with the same category and choice: an earlier one
        # can only add "before the start".
        for group_id, *facts in (
            Expense.objects.filter(group_id__in=open_ended)
            .order_by()
            .values("group_id", "category_id", "per_day")
            .annotate(first=Min("date"), last=Max("date"))
            .values_list("group_id", "category_id", "per_day", "first", "last")
        ):
            rows[group_id].append(tuple(facts))
    advance = advance_categories() if rows else set()
    return {g.pk: _span(g, rows[g.pk], advance) for g in found}


def _span(group: Group, rows: list[tuple], advance: Collection[int]) -> Span:
    start, end = group.trip_start, group.trip_end
    if start is not None and end is not None:
        return Span(start, end, end + DAY)
    if not rows:
        return Span(start, start)
    daily = [
        (first, last)
        for category_id, per_day, first, last in rows
        if advance_reason(last, category_id, per_day, start, advance) is None
    ]
    dates = daily or [(first, last) for _, _, first, last in rows]
    first = start or min(f for f, _ in dates)
    last = max(first, *(last for _, last in dates))
    if not daily:  # a flight and a hotel only: the trip is still to come
        return Span(first, last)
    quiet_since = max(first, *(last for *_, last in rows))
    return Span(first, last, quiet_since + FINISHED_AFTER)


# ---- reading ----


@dataclass(frozen=True)
class Item:
    """One expense, as one view counts it."""

    expense_id: int
    description: str
    date: datetime.date
    currency: str  # the one it was paid in
    reason: str | None  # why in advance; None = per day
    amount_cents: int  # everybody's shares
    cents: int


@dataclass(frozen=True)
class DayRow:
    date: datetime.date
    phase: str
    days_to_go: int | None
    days_left: int | None
    total_cents: int
    before_cents: int
    today_cents: int
    later_cents: int
    average_cents: int | None
    state: str | None = None
    can_spend_cents: int | None = None
    over_cents: int | None = None
    coming_days_cents: int | None = None
    plan_diff_cents: int | None = None
    budget_left_cents: int | None = None
    local: dict | None = None


@dataclass
class View:
    person_id: int | None  # a member; None = the whole group
    person_name: str | None
    mine: bool
    budget: TripBudget | None
    items: list[Item] = field(default_factory=list)


def phase_of(date: datetime.date, start: datetime.date | None, end: datetime.date | None) -> str:
    if start is None:
        return "none"
    if date < start:
        return "before"
    if end is None:
        return "open"
    return "running" if date <= end else "after"


def day_row(
    date: datetime.date,
    start: datetime.date | None,
    end: datetime.date | None,
    items: Iterable[Item],
    budget: int | None,
) -> DayRow:
    """The card of one date, as if nothing more is recorded."""
    advance = before = spent = later = 0
    for item in items:
        if item.reason is not None:
            advance += item.cents
        elif item.date < date:
            before += item.cents
        elif item.date == date:
            spent += item.cents
        else:
            later += item.cents
    total = advance + before + spent + later
    phase = phase_of(date, start, end)
    going = phase in ("running", "open")
    # Today is not over, so it is not in the average: a morning would pull it down.
    finished = (date - start).days if going and start else 0
    days_left = (end - date).days + 1 if phase == "running" and end else None
    found = {
        "date": date,
        "phase": phase,
        "days_to_go": (start - date).days if phase == "before" and start else None,
        "days_left": days_left,
        "total_cents": total,
        "before_cents": before,
        "today_cents": spent,
        "later_cents": later,
        "average_cents": div_half_even(before, finished) if finished else None,
    }
    if budget is None:
        return DayRow(**found)

    remaining = budget - total
    found["budget_left_cents"] = max(0, remaining)
    if remaining < 0:
        found |= {"state": "over_budget", "over_cents": -remaining}
    else:
        found["state"] = "ok"
        if phase == "before" and start and end:
            found["coming_days_cents"] = remaining // ((end - start).days + 1)
        elif days_left is not None:
            # Rounded down: the shares of all days together are never more than there is.
            can = (remaining + spent) // days_left - spent
            if can < 0:
                found |= {"state": "over_today", "over_cents": -can}
            else:
                found["can_spend_cents"] = can
            if days_left > 1:
                found["coming_days_cents"] = remaining // (days_left - 1)
    if days_left is not None and start and end and budget > advance:
        planned = div_half_even((budget - advance) * days_left, (end - start).days + 1)
        found["plan_diff_cents"] = remaining + spent - planned
    return DayRow(**found)


def _dates(now: datetime.datetime) -> list[datetime.date]:
    utc = now.astimezone(datetime.UTC)
    first, last = (utc + EARLIEST).date(), (utc + LATEST).date()
    return [first + i * DAY for i in range((last - first).days + DAYS_AHEAD + 1)]


def views_for(group: Group, me: Member) -> list[View]:
    """Everyone, me, and each person who shares a budget; with the budgets I may see."""
    budgets = {b.owner_id: b for b in visible(group, me.profile)}
    members = list(Member.objects.filter(group=group).order_by("id"))
    mine = View(me.id, me.display_name, True, budgets.get(me.profile_id) if me.profile_id else None)
    if len(members) == 1 and None not in budgets:
        return [mine]
    shared = [
        View(m.id, m.display_name, False, budgets[m.profile_id])
        for m in members
        if m.id != me.id and m.profile_id in budgets and m.profile_id is not None
    ]
    return [View(None, None, False, budgets.get(None)), mine, *shared]


def _fill(group: Group, views: list[View]) -> None:
    rows = analytics.rows_in_range(group, datetime.date.min, datetime.date.max, None).values_list(
        "expense_id",
        "expense__description",
        "expense__date",
        "expense__original_currency",
        "expense__category_id",
        "expense__per_day",
        "member_id",
        "cents",
    )
    found: dict[int, tuple] = {}
    shares: dict[int, dict[int, int]] = defaultdict(dict)
    for expense_id, *facts, member_id, cents in rows:
        found[expense_id] = tuple(facts)
        shares[expense_id][member_id] = cents
    advance = advance_categories()
    for expense_id, (description, date, currency, category_id, per_day) in sorted(found.items()):
        reason = advance_reason(date, category_id, per_day, group.trip_start, advance)
        whole = sum(shares[expense_id].values())
        for view in views:
            cents = whole if view.person_id is None else shares[expense_id].get(view.person_id, 0)
            view.items.append(Item(expense_id, description, date, currency, reason, whole, cents))


def items_of(group: Group) -> list[Item]:
    """Every expense of the group, as the card's "Everyone" counts it."""
    everyone = View(None, None, False, None)
    _fill(group, [everyone])
    return everyone.items


class _Local:
    """The currency paid in most often during the last days, and an amount in it."""

    def __init__(self, group: Group, items: list[Item], today: datetime.date) -> None:
        self.group, self.items, self.today = group, items, today
        self.rates: dict[str, rates.Rate | None] = {}

    def currency(self, date: datetime.date) -> str | None:
        used: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for item in self.items:
            if date - (LOCAL_DAYS - 1) * DAY <= item.date <= date:
                used[item.currency][0] += 1
                used[item.currency][1] += item.amount_cents
        if not used:
            return None
        found = min(used, key=lambda c: (-used[c][0], -used[c][1], c))
        return found if found != self.group.currency else None

    def amount(self, row: DayRow) -> dict | None:
        if row.phase not in ("running", "open"):
            return None
        shown = next(
            (c for c in (row.can_spend_cents, row.over_cents, row.average_cents) if c is not None),
            None,
        )
        currency = self.currency(row.date)
        if shown is None or currency is None:
            return None
        if currency not in self.rates:
            try:
                self.rates[currency] = rates.rate(self.today, self.group.currency, currency)
            except LedgerError:
                self.rates[currency] = None  # the second line is missing, never the card
        rate = self.rates[currency]
        if rate is None:
            return None
        return {"currency": currency, "cents": rates.convert_with_rate(shown, rate)}


def _budget_out(budget: TripBudget | None) -> dict | None:
    if budget is None:
        return None
    return {
        "id": budget.id,
        "amount_cents": budget.amount_cents,
        "visible_to_others": budget.visible_to_others,
    }


def _view_out(view: View, group: Group, dates: list[datetime.date], today: datetime.date) -> dict:
    local = _Local(group, view.items, today)
    advance = [i for i in view.items if i.reason is not None and i.cents > 0]
    advance.sort(key=lambda i: (-i.cents, i.date, i.expense_id))
    budget = view.budget.amount_cents if view.budget else None
    days = []
    for date in dates:
        row = day_row(date, group.trip_start, group.trip_end, view.items, budget)
        days.append({**vars(row), "local": local.amount(row)})
    return {
        "person_id": view.person_id,
        "person_name": view.person_name,
        "mine": view.mine,
        "budget": _budget_out(view.budget),
        "advance": {
            "cents": sum(i.cents for i in advance),
            "count": len(advance),
            "rows": [
                {
                    "expense_id": i.expense_id,
                    "description": i.description,
                    "date": i.date,
                    "cents": i.cents,
                    "reason": i.reason,
                }
                for i in advance[:ADVANCE_ROWS]
            ],
        },
        "days": days,
    }


def report(group: Group, me: Member, now: datetime.datetime | None = None) -> dict:
    """Everything the card shows, for each date a device can have. No views while nothing is set,
    or for a group that is not a trip: then there is no card."""
    now = now or timezone.now()
    trip = group.kind == GroupKind.TRIP
    found = {
        "currency": group.currency,
        "start_date": group.trip_start if trip else None,
        "end_date": group.trip_end if trip else None,
        "finished_from": None,
        "views": [],
    }
    if not trip:
        return found
    with one_moment():
        found["finished_from"] = spans([group])[group.pk].finished_from
        views = views_for(group, me)
        if group.trip_start is None and all(v.budget is None for v in views):
            return found
        _fill(group, views)
        dates, today = _dates(now), timezone.localdate(now)
        found["views"] = [_view_out(v, group, dates, today) for v in views]
    return found
