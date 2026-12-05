"""A user-mapped bank CSV (ticket 042's BankFormat) → money-out BankRows. Pure: no DB.

Row ids follow docs/adr/010-mapped-bank-row-ids.md, FROZEN once a real file is staged.
Nothing stages a mapped file before 042 adds the source value and the BankFormat model.
"""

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


@dataclass(frozen=True)
class MappedSpec:
    format_id: int
    date_column: str
    date_format: str
    default_currency: str
    description_columns: tuple[str, ...]
    amount: AmountSpec = field(default_factory=AmountSpec)
    # Either one signed column ...
    amount_column: str | None = None
    money_out_negative: bool = True
    # ... or a debit/credit pair (Dare/Avere).
    debit_column: str | None = None
    credit_column: str | None = None
    merchant_column: str | None = None
    reference_column: str | None = None
    currency_column: str | None = None

    def __post_init__(self) -> None:
        single = self.amount_column is not None
        pair = self.debit_column is not None and self.credit_column is not None
        if single == pair or (not pair and (self.debit_column or self.credit_column)):
            raise ValueError("map either one amount column or a debit and a credit column")
        if not 1 <= len(self.description_columns) <= 3:
            raise ValueError("map one to three description columns")


@dataclass(frozen=True)
class MappedParse:
    rows: list[BankRow]
    ignored: int  # money in, zero, and lines without date and amount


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


def reference_id(format_id: int, reference: str) -> str:
    # FROZEN recipe (ADR 010): the bank's own reference, scoped by the format.
    return f"bkref:{format_id}:{reference}"


def _cell(line: CsvLine, column: str | None) -> str:
    return line.values.get(column, "") if column else ""


def _amount_cells(spec: MappedSpec, line: CsvLine) -> list[str]:
    if spec.amount_column is not None:
        return [_cell(line, spec.amount_column)]
    return [_cell(line, spec.debit_column), _cell(line, spec.credit_column)]


def _repeated_references(spec: MappedSpec, lines: list[CsvLine]) -> str:
    """A repeated reference refuses the file: merging two rows into one id would drop money."""
    seen: dict[str, list[int]] = {}
    for line in lines:
        ref = _cell(line, spec.reference_column).strip()
        if ref:
            seen.setdefault(ref, []).append(line.number)
    repeated = [(ref, nums) for ref, nums in seen.items() if len(nums) > 1]
    return "; ".join(
        f"reference {ref!r} on lines {', '.join(map(str, nums))}" for ref, nums in repeated
    )


def _check_references(spec: MappedSpec, lines: list[CsvLine]) -> None:
    detail = _repeated_references(spec, lines)
    if detail:
        raise LedgerError("reference_not_unique", detail)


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
    kind: str  # "out" | "in" (money in or zero) | "ignored" (no date, no amount) | "error"
    row: BankRow | None
    problems: list[CellProblem]


def _read_line(
    spec: MappedSpec, line: CsvLine, occurrences: Counter[tuple[str, int, str]]
) -> LineResult:
    """One line → its result. The only reader of a mapped line: parse and preview both use it,
    so a clean preview and the upload read the same rows and the same ids."""
    bad = BadRows()

    def failed() -> LineResult:
        return LineResult(line, "error", None, bad.cells)

    date_text = _cell(line, spec.date_column)
    amount_texts = _amount_cells(spec, line)
    if not date_text.strip() and not any(t.strip() for t in amount_texts):
        return LineResult(line, "ignored", None, [])  # opening/closing balance and total lines
    try:
        day = parse_date(date_text, spec.date_format)
    except CellError as exc:
        bad.add(line, spec.date_column, date_text, exc.code)
    try:
        if spec.amount_column is not None:
            signed = spec.amount.parse(amount_texts[0])
            out = -signed if spec.money_out_negative else signed
        else:
            out = -debit_credit(amount_texts[0], amount_texts[1], spec.amount)
    except CellError as exc:
        column = spec.amount_column or f"{spec.debit_column}/{spec.credit_column}"
        bad.add(line, column, " / ".join(amount_texts), exc.code)
        return failed()
    if bad.cells:
        return failed()
    if out <= 0:
        return LineResult(line, "in", None, [])  # money in, or nothing moved
    currency = (_cell(line, spec.currency_column).strip() or spec.default_currency).upper()
    if len(currency) != 3 or not currency.isascii() or not currency.isalpha():
        bad.add(line, spec.currency_column or "currency", currency, "currency_invalid")
        return failed()
    description = DESCRIPTION_JOIN.join(
        collapse_spaces(_cell(line, c)) for c in spec.description_columns if _cell(line, c).strip()
    )
    if spec.reference_column is not None:
        ref = _cell(line, spec.reference_column).strip()
        if not ref or len(ref) > MAX_REFERENCE_LENGTH:
            bad.add(line, spec.reference_column, ref, "reference_invalid")
            return failed()
        external_id = reference_id(spec.format_id, ref)
    else:
        key = (day.isoformat(), out, normalise_description(description))
        external_id = content_id(spec.format_id, key[0], out, description, occurrences[key])
        occurrences[key] += 1
    row = BankRow(
        date=day,
        amount_cents=out,
        currency=currency,
        description=description,
        merchant=collapse_spaces(_cell(line, spec.merchant_column)),
        external_id=external_id,
        raw=dict(line.values),
    )
    return LineResult(line, "out", row, [])


def parse(lines: list[CsvLine], spec: MappedSpec) -> MappedParse:
    bad = BadRows()
    if spec.reference_column is not None:
        _check_references(spec, lines)
    if not _check_signs(spec, lines, bad):
        bad.raise_if_any()
    rows: list[BankRow] = []
    ignored = 0
    occurrences: Counter[tuple[str, int, str]] = Counter()
    for line in lines:
        result = _read_line(spec, line, occurrences)
        if result.kind == "error":
            for p in result.problems:
                bad.add(line, p.column, p.value, p.code)
        elif result.row is not None:
            rows.append(result.row)
        else:
            ignored += 1
    bad.raise_if_any()
    return MappedParse(rows, ignored)


@dataclass
class MappedPreview:
    lines: list[LineResult]
    file_errors: list[tuple[str, str]]  # (code, message): problems no single cell owns

    @property
    def clean(self) -> bool:
        return not self.file_errors and all(r.kind != "error" for r in self.lines)


def preview(lines: list[CsvLine], spec: MappedSpec) -> MappedPreview:
    """Every line of the file read as the upload would, with errors per cell instead of one
    refusal. Never raises a LedgerError: the wizard shows everything at once."""
    file_errors: list[tuple[str, str]] = []
    if spec.reference_column is not None:
        detail = _repeated_references(spec, lines)
        if detail:
            file_errors.append(("reference_not_unique", detail))
    signs = BadRows()
    _check_signs(spec, lines, signs)
    sign_problems: dict[int, list[CellProblem]] = {}
    for p in signs.cells:
        sign_problems.setdefault(p.line, []).append(p)
    results: list[LineResult] = []
    occurrences: Counter[tuple[str, int, str]] = Counter()
    for line in lines:
        if line.number in sign_problems:
            results.append(LineResult(line, "error", None, sign_problems[line.number]))
            continue
        results.append(_read_line(spec, line, occurrences))
    return MappedPreview(results, file_errors)
