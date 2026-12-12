"""One payment paid from several balances (061, ADR 020): grouping, merged amounts, labels.

A bank with multi-currency balances (Wise) writes one line per balance under one id. Staging
keeps each line as a part row n/N sharing `payment_key`; review shows a complete, `merged`
group as ONE row (its lead = part 1) and decides it as ONE expense whose external_id is the
payment key. Amounts are integer cents throughout; the rate is found in `rates`.
"""

import datetime
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from importers.models import BankRowStatus, PendingBankRow
from ledger.models import Group
from ledger.services import rates


def part_label(row: PendingBankRow) -> str:
    """The "part n/N" mark of a part decided on its own (split, merge off, incomplete)."""
    if row.payment_part is None or row.payment_parts is None:
        return ""
    return f" (part {row.payment_part}/{row.payment_parts})"


def labelled(row: PendingBankRow, text: str, limit: int = 300) -> str:
    """The expense description of a part decided alone: the label once, also after an edit."""
    label = part_label(row)
    if not label or text.endswith(label):
        return text[:limit]
    return text[: limit - len(label)] + label


def unlabelled(row: PendingBankRow, text: str) -> str:
    """`text` without exactly this row's label: what a shop memory may learn (review r2 p2)."""
    label = part_label(row)
    if label and text.endswith(label):
        return text[: -len(label)]
    return text


def merged_parts_by_lead(
    group: Group, rows: Iterable[PendingBankRow]
) -> dict[int, list[PendingBankRow]]:
    """For each complete merged group touched by `rows`: lead id → every part, part order.

    Complete = all N parts present with the key, same uploader, `merged`, pending. One query.
    """
    keys = {(r.payment_key, r.uploaded_by_id) for r in rows if r.merged and r.payment_key}
    if not keys:
        return {}
    found = PendingBankRow.objects.filter(
        group=group,
        merged=True,
        status=BankRowStatus.PENDING,
        payment_key__in={k for k, _ in keys},
    ).order_by("payment_part", "id")
    by_key: dict[tuple[str, int], list[PendingBankRow]] = {}
    for r in found:
        by_key.setdefault((r.payment_key, r.uploaded_by_id), []).append(r)
    out: dict[int, list[PendingBankRow]] = {}
    for key in keys:
        parts = by_key.get(key, [])
        if parts and is_complete(parts):
            out[parts[0].id] = parts
    return out


def is_complete(parts: list[PendingBankRow]) -> bool:
    if not parts or parts[0].payment_parts is None:
        return False
    numbers = sorted(p.payment_part for p in parts if p.payment_part is not None)
    return numbers == list(range(1, parts[0].payment_parts + 1)) and all(
        p.merged and p.status == BankRowStatus.PENDING for p in parts
    )


def hidden_ids(groups: dict[int, list[PendingBankRow]]) -> set[int]:
    """Parts 2..N of the complete merged groups: shown and decided through their lead."""
    return {p.id for parts in groups.values() for p in parts[1:]}


@dataclass(frozen=True)
class Merged:
    amount_cents: int  # group currency, every part counted
    original_amount_cents: int | None  # None: no foreign original (group currency only)
    original_currency: str | None
    rate_used: "rates.Rate | None"

    @property
    def shown(self) -> tuple[int, str] | None:
        if self.original_amount_cents is None or self.original_currency is None:
            return None
        return self.original_amount_cents, self.original_currency


Converter = Callable[[int, datetime.date, str, str], int]


def merged_amount(
    group: Group, parts: list[PendingBankRow], convert: Converter = rates.convert
) -> Merged:
    """The one expense a merged group becomes (spec §3). Raises LedgerError(no_rate) when a
    part's currency has no rate on the date, like a single row."""
    gc = group.currency
    day = parts[0].date

    def into(p: PendingBankRow, currency: str) -> int:
        if p.currency == currency:
            return p.amount_cents
        return convert(p.amount_cents, day, p.currency, currency)

    in_group = [into(p, gc) for p in parts]
    total = sum(in_group)
    candidates: list[tuple[int, str]] = []
    shops = {p.shop_currency for p in parts}
    if all(p.shop_amount_cents is not None for p in parts) and len(shops) == 1 and "" not in shops:
        candidates.append((sum(p.shop_amount_cents or 0 for p in parts), shops.pop()))
    largest = max(range(len(parts)), key=lambda i: (in_group[i], -i))
    currency = parts[largest].currency
    candidates.append(
        (
            sum(into(p, currency) for p in parts),
            currency,
        )
    )
    for original, cur in candidates:
        if cur == gc:
            break  # the original is the group currency: no foreign original
        rate = rates.reproducing_rate(total, original)
        if rate is not None:
            return Merged(total, original, cur, rate)
    return Merged(total, None, None, None)
