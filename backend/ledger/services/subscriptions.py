"""Subscriptions (ticket 031): what every active recurring rule costs us per year.

The figure is a commitment per year, not the sum of generated expenses: the rule's yearly
amount (`amount × occurrences`) is split ONCE with the rule's split, so Netflix 17.99 monthly
50/50 is 107.94 / 107.94 a year, while twelve generated 9.00/8.99 expenses would give 108.00
or 107.88. The one rounding rule (`split_for_preset`) is applied to the yearly amount; nothing
else here rounds except the one conversion of a foreign line at today's rate (half-even).

Who counts is the Home rule of `home`: in the main group every member with a profile; in a
linked sub-group only the members of the profiles whose link into the main group is active.
Guests never count. A lens (063) keeps one person's part; with `paid` a rule's whole yearly
amount belongs to its payer. `today` is passed in by the caller (`timezone.localdate()`, Rome).
"""

import datetime
from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Q

from ledger.models import Frequency, Member, RecurringRule, SplitType
from ledger.services import home, rates
from ledger.services.insights import Scope
from ledger.services.splits import split_for_preset

OCCURRENCES = {Frequency.MONTHLY: 12, Frequency.YEARLY: 1}


@dataclass(frozen=True)
class SubscriptionLine:
    rule_id: int
    group_id: int
    group_name: str
    description: str
    frequency: str
    cents: int


def active_rules(group_ids: Collection[int], today: datetime.date) -> list[RecurringRule]:
    """Live, not paused, not ended before today. A rule starting later counts (it is entered)."""
    return list(
        RecurringRule.objects.filter(group_id__in=list(group_ids), paused=False)
        .filter(Q(end_date__isnull=True) | Q(end_date__gte=today))
        .select_related("group")
        .order_by("id")
    )


def yearly_shares(rule: RecurringRule, member_ids: Collection[int]) -> dict[int, int]:
    """Per member, the rule's yearly amount split once; sums to `amount × occurrences`."""
    n = OCCURRENCES[rule.frequency]
    # The occurrence split first: a broken rule fails with the code it fails with when due.
    once = split_for_preset(
        rule.split_type, rule.amount_cents, member_ids, rule.payer_id, rule.split_params
    )
    if rule.split_type == SplitType.EXACT:
        return {member: cents * n for member, cents in once.items()}
    return split_for_preset(
        rule.split_type, rule.amount_cents * n, member_ids, rule.payer_id, rule.split_params
    )


def _counted_members(scope: Scope) -> dict[int, set[int] | None]:
    """group id → profile ids whose members count there; None = every member (group scope)."""
    if not scope.home:
        return {scope.group.id: None}
    counted: dict[int, set[int] | None] = {}
    # `_links` has one row per (sub-group, profile): grouped here so a trip linked by both
    # partners yields its rules once, with both shares.
    for group_id, _, _, profile_id in home._links(scope.group, scope.home_viewer):
        profiles = counted.setdefault(group_id, set())
        assert profiles is not None
        profiles.add(profile_id)
    return counted


def subscriptions(scope: Scope, today: datetime.date) -> list[SubscriptionLine]:
    main = scope.group
    counted = _counted_members(scope)
    group_ids = [main.id, *counted] if scope.home else [main.id]
    rules = active_rules(group_ids, today)
    if not rules:
        return []
    members: dict[int, list[tuple[int, int | None]]] = {}
    for group_id, member_id, profile_id in Member.objects.filter(
        group_id__in={r.group_id for r in rules}
    ).values_list("group_id", "id", "profile_id"):
        members.setdefault(group_id, []).append((member_id, profile_id))

    to_main: dict[int, Decimal] = {}
    lines = []
    for rule in rules:
        group_members = members[rule.group_id]
        shares = yearly_shares(rule, [m for m, _ in group_members])
        if not scope.home:
            ours = {m for m, _ in group_members}
        elif rule.group_id == main.id:
            ours = {m for m, profile in group_members if profile is not None}
        else:
            linked = counted[rule.group_id] or set()
            ours = {m for m, profile in group_members if profile in linked}
        personal = sum(c > 0 for c in shares.values()) == 1
        if scope.lens.kind != "all" and personal != (scope.lens.kind == "personal"):
            continue
        if scope.lens.measure == "paid":
            shares = {rule.payer_id: rule.amount_cents * OCCURRENCES[rule.frequency]}
        if scope.lens.member is not None:
            ours &= {scope.lens.member}
        if scope.lens.profile is not None:
            ours &= {m for m, profile in group_members if profile == scope.lens.profile}
        cents = sum(c for m, c in shares.items() if m in ours)
        if cents and rule.group.currency != main.currency:
            if rule.group_id not in to_main:
                to_main[rule.group_id] = rates.rate(today, rule.group.currency, main.currency)
            cents = rates.convert_with_rate(cents, to_main[rule.group_id])
        if cents:
            lines.append(
                SubscriptionLine(
                    rule.id,
                    rule.group_id,
                    rule.group.name,
                    rule.description,
                    rule.frequency,
                    cents,
                )
            )
    return sorted(lines, key=lambda line: (-line.cents, line.rule_id))
