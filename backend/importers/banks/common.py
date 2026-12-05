"""Shared pieces of the bank CSV parsers. Pure: no DB, no network.

Money is parsed from the text into integer cents with integer arithmetic only; a grep test
keeps binary floating point and decimal types out of this package.
"""

import csv
import datetime
import hashlib
import io
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from ledger.errors import LedgerError
from sharelo.params import DATE_MAX, DATE_MIN, INT_MAX

REVOLUT = "revolut"
WISE = "wise"

REQUIRED: dict[str, list[str]] = {
    REVOLUT: [
        "Type",
        "Product",
        "Started Date",
        "Completed Date",
        "Description",
        "Amount",
        "Fee",
        "Currency",
        "State",
        "Balance",
    ],
    WISE: ["TransferWise ID", "Date", "Amount", "Currency", "Description", "Merchant"],
}


@dataclass(frozen=True)
class BankRow:
    date: datetime.date
    amount_cents: int  # always positive: money out of the account
    currency: str
    description: str
    merchant: str
    external_id: str
    raw: dict[str, str] = field(compare=False)
    kind: str = field(default="", compare=False)  # Revolut Type / Wise id prefix, for reports


@dataclass(frozen=True)
class CsvLine:
    number: int  # 1-based line number in the file, for error messages
    values: dict[str, str]


class CellError(ValueError):
    """One unreadable cell. Internal to this package: every parser turns it into a BadRows entry,
    so the only exception that leaves the package is LedgerError."""

    def __init__(self, code: str, text: str) -> None:
        self.code = code
        super().__init__(f"{code}: {text!r}")


DECIMALS = (".", ",")
# Thousands separators a mapping may name. " " and NBSP are one family (either accepts space,
# NBSP and narrow NBSP); "'" also accepts the typographic apostrophe Swiss exports use.
THOUSANDS: dict[str | None, str] = {
    None: "",
    ".": ".",
    ",": ",",
    " ": " \u00a0\u202f",
    "\u00a0": " \u00a0\u202f",
    "'": "'\u2019",
}


@dataclass(frozen=True)
class AmountSpec:
    """How one file writes amounts. The mapping decides, never the value (`1.234` is 123400 or
    an error depending on the spec, never guessed)."""

    decimal: str = "."
    thousands: str | None = None

    def __post_init__(self) -> None:
        if self.decimal not in DECIMALS:
            raise ValueError(f"decimal separator must be one of {DECIMALS}")
        if self.thousands not in THOUSANDS:
            raise ValueError(f"thousands separator must be one of {sorted(map(repr, THOUSANDS))}")
        if self.thousands is not None and self.decimal in THOUSANDS[self.thousands]:
            raise ValueError("thousands and decimal separators must differ")

    def parse(self, text: str) -> int:
        return parse_cents(text, self.decimal, self.thousands)


def _amount_pattern(decimal: str, thousands: str | None, frac: str) -> re.Pattern[str]:
    # [0-9], never \d: \d matches non-ASCII digits, which int() would then accept.
    if thousands is None:
        whole = "[0-9]+"
    else:
        sep = "[" + re.escape(THOUSANDS[thousands]) + "]"
        whole = f"(?:[0-9]{{1,3}}(?:{sep}[0-9]{{3}})+|[0-9]+)"
    return re.compile(
        rf"^(?P<lead>[+-]?)(?P<whole>{whole})(?:{re.escape(decimal)}(?P<frac>{frac}))?(?P<trail>-?)$"
    )


def parse_cents(text: str, decimal: str = ".", thousands: str | None = None) -> int:
    """`"-1.234,5"` (decimal ",", thousands ".") → -123450, integer arithmetic only.

    Raises CellError `amount_too_many_decimals` when the only problem is a third decimal digit,
    else `amount_invalid`. Revolut and Wise call it with the defaults.
    """
    AmountSpec(decimal, thousands)  # validates the pair
    value = text.strip()
    match = _amount_pattern(decimal, thousands, "[0-9]{1,2}").match(value)
    if match is None:
        if _amount_pattern(decimal, thousands, "[0-9]{3,}").match(value):
            raise CellError("amount_too_many_decimals", text)
        raise CellError("amount_invalid", text)
    lead, trail = match.group("lead"), match.group("trail")
    if lead and trail:
        raise CellError("amount_invalid", text)
    digits = re.sub("[^0-9]", "", match.group("whole"))
    cents = int(digits) * 100 + int((match.group("frac") or "0").ljust(2, "0"))
    if cents > INT_MAX:
        raise CellError("amount_invalid", text)
    return -cents if (lead == "-" or trail == "-") else cents


def _is_blank_or_zero(text: str, spec: AmountSpec) -> bool:
    return not text.strip() or spec.parse(text) == 0


def cell_sign(text: str) -> str:
    """`-` when the cell is written negative (leading or trailing minus), else `+`."""
    value = text.strip()
    return "-" if value.startswith("-") or value.endswith("-") else "+"


def debit_credit(debit_text: str, credit_text: str, spec: AmountSpec) -> int:
    """Two-column amounts → signed cents, money out negative; 0 when both sides are empty.

    A side that is blank or zero counts as empty. Each cell is read by magnitude: callers run
    `column_signs` on both columns of the file first, so a sign here is the column's convention,
    never a per-row direction.
    """
    debit_empty = _is_blank_or_zero(debit_text, spec)
    credit_empty = _is_blank_or_zero(credit_text, spec)
    if not debit_empty and not credit_empty:
        raise CellError("amount_invalid", f"{debit_text} / {credit_text}")
    if not debit_empty:
        return -abs(spec.parse(debit_text))
    if not credit_empty:
        return abs(spec.parse(credit_text))
    return 0


def column_signs(lines: Iterable["CsvLine"], column: str, spec: AmountSpec) -> list["CsvLine"]:
    """Lines whose cell in `column` breaks the column's one sign convention; [] when consistent.

    Over the column's readable non-zero cells, every cell must be unsigned/`+` or every cell
    negative. A mixed column (a negative Dare cell is a reversal) cannot be read by magnitude,
    so the lines of the less frequent sign are returned (on a tie, every negative line).
    Unreadable cells are left to the row parser, which reports them with their own code.
    """
    signed: list[tuple[CsvLine, str]] = []
    for line in lines:
        text = line.values.get(column, "")
        try:
            if _is_blank_or_zero(text, spec):
                continue
        except CellError:
            continue
        signed.append((line, cell_sign(text)))
    counts = Counter(sign for _, sign in signed)
    if len(counts) < 2:
        return []
    minority = "+" if counts["+"] < counts["-"] else "-"
    return [line for line, sign in signed if sign == minority]


def normalise_header(text: str) -> str:
    """NFC, whitespace runs (NBSP too) collapsed, casefolded: "Completed\u00a0date" matches."""
    return " ".join(unicodedata.normalize("NFC", text).split()).casefold()


DATE_FORMATS: dict[str, re.Pattern[str]] = {
    "DD.MM.YYYY": re.compile(r"^(?P<d>[0-9]{1,2})\.(?P<m>[0-9]{1,2})\.(?P<y>[0-9]{4})$"),
    "DD/MM/YYYY": re.compile(r"^(?P<d>[0-9]{1,2})/(?P<m>[0-9]{1,2})/(?P<y>[0-9]{4})$"),
    "YYYY-MM-DD": re.compile(r"^(?P<y>[0-9]{4})-(?P<m>[0-9]{1,2})-(?P<d>[0-9]{1,2})$"),
    "DD.MM.YY": re.compile(r"^(?P<d>[0-9]{1,2})\.(?P<m>[0-9]{1,2})\.(?P<y>[0-9]{2})$"),
}


def parse_date(text: str, fmt: str) -> datetime.date:
    """One explicit format per file; never guessed per row. `DD.MM.YY` means 20YY."""
    pattern = DATE_FORMATS[fmt]
    match = pattern.match(text.strip())
    if match is None:
        raise CellError("date_invalid", text)
    year = int(match.group("y")) + (2000 if fmt == "DD.MM.YY" else 0)
    try:
        day = datetime.date(year, int(match.group("m")), int(match.group("d")))
    except ValueError as exc:
        raise CellError("date_invalid", text) from exc
    if not DATE_MIN <= day <= DATE_MAX:
        raise CellError("date_invalid", text)
    return day


def read_csv(data: bytes) -> tuple[list[str], list[CsvLine]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise LedgerError("unknown_bank_format", "file is not UTF-8 text") from exc
    reader = csv.reader(io.StringIO(text, newline=""))
    header: list[str] = []
    lines: list[CsvLine] = []
    for cells in reader:
        if not any(c.strip() for c in cells):
            continue
        if not header:
            header = [c.strip() for c in cells]
            continue
        values = {name: (cells[i] if i < len(cells) else "") for i, name in enumerate(header)}
        lines.append(CsvLine(reader.line_num, values))
    return header, lines


def _columns_for(header: list[str], required: list[str]) -> tuple[dict[str, str], list[str]]:
    """Canonical required name → the file's column, plus the required names not found."""
    by_norm: dict[str, list[str]] = {}
    for name in header:
        by_norm.setdefault(normalise_header(name), []).append(name)
    found: dict[str, str] = {}
    missing: list[str] = []
    for col in required:
        matches = by_norm.get(normalise_header(col), [])
        if len(matches) > 1:
            # Never pick one silently: the two columns may hold different values.
            shown = ", ".join(repr(m) for m in matches)
            raise LedgerError("unknown_bank_format", f"columns {shown} are all read as {col!r}")
        if matches:
            found[col] = matches[0]
        else:
            missing.append(col)
    return found, missing


def detect(header: list[str]) -> str:
    missing: dict[str, list[str]] = {}
    for bank, cols in REQUIRED.items():
        _, missing[bank] = _columns_for(header, cols)
        if not missing[bank]:
            return bank
    detail = "; ".join(f"{bank} missing: {', '.join(cols)}" for bank, cols in missing.items())
    raise LedgerError("unknown_bank_format", detail)


def canonical_lines(source: str, header: list[str], lines: list[CsvLine]) -> list[CsvLine]:
    """Re-key each line so the parser's REQUIRED spelling reads the file's matching column.

    Other columns keep their own text; a file whose headers already match is unchanged.
    """
    found, _ = _columns_for(header, REQUIRED[source])
    renames = {actual: canon for canon, actual in found.items() if actual != canon}
    if not renames:
        return lines
    return [
        CsvLine(line.number, {renames.get(k, k): v for k, v in line.values.items()})
        for line in lines
    ]


@dataclass(frozen=True)
class CellProblem:
    line: int
    column: str
    value: str
    code: str


class BadRows:
    """Collects every unreadable row, so one error lists them all."""

    def __init__(self) -> None:
        self.problems: list[str] = []
        # The same problems, structured, for the mapping preview's per-cell errors (042).
        self.cells: list[CellProblem] = []

    def add(self, line: CsvLine, column: str, value: str, code: str = "") -> None:
        suffix = f" ({code})" if code else ""
        self.problems.append(f"line {line.number}: {column} {value!r}{suffix}")
        self.cells.append(CellProblem(line.number, column, value, code))

    def raise_if_any(self) -> None:
        if self.problems:
            raise LedgerError("bad_bank_row", "; ".join(self.problems))


def collapse_spaces(text: str) -> str:
    return " ".join(text.split())


# --- Any bank's file (042): decoding, splitting, header lookup. ---

ENCODINGS = ("utf-8", "cp1252", "latin-1")
DELIMITERS = (",", ";", "\t", "|")


def decode_chain(data: bytes) -> tuple[str, str]:
    """Strict UTF-8 (BOM allowed), else strict cp1252, else latin-1 (always decodes).

    Never a replacement character. UTF-8 is tried first, so UTF-8 bytes are never read as cp1252.
    """
    try:
        return data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252"), "cp1252"
    except UnicodeDecodeError:
        return data.decode("latin-1"), "latin-1"


def decode_as(data: bytes, encoding: str) -> str | None:
    """One explicit encoding, strict; None when the bytes are not in it."""
    try:
        return data.decode("utf-8-sig" if encoding == "utf-8" else encoding)
    except UnicodeDecodeError:
        return None


@dataclass(frozen=True)
class RawRow:
    number: int  # line number in the file where the row ends
    cells: list[str]


def split_rows(text: str, delimiter: str) -> list[RawRow]:
    """Every non-blank CSV row with its line number."""
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    rows: list[RawRow] = []
    try:
        for cells in reader:
            if any(c.strip() for c in cells):
                rows.append(RawRow(reader.line_num, cells))
    except csv.Error as exc:
        raise LedgerError("unknown_bank_format", f"the file is not readable CSV: {exc}") from exc
    return rows


def header_columns(cells: list[str]) -> list[str]:
    """The header cells as written, blanks dropped; two cells with one normalised name refuse."""
    seen: dict[str, str] = {}
    columns: list[str] = []
    for cell in cells:
        name = cell.strip()
        if not name:
            continue
        key = normalise_header(name)
        if key in seen:
            raise LedgerError(
                "duplicate_column",
                f"columns {seen[key]!r} and {name!r} are both read as {key!r}",
            )
        seen[key] = name
        columns.append(name)
    return columns


def fingerprint(columns: Iterable[str]) -> str:
    """sha256 of the sorted set of normalised header names (ADR 011)."""
    names = sorted({normalise_header(c) for c in columns if c.strip()})
    return hashlib.sha256("\x1f".join(names).encode()).hexdigest()


def keyed_lines(rows: list[RawRow], header_index: int) -> list[CsvLine]:
    """Lines after the header, keyed by the normalised header name; blank-named columns dropped."""
    names = [normalise_header(c) for c in rows[header_index].cells]
    lines: list[CsvLine] = []
    for row in rows[header_index + 1 :]:
        values = {
            name: (row.cells[i] if i < len(row.cells) else "")
            for i, name in enumerate(names)
            if name
        }
        lines.append(CsvLine(row.number, values))
    return lines
