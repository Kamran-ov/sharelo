"""Who gets which push, and when (ticket 033). Sending itself is `accounts/push/webpush.py`.

Event pushes (expense added, payment) are queued with `transaction.on_commit`: a rolled-back
write sends nothing, and a push only ever points at a row that exists. Scheduled pushes
(weekly summary, budget alerts) are claimed in `NotificationSent` before sending, so a job that
runs twice, or two runs that overlap, send at most once per (profile, key).
"""

import datetime
import logging
from collections import Counter
from dataclasses import dataclass
from functools import partial

from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import NotificationSent, Profile, PushSubscription
from accounts.push import webpush
from ledger.errors import LedgerError
from ledger.models import (
    Budget,
    BudgetPeriod,
    Category,
    Expense,
    ExpensePayer,
    ExpenseSplit,
    Group,
    Member,
    RecurringRule,
    Settlement,
)
from ledger.services import budgets, home, insights, pay, tracked
from ledger.services.recurring_finder import PriceChange

logger = logging.getLogger(__name__)

PREFS = ("expenses", "payments", "weekly", "budgets", "prices", "reminders")


def format_cents(cents: int) -> str:
    """1234567 → "12,345.67", the app's display format (`frontend/src/lib/money.ts:formatMoney`).

    Integer arithmetic only: money is never divided into a float.
    """
    if cents < 0:
        raise ValueError(f"format_cents needs a non-negative amount, got {cents}")
    units, rest = divmod(cents, 100)
    return f"{units:,}.{rest:02d}"


@dataclass(frozen=True)
class Message:
    title: str
    body: str
    url: str
    tag: str

    def payload(self) -> dict:
        return {"title": self.title, "body": self.body, "url": self.url, "tag": self.tag}


def _subscribed(profile_ids, pref: str) -> list[int]:
    """Of `profile_ids`, those with `pref` on and at least one device."""
    with_device = PushSubscription.objects.filter(profile_id__in=profile_ids).values("profile_id")
    return list(
        Profile.objects.filter(id__in=profile_ids, **{f"notify_{pref}": True})
        .filter(id__in=with_device)
        .values_list("id", flat=True)
    )


def _push_to(profile_ids, message: Message, delivered: set[int] | None = None) -> int:
    """Push to every device; returns pushes sent. `delivered` collects, as each send returns,
    the profiles with at least one device that took it."""
    sent = 0
    # One device after another: worst case N × PUSH_TIMEOUT_SECONDS, fine for a household.
    for sub in PushSubscription.objects.filter(profile_id__in=profile_ids).order_by("id"):
        if webpush.send(sub, message.payload()) is webpush.Outcome.SENT:
            sent += 1
            if delivered is not None:
                delivered.add(sub.profile_id)
    return sent


def deliver(profile_ids, pref: str, message: Message) -> int:
    """Send `message` to every device of the profiles that want `pref`; returns pushes sent."""
    return _push_to(_subscribed(profile_ids, pref), message)


# ---- events ----


def _others(group: Group, actor: Member | None, also: set[int] | None = None) -> list[int]:
    """Profiles of the group's members (or of `also` member ids), never the actor's."""
    members = Member.objects.filter(group=group, profile__isnull=False)
    if also is not None:
        members = members.filter(id__in=also)
    if actor is not None and actor.profile_id is not None:
        members = members.exclude(profile_id=actor.profile_id)
    return list(members.values_list("profile_id", flat=True))


def notify_expense_added(expense: Expense, actor: Member) -> None:
    """After commit: every other profile in the group hears "<actor> added <what> <amount>"."""
    recipients = _others(expense.group, actor)
    if not recipients:
        return
    message = Message(
        title=expense.group.name,
        body=f"{actor.display_name} added {expense.description} "
        f"{format_cents(expense.amount_cents)}",
        url=f"/g/{expense.group_id}/expenses#expense-{expense.id}",
        tag=f"expense-{expense.id}",
    )
    transaction.on_commit(lambda: deliver(recipients, "expenses", message))


def notify_settlement(settlement: Settlement, actor: Member) -> None:
    """After commit: the payer and the receiver hear about it, except whoever recorded it."""
    recipients = _others(
        settlement.group, actor, also={settlement.from_member_id, settlement.to_member_id}
    )
    if not recipients:
        return
    paid = (
        f"{settlement.from_member.display_name} paid {settlement.to_member.display_name} "
        f"{format_cents(settlement.amount_cents)}"
    )
    involved = actor.id in (settlement.from_member_id, settlement.to_member_id)
    message = Message(
        title=settlement.group.name,
        body=paid if involved else f"{actor.display_name} recorded: {paid}",
        url=f"/g/{settlement.group_id}/balances",
        tag=f"settlement-{settlement.id}",
    )
    transaction.on_commit(lambda: deliver(recipients, "payments", message))


def notify_rules_paused(rules: list[RecurringRule], actor: Member | None = None) -> None:
    """After commit: the others hear that rules stopped because somebody's access ended (076). One
    push per group and person, however many rules; no actor when the daily job did it."""
    by_person: dict[tuple[int, int], list[RecurringRule]] = {}
    for rule in rules:
        assert rule.paused_for_id is not None
        by_person.setdefault((rule.group_id, rule.paused_for_id), []).append(rule)
    for (group_id, member_id), paused in by_person.items():
        first, more = paused[0], len(paused) - 1
        recipients = _others(first.group, actor)
        if not recipients:
            continue
        assert first.paused_for is not None
        what = f"{first.description} and {more} more are" if more else f"{first.description} is"
        message = Message(
            title=first.group.name,
            body=f"{what} paused: {first.paused_for.display_name} no longer has access",
            url=f"/g/{group_id}/recurring",
            tag=f"rules-paused-{member_id}",
        )
        transaction.on_commit(partial(deliver, recipients, "expenses", message))


# ---- a reminder to pay (083) ----

REMIND_EVERY = datetime.timedelta(hours=72)


def _claim_again(profile_id: int, key: str, now: datetime.datetime) -> bool:
    """Takes `key` when it was never taken or its last time is 72 hours ago. One statement, so of
    two people who remind at the same moment one gets it."""
    table = NotificationSent._meta.db_table
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {table} AS t (profile_id, key, created_at) "  # noqa: S608 (table is ours)
            "VALUES (%s, %s, %s) ON CONFLICT (profile_id, key) "
            "DO UPDATE SET created_at = EXCLUDED.created_at WHERE t.created_at <= %s "
            "RETURNING t.id",
            [profile_id, key, now, now - REMIND_EVERY],
        )
        return cursor.fetchone() is not None


def _day(at: datetime.datetime) -> str:
    return f"{at.day} {at:%b}"


def remind(group: Group, viewer: Member, member_id: int) -> bool:
    """Push "still open" to somebody who owes the viewer; False when it reached no device. At most
    one per person and group in 72 hours, whoever sends it."""
    debtor = pay.other_member(group, member_id)
    cents = pay.owed(group, debtor, viewer.pk)
    if cents is None:
        raise LedgerError(
            "no_debt", f"{debtor.display_name} doesn't owe you anything in this group."
        )
    wanted = _subscribed([debtor.profile_id], "reminders") if debtor.profile_id else []
    if not wanted:
        return False
    message = Message(
        title=group.name,
        body=f"{viewer.display_name} reminds you: {format_cents(cents)} {group.currency} is open",
        url=f"/g/{group.id}/balances",
        tag=f"remind-{group.id}",
    )
    key, now = f"remind:{group.id}", timezone.now()
    if not _claim_again(wanted[0], key, now):
        last = NotificationSent.objects.get(profile_id=wanted[0], key=key).created_at
        since, until = timezone.localtime(last), timezone.localtime(last + REMIND_EVERY)
        raise LedgerError(
            "reminded_recently",
            f"{debtor.display_name} was already reminded on {_day(since)}. "
            f"You can send the next one from {_day(until)}, {until:%H:%M}.",
        )
    delivered: set[int] = set()
    try:
        _push_to(wanted, message, delivered)
    finally:
        if not delivered:
            # Back to how it was: a row this one replaced was too old to count anyway.
            NotificationSent.objects.filter(profile_id=wanted[0], key=key, created_at=now).delete()
    return bool(delivered)


# ---- scheduled ----


def claim(pairs: list[tuple[int, str]]) -> set[tuple[int, str]]:
    """Insert (profile, key) claims; returns exactly the pairs THIS statement inserted.

    `ON CONFLICT DO NOTHING RETURNING` reports only rows it wrote, and a concurrent run's
    conflicting insert waits for ours and then skips, so two overlapping runs never both win.
    """
    if not pairs:
        return set()
    table = NotificationSent._meta.db_table
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {table} (profile_id, key, created_at) "  # noqa: S608 (table is ours)
            "SELECT p, k, %s FROM unnest(%s::bigint[], %s::text[]) AS t(p, k) "
            "ON CONFLICT (profile_id, key) DO NOTHING RETURNING profile_id, key",
            [timezone.now(), [p for p, _ in pairs], [k for _, k in pairs]],
        )
        return {(p, k) for p, k in cursor.fetchall()}


def release(pairs: set[tuple[int, str]]) -> None:
    """Delete these claims: what they recorded as sent never reached a device."""
    if not pairs:
        return
    profiles, keys = zip(*sorted(pairs), strict=True)
    table = NotificationSent._meta.db_table
    with connection.cursor() as cursor:
        cursor.execute(
            f"DELETE FROM {table} WHERE (profile_id, key) IN "  # noqa: S608 (table is ours)
            "(SELECT * FROM unnest(%s::bigint[], %s::text[]))",
            [list(profiles), list(keys)],
        )


def _send_claimed(profile_ids: list[int], key: str, message: Message, extra: str = "") -> int:
    """Claim `key` (and `extra`, if given) for each profile; send only to those that won `key`.

    The message is built before this is called, so nothing that can raise sits between the claim
    and the push. A winner none of whose devices took the push gets its claims back (only the
    ones THIS call inserted), so the next run retries instead of recording a lie (044 class 11).
    No transaction wraps the push: a rollback can never remove a claim whose push went out.
    """
    pairs = [(p, key) for p in profile_ids] + ([(p, extra) for p in profile_ids] if extra else [])
    won = claim(pairs)
    winners = sorted({p for p, k in won if k == key})
    delivered: set[int] = set()
    try:
        return _push_to(winners, message, delivered)
    finally:
        release({(p, k) for p, k in won if p not in delivered})


def week_before(today: datetime.date) -> tuple[datetime.date, datetime.date]:
    """The Monday..Sunday that ended before `today`'s week."""
    monday = today - datetime.timedelta(days=today.weekday())
    return monday - datetime.timedelta(days=7), monday - datetime.timedelta(days=1)


def weekly_key(sunday: datetime.date) -> str:
    year, week, _ = sunday.isocalendar()
    return f"weekly:{year}-W{week:02d}"


STATE_WORDS = (("ok", "ok"), ("warning", "almost used"), ("over", "over"))


def weekly_message(main: Group, today: datetime.date, viewer: Profile) -> Message:
    """Last week's Home figures as this person's Insights show them (063; trips spread)."""
    monday, sunday = week_before(today)
    scope = insights.Scope(main, home=True, trips="spread", viewer=viewer)
    total = insights.total(scope, monday, sunday)
    parts = [f"Last week {format_cents(total)}"]
    by_category = home.home_spending_by_category(
        main, monday, sunday, "spread", level=1, viewer=viewer
    )
    positive = [(cents, key) for key, cents in by_category.items() if cents > 0]
    if positive:
        cents, key = min(positive, key=lambda t: (-t[0], t[1]))
        name = Category.objects.get(pk=key).name
        parts.append(f"most on {name} {format_cents(cents)}")
    # The month of the summarised Sunday: on Monday the 1st, last month is the one that ended.
    rows = budgets.budget_status(main, sunday, sunday, viewer=viewer)
    states = Counter(s.state for s in budgets.concerning(rows))
    if states:
        parts.append("budgets: " + ", ".join(f"{states[s]} {w}" for s, w in STATE_WORDS))
    return Message(
        title=f"Your week in {main.name}",
        body=" · ".join(parts),
        url=f"/g/{main.id}/insights",
        tag=weekly_key(sunday),
    )


# Monday sends; Tuesday is the one retry for whoever Monday's run did not reach (its claim was
# released, or there was no run). `week_before(Tuesday)` is Monday's week: same key, same body.
WEEKLY_DAYS = (0, 1)


class Failures:
    """Groups a scheduled pass could not handle: (pass, group id, code). The pass goes on."""

    def __init__(self) -> None:
        self.items: list[tuple[str, int, str]] = []

    def add(self, job: str, group: Group, exc: Exception) -> None:
        code = getattr(exc, "code", type(exc).__name__)
        logger.exception("%s failed for group %s (%s)", job, group.id, code)
        self.items.append((job, group.id, code))


def send_weekly_summaries(today: datetime.date, failures: Failures | None = None) -> int:
    if today.weekday() not in WEEKLY_DAYS:
        return 0
    failures = failures if failures is not None else Failures()
    _, sunday = week_before(today)
    key = weekly_key(sunday)
    by_main: dict[int, list[int]] = {}
    candidates = Profile.objects.filter(main_group__isnull=False).values_list("id", "main_group_id")
    for profile_id, main_id in candidates:
        by_main.setdefault(main_id, []).append(profile_id)
    sent = 0
    for main in Group.objects.filter(id__in=by_main).order_by("id"):
        try:
            # No device = no claim, so subscribing on Tuesday still gets last week's summary.
            wanted = _subscribed(by_main[main.id], "weekly")
            if not wanted:
                continue
            # Per person (063): partners can have linked different groups. Every message is
            # built before the first claim.
            messages = [
                (p.id, weekly_message(main, today, p))
                for p in Profile.objects.filter(id__in=wanted).order_by("id")
            ]
            for profile_id, message in messages:
                sent += _send_claimed([profile_id], key, message)
        except Exception as exc:  # one group's failure must not cost every later group its push
            failures.add("weekly", main, exc)
    return sent


def budget_message(main: Group, status: budgets.BudgetStatus) -> Message:
    """The real figures, as Insights shows them, also when they are announced as a warning."""
    name = f"Your budget, {status.category_label}" if status.mine else status.category_label
    year = f" for {status.period_from.year}" if status.period == BudgetPeriod.YEARLY else ""
    if status.state == "over":
        title = "Over budget"
        body = f"{name} is over budget{year} by {format_cents(status.over_by_cents)}"
    else:
        title = "Budget almost used"
        share = (status.percent_tenths or 0) // 10
        body = f"{name}: {share}% of {format_cents(status.available_cents)}{year} used"
    if status.carried_cents:
        before = status.period_from - datetime.timedelta(days=1)
        body += (
            f" (limit {format_cents(status.limit_cents)}, "
            f"{signed_cents(status.carried_cents)} carried from {before:%B})"
        )
    return Message(
        title=title, body=body, url=f"/g/{main.id}/insights", tag=f"budget-{status.budget_id}"
    )


def send_budget_alerts(today: datetime.date, failures: Failures | None = None) -> int:
    failures = failures if failures is not None else Failures()
    month = budgets.month_start(today)
    sent = 0
    main_ids = Budget.objects.values_list("group_id", flat=True).distinct()
    for main in Group.objects.filter(id__in=main_ids).order_by("id"):
        try:
            sent += _budget_alerts_for(main, month, today)
        except Exception as exc:  # one group's failure must not cost every later group its alert
            failures.add("budgets", main, exc)
    return sent


def _budget_alerts_for(main: Group, month: datetime.date, today: datetime.date) -> int:
    profile_ids = list(Profile.objects.filter(main_group=main).values_list("id", flat=True))
    # No device = no claim: a person who subscribes mid-month still gets that month's alert.
    wanted = _subscribed(profile_ids, "budgets")
    if not wanted:
        return 0
    # Compute every message first: nothing that can raise may run after a claim. Per person
    # (063): "spent" is that person's Home, which their partner's can differ from.
    sends: list[tuple[int, str, str, Message]] = []
    for viewer in Profile.objects.filter(id__in=wanted).order_by("id"):
        for alert in budgets.alerts(main, month, today, viewer=viewer):
            status = alert.status
            yearly = status.period == BudgetPeriod.YEARLY
            base = f"budget:{status.budget_id}:{status.period_from:{'%Y' if yearly else '%Y-%m'}}"
            warning, over = f"{base}:warning", f"{base}:over"
            message = budget_message(main, status)
            if alert.level == "over":
                # Claims warning too: straight past 100 % is one alert, and a dip back to
                # warning later in the period sends nothing.
                sends.append((viewer.id, over, warning, message))
            elif status.state == "over":
                # A late import made it over; only "almost used" may be announced (071). The text
                # says over, as the screen does, so it claims over too: said once per period.
                # Whoever had the warning already gets nothing, and keeps "over" for later.
                sends.append((viewer.id, warning, over, message))
            else:
                sends.append((viewer.id, warning, "", message))
    return sum(
        _send_claimed([profile_id], key, message, extra=extra)
        for profile_id, key, extra, message in sends
    )


# A price change is news for this many days after its expense was ENTERED; the daily pass retries
# inside them. Older ones are never announced to a device that signs up later.
PRICE_NEWS_DAYS = 7


def signed_cents(cents: int) -> str:
    """+24.00 / −24.00 (U+2212), as `frontend/src/lib/money.ts` writes a minus."""
    return ("\u2212" if cents < 0 else "+") + format_cents(abs(cents))


def price_message(
    group: Group, item: tracked.Tracked, change: PriceChange, today: datetime.date
) -> Message:
    """Same words as `frontend/src/lib/subscriptions.ts:priceChangeText`."""
    code = f" {item.answer.currency}" if item.answer.currency != group.currency else ""
    since = f"{change.since:%B}" + (
        f" {change.since.year}" if change.since.year != today.year else ""
    )
    return Message(
        title=group.name,
        body=f"{item.label}: {format_cents(change.old_cents)} → {format_cents(change.new_cents)}"
        f"{code} since {since}, {signed_cents(change.per_year_cents)}{code} a year",
        url=f"/g/{group.id}/recurring#sub-{item.answer.id}",
        tag=f"price-{item.answer.id}",
    )


def _price_changes_for(group: Group, today: datetime.date) -> int:
    changes = tracked.price_changes(group, today)
    entered = dict(
        Expense.objects.filter(pk__in=[c.payment_id for _, c in changes]).values_list(
            "id", "created_at"
        )
    )
    # Every message is built before the first claim (044).
    sends: list[tuple[list[int], str, Message]] = []
    for item, change in changes:
        at = entered[change.payment_id]
        news = (today - timezone.localtime(at).date()).days <= PRICE_NEWS_DAYS
        if not news or at <= item.answer.created_at or item.series is None:
            continue
        newest = item.series.newest.id
        people = Profile.objects.filter(
            Q(id__in=_profiles_of(ExpenseSplit, newest, owed_cents__gt=0))
            | Q(id__in=_profiles_of(ExpensePayer, newest, paid_cents__gt=0))
        )
        key = f"price:{item.answer.id}:{change.old_cents}:{change.new_cents}:{change.since:%Y-%m}"
        wanted = _subscribed(list(people.values_list("id", flat=True)), "prices")
        sends.append((wanted, key, price_message(group, item, change, today)))
    return sum(_send_claimed(wanted, key, message) for wanted, key, message in sends if wanted)


def send_backup_alarm(problems: list[str], today: datetime.date) -> int:
    """068: one push a day to every superuser with a device while a problem lasts. No setting
    turns it off; a day on which no device took it is tried again the next day."""
    if not problems:
        return 0
    operators = Profile.objects.filter(user__is_superuser=True, user__is_active=True)
    message = Message(
        title="Backup problem",
        body=" · ".join(problems),
        url="/admin/health/",
        tag="backup",
    )
    return _send_claimed(
        list(operators.values_list("id", flat=True)), f"backup:{today:%Y-%m-%d}", message
    )


def _profiles_of(model, expense_id: int, **having):
    rows = model.objects.filter(expense_id=expense_id, member__profile__isnull=False, **having)
    return rows.values("member__profile_id")


def send_price_changes(today: datetime.date, failures: Failures | None = None) -> int:
    failures = failures if failures is not None else Failures()
    sent = 0
    for group in Group.objects.filter(id__in=tracked.tracked_group_ids()).order_by("id"):
        try:
            sent += _price_changes_for(group, today)
        except Exception as exc:  # one group's failure must not cost every later group its push
            failures.add("prices", group, exc)
    return sent
