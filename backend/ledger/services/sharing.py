"""Between whom something new is split (076, ADR 032).

A person whose access ended keeps their name, their past expenses and their balance, but gets no
share of anything new. This is the one place that says so: every caller of `split_for_preset`
takes its people from here. Balances, filters, Insights and exports are about what happened, so
they go on listing every member.
"""

from collections.abc import Collection, Mapping
from typing import Any

from ledger.errors import LedgerError
from ledger.models import Category, Expense, Group, Member, RecurringRule, SplitType
from ledger.services.splits import default_split_for, named_ids, split_for_preset


def sharing_ids(group: Group) -> list[int]:
    """Who a new split is between, ascending. Guests and unclaimed names count, as ever."""
    rows = Member.objects.filter(group=group, access_ended_at__isnull=True)
    return sorted(rows.values_list("id", flat=True))


def all_ids(group: Group) -> list[int]:
    """Every name, for callers that let a person name somebody on purpose (`named`)."""
    return sorted(Member.objects.filter(group=group).values_list("id", flat=True))


def people_of(expense: Expense, sharing: Collection[int]) -> list[int]:
    """Who an EDIT of a stored expense splits between: those who share now, and everybody who is
    in it already. Changing the amount of an old expense must not move money between people."""
    paid = {p.member_id for p in expense.payers.all()}
    owed = {s.member_id for s in expense.splits.all()}
    return sorted({*sharing, *paid, *owed})


def fits(
    preset: str, params: Mapping[str, Any] | None, payer_id: int, sharing: Collection[int]
) -> bool:
    """Whether a stored split (shop rule, learned shop, category default) works between those who
    share. One that names somebody else is kept, but not used: undoing the end brings it back."""
    try:
        split_for_preset(preset, 100, sharing, payer_id, params)
    except LedgerError:
        return False
    return True


def default_split(
    group: Group, category: Category, sharing: Collection[int]
) -> tuple[str, dict[str, Any]]:
    """The category's stored split, or `equal` while it names somebody who does not share."""
    preset, params = default_split_for(group, category)
    if not named_ids(preset, params) <= set(sharing):
        return SplitType.EQUAL.value, {}
    return preset, params


# ---- recurring rules ----


def ended_members(group: Group) -> dict[int, Member]:
    rows = Member.objects.filter(group=group, access_ended_at__isnull=False)
    return {m.id: m for m in rows.order_by("id")}


def needs_ended(rule: RecurringRule, ended: Mapping[int, Member]) -> Member | None:
    """The person without access this rule cannot do without: its payer, else the lowest id its
    split names. An equal split names nobody."""
    if not ended:
        return None
    if rule.payer_id in ended:
        return ended[rule.payer_id]
    hit = sorted(named_ids(rule.split_type, rule.split_params) & set(ended))
    if hit:
        return ended[hit[0]]
    if rule.split_type == SplitType.FULL_FOR_OTHER and "other_id" not in rule.split_params:
        # "The other of two", without a name. Since somebody left it would silently mean somebody
        # else; rules saved since 076 always hold the name.
        return next(iter(ended.values()))
    return None
