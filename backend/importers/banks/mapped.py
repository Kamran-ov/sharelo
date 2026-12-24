"""A bank export read through a person's BankFormat (042/060) → BankRows. Pure: no DB.

Row ids follow docs/adr/010-mapped-bank-row-ids.md, FROZEN once a real file is staged.
"""

import dataclasses
import hashlib
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from importers.banks.common import (
    AmountSpec,
    BadRows,
    BankRow,
    CellError,
    CellProblem,
    CsvLine,
    collapse_spaces,
    column_signs,
    debit_credit,
    parse_date,
)
from ledger.errors import LedgerError

DESCRIPTION_JOIN = " · "
MAX_REFERENCE_LENGTH = 150


def fold_value(text: str) -> str:
    """How direction and status cells are compared with the format's lists (060)."""
    return collapse_spaces(unicodedata.normalize("NFC", text)).casefold()


@dataclass(frozen=True)
class SkipRule:
    """Skip the lines whose `column` holds one of `values` (064). `known` = every value the
    format's sample had; anything outside it is kept and marked. Both folded."""

    column: str
    label: str  # as written in the file
    values: frozenset[str]
    known: frozenset[str]


@dataclass(frozen=True)
class MappedSpec:
    format_id: int
    date_column: str
    date_format: str
    # None only in a preview without a group: rows then show "the group's currency".
    default_currency: str | None
    description_columns: tuple[str, ...]
    amount: AmountSpec = field(default_factory=AmountSpec)
    # One signed column, or one unsigned column plus a direction column (060) ...
    amount_column: str | None = None
    money_out_negative: bool = True
    direction_column: str | None = None
    direction_out: frozenset[str] = frozenset()  # folded values
    direction_in: frozenset[str] = frozenset()
    direction_skip: frozenset[str] = frozenset()
    # ... or a debit/credit pair (Dare/Avere).
    debit_column: str | None = None
    credit_column: str | None = None
    merchant_column: str | None = None
    # A fee charged on the line (Revolut "Fee", 060 review round 1): added to what left the
    # account, so an expense is what the bank debited. Read by magnitude; blank = 0.
    fee_column: str | None = None
    reference_column: str | None = None
    currency_column: str | None = None
    # Lines whose status (folded) is not in `status_keep` are skipped (060).
    status_column: str | None = None
    status_keep: frozenset[str] = frozenset()
    money_in: bool = False
    hint_columns: tuple[str, ...] = ()
    hint_labels: tuple[str, ...] = ()  # the same columns as written in the file
    # What the shop got (061, Wise "Target amount"/"Target currency"): read only to merge a
    # payment paid from several balances. Amount by magnitude; blank = none.
    shop_amount_column: str | None = None
    shop_currency_column: str | None = None
    skip_rules: tuple[SkipRule, ...] = ()

    def __post_init__(self) -> None:
        single = self.amount_column is not None
        pair = self.debit_column is not None and self.credit_column is not None
        if single == pair or (not pair and (self.debit_column or self.credit_column)):
            raise ValueError("map either one amount column or a debit and a credit column")
        if self.direction_column is not None and not single:
            raise ValueError("a direction column goes with one amount column")
        if not 1 <= len(self.description_columns) <= 3:
            raise ValueError("map one to three description columns")
        if len(self.hint_labels) not in (0, len(self.hint_columns)):
            raise ValueError("hint labels must match hint columns")


@dataclass(frozen=True)
class MappedParse:
    rows: list[BankRow]
    ignored: int  # lines without date and amount (balance and total lines)
    skipped: dict[str, int] = field(default_factory=dict)  # reason -> lines


def normalise_description(text: str) -> str:
    return collapse_spaces(unicodedata.normalize("NFC", text)).casefold()


def content_id(
    format_id: int, date: str, amount_cents: int, description: str, occurrence: int
) -> str:
    # FROZEN recipe (ADR 010). Only canonical values go in: ISO date, positive cents, the
    # normalised description, and the occurrence of identical lines earlier in the same file.
    parts = [
        str(format_id),
        date,
        str(amount_cents),
        normalise_description(description),
        str(occurrence),
    ]
    return f"bk:{format_id}:" + hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def content_in_id(
    format_id: int, date: str, amount_cents: int, description: str, occurrence: int
) -> str:
    # FROZEN recipe (ADR 010 addendum, 060): money-in rows hash exactly like content_id under
    # their own prefix, so an in and an out of one size, day and text never share an id.
    return "bkin:" + content_id(format_id, date, amount_cents, description, occurrence)[3:]


def reference_id(format_id: int, reference: str) -> str:
    # FROZEN recipe (ADR 010): the bank's own reference, scoped by the format.
    return f"bkref:{format_id}:{reference}"


def part_id(format_id: int, currency: str, amount_cents: int, reference: str) -> str:
    # FROZEN recipe (ADR 010 addendum, 061): one part of a payment paid from several balances.
    # Reference last so `split(":", 4)` parses it; file order is not in it.
    return f"bkpart:{format_id}:{currency}:{amount_cents}:{reference}"


def part_reference(external_id: str) -> str | None:
    """`bkpart:<fid>:<CUR>:<cents>:<ref>` → the bank's reference."""
    if not external_id.startswith("bkpart:"):
        return None
    parts = external_id.split(":", 4)
    return parts[4] if len(parts) == 5 else None


def key_of_part(external_id: str) -> str | None:
    """`bkpart:<fid>:<CUR>:<cents>:<ref>` → the payment key `bkref:<fid>:<ref>`."""
    parts = external_id.split(":", 4)
    if not external_id.startswith("bkpart:") or len(parts) != 5:
        return None
    return f"bkref:{parts[1]}:{parts[4]}"


def _cell(line: CsvLine, column: str | None) -> str:
    return line.values.get(column, "") if column else ""


def _amount_cells(spec: MappedSpec, line: CsvLine) -> list[str]:
    if spec.amount_column is not None:
        return [_cell(line, spec.amount_column)]
    return [_cell(line, spec.debit_column), _cell(line, spec.credit_column)]


def _spec_columns(spec: "MappedSpec") -> list[str]:
    """Every column the format maps: what "identical line" compares (061). Skip columns (064)
    stay out: adding a rule must never turn an identical line into `reference_not_unique`."""
    cols = [spec.date_column, *spec.description_columns, *spec.hint_columns]
    cols += [
        c
        for c in (
            spec.amount_column,
            spec.direction_column,
            spec.debit_column,
            spec.credit_column,
            spec.merchant_column,
            spec.fee_column,
            spec.reference_column,
            spec.currency_column,
            spec.status_column,
            spec.shop_amount_column,
            spec.shop_currency_column,
        )
        if c is not None
    ]
    return cols


def _mapped_cells(spec: "MappedSpec", line: CsvLine) -> tuple[str, ...]:
    return tuple(collapse_spaces(_cell(line, c)) for c in _spec_columns(spec))


def _group_references(spec: "MappedSpec", results: list["LineResult"]) -> str:
    """Lines sharing a reference (061, spec §1), in file order.

    1. A line whose every mapped cell equals an earlier line's with that reference is not a
       row: kind `identical`, skip reason `identical_line`.
    2. The others form one payment paid from several balances when they share date and
       direction and no two have the same (currency, amount): parts 1..N, `bkpart:` ids.
    3. Anything else refuses the file: merging two purchases into one id would drop money.
    Returns the refusal text ("" when none).
    """
    seen: dict[str, list[LineResult]] = {}
    for r in results:
        if r.row is not None and r.reference:
            seen.setdefault(r.reference, []).append(r)
    problems: list[str] = []
    for ref, lines in seen.items():
        if len(lines) < 2:
            continue
        kept: list[LineResult] = []
        for r in lines:
            cells = _mapped_cells(spec, r.line)
            twin = next((k for k in kept if _mapped_cells(spec, k.line) == cells), None)
            if twin is not None:
                r.kind, r.row, r.skip_reason = "identical", None, "identical_line"
                r.same_as = twin.line.number
                continue
            kept.append(r)
        if len(kept) < 2:
            continue
        nums = ", ".join(str(r.line.number) for r in kept)
        rows = [r.row for r in kept if r.row is not None]
        if len({row.date for row in rows}) > 1:
            problems.append(f"reference {ref!r} on lines {nums} (different dates)")
            continue
        if len({row.direction for row in rows}) > 1:
            problems.append(f"reference {ref!r} on lines {nums} (money in and money out)")
            continue
        if len({(row.currency, row.amount_cents) for row in rows}) < len(rows):
            problems.append(
                f"reference {ref!r} on lines {nums} "
                "(same amount and currency, other columns differ)"
            )
            continue
        for n, r in enumerate(kept, start=1):
            row = r.row
            assert row is not None
            r.row = dataclasses.replace(
                row,
                external_id=part_id(spec.format_id, row.currency, row.amount_cents, ref),
                payment_part=n,
                payment_parts=len(kept),
            )
    return "; ".join(problems)


def _check_signs(spec: MappedSpec, lines: list[CsvLine], bad: BadRows) -> bool:
    ok = True
    for column in (spec.debit_column, spec.credit_column):
        if column is None:
            continue
        for line in column_signs(lines, column, spec.amount):
            bad.add(line, column, line.values.get(column, ""), "amount_mixed_signs")
            ok = False
    return ok


@dataclass
class LineResult:
    line: CsvLine
    # "out" | "in" (a row either way) | "skipped" (status, direction, zero, money in off)
    # | "identical" (061: a repeat of an earlier line with the same reference; not a row)
    # | "ignored" (no date, no amount) | "error"
    kind: str
    row: BankRow | None
    problems: list[CellProblem]
    skip_reason: str = ""
    reference: str = ""
    same_as: int | None = None  # the earlier line an `identical` line repeats


def _shown_value(text: str) -> str:
    return collapse_spaces(text) or "(blank)"


def _read_line(
    spec: MappedSpec, line: CsvLine, occurrences: Counter[tuple[str, ...]]
) -> LineResult:
    """One line → its result. The only reader of a mapped line: parse and preview both use it,
    so a clean preview and the upload read the same rows and the same ids.

    Order (spec 060 §2, 064 §4): blank → ignored; status not kept → skipped; a skip column's
    value → skipped, before anything is parsed so such a line has no cell error; direction `skip` →
    skipped; date and amount read; zero → skipped; money in with `money_in` off → skipped.
    """
    bad = BadRows()

    def failed() -> LineResult:
        return LineResult(line, "error", None, bad.cells)

    def skipped(reason: str) -> LineResult:
        return LineResult(line, "skipped", None, [], skip_reason=reason)

    date_text = _cell(line, spec.date_column)
    amount_texts = _amount_cells(spec, line)
    if not date_text.strip() and not any(t.strip() for t in amount_texts):
        return LineResult(line, "ignored", None, [])  # opening/closing balance and total lines
    if spec.status_column is not None:
        status = _cell(line, spec.status_column)
        if fold_value(status) not in spec.status_keep:
            return skipped(f"status:{_shown_value(status)}")
    new_values: list[tuple[str, str]] = []
    for rule in spec.skip_rules:
        written = collapse_spaces(_cell(line, rule.column))
        value = fold_value(written)
        if value in rule.values:
            return skipped(f"column:{rule.label}: {written}")
        if value and value not in rule.known:
            new_values.append((rule.label, written))
    direction: str | None = None
    if spec.direction_column is not None:
        written = _cell(line, spec.direction_column)
        value = fold_value(written)
        if value in spec.direction_skip:
            return skipped(f"direction:{_shown_value(written)}")
        if value in spec.direction_out:
            direction = "out"
        elif value in spec.direction_in:
            direction = "in"
        else:
            bad.add(line, spec.direction_column, written, "direction_unknown")
    try:
        day = parse_date(date_text, spec.date_format)
    except CellError as exc:
        bad.add(line, spec.date_column, date_text, exc.code)
    try:
        if spec.direction_column is not None:
            size = spec.amount.parse(amount_texts[0])
            if size < 0:
                raise CellError("amount_sign_unexpected", amount_texts[0])
            out = -size if direction == "in" else size
        elif spec.amount_column is not None:
            signed = spec.amount.parse(amount_texts[0])
            out = -signed if spec.money_out_negative else signed
        else:
            out = -debit_credit(amount_texts[0], amount_texts[1], spec.amount)
    except CellError as exc:
        column = spec.amount_column or f"{spec.debit_column}/{spec.credit_column}"
        bad.add(line, column, " / ".join(amount_texts), exc.code)
        return failed()
    if spec.fee_column is not None:
        fee_text = _cell(line, spec.fee_column)
        try:
            # The fee leaves the account whichever way the amount went (020's Revolut rule:
            # money out = Fee − Amount), so a fee-only line is a payment of the fee.
            out += abs(spec.amount.parse(fee_text)) if fee_text.strip() else 0
        except CellError as exc:
            bad.add(line, spec.fee_column, fee_text, exc.code)
    shop_amount: int | None = None
    if spec.shop_amount_column is not None:
        shop_text = _cell(line, spec.shop_amount_column)
        try:
            shop_amount = abs(spec.amount.parse(shop_text)) if shop_text.strip() else None
        except CellError as exc:
            bad.add(line, spec.shop_amount_column, shop_text, exc.code)
    shop_currency = ""
    if spec.shop_currency_column is not None:
        shop_currency = _cell(line, spec.shop_currency_column).strip().upper()
        if shop_currency and (
            len(shop_currency) != 3 or not shop_currency.isascii() or not shop_currency.isalpha()
        ):
            bad.add(line, spec.shop_currency_column, shop_currency, "currency_invalid")
    if bad.cells:
        return failed()
    if out == 0:
        return skipped("zero")
    if out < 0 and not spec.money_in:
        return skipped("money_in")
    is_in = out < 0
    size = -out if is_in else out
    currency = _cell(line, spec.currency_column).strip() or spec.default_currency or ""
    currency = currency.upper()
    if currency and (len(currency) != 3 or not currency.isascii() or not currency.isalpha()):
        bad.add(line, spec.currency_column or "currency", currency, "currency_invalid")
        return failed()
    description = DESCRIPTION_JOIN.join(
        collapse_spaces(_cell(line, c)) for c in spec.description_columns if _cell(line, c).strip()
    )
    reference = ""
    payment_key = ""
    if spec.reference_column is not None:
        reference = _cell(line, spec.reference_column).strip()
        if not reference or len(reference) > MAX_REFERENCE_LENGTH:
            bad.add(line, spec.reference_column, reference, "reference_invalid")
            return failed()
        external_id = reference_id(spec.format_id, reference)
        payment_key = external_id
    else:
        key = (day.isoformat(), str(size), normalise_description(description))
        counter_key = ("in", *key) if is_in else key
        recipe = content_in_id if is_in else content_id
        external_id = recipe(spec.format_id, key[0], size, description, occurrences[counter_key])
        occurrences[counter_key] += 1
    labels = spec.hint_labels or spec.hint_columns
    hints = tuple(
        (label, collapse_spaces(_cell(line, column)))
        for column, label in zip(spec.hint_columns, labels, strict=True)
        if _cell(line, column).strip()
    )
    row = BankRow(
        date=day,
        amount_cents=size,
        currency=currency,
        description=description,
        merchant=collapse_spaces(_cell(line, spec.merchant_column)),
        external_id=external_id,
        raw=dict(line.values),
        direction="in" if is_in else "out",
        hints=hints,
        payment_key=payment_key,
        shop_amount_cents=shop_amount,
        shop_currency=shop_currency,
        new_values=tuple(new_values),
    )
    return LineResult(line, "in" if is_in else "out", row, [], reference=reference)


def parse(lines: list[CsvLine], spec: MappedSpec) -> MappedParse:
    bad = BadRows()
    if not _check_signs(spec, lines, bad):
        bad.raise_if_any()
    results: list[LineResult] = []
    occurrences: Counter[tuple[str, ...]] = Counter()
    for line in lines:
        result = _read_line(spec, line, occurrences)
        results.append(result)
        for p in result.problems:
            bad.add(line, p.column, p.value, p.code)
    bad.raise_if_any()
    detail = _group_references(spec, results)
    if detail:
        raise LedgerError("reference_not_unique", detail)
    skipped = Counter(r.skip_reason for r in results if r.kind in ("skipped", "identical"))
    return MappedParse(
        [r.row for r in results if r.row is not None],
        ignored=sum(1 for r in results if r.kind == "ignored"),
        skipped=dict(sorted(skipped.items())),
    )


@dataclass
class MappedPreview:
    lines: list[LineResult]
    file_errors: list[tuple[str, str]]  # (code, message): problems no single cell owns

    @property
    def clean(self) -> bool:
        return not self.file_errors and all(r.kind != "error" for r in self.lines)


def preview(lines: list[CsvLine], spec: MappedSpec) -> MappedPreview:
    """Every line of the file read as the upload would, with errors per cell instead of one
    refusal. Never raises a LedgerError: the editor shows everything at once."""
    signs = BadRows()
    _check_signs(spec, lines, signs)
    sign_problems: dict[int, list[CellProblem]] = {}
    for p in signs.cells:
        sign_problems.setdefault(p.line, []).append(p)
    results: list[LineResult] = []
    occurrences: Counter[tuple[str, ...]] = Counter()
    for line in lines:
        if line.number in sign_problems:
            results.append(LineResult(line, "error", None, sign_problems[line.number]))
            continue
        results.append(_read_line(spec, line, occurrences))
    file_errors: list[tuple[str, str]] = []
    detail = _group_references(spec, results)
    if detail:
        file_errors.append(("reference_not_unique", detail))
    return MappedPreview(results, file_errors)
