"""Recurring rules: fixed bills (rent, Netflix) that turn into expenses on their due date.

`next_date` is the cursor: the next occurrence that has not been turned into an expense yet.
Idempotency does not rely on the cursor alone: every expense carries
`external_id = "rule:<id>:<date>"` under the `(source, external_id)` unique constraint, so a
cursor left behind by a crash or an overlapping cron run heals instead of duplicating.

Services never read the clock; callers pass `today`.
"""

import calendar
import datetime
import logging
from dataclasses import dataclass, field
from typing import Any

from django.db import transaction
from django.utils import timezone

from ledger.errors import LedgerError
from ledger.models import Frequency, Group, JobRun, Member, RecurringRule, Source, SplitType
from ledger.services.expenses import create_expense_from_preset
from ledger.services.sharing import all_ids, ended_members, needs_ended, sharing_ids
from ledger.services.splits import split_for_preset

logger = logging.getLogger(__name__)

_SCHEDULE_FIELDS = ("day_of_month", "month", "frequency", "start_date")
_EDITABLE = {
    "description",
    "amount_cents",
    "payer",
    "split_type",
    "split_params",
    "category",
    "end_date",
    *_SCHEDULE_FIELDS,
}


@dataclass
class GenerateResult:
    created: list = field(default_factory=list)
    failed: list[tuple[int, str]] = field(default_factory=list)
    # Rules that needed somebody whose access ended (076): paused instead.
    paused: list[RecurringRule] = field(default_factory=list)


def _occurrence_in_month(year: int, month: int, day_of_month: int) -> datetime.date:
    return datetime.date(year, month, min(day_of_month, calendar.monthrange(year, month)[1]))


def next_occurrence(after: datetime.date, rule: RecurringRule) -> datetime.date:
    """First occurrence strictly after `after`. The day is clamped to the month's length each
    time from the rule's own day, so Jan 31 -> Feb 28 -> Mar 31 never drifts."""
    if rule.frequency == Frequency.YEARLY:
        assert rule.month is not None
        year = after.year
        while True:
            candidate = _occurrence_in_month(year, rule.month, rule.day_of_month)
            if candidate > after:
                return candidate
            year += 1
    year, month = after.year, after.month
    while True:
        candidate = _occurrence_in_month(year, month, rule.day_of_month)
        if candidate > after:
            return candidate
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


def first_occurrence(on_or_after: datetime.date, rule: RecurringRule) -> datetime.date:
    return next_occurrence(on_or_after - datetime.timedelta(days=1), rule)


def _check(rule: RecurringRule) -> None:
    if rule.amount_cents <= 0:
        raise LedgerError("amount_not_positive", f"amount_cents={rule.amount_cents}")
    if rule.frequency not in Frequency.values:
        raise LedgerError("invalid_frequency", repr(rule.frequency))
    if not 1 <= rule.day_of_month <= 31:
        raise LedgerError("invalid_day", f"day_of_month={rule.day_of_month}")
    if rule.frequency == Frequency.MONTHLY and rule.month is not None:
        raise LedgerError("invalid_month", "month is for yearly rules only")
    if rule.frequency == Frequency.YEARLY and (rule.month is None or not 1 <= rule.month <= 12):
        raise LedgerError("invalid_month", f"month={rule.month}")
    if rule.end_date is not None and rule.end_date < rule.start_date:
        raise LedgerError("invalid_end_date", "end_date is before start_date")
    if rule.payer.group_id != rule.group_id:
        raise LedgerError("not_a_member", f"payer {rule.payer_id} is not in the group")
    # Dry run so a bad preset or params fails when the rule is saved, not on the due date.
    shares = split_for_preset(
        rule.split_type,
        rule.amount_cents,
        sharing_ids(rule.group),
        rule.payer_id,
        rule.split_params,
        named=all_ids(rule.group),
    )
    ended = needs_ended(rule, ended_members(rule.group))
    if ended is None:
        if rule.split_type == SplitType.FULL_FOR_OTHER:
            # Always by name (076): with other people in the group, "the other" is somebody else.
            [other] = shares
            rule.split_params = {"other_id": other}
    elif not rule.paused:
        raise LedgerError(
            "rule_needs_ended_member",
            f"{ended.display_name} no longer has access. Choose somebody else first.",
        )


def create_rule(group: Group, **fields: Any) -> RecurringRule:
    rule = RecurringRule(group=group, **fields)
    rule.next_date = rule.start_date
    _check(rule)
    rule.next_date = first_occurrence(rule.start_date, rule)
    rule.save()
    return rule


def update_rule(
    rule: RecurringRule, today: datetime.date | None = None, **fields: Any
) -> RecurringRule:
    """Edits the rule only; expenses already created keep their amount.

    A change to day, month, frequency or start date needs `today` and moves the cursor to the
    first occurrence of the new schedule on or after max(next_date, today), so an edit
    mid-month cannot bill the same month twice. Other edits leave `next_date` alone.
    """
    unknown = set(fields) - _EDITABLE
    if unknown:
        raise LedgerError("unknown_field", ", ".join(sorted(unknown)))
    reschedule = any(
        name in fields and fields[name] != getattr(rule, name) for name in _SCHEDULE_FIELDS
    )
    if reschedule and today is None:
        raise LedgerError("today_required", "a schedule change needs today")
    for name, value in fields.items():
        setattr(rule, name, value)
    _check(rule)
    touched = [*fields, "split_params", "updated_at"]
    if reschedule:
        assert today is not None
        rule.next_date = first_occurrence(max(rule.next_date, today), rule)
        touched.append("next_date")
    # update_fields: a concurrent generate_due may have moved next_date; never write it back stale.
    rule.save(update_fields=touched)
    return rule


def delete_rule(rule: RecurringRule) -> None:
    rule.deleted_at = timezone.now()
    rule.paused_for = None
    rule.save(update_fields=["deleted_at", "paused_for", "updated_at"])


def pause_rule(rule: RecurringRule) -> None:
    """By hand. On a rule the app paused (076) it means "keep it paused": nobody asks again."""
    rule.paused, rule.paused_for = True, None
    rule.save(update_fields=["paused", "paused_for", "updated_at"])


def _pause_for(rule: RecurringRule, member: Member) -> RecurringRule:
    rule.paused, rule.paused_for = True, member
    rule.save(update_fields=["paused", "paused_for", "updated_at"])
    return rule


def pause_rules_needing(group: Group, member: Member) -> list[RecurringRule]:
    """This person's access just ended: every running rule that cannot go on without them stops
    (076). A rule split equally and paid by somebody else goes on, between the others."""
    running = RecurringRule.objects.select_for_update().filter(group=group, paused=False)
    return [
        _pause_for(rule, member)
        for rule in running.order_by("id")
        if needs_ended(rule, {member.pk: member}) is not None
    ]


def paused_by_the_app(group: Group) -> list[dict[str, Any]]:
    """The rules somebody still has to decide about (076), for the card on every tab."""
    rules = list(
        RecurringRule.objects.filter(group=group, paused=True, paused_for__isnull=False).order_by(
            "id"
        )
    )
    ended = ended_members(group) if rules else {}
    return [
        {
            "id": r.id,
            "description": r.description,
            "member": r.paused_for_id,
            "needs_change": needs_ended(r, ended) is not None,
        }
        for r in rules
    ]


def resume_rule(rule: RecurringRule, today: datetime.date) -> None:
    """Paused months are not back-filled: the cursor jumps to the first occurrence from today."""
    rule.paused, rule.paused_for = False, None
    _check(rule)
    rule.next_date = first_occurrence(max(rule.next_date, today), rule)
    rule.save(update_fields=["paused", "paused_for", "split_params", "next_date", "updated_at"])


def skip_next(rule: RecurringRule) -> None:
    # A paused rule creates nothing, so moving its cursor would be a silent change.
    if rule.paused:
        raise LedgerError("rule_paused", f"rule {rule.pk} is paused")
    rule.next_date = next_occurrence(rule.next_date, rule)
    rule.save(update_fields=["next_date", "updated_at"])


def _is_due(rule: RecurringRule, today: datetime.date) -> bool:
    return (
        not rule.paused
        and rule.next_date <= today
        and (rule.end_date is None or rule.next_date <= rule.end_date)
    )


def _lock(rule_id: int) -> RecurringRule | None:
    # The group first, as `groups.end_access` does: the other way round the two could deadlock.
    Group.objects.select_for_update().filter(recurring_rules=rule_id).first()
    # Re-read after the lock: a concurrent run may already have moved the cursor.
    return (
        RecurringRule.objects.select_for_update()
        .select_related("group", "category")
        .filter(pk=rule_id)
        .first()
    )


def _generate_one(rule_id: int, today: datetime.date, result: GenerateResult):
    """One occurrence. Returns (more_to_do, expense_or_None)."""
    try:
        with transaction.atomic():
            rule = _lock(rule_id)
            if rule is None or not _is_due(rule, today):
                return False, None
            # Asked again here (076): the access may have ended before rules were paused for it,
            # or in the second this rule was saved.
            ended = needs_ended(rule, ended_members(rule.group))
            if ended is not None:
                result.paused.append(_pause_for(rule, ended))
                return False, None
            expense = create_expense_from_preset(
                rule.group,
                preset=rule.split_type,
                payer_id=rule.payer_id,
                params=rule.split_params,
                description=rule.description,
                amount_cents=rule.amount_cents,
                currency=rule.group.currency,
                date=rule.next_date,
                category=rule.category,
                source=Source.RECURRING,
                external_id=f"rule:{rule.pk}:{rule.next_date.isoformat()}",
                recurring_rule=rule,
            )
            rule.next_date = next_occurrence(rule.next_date, rule)
            rule.save(update_fields=["next_date", "updated_at"])
            return True, expense
    except LedgerError as exc:
        # Caught outside the atomic block above: inside it, the next statement would hit an
        # aborted savepoint.
        if exc.code != "duplicate_external_id":
            raise
    with transaction.atomic():
        rule = _lock(rule_id)
        if rule is not None and _is_due(rule, today):
            rule.next_date = next_occurrence(rule.next_date, rule)
            rule.save(update_fields=["next_date", "updated_at"])
    return True, None


def generate_due(today: datetime.date) -> GenerateResult:
    """Create every expense that is due, catching up missed occurrences. One transaction per
    occurrence; a failing rule is recorded in `failed` and never blocks the others."""
    result = GenerateResult()
    rule_ids = (
        RecurringRule.objects.filter(paused=False, next_date__lte=today)
        .order_by("id")
        .values_list("id", flat=True)
    )
    for rule_id in list(rule_ids):
        more = True
        while more:
            try:
                more, expense = _generate_one(rule_id, today, result)
            except LedgerError as exc:
                result.failed.append((rule_id, exc.code))
                break
            except Exception:
                logger.exception("recurring rule %s failed", rule_id)
                result.failed.append((rule_id, "unexpected_error"))
                break
            if expense is not None:
                result.created.append(expense)
    return result


def record_job_run(
    name: str, at: datetime.datetime, ok: bool | None = None, summary: str = ""
) -> None:
    JobRun.objects.update_or_create(
        name=name, defaults={"last_run_at": at, "ok": ok, "summary": summary[:300]}
    )


def job_status(name: str) -> datetime.datetime | None:
    return JobRun.objects.filter(name=name).values_list("last_run_at", flat=True).first()
