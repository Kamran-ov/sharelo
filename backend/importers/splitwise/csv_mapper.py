"""One Splitwise CSV row -> an expense, a payment, or why it is skipped. Pure: no DB (plan 035
section 2).

The CSV keeps only each person's net per row, so paid/owed are rebuilt by one rule: people below
zero owe their net and paid nothing; the people above zero share what is left of the cost with
`split_equal` (the one rounding rule) and each pays `owed + net`. Paid then always sums to the
cost; owed sums to `cost − Σnets`, and a one-cent Splitwise gap goes on the owed side of the
lowest member id among the row's owers (019's `close_gap`), counted as an adjustment.
"""

import datetime
import hashlib
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from ledger.errors import LedgerError
from ledger.models import SplitType
from ledger.services.rates import convert_with_rate
from ledger.services.splits import split_equal, split_shares

from .csv import CsvRow
from .mapper import (
    DESCRIPTION_MAX,
    CentAdjustment,
    NameCategoryMap,
    close_gap,
    format_cents,
    split_type_for,
)

ID_PREFIX = "swcsv:"
PAYMENT_CATEGORY = "payment"

RateFor = Callable[[datetime.date, str], Decimal]


@dataclass
class CsvExpense:
    line: int
    date: datetime.date
    description: str
    currency: str  # the row's Splitwise currency
    category_id: int
    category_name: str
    unknown_category: str | None
    split_type: str
    amount_cents: int  # in the group currency
    payers: dict[int, int]
    splits: dict[int, int]
    original_amount_cents: int | None = None
    original_currency: str | None = None
    rate_used: Decimal | None = None
    adjustments: list[CentAdjustment] = field(default_factory=list)
    key: str = ""
    external_id: str = ""
    notes: str = ""  # the CSV export has no notes column
    personal_how: str | None = None  # marker | hand: a zero-net row given to someone (045)

    def nets(self) -> dict[int, int]:
        """What the expense does to each member's balance, in the group currency."""
        out = dict(self.payers)
        for member, owed in self.splits.items():
            out[member] = out.get(member, 0) - owed
        return out


@dataclass
class CsvPayment:
    line: int
    date: datetime.date
    description: str
    currency: str
    from_member_id: int
    to_member_id: int
    amount_cents: int
    notes: str
    adjustments: list[CentAdjustment] = field(default_factory=list)
    key: str = ""
    external_id: str = ""

    def nets(self) -> dict[int, int]:
        return {self.from_member_id: self.amount_cents, self.to_member_id: -self.amount_cents}


@dataclass
class CsvSkipped:
    line: int
    date: datetime.date
    description: str
    currency: str
    cost_cents: int
    reason: str  # zero_cost | no_effect | existing | personal_skipped
    external_id: str = ""
    row: "CsvExpense | CsvPayment | CsvUnassigned | None" = None  # the mapped row, for `existing`
    key: str = ""  # set only for `personal_skipped`, so its id is computed like the others


@dataclass
class CsvUnassigned:
    """A zero-net row nobody has been chosen for yet (045): the export does not say whose it
    is, and nothing is guessed. Blocks the import until chosen or skipped."""

    line: int
    date: datetime.date
    description: str
    currency: str
    cost_cents: int
    category: str
    key: str
    external_id: str = ""
    adjustments: list[CentAdjustment] = field(default_factory=list)

    def nets(self) -> dict[int, int]:
        return {}


CsvMapped = CsvExpense | CsvPayment | CsvSkipped | CsvUnassigned

SKIP = "skip"
HOW_MARKER = "marker"
HOW_HAND = "hand"


@dataclass(frozen=True)
class PersonalChoice:
    """Who a zero-net row belongs to, and the description to store (marker removed)."""

    member_id: int
    description: str
    how: str  # marker | hand


@dataclass(frozen=True)
class Marker:
    text: str
    at: str  # start | end


@dataclass(frozen=True)
class MarkerMatch:
    name: str | None
    description: str
    ambiguous: tuple[str, ...] = ()


def _prefix_len(body: str, folded: str) -> int | None:
    # Casefolding can change length ("ß" -> "ss"), so the cut is found on the original text.
    for k in range(len(body) + 1):
        if body[:k].casefold() == folded:
            return k
    return None


def _suffix_len(body: str, folded: str) -> int | None:
    for k in range(len(body) + 1):
        if body[len(body) - k :].casefold() == folded:
            return k
    return None


def match_marker(description: str, markers: Mapping[str, Marker]) -> MarkerMatch:
    """The one person whose marker the description carries, and the description without it.
    Case-insensitive, surrounding spaces ignored; two people matching -> nobody; a match that
    would leave nothing is no match (plan 045 section 2)."""
    body = description.strip()
    folded_body = body.casefold()
    hits: list[tuple[str, str]] = []
    for name, marker in markers.items():
        text = marker.text.strip().casefold()
        if not text:
            continue
        rest: str | None = None
        if marker.at == "start" and folded_body.startswith(text):
            k = _prefix_len(body, text)
            rest = None if k is None else body[k:]
        elif marker.at == "end" and folded_body.endswith(text):
            k = _suffix_len(body, text)
            rest = None if k is None else body[: len(body) - k]
        if rest is not None and rest.strip():
            hits.append((name, rest.strip()))
    if len(hits) == 1:
        return MarkerMatch(hits[0][0], hits[0][1])
    if len(hits) > 1:
        return MarkerMatch(None, description, tuple(name for name, _ in hits))
    return MarkerMatch(None, description)


def is_zero_net(row: CsvRow) -> bool:
    """A row someone paid for themselves in a file of two or more people: a cost, and every
    person's net zero. One-person files (036) are not this case."""
    return (
        len(row.nets) > 1
        and row.cost_cents != 0
        and not is_payment(row)
        and not any(row.nets.values())
    )


def normal_description(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def is_payment(row: CsvRow) -> bool:
    return row.category.strip().casefold() == PAYMENT_CATEGORY


def _row_key(row: CsvRow, nets: Mapping[int, int], group_id: int) -> str:
    people = ";".join(f"{m}={c}" for m, c in sorted(nets.items()))
    # A payment's description is generated by Splitwise from the people's names ("Alex paid
    # Sam"), so a rename would re-hash it; date, amount and member ids identify it instead.
    description = "" if is_payment(row) else normal_description(row.description)
    return "\x1f".join(
        [
            str(group_id),
            row.date.isoformat(),
            description,
            str(row.cost_cents),
            row.currency,
            people,
        ]
    )


def external_id_for(key: str, dup_index: int, currency: str) -> str:
    """FROZEN recipe — docs/adr/006-splitwise-csv-row-ids.md. Changing anything here (fields,
    order, separator, prefix) re-imports every CSV row ever imported."""
    digest = hashlib.sha256(f"{key}\x1f{dup_index}".encode()).hexdigest()
    return f"{ID_PREFIX}{currency}:{digest}"


def assign_external_ids(
    rows: Iterable[CsvExpense | CsvPayment | CsvUnassigned | CsvSkipped],
) -> None:
    """`dup_index` = earlier rows in the file with the same key, so identical rows get
    distinct ids and a newer export with one more of them creates exactly one."""
    seen: dict[str, int] = {}
    for row in rows:
        index = seen.get(row.key, 0)
        seen[row.key] = index + 1
        row.external_id = external_id_for(row.key, index, row.currency)


def mapped_nets(row: CsvRow, member_for: Mapping[str, int]) -> dict[int, int]:
    out: dict[int, int] = {}
    for name, cents in row.nets.items():
        if cents == 0:
            continue
        if name not in member_for:
            raise LedgerError("unmapped_person", name)
        member = member_for[name]
        out[member] = out.get(member, 0) + cents
    return {m: c for m, c in out.items() if c}


def _sole_person(row: CsvRow, member_for: Mapping[str, int]) -> int | None:
    """The member of a one-person file's only column, else None. The row key stays the frozen
    recipe with an empty people part (ADR 006 addendum)."""
    if len(row.nets) != 1:
        return None
    (name,) = row.nets
    if name not in member_for:
        raise LedgerError("unmapped_person", name)
    return member_for[name]


def map_row(
    row: CsvRow,
    *,
    member_for: Mapping[str, int],
    categories: NameCategoryMap,
    group_id: int,
    group_currency: str,
    rate_for: RateFor,
    personal: PersonalChoice | str | None = None,
) -> CsvMapped:
    """Raises LedgerError; the caller collects it against the row's line. `personal` decides a
    zero-net row (045): None leaves it unassigned, SKIP skips it, a PersonalChoice makes it
    that member's personal expense. Its key never depends on that decision."""

    def skipped(reason: str) -> CsvSkipped:
        return CsvSkipped(row.line, row.date, row.description, row.currency, row.cost_cents, reason)

    if row.cost_cents == 0:
        return skipped("zero_cost")
    if is_zero_net(row):
        # Empty people part and the ORIGINAL description: the id is the same whoever is chosen
        # (ADR 006 addendum 045).
        key = _row_key(row, {}, group_id)
        if personal is None:
            return CsvUnassigned(
                row.line,
                row.date,
                row.description,
                row.currency,
                row.cost_cents,
                row.category,
                key,
            )
        if personal == SKIP:
            out = skipped("personal_skipped")
            out.key = key
            return out
        assert isinstance(personal, PersonalChoice)
        return _personal_expense(
            row,
            personal.member_id,
            personal.description,
            key,
            categories,
            group_currency,
            rate_for,
            personal.how,
        )
    nets = mapped_nets(row, member_for)
    # A one-person export (036): every net is zero, yet each row is that person's spending.
    owner = _sole_person(row, member_for) if not nets and not is_payment(row) else None
    if not nets and owner is None:
        # Only an all-zero Payment row reaches here: it moves nothing and is no one's spending.
        return skipped("no_effect")
    key = _row_key(row, nets, group_id)
    if owner is not None:
        return _personal_expense(
            row, owner, row.description, key, categories, group_currency, rate_for, None
        )
    cost = row.cost_cents
    positive = {m: c for m, c in nets.items() if c > 0}
    negative = {m: -c for m, c in nets.items() if c < 0}

    rate: Decimal | None = None
    amount = cost
    if row.currency != group_currency:
        rate = rate_for(row.date, row.currency)
        amount = convert_with_rate(cost, rate)
        if amount <= 0:
            raise LedgerError("converted_to_zero", f"{format_cents(cost)} {row.currency}")
    foreign_note = "" if rate is None else f"Splitwise: {format_cents(cost)} {row.currency}"

    if is_payment(row):
        if (
            len(positive) != 1
            or len(negative) != 1
            or next(iter(positive.values())) != cost
            or next(iter(negative.values())) != cost
        ):
            raise LedgerError(
                "splitwise_payment_shape",
                f"{len(positive)} payer(s), {len(negative)} receiver(s), cost {format_cents(cost)}",
            )
        # From the person who paid (positive) to the one who received (negative): our
        # Settlement raises `from`'s net, so only this direction reproduces the file's totals.
        # ADR 006 "Payment direction"; the ticket's wording is the other way round.
        description = row.description[:DESCRIPTION_MAX]
        return CsvPayment(
            line=row.line,
            date=row.date,
            description=description,
            currency=row.currency,
            from_member_id=next(iter(positive)),
            to_member_id=next(iter(negative)),
            amount_cents=amount,
            notes=" · ".join(p for p in (description, foreign_note) if p),
            key=key,
        )

    if not positive:
        raise LedgerError("splitwise_csv_row", "nobody paid more than their share")
    rest = cost - sum(positive.values())
    if rest < 0:
        raise LedgerError("splitwise_csv_row", "person columns exceed cost")
    splits = dict(negative)
    owed_by_payers = split_equal(rest, sorted(positive)) if rest else {}
    payers: dict[int, int] = {}
    for member, net in positive.items():
        owed = owed_by_payers.get(member, 0)
        payers[member] = owed + net
        if owed:
            splits[member] = owed
    adjustments = close_gap(splits, cost, side="owed", sw_id=row.line, currency=row.currency)

    if rate is not None:
        payers = split_shares(amount, payers)
        splits = split_shares(amount, splits)

    category_id, unknown = categories.resolve(row.category)
    return CsvExpense(
        line=row.line,
        date=row.date,
        description=row.description[:DESCRIPTION_MAX],
        currency=row.currency,
        category_id=category_id,
        category_name=row.category,
        unknown_category=unknown,
        split_type=split_type_for(payers, splits, amount),
        amount_cents=amount,
        payers=payers,
        splits=splits,
        original_amount_cents=cost if rate is not None else None,
        original_currency=row.currency if rate is not None else None,
        rate_used=rate,
        adjustments=adjustments,
        key=key,
    )


def _personal_expense(
    row: CsvRow,
    member: int,
    description: str,
    key: str,
    categories: NameCategoryMap,
    group_currency: str,
    rate_for: RateFor,
    how: str | None,
) -> CsvExpense:
    """One payer = one split = `member`, `personal`: no effect on balances, full effect on that
    person's analytics. A foreign cost is converted at the row date's rate."""
    cost = row.cost_cents
    rate: Decimal | None = None
    amount = cost
    if row.currency != group_currency:
        rate = rate_for(row.date, row.currency)
        amount = convert_with_rate(cost, rate)
        if amount <= 0:
            raise LedgerError("converted_to_zero", f"{format_cents(cost)} {row.currency}")
    category_id, unknown = categories.resolve(row.category)
    return CsvExpense(
        line=row.line,
        date=row.date,
        description=description[:DESCRIPTION_MAX],
        currency=row.currency,
        category_id=category_id,
        category_name=row.category,
        unknown_category=unknown,
        split_type=SplitType.PERSONAL,
        amount_cents=amount,
        payers={member: amount},
        splits={member: amount},
        original_amount_cents=cost if rate is not None else None,
        original_currency=row.currency if rate is not None else None,
        rate_used=rate,
        key=key,
        personal_how=how,
    )
