"""What a description was last filed as (069, ADR 027): the add form's suggestions.

Read from the group's own live expenses, never stored: the newest one per `Expense.merchant_key`
answers, so a thing typed by hand counts as much as an import, and an Undo or a delete is
forgotten by itself. The bank memory (030) answers only for a text no expense has.

`repeatable_split` turns stored cents back into a preset; 066's rule draft reads it too.
"""

import datetime
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from django.db.models import Prefetch, QuerySet

from ledger.errors import LedgerError
from ledger.models import Expense, ExpensePayer, ExpenseSplit, Group, MerchantMemory, SplitType
from ledger.services import categories, merchants
from ledger.services.sharing import people_of, sharing_ids
from ledger.services.splits import named_ids, split_for_preset

MAX_ROWS = 200

Preset = tuple[str, dict[str, Any]]


@dataclass(frozen=True)
class Described:
    description: str
    category: int | None  # None: this person's pickers do not offer it
    split: dict[str, Any] | None  # {preset, params}; None: only exact cents would repeat it
    payer: int | None
    last_date: datetime.date | None


def payer_of(expense: Expense) -> int:
    """The payer, or the largest of several (the lowest member id on a tie)."""
    return max(expense.payers.all(), key=lambda p: (p.paid_cents, -p.member_id)).member_id


def _readings(expense: Expense, sharing: list[int], memory: MerchantMemory | None) -> list[Preset]:
    """Every preset that gives the expense's shares to the cent, the stored split type first. An
    expense does not keep its params, so they come from the shop's memory or a round percentage.
    It is read with the people it had, then only what works between those who share now counts
    (076): "equally" among three is still "equally" among the two who are left."""
    member_ids = people_of(expense, sharing)
    owed = {s.member_id: s.owed_cents for s in expense.splits.all() if s.owed_cents}
    payer = payer_of(expense)
    tries: list[Preset] = [(SplitType.PERSONAL.value, {}), (SplitType.EQUAL.value, {})]
    if memory is not None:
        tries.append((memory.preset, dict(memory.params)))
    if len(member_ids) == 2:
        tries.append((SplitType.FULL_FOR_OTHER.value, {}))
        other = next(m for m in member_ids if m != payer)
        tries += [
            (SplitType.PERCENTAGE.value, {"basis_points": {str(payer): bp, str(other): 10000 - bp}})
            for bp in range(500, 10000, 500)
        ]
    elif 1 < len(owed) < len(member_ids):  # "equal among some" is stored as shares of 1
        tries.append((SplitType.SHARES.value, {"shares": {str(m): 1 for m in sorted(owed)}}))
    # Stable sort: of 0.01 "split equally" the cents alone would say "personal".
    tries.sort(key=lambda t: t[0] != expense.split_type)
    found = []
    for preset, params in tries:
        try:
            shares = split_for_preset(preset, expense.amount_cents, member_ids, payer, params)
        except LedgerError:
            continue
        if {m: c for m, c in shares.items() if c} == owed:
            found.append((preset, params))
    if member_ids == sharing:
        return found
    return [(preset, params) for preset, params in found if _usable(preset, params, payer, sharing)]


def _usable(preset: str, params: dict[str, Any], payer: int, sharing: list[int]) -> bool:
    if preset == SplitType.PERSONAL and payer not in sharing:
        return False
    if preset == SplitType.FULL_FOR_OTHER and "other_id" not in params:
        return False  # "the other" was somebody of then
    return named_ids(preset, params) <= set(sharing)


def split_of(
    expense: Expense, member_ids: list[int], memory: MerchantMemory | None
) -> tuple[int, str, dict[str, Any]]:
    """(payer, split_type, params) that reproduce the expense's shares, the exact cents at last."""
    found = _readings(expense, member_ids, memory)
    if found:
        return payer_of(expense), *found[0]
    owed = {str(s.member_id): s.owed_cents for s in expense.splits.all() if s.owed_cents}
    return payer_of(expense), SplitType.EXACT.value, {"cents": dict(sorted(owed.items()))}


def _repeatable(preset: str, params: dict[str, Any], payer: int | None, member_ids: list[int]):
    """The preset as the form reads it. `other_id` is always named, so the form can tell whether
    "all for Bea" still means Bea when somebody else pays."""
    if preset == SplitType.EXACT:
        return None  # cents of one amount say nothing about the next
    if preset == SplitType.FULL_FOR_OTHER and "other_id" not in params:
        if payer is None or len(member_ids) != 2:
            return None
        params = {"other_id": next(m for m in member_ids if m != payer)}
    return {"preset": preset, "params": params}


def repeatable_split(
    expense: Expense, member_ids: list[int], memory: MerchantMemory | None
) -> dict[str, Any] | None:
    """The preset to use for another amount, or None when the cents do not name exactly one."""
    found = _readings(expense, member_ids, memory)
    if not found:
        return None
    preset, params = found[0]
    if len(expense.payers.all()) > 1 and preset != SplitType.EQUAL:
        return None  # every other preset is about THE payer
    percentages = [p for p in found if p[0] == SplitType.PERCENTAGE]
    if preset == SplitType.PERCENTAGE and len(percentages) > 1:
        remembered = memory is not None and (memory.preset, dict(memory.params)) == found[0]
        if not remembered:
            return None  # of a few cents, 65 % and 70 % are the same: do not guess
    return _repeatable(preset, params, payer_of(expense), member_ids)


def _pickable(household: int | None) -> set[int]:
    return {
        child.id
        for parent in categories.tree(household)
        for child in parent.children
        if not (child.archived or child.hidden or child.foreign)
    }


def _newest_per_key(rows: QuerySet[Expense]) -> list[Expense]:
    newest = (
        rows.exclude(merchant_key="")
        .order_by("merchant_key", "-date", "-id")
        .distinct("merchant_key")
        .values("pk")
    )
    return list(
        Expense.objects.filter(pk__in=newest)
        .prefetch_related(
            Prefetch("payers", queryset=ExpensePayer.objects.order_by("id")),
            Prefetch("splits", queryset=ExpenseSplit.objects.order_by("id")),
        )
        .order_by("-date", "-id")[:MAX_ROWS]
    )


def _from_memory(memory: MerchantMemory, member_ids: list[int], usable: set[int]) -> Described:
    split = _repeatable(memory.preset, dict(memory.params), None, member_ids)
    if split is not None:
        try:  # the members may have changed since
            split_for_preset(split["preset"], 100, member_ids, member_ids[0], split["params"])
        except LedgerError:
            split = None
    category = memory.category_id if memory.category_id in usable else None
    return Described(memory.description, category, split, None, None)


def last_used(
    group: Group, household: int | None, *, text: str | None = None
) -> Collection[Described]:
    """Newest use first, one row per shop key; with `text`, the row of that text's key (0 or 1)."""
    rows = Expense.objects.filter(group=group)
    if text is not None:
        rows = rows.filter(merchant_key=merchants.merchant_key(text))
    expenses = _newest_per_key(rows)
    member_ids = sharing_ids(group)
    keys = [e.merchant_key for e in expenses] if text is None else [merchants.merchant_key(text)]
    memories = {
        m.merchant_key: m for m in MerchantMemory.objects.filter(group=group, merchant_key__in=keys)
    }
    usable = _pickable(household)
    if text is not None and not expenses:
        return [_from_memory(m, member_ids, usable) for m in memories.values()]
    return [
        Described(
            e.description,
            e.category_id if e.category_id in usable else None,
            repeatable_split(e, member_ids, memories.get(e.merchant_key)),
            payer if (payer := payer_of(e)) in member_ids else None,
            e.date,
        )
        for e in expenses
    ]
