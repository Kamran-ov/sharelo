"""Guess how an unknown bank's CSV is written (042). Pure: no DB, stores nothing.

The guesses only pre-fill the wizard; the user confirms them against a live preview, and the
saved mapping decides from then on (`formats.py`).
"""

from collections import Counter
from dataclasses import dataclass, field

from importers.banks.common import (
    DATE_FORMATS,
    DELIMITERS,
    ENCODINGS,
    AmountSpec,
    CellError,
    RawRow,
    decode_as,
    decode_chain,
    header_columns,
    keyed_lines,
    normalise_header,
    parse_date,
    split_rows,
)
from ledger.errors import LedgerError

SCAN_LINES = 50
LOOKAHEAD = 10
SAMPLE_LINES = 50

# Thousands variants first: a sample month with no amount >= 1000 must not save
# `thousands: null` and break next month's `1.234,56` (plan review round 1). A thousands group is
# exactly three digits in `parse_cents`, so `4.50` never reads under (",", ".").
AMOUNT_SPECS: tuple[tuple[str, str | None], ...] = (
    (",", "."),
    (".", ","),
    (",", " "),
    (".", " "),
    (".", "'"),
    (".", None),
    (",", None),
)

# Exact normalised header names, in priority order (English and Italian).
VOCABULARY: dict[str, tuple[str, ...]] = {
    "date": (
        "data contabile",
        "data operazione",
        "booking date",
        "transaction date",
        "date",
        "data",
        "completed date",
        # Value date last: it is the settlement day, not the day of the purchase.
        "data valuta",
        "value date",
    ),
    "amount": ("amount", "importo", "importo (eur)", "amount (eur)"),
    "debit": ("debit", "dare", "uscite", "addebiti", "money out", "paid out"),
    "credit": ("credit", "avere", "entrate", "accrediti", "money in", "paid in"),
    "description": (
        "description",
        "descrizione",
        "causale",
        "descrizione operazione",
        "details",
        "dettagli",
        "narrative",
        "memo",
    ),
    "merchant": ("merchant", "esercente", "payee", "beneficiario"),
    "reference": ("reference", "riferimento", "transaction id", "id operazione", "cro"),
    "currency": ("currency", "divisa", "valuta", "ccy"),
}


@dataclass(frozen=True)
class Guesses:
    date_column: str | None = None
    date_format: str | None = None
    amount_mode: str | None = None  # "signed" | "debit_credit"
    amount_column: str | None = None
    debit_column: str | None = None
    credit_column: str | None = None
    money_out: str = "negative"
    decimal: str | None = None
    thousands: str | None = None
    description_columns: tuple[str, ...] = ()
    merchant_column: str | None = None
    reference_column: str | None = None
    currency_column: str | None = None


@dataclass(frozen=True)
class Sniff:
    encoding: str
    delimiter: str
    header_row: int | None
    columns: list[str]  # as written, blanks dropped
    guesses: Guesses
    lines: list[RawRow] = field(default_factory=list)


def _reads_as_amount(text: str) -> bool:
    for decimal, thousands in AMOUNT_SPECS:
        try:
            AmountSpec(decimal, thousands).parse(text)
            return True
        except CellError:
            continue
    return False


def _reads_as_date(text: str) -> bool:
    for fmt in DATE_FORMATS:
        try:
            parse_date(text, fmt)
            return True
        except CellError:
            continue
    return False


def _non_blank(row: RawRow) -> list[str]:
    return [c for c in row.cells if c.strip()]


def guess_delimiter(text: str) -> str:
    """The candidate whose modal field count (cells incl. blanks) is >= 2 and covers the most of
    the first 50 lines; ties in DELIMITERS order."""
    best, best_score = DELIMITERS[0], 0
    for delimiter in DELIMITERS:
        try:
            rows = split_rows(text, delimiter)[:SCAN_LINES]
        except LedgerError:
            continue
        counts = Counter(len(r.cells) for r in rows)
        if not counts:
            continue
        width, score = max(counts.items(), key=lambda kv: (kv[1], kv[0]))
        if width >= 2 and score > best_score:
            best, best_score = delimiter, score
    return best


def find_header(rows: list[RawRow]) -> int | None:
    """Index of the header row among the first 50 rows, or None.

    The first row with (a) >= 2 non-blank cells, (b) no cell that reads as an amount or a date,
    and (c) at least as many non-blank cells as any of the next 10 rows. (c) uses non-blank
    counts, so a header wider than its data lines (Dare/Avere with the unused side blank) is
    found, while an info line like `Periodo;01/10/2026 - 31/10/2026;;;;` is skipped.
    """
    scan = rows[:SCAN_LINES]
    for i, row in enumerate(scan):
        cells = _non_blank(row)
        if len(cells) < 2:
            continue
        if any(_reads_as_amount(c) or _reads_as_date(c) for c in cells):
            continue
        following = [len(_non_blank(r)) for r in rows[i + 1 : i + 1 + LOOKAHEAD]]
        if len(cells) >= max(following, default=0):
            return i
    return None


def _first(columns: list[str], field_name: str) -> str | None:
    by_norm = {normalise_header(c): c for c in columns}
    for word in VOCABULARY[field_name]:
        if word in by_norm:
            return normalise_header(by_norm[word])
    return None


def _guess_date_format(values: list[str]) -> str | None:
    cells = [v for v in values if v.strip()]
    if not cells:
        return None
    for fmt in DATE_FORMATS:
        try:
            for c in cells:
                parse_date(c, fmt)
            return fmt
        except CellError:
            continue
    return None


def _guess_amount_spec(values: list[str]) -> tuple[str, str | None] | None:
    cells = [v for v in values if v.strip()]
    if not cells:
        return None
    for decimal, thousands in AMOUNT_SPECS:
        spec = AmountSpec(decimal, thousands)
        try:
            for c in cells:
                spec.parse(c)
            return decimal, thousands
        except CellError:
            continue
    return None


def guess_fields(columns: list[str], rows: list[RawRow], header_index: int) -> Guesses:
    """Per-field guesses; column names in the result are normalised."""
    lines = keyed_lines(rows, header_index)[:SAMPLE_LINES]
    norm = [normalise_header(c) for c in columns]
    date_column = _first(columns, "date")
    debit, credit = _first(columns, "debit"), _first(columns, "credit")
    amount = _first(columns, "amount")
    if debit and credit:
        mode, amount_columns = "debit_credit", [debit, credit]
        amount = None
    elif amount:
        mode, amount_columns = "signed", [amount]
        debit = credit = None
    else:
        mode, amount_columns = None, []
        debit = credit = None
    spec = _guess_amount_spec([ln.values.get(c, "") for ln in lines for c in amount_columns])
    descriptions = tuple(c for c in norm if c in VOCABULARY["description"])[:3]
    return Guesses(
        date_column=date_column,
        date_format=(
            _guess_date_format([ln.values.get(date_column, "") for ln in lines])
            if date_column
            else None
        ),
        amount_mode=mode,
        amount_column=amount,
        debit_column=debit,
        credit_column=credit,
        decimal=spec[0] if spec else None,
        thousands=spec[1] if spec else None,
        description_columns=descriptions,
        merchant_column=_first(columns, "merchant"),
        reference_column=_first(columns, "reference"),
        currency_column=_first(columns, "currency"),
    )


def decode(data: bytes, encoding: str | None) -> tuple[str, str]:
    """(text, encoding used): the explicit encoding, strict, or the decode chain."""
    if encoding is None:
        return decode_chain(data)
    if encoding not in ENCODINGS:
        raise LedgerError("mapping_invalid", f"encoding must be one of {', '.join(ENCODINGS)}")
    text = decode_as(data, encoding)
    if text is None:
        raise LedgerError("mapping_invalid", f"the file is not {encoding} text")
    return text, encoding


def header_index_for(rows: list[RawRow], header_row: int | None) -> int | None:
    """Index of the row on line `header_row` (an override), else the guessed header."""
    if header_row is None:
        return find_header(rows)
    for i, row in enumerate(rows[:SCAN_LINES]):
        if row.number == header_row:
            return i
    raise LedgerError(
        "header_row_invalid",
        f"line {header_row} is not one of the first {SCAN_LINES} non-blank lines of the file",
    )


def sniff(
    data: bytes,
    encoding: str | None = None,
    delimiter: str | None = None,
    header_row: int | None = None,
) -> Sniff:
    text, used = decode(data, encoding)
    if delimiter is not None and delimiter not in DELIMITERS:
        raise LedgerError("mapping_invalid", "delimiter must be one of , ; tab |")
    delimiter = delimiter or guess_delimiter(text)
    rows = split_rows(text, delimiter)
    index = header_index_for(rows, header_row)
    if index is None:
        return Sniff(used, delimiter, None, [], Guesses(), rows[:SAMPLE_LINES])
    columns = header_columns(rows[index].cells)
    return Sniff(
        used,
        delimiter,
        rows[index].number,
        columns,
        guess_fields(columns, rows, index),
        rows[:SAMPLE_LINES],
    )
