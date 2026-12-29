"""Found and tracked subscriptions of a group (ticket 066, ADR 023).

Reads the group's expenses, asks `recurring_finder`, and stores only a person's answer. Every
figure is computed per read. `counted` is the one place that says which tracked payments are in
the yearly total; `subscriptions.subscriptions` adds them to the rules.
"""

import datetime
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from django.db import transaction
from django.utils import timezone

from ledger.errors import LedgerError
from ledger.models import (
    AnswerStatus,
    Expense,
    ExpensePayer,
    ExpenseSplit,
    Frequency,
    Group,
    Member,
    MerchantMemory,
    PaymentCadence,
    RecurringRule,
    Source,
    SplitType,
    SubscriptionAnswer,
)
from ledger.services import recurring
from ledger.services import recurring_finder as finder
from ledger.services.descriptions import split_of
from ledger.services.merchants import merchant_key
from ledger.services.recurring_finder import Anchor, Payment, Series
from ledger.services.sharing import sharing_ids
from ledger.services.splits import named_ids

BANK_SOURCES = (Source.BANK, Source.REVOLUT, Source.WISE)
# "Arrives with your bank import" when one of this many newest payments did.
BANK_LOOKBACK = 3
ACTIONS = ("track", "dismiss")

Shop = tuple[int, str, str]  # group, merchant key, original currency
Pool = dict[Shop, list[Payment]]


@dataclass
class Tracked:
    answer: SubscriptionAnswer
    label: str
    series: Series | None  # None: no payment is left
    covered_by: RecurringRule | None = None


@dataclass
class Suggestion:
    key: str
    label: str
    series: Series
    covered_by: RecurringRule | None = None

    @property
    def expense_id(self) -> int:
        """Names the suggestion: its newest payment."""
        return self.series.newest.id


@dataclass
class Overview:
    suggestions: list[Suggestion]
    tracked: list[Tracked]
    dismissed: list[SubscriptionAnswer]


def _payments(group_ids: Collection[int], keys: Collection[str] | None = None) -> Pool:
    """Live expenses no rule created, by shop. One query."""
    rows = Expense.objects.filter(
        group_id__in=list(group_ids), recurring_rule__isnull=True
    ).exclude(merchant_key="")
    if keys is not None:
        rows = rows.filter(merchant_key__in=list(keys))
    pool: Pool = {}
    for group_id, key, pk, date, cents, currency, group_cents in rows.order_by().values_list(
        "group_id",
        "merchant_key",
        "id",
        "date",
        "original_amount_cents",
        "original_currency",
        "amount_cents",
    ):
        pool.setdefault((group_id, key, currency), []).append(
            Payment(pk, date, cents, currency, key, group_cents)
        )
    return pool


def _answers(group_ids: Collection[int]) -> list[SubscriptionAnswer]:
    """Live answers; one whose rule was deleted no longer says anything."""
    rows = SubscriptionAnswer.objects.filter(group_id__in=list(group_ids))
    found = rows.select_related("rule", "group").order_by("id")
    return [a for a in found if a.rule is None or a.rule.deleted_at is None]


def _follow(pool: Pool, answers: Iterable[SubscriptionAnswer]) -> dict[int, Series]:
    """answer id → its payments; answers of one shop are followed together."""
    anchors: dict[Shop, list[Anchor]] = {}
    for a in answers:
        if a.status == AnswerStatus.DISMISSED:
            continue
        assert a.first_date is not None and a.first_cents is not None  # check constraint
        shop = (a.group_id, a.merchant_key, a.currency)
        anchors.setdefault(shop, []).append(Anchor(a.id, a.frequency, a.first_date, a.first_cents))
    out: dict[int, Series] = {}
    for shop, found in anchors.items():
        out.update(finder.follow(pool.get(shop, []), found))
    return {pk: series for pk, series in out.items() if series.prices}


def _labels(ids: Iterable[int]) -> dict[int, str]:
    return dict(Expense.objects.filter(pk__in=list(ids)).values_list("id", "description"))


def _cover(
    items: Iterable[tuple[int, str, Tracked | Suggestion]], rules: list[RecurringRule]
) -> list[RecurringRule]:
    """Mark the items a typed rule stands for; one rule, one item, closest amount first.
    `items` are (group, merchant key, item). Returns the rules left over."""
    by_shop: dict[tuple[int, str], list[RecurringRule]] = {}
    for rule in rules:
        by_shop.setdefault((rule.group_id, merchant_key(rule.description)), []).append(rule)
    pairs = []
    for n, (group_id, key, item) in enumerate(items):
        if item.series is None:
            continue
        for rule in by_shop.get((group_id, key), []):
            if finder.covers(
                item.series, rule.frequency, rule.month, rule.day_of_month, rule.amount_cents
            ):
                off = abs(rule.amount_cents - item.series.newest.group_cents)
                pairs.append((off, rule.id, n, rule, item))
    used: set[int] = set()
    for _, rule_id, _, rule, item in sorted(pairs, key=lambda p: p[:3]):
        if rule_id not in used and item.covered_by is None:
            item.covered_by = rule
            used.add(rule_id)
    return [r for r in rules if r.id not in used]


def _tracked(
    answers: list[SubscriptionAnswer], pool: Pool, rules: list[RecurringRule]
) -> tuple[list[Tracked], list[RecurringRule], set[int]]:
    """Tracked items with their payments and covers, the rules left over, the payments taken."""
    series = _follow(pool, answers)
    mine = [a for a in answers if a.status == AnswerStatus.TRACKED]
    labels = _labels(series[a.id].newest.id for a in mine if a.id in series)
    items = [
        Tracked(a, labels[series[a.id].newest.id], series[a.id])
        if a.id in series
        else Tracked(a, a.label, None)
        for a in mine
    ]
    # A rule made from an answer already stands for that answer's payments.
    linked = {a.rule_id for a in answers if a.rule_id is not None}
    free = [r for r in rules if r.id not in linked]
    left = _cover([(t.answer.group_id, t.answer.merchant_key, t) for t in items], free)
    taken = {p.id for s in series.values() for p in s.payments}
    return items, left, taken


def counted(
    group_ids: Collection[int], rules: list[RecurringRule], today: datetime.date
) -> list[Tracked]:
    """The tracked payments in the yearly total: not stopped, and no active rule stands for them.
    One query when nothing is tracked."""
    answers = _answers(group_ids)
    if not any(a.status == AnswerStatus.TRACKED for a in answers):
        return []
    keys = {a.merchant_key for a in answers if a.status != AnswerStatus.DISMISSED}
    items, _, _ = _tracked(answers, _payments({a.group_id for a in answers}, keys), rules)
    return [
        t
        for t in items
        if t.series is not None and t.covered_by is None and not finder.stopped(t.series, today)
    ]


@dataclass(frozen=True)
class Waiting:
    """A bank row its uploader has not decided yet (080), as the payment it will be."""

    payment: Payment
    group_id: int
    uploader: int  # member id
    group_cents: int | None  # None: no rate for its currency on its date


def _waiting(group_ids: Collection[int], uploaders: Mapping[int, Member]) -> list[Waiting]:
    # The importers app sits on top of the ledger, so it is imported late (as in purge_order).
    from importers.banks.review import waiting_payments

    return [
        w
        for group_id in sorted(set(group_ids) & set(uploaders))
        for w in waiting_payments(uploaders[group_id])
    ]


def scheduled(
    group_ids: Collection[int],
    rules: list[RecurringRule],
    today: datetime.date,
    uploaders: Mapping[int, Member],
) -> tuple[list[tuple[Tracked, Series]], dict[int, Waiting]]:
    """What `counted` counts, each with its payments INCLUDING the waiting bank rows of
    `uploaders` (group id → that person's member), and those rows by payment id (080).

    A waiting payment has arrived, so its series is not stopped and its next date comes after it.
    Recorded payments win: a row close to one of them is that payment, or another person's
    purchase, and joins nothing. Which rule covers what is asked of recorded payments only.
    """
    answers = _answers(group_ids)
    if not any(a.status == AnswerStatus.TRACKED for a in answers):
        return [], {}
    keys = {a.merchant_key for a in answers if a.status != AnswerStatus.DISMISSED}
    pool = _payments({a.group_id for a in answers}, keys)
    items, _, _ = _tracked(answers, pool, rules)
    recorded = _follow(pool, answers)
    shops: dict[Shop, list[Series]] = {}
    for a in answers:
        if a.id in recorded:
            shops.setdefault((a.group_id, a.merchant_key, a.currency), []).append(recorded[a.id])
    joined = {shop: list(payments) for shop, payments in pool.items()}
    rows: dict[int, Waiting] = {}
    for w in _waiting({a.group_id for a in answers if a.status == AnswerStatus.TRACKED}, uploaders):
        shop = (w.group_id, w.payment.key, w.payment.currency)
        if shop not in shops or any(
            abs((p.date - w.payment.date).days) < finder.CADENCES[s.frequency].min_gap
            and finder._near(p.cents, w.payment.cents)
            for s in shops[shop]
            for p in s.payments
        ):
            continue
        joined.setdefault(shop, []).append(w.payment)
        rows[w.payment.id] = w
    series = _follow(joined, answers) if rows else recorded
    return [
        (t, series[t.answer.id])
        for t in items
        if t.series is not None
        and t.covered_by is None
        and not finder.stopped(series[t.answer.id], today)
    ], rows


Parts = dict[int, dict[int, int]]


def yearly_parts(items: Collection[Tracked]) -> tuple[Parts, Parts]:
    """answer id → {member: owed a year} and {member: paid a year}, from the newest payment."""
    newest = {t.series.newest.id: t.answer for t in items if t.series is not None}

    def read(model, column: str) -> Parts:
        out: Parts = {}
        rows = model.objects.filter(expense_id__in=list(newest))
        for expense_id, member_id, cents in rows.values_list("expense_id", "member_id", column):
            answer_ = newest[expense_id]
            times = finder.CADENCES[answer_.frequency].per_year
            out.setdefault(answer_.id, {})[member_id] = cents * times
        return out

    if not newest:
        return {}, {}
    return read(ExpenseSplit, "owed_cents"), read(ExpensePayer, "paid_cents")


def _yearly(series: Series) -> int:
    return series.newest.group_cents * finder.CADENCES[series.frequency].per_year


def _find(
    group_ids: Collection[int],
    rules: list[RecurringRule],
    today: datetime.date,
    keys: Collection[str] | None = None,
) -> tuple[list[SubscriptionAnswer], list[Tracked], list[tuple[int, Suggestion]], set[int]]:
    """The answers, the tracked payments, what else repeats (group id, suggestion; one a rule
    stands for is marked), and the payments the answers already explain."""
    pool = _payments(group_ids, keys)
    answers = _answers(group_ids)
    items, rules_left, taken = _tracked(answers, pool, rules)
    never = {(a.group_id, a.merchant_key) for a in answers if a.status == AnswerStatus.DISMISSED}
    found: list[tuple[int, Suggestion]] = []
    for (group_id, key, _), payments in pool.items():
        if (group_id, key) in never:
            continue
        rest = [p for p in payments if p.id not in taken]
        anchors = [
            Anchor(n, frequency, first.date, first.cents)
            for n, (frequency, first) in enumerate(finder.find(rest, today))
        ]
        for series in finder.follow(rest, anchors).values():
            if series.prices and not finder.stopped(series, today):
                found.append((group_id, Suggestion(key, "", series)))
    _cover([(group_id, s.key, s) for group_id, s in found], rules_left)
    labels = _labels(s.expense_id for _, s in found if s.covered_by is None)
    for _, s in found:
        s.label = labels.get(s.expense_id, "")
    return answers, items, found, taken


def overview(group: Group, rules: list[RecurringRule], today: datetime.date) -> Overview:
    """Everything the Recurring page shows besides the rules. `rules` are the active ones."""
    answers, items, everything, _ = _find([group.id], rules, today)
    dismissed = [a for a in answers if a.status == AnswerStatus.DISMISSED]
    found = [s for _, s in everything if s.covered_by is None]
    found.sort(key=lambda s: (-_yearly(s.series), s.expense_id))
    items.sort(key=lambda t: (-_yearly(t.series) if t.series else 0, t.answer.id))
    return Overview(found, items, dismissed)


def recurring_payments(
    group_ids: Collection[int],
    keys: Collection[str],
    rules: list[RecurringRule],
    today: datetime.date,
) -> tuple[set[int], list[tuple[int, Suggestion]]]:
    """For the shops `keys` (080): the ids of every payment that belongs to something recurring,
    whether tracked, turned into a rule, covered by one or only found; and the found ones nobody
    has answered yet, as (group id, suggestion)."""
    if not keys:
        return set(), []
    _, _, found, taken = _find(group_ids, rules, today, keys)
    ids = taken | {p.id for _, s in found for p in s.series.payments}
    open_ones = [(g, s) for g, s in found if s.covered_by is None]
    return ids, sorted(open_ones, key=lambda x: (x[0], -_yearly(x[1].series), x[1].expense_id))


# ---- rows for the API ----


def _bank_ids(ids: Collection[int]) -> set[int]:
    """Which of these expenses came from a bank file, or are linked to one of its rows."""
    # The importers app sits on top of the ledger, so it is imported late (as in purge_order).
    from importers.models import BankDirection, BankRowStatus, PendingBankRow

    imported = Expense.objects.filter(pk__in=list(ids), source__in=BANK_SOURCES)
    linked = PendingBankRow.objects.filter(
        expense_id__in=list(ids), status=BankRowStatus.LINKED, direction=BankDirection.OUT
    )
    return {*imported.values_list("id", flat=True), *linked.values_list("expense_id", flat=True)}


def _rule_draft(
    series: Series,
    expense: Expense,
    member_ids: list[int],
    memory: MerchantMemory | None,
    today: datetime.date,
) -> dict[str, Any] | None:
    """The rule form's first values; None for weekly, which rules cannot do."""
    if series.frequency == PaymentCadence.WEEKLY:
        return None
    payer, split_type, params = split_of(expense, member_ids, memory)
    if not named_ids(split_type, params) <= set(member_ids):
        split_type, params = SplitType.EQUAL.value, {}  # named somebody without access (076)
    month, day = finder.usual_day(series)
    yearly = series.frequency == PaymentCadence.YEARLY
    shape = RecurringRule(
        frequency=Frequency.YEARLY if yearly else Frequency.MONTHLY,
        day_of_month=day,
        month=month if yearly else None,
    )
    # After today, and not for an interval that is paid already (a payment a few days early):
    # saving the rule must never record a payment a second time.
    gap = datetime.timedelta(days=finder.CADENCES[series.frequency].min_gap - 1)
    start = recurring.next_occurrence(max(today, series.newest.date + gap), shape)
    return {
        "description": expense.description,
        "amount_cents": expense.amount_cents,
        "payer": payer if payer in member_ids else None,
        "split_type": split_type,
        "split_params": params,
        "category": expense.category_id,
        "frequency": shape.frequency,
        "day_of_month": day,
        "month": shape.month,
        "start_date": start,
    }


def _default(series: Series, by_bank: bool, currency: str) -> tuple[str, str]:
    """(action, reason): what is offered first, and why it is not a rule."""
    if by_bank:
        return "track", "bank"
    if series.frequency == PaymentCadence.WEEKLY:
        return "track", "weekly"
    if series.newest.currency != currency:
        return "track", "foreign"
    return "rule", ""


_NO_PAYMENT = {
    "amount_cents": None,
    "group_amount_cents": None,
    "last_date": None,
    "next_date": None,
    "per_year_cents": 0,
    "count": 0,
    "by_bank": False,
    "rule_draft": None,
}


def report(group: Group, rules: list[RecurringRule], today: datetime.date) -> dict[str, Any]:
    """`GET groups/{id}/subscriptions/`."""
    found = overview(group, rules, today)
    every = [s.series for s in found.suggestions]
    every += [t.series for t in found.tracked if t.series is not None]
    bank = _bank_ids({p.id for s in every for p in s.payments[-BANK_LOOKBACK:]})
    rows = Expense.objects.filter(pk__in=[s.newest.id for s in every])
    newest = {e.id: e for e in rows.prefetch_related("payers", "splits")}
    memories = MerchantMemory.objects.filter(
        group=group, merchant_key__in={s.newest.key for s in every}
    )
    memory = {m.merchant_key: m for m in memories}
    member_ids = sharing_ids(group)

    def facts(series: Series) -> dict[str, Any]:
        p = series.newest
        return {
            "frequency": series.frequency,
            "amount_cents": p.cents,
            "currency": p.currency,
            "group_amount_cents": p.group_cents,
            "last_date": p.date,
            "next_date": finder.next_date(series),
            "per_year_cents": _yearly(series),
            "count": len(series.payments),
            "by_bank": any(q.id in bank for q in series.payments[-BANK_LOOKBACK:]),
            "rule_draft": _rule_draft(series, newest[p.id], member_ids, memory.get(p.key), today),
        }

    def suggestion_row(s: Suggestion) -> dict[str, Any]:
        row = facts(s.series)
        action, reason = _default(s.series, row["by_bank"], group.currency)
        return {
            "label": s.label,
            "expense": s.expense_id,
            "default_action": action,
            "reason": reason,
            **row,
        }

    def tracked_row(t: Tracked) -> dict[str, Any]:
        row = (
            {**_NO_PAYMENT, "frequency": t.answer.frequency, "currency": t.answer.currency}
            if t.series is None
            else facts(t.series)
        )
        change = finder.price_change(t.series, today) if t.series is not None else None
        rule = t.covered_by
        return {
            "id": t.answer.id,
            "label": t.label,
            "stopped": t.series is None or finder.stopped(t.series, today),
            "price_change": change
            and {
                "old_cents": change.old_cents,
                "new_cents": change.new_cents,
                "since": change.since,
                "per_year_cents": change.per_year_cents,
            },
            "counted_by_rule": rule
            and {
                "id": rule.id,
                "description": rule.description,
                "amount_cents": rule.amount_cents,
            },
            **row,
        }

    return {
        "currency": group.currency,
        "suggestions": [suggestion_row(s) for s in found.suggestions],
        "tracked": [tracked_row(t) for t in found.tracked],
        "dismissed": [{"id": a.id, "label": a.label} for a in found.dismissed],
    }


# ---- answers ----


def _lock(group: Group) -> None:
    """Two people answering at once wait here, then the second one searches again."""
    Group.objects.select_for_update(no_key=True).filter(pk=group.pk).first()


def _suggestion(
    group: Group, expense_id: int, rules: list[RecurringRule], today: datetime.date
) -> Suggestion:
    for s in overview(group, rules, today).suggestions:
        if s.expense_id == expense_id:
            return s
    # One answer for every reason, so it says nothing about another group's expense.
    raise LedgerError("suggestion_gone", "this suggestion is no longer there")


def _new_answer(group: Group, s: Suggestion, **fields: Any) -> SubscriptionAnswer:
    first = s.series.payments[0]
    return SubscriptionAnswer.objects.create(
        group=group,
        merchant_key=s.key,
        label=s.label,
        currency=first.currency,
        frequency=s.series.frequency,
        first_date=first.date,
        first_cents=first.cents,
        **fields,
    )


def answer(
    group: Group, expense_id: int, action: str, rules: list[RecurringRule], today: datetime.date
) -> SubscriptionAnswer:
    if action not in ACTIONS:
        raise LedgerError("invalid_request", f"action must be one of {', '.join(ACTIONS)}")
    with transaction.atomic():
        _lock(group)
        s = _suggestion(group, expense_id, rules, today)
        if action == "track":
            return _new_answer(group, s, status=AnswerStatus.TRACKED)
        return SubscriptionAnswer.objects.create(
            group=group, merchant_key=s.key, label=s.label, status=AnswerStatus.DISMISSED
        )


def _get(group: Group, answer_id: int) -> SubscriptionAnswer:
    found = SubscriptionAnswer.objects.filter(group=group, pk=answer_id).first()
    if found is None:
        raise LedgerError("not_found")
    return found


def stop_tracking(group: Group, answer_id: int) -> SubscriptionAnswer:
    """A tracked payment becomes "Not recurring" for its whole shop."""
    with transaction.atomic():
        _lock(group)
        item = _get(group, answer_id)
        if item.status != AnswerStatus.TRACKED:
            raise LedgerError("not_found")
        already = SubscriptionAnswer.objects.filter(
            group=group, merchant_key=item.merchant_key, status=AnswerStatus.DISMISSED
        ).first()
        if already is not None:
            item.deleted_at = timezone.now()
            item.save(update_fields=["deleted_at", "updated_at"])
            return already
        item.status = AnswerStatus.DISMISSED
        item.currency = item.frequency = ""
        item.first_date = item.first_cents = None
        item.save()
        return item


def suggest_again(group: Group, answer_id: int) -> None:
    with transaction.atomic():
        _lock(group)
        item = _get(group, answer_id)
        if item.status != AnswerStatus.DISMISSED:
            raise LedgerError("not_dismissed", "only a Not recurring entry can be suggested again")
        item.deleted_at = timezone.now()
        item.save(update_fields=["deleted_at", "updated_at"])


def _refuse_weekly(frequency: str) -> None:
    if frequency == PaymentCadence.WEEKLY:
        raise LedgerError("weekly_rule_not_supported", "rules can be monthly or yearly")


def create_rule_from(
    group: Group,
    fields: dict[str, Any],
    rules: list[RecurringRule],
    today: datetime.date,
    *,
    suggestion: int | None = None,
    tracked_id: int | None = None,
) -> RecurringRule:
    """A recurring rule that takes the place of a suggestion or a tracked payment. The rule and
    the answer are one transaction, so a refusal of any kind changes neither."""
    if (suggestion is None) == (tracked_id is None):
        raise LedgerError("invalid_request", "give from_suggestion or from_tracked, not both")
    with transaction.atomic():
        _lock(group)
        if suggestion is not None:
            found = _suggestion(group, suggestion, rules, today)
            _refuse_weekly(found.series.frequency)
            rule = recurring.create_rule(group, **fields)
            _new_answer(group, found, status=AnswerStatus.RULE, rule=rule)
            return rule
        assert tracked_id is not None
        item = _get(group, tracked_id)
        if item.status == AnswerStatus.DISMISSED:
            raise LedgerError("not_found")
        if item.status == AnswerStatus.RULE:
            raise LedgerError("already_a_rule", "this payment already became a recurring rule")
        _refuse_weekly(item.frequency)
        rule = recurring.create_rule(group, **fields)
        item.status, item.rule = AnswerStatus.RULE, rule
        item.save(update_fields=["status", "rule", "updated_at"])
        return rule


# ---- for the 08:00 pass ----


def tracked_group_ids() -> list[int]:
    rows = SubscriptionAnswer.objects.filter(status=AnswerStatus.TRACKED)
    return sorted(set(rows.values_list("group_id", flat=True)))


def price_changes(group: Group, today: datetime.date) -> list[tuple[Tracked, finder.PriceChange]]:
    """Tracked payments of the group that still arrive and changed their price."""
    answers = _answers([group.id])
    keys = {a.merchant_key for a in answers if a.status != AnswerStatus.DISMISSED}
    items, _, _ = _tracked(answers, _payments([group.id], keys), [])
    out = []
    for t in items:
        if t.series is None or finder.stopped(t.series, today):
            continue
        change = finder.price_change(t.series, today)
        if change is not None:
            out.append((t, change))
    return out
