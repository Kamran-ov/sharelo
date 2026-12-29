"""Subscriptions (ticket 031): what every active recurring rule and tracked payment costs a year.

The figure is a commitment per year, not the sum of generated expenses: the rule's yearly
amount (`amount × occurrences`) is split ONCE with the rule's split, so Netflix 17.99 monthly
50/50 is 107.94 / 107.94 a year, while twelve generated 9.00/8.99 expenses would give 108.00
or 107.88. The one rounding rule (`split_for_preset`) is applied to the yearly amount; nothing
else here rounds except the one conversion of a foreign line at today's rate (half-even).

A tracked payment (066) is a line too: the shares of its newest payment × times a year, already
split, so nothing is rounded. One that stopped, or that a rule stands for, is no line
(`tracked.counted`), so each subscription is counted once.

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
from ledger.services import home, rates, tracked
from ledger.services.insights import Scope
from ledger.services.splits import split_for_preset

OCCURRENCES = {Frequency.MONTHLY: 12, Frequency.YEARLY: 1}


@dataclass(frozen=True)
class SubscriptionLine:
    rule_id: int | None  # exactly one of the two ids is set
    tracked_id: int | None
    group_id: int
    group_name: str
    description: str
    frequency: str
    cents: int


@dataclass(frozen=True)
class _Commitment:
    """One yearly cost before the scope and the lens."""

    rule_id: int | None
    tracked_id: int | None
    group_id: int
    description: str
    frequency: str
    shares: dict[int, int]
    paid: dict[int, int]


def active_rules(group_ids: Collection[int], today: datetime.date) -> list[RecurringRule]:
    """Live, not paused, not ended before today. A rule starting later counts (it is entered)."""
    return list(
        RecurringRule.objects.filter(group_id__in=list(group_ids), paused=False)
        .filter(Q(end_date__isnull=True) | Q(end_date__gte=today))
        .select_related("group", "category")
        .order_by("id")
    )


def yearly_shares(
    rule: RecurringRule, member_ids: Collection[int], named: Collection[int] = ()
) -> dict[int, int]:
    """Per member, the rule's yearly amount split once; sums to `amount × occurrences`."""
    n = OCCURRENCES[rule.frequency]
    # The occurrence split first: a broken rule fails with the code it fails with when due.
    once = split_for_preset(
        rule.split_type, rule.amount_cents, member_ids, rule.payer_id, rule.split_params, named
    )
    if rule.split_type == SplitType.EXACT:
        return {member: cents * n for member, cents in once.items()}
    return split_for_preset(
        rule.split_type, rule.amount_cents * n, member_ids, rule.payer_id, rule.split_params, named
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


def _commitments(
    rules: list[RecurringRule],
    followed: list[tracked.Tracked],
    members: dict[int, list[tuple[int, int | None]]],
    ended: set[int],
) -> list[_Commitment]:
    out = [
        _Commitment(
            rule.id,
            None,
            rule.group_id,
            rule.description,
            rule.frequency,
            # A rule that needs somebody without access is paused on its date (076); until then it
            # is still what the group pays, so it may name them.
            yearly_shares(
                rule, [m for m, _ in members[rule.group_id] if m not in ended], sorted(ended)
            ),
            {rule.payer_id: rule.amount_cents * OCCURRENCES[rule.frequency]},
        )
        for rule in rules
    ]
    shares, paid = tracked.yearly_parts(followed)
    for item in followed:
        a = item.answer
        out.append(
            _Commitment(None, a.id, a.group_id, item.label, a.frequency, shares[a.id], paid[a.id])
        )
    return out


def subscriptions(scope: Scope, today: datetime.date) -> list[SubscriptionLine]:
    main = scope.group
    counted = _counted_members(scope)
    group_ids = [main.id, *counted] if scope.home else [main.id]
    rules = active_rules(group_ids, today)
    followed = tracked.counted(group_ids, rules, today)
    if not rules and not followed:
        return []
    groups = {r.group_id: r.group for r in rules}
    groups |= {t.answer.group_id: t.answer.group for t in followed}
    members: dict[int, list[tuple[int, int | None]]] = {}
    ended: set[int] = set()
    for group_id, member_id, profile_id, ended_at in Member.objects.filter(
        group_id__in=groups
    ).values_list("group_id", "id", "profile_id", "access_ended_at"):
        if ended_at is not None:
            ended.add(member_id)
        members.setdefault(group_id, []).append((member_id, profile_id))

    to_main: dict[int, Decimal] = {}
    lines = []
    for item in _commitments(rules, followed, members, ended):
        group, shares = groups[item.group_id], item.shares
        group_members = members[item.group_id]
        if not scope.home:
            ours = {m for m, _ in group_members}
        elif group.id == main.id:
            ours = {m for m, profile in group_members if profile is not None}
        else:
            linked = counted[group.id] or set()
            ours = {m for m, profile in group_members if profile in linked}
        personal = sum(c > 0 for c in shares.values()) == 1
        if scope.lens.kind != "all" and personal != (scope.lens.kind == "personal"):
            continue
        if scope.lens.measure == "paid":
            shares = item.paid
        if scope.lens.member is not None:
            ours &= {scope.lens.member}
        if scope.lens.profile is not None:
            ours &= {m for m, profile in group_members if profile == scope.lens.profile}
        cents = sum(c for m, c in shares.items() if m in ours)
        if cents and group.currency != main.currency:
            if group.id not in to_main:
                to_main[group.id] = rates.rate(today, group.currency, main.currency)
            cents = rates.convert_with_rate(cents, to_main[group.id])
        if cents:
            lines.append(
                SubscriptionLine(
                    item.rule_id,
                    item.tracked_id,
                    group.id,
                    group.name,
                    item.description,
                    item.frequency,
                    cents,
                )
            )
    # Rules before tracked payments of the same cost, then by id.
    return sorted(
        lines, key=lambda ln: (-ln.cents, ln.rule_id is None, ln.rule_id or ln.tracked_id or 0)
    )
