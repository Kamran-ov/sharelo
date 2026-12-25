"""Splitwise's group CSV export -> rows. Pure: no DB, no network (plan 035 section 1).

Layout: `Date,Description,Category,Cost,Currency,<Person 1>,<Person 2>,…`, one row per expense or
payment, person cells = that person's net for the row (positive = paid more than their share),
and one `Total balance` line per currency. Columns are read by name. Amounts are parsed from
their text into integer cents; nothing here ever goes through a binary float.

`import csv` below is the stdlib module: imports are absolute, and this package's directory is
never on `sys.path` (pinned by `test_parser_uses_stdlib_csv`).
"""

import csv
import datetime
import io
import re
from dataclasses import dataclass, field

from importers import limits
from ledger.errors import LedgerError

REQUIRED = ("Date", "Description", "Category", "Cost", "Currency")
TOTAL_DESCRIPTION = "total balance"
FORMAT_ERROR = "splitwise_csv_format"

# (strptime format, label shown to the user). Order = preference when several fit.
DATE_FORMATS = (
    ("%Y-%m-%d", "YYYY-MM-DD"),
    ("%d/%m/%Y", "DD/MM/YYYY"),
    ("%m/%d/%Y", "MM/DD/YYYY"),
    ("%d.%m.%Y", "DD.MM.YYYY"),
)
DMY, MDY = "DD/MM/YYYY", "MM/DD/YYYY"
_ISO_WITH_TIME = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T]")
_DECIMAL_MARK = re.compile(r"[.,](\d{1,2})$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True)
class CsvRow:
    line: int
    date: datetime.date
    description: str
    category: str
    cost_cents: int
    currency: str
    nets: dict[str, int]


@dataclass
class CsvFile:
    people: list[str]
    rows: list[CsvRow]
    totals: dict[str, dict[str, int]]
    date_format: str
    date_ambiguous: bool
    decimal: str
    errors: list[tuple[int, str, str]] = field(default_factory=list)

    @property
    def currencies(self) -> list[str]:
        return sorted({r.currency for r in self.rows} | set(self.totals))

    def has_amounts(self, name: str) -> bool:
        # A one-person export (036) has all-zero nets, but every row is that person's spending.
        if self.people == [name] and any(r.cost_cents for r in self.rows):
            return True
        if any(r.nets.get(name) for r in self.rows):
            return True
        return any(t.get(name) for t in self.totals.values())


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise LedgerError(FORMAT_ERROR, "file is not UTF-8 text") from exc


def _delimiter(text: str) -> str:
    header = next((line for line in text.splitlines() if line.strip()), "")
    return ";" if header.count(";") > header.count(",") else ","


def _detect_decimal(cells: list[str]) -> str:
    marks = set()
    for cell in cells:
        match = _DECIMAL_MARK.search(cell.strip())
        if match:
            marks.add(cell.strip()[match.start()])
    if len(marks) > 1:
        raise LedgerError(FORMAT_ERROR, "ambiguous decimal separator: both '.' and ',' are used")
    return marks.pop() if marks else "."


def _amount_pattern(decimal: str) -> re.Pattern[str]:
    thousands = "," if decimal == "." else "."
    t, d = re.escape(thousands), re.escape(decimal)
    return re.compile(rf"^(\d{{1,3}}(?:{t}\d{{3}})+|\d+)(?:{d}(\d{{1,2}}))?$")


def parse_amount(text: str, pattern: re.Pattern[str], thousands: str) -> int:
    """'-1.200,5' -> -120050 for a decimal-comma file. ValueError when it is not an amount."""
    body = text.strip()
    negative = body.startswith("-")
    if negative:
        body = body[1:]
    match = pattern.match(body)
    if match is None:
        raise ValueError(text)
    units = int(match.group(1).replace(thousands, ""))
    fraction = int((match.group(2) or "").ljust(2, "0"))
    cents = units * 100 + fraction
    return -cents if negative else cents


def _normal_date(value: str) -> str:
    value = value.strip()
    match = _ISO_WITH_TIME.match(value)
    return match.group(1) if match else value


def _parses(value: str, fmt: str) -> bool:
    try:
        datetime.datetime.strptime(value, fmt)
    except ValueError:
        return False
    return True


def _detect_date_format(values: list[str], date_order: str | None) -> tuple[str, str, bool]:
    """(strptime format, label, ambiguous)."""
    if not values:
        return DATE_FORMATS[0][0], DATE_FORMATS[0][1], False
    fits = [(f, label) for f, label in DATE_FORMATS if all(_parses(v, f) for v in values)]
    if not fits:
        best = max(DATE_FORMATS, key=lambda fl: sum(_parses(v, fl[0]) for v in values))
        bad = next(v for v in values if not _parses(v, best[0]))
        raise LedgerError(FORMAT_ERROR, f"unknown date format: {bad!r}")
    labels = [label for _, label in fits]
    ambiguous = DMY in labels and MDY in labels
    if ambiguous:
        wanted = MDY if date_order == "mdy" else DMY
        fmt = next(f for f, label in fits if label == wanted)
        return fmt, wanted, True
    return fits[0][0], fits[0][1], False


def _header(row: list[str]) -> tuple[dict[str, int], list[tuple[int, str]]]:
    names = [cell.strip() for cell in row]
    index = {name: i for i, name in enumerate(names) if name in REQUIRED}
    missing = [name for name in REQUIRED if name not in index]
    if missing:
        raise LedgerError(FORMAT_ERROR, f"missing column(s): {', '.join(missing)}")
    start = max(index.values()) + 1
    people = [(i, names[i]) for i in range(start, len(names)) if names[i]]
    if not people:
        raise LedgerError(FORMAT_ERROR, "no person columns after the Currency column")
    seen = [name for _, name in people]
    duplicates = sorted({n for n in seen if seen.count(n) > 1})
    if duplicates:
        raise LedgerError(FORMAT_ERROR, f"person column(s) given twice: {', '.join(duplicates)}")
    return index, people


def parse_csv(data: bytes, date_order: str | None = None) -> CsvFile:
    """Raises LedgerError for a file it cannot read at all; collects per-row problems in
    `errors` so the preview can list every one of them."""
    text = _decode(data)
    reader = csv.reader(io.StringIO(text), delimiter=_delimiter(text))
    lines: list[tuple[int, list[str]]] = []
    try:
        for row in reader:
            if any(cell.strip() for cell in row):
                limits.check_row(len(lines) + 1, len(row))
                lines.append((reader.line_num, row))
    except csv.Error as exc:  # e.g. one cell over 128 KB
        raise LedgerError(FORMAT_ERROR, f"the file is not readable CSV: {exc}") from exc
    if not lines:
        raise LedgerError(FORMAT_ERROR, "the file is empty")
    index, people = _header(lines[0][1])
    width = max(index.values()) + 1

    def cell(row: list[str], i: int) -> str:
        return row[i].strip() if i < len(row) else ""

    data_lines: list[tuple[int, list[str]]] = []
    total_lines: list[tuple[int, list[str]]] = []
    errors: list[tuple[int, str, str]] = []
    for line, row in lines[1:]:
        if len(row) < width:
            errors.append((line, "splitwise_csv_row", "missing cells"))
            continue
        if cell(row, index["Description"]).lower() == TOTAL_DESCRIPTION:
            total_lines.append((line, row))
        else:
            data_lines.append((line, row))
    if not total_lines:
        raise LedgerError(FORMAT_ERROR, "no 'Total balance' row")

    amount_cells = [cell(r, index["Cost"]) for _, r in data_lines]
    amount_cells += [cell(r, i) for _, r in data_lines + total_lines for i, _ in people]
    decimal = _detect_decimal([c for c in amount_cells if c])
    thousands = "," if decimal == "." else "."
    pattern = _amount_pattern(decimal)

    date_values = [_normal_date(cell(r, index["Date"])) for _, r in data_lines]
    fmt, label, ambiguous = _detect_date_format(date_values, date_order)

    def nets_of(line: int, row: list[str]) -> dict[str, int] | None:
        out: dict[str, int] = {}
        ok = True
        for i, name in people:
            text = cell(row, i)
            if not text:
                out[name] = 0
                continue
            try:
                out[name] = parse_amount(text, pattern, thousands)
            except ValueError:
                errors.append((line, "splitwise_amount", f"{name} {text!r}"))
                ok = False
        return out if ok else None

    totals: dict[str, dict[str, int]] = {}
    for line, row in total_lines:
        currency = cell(row, index["Currency"]).upper()
        if not _CURRENCY.match(currency):
            errors.append((line, "invalid_currency", repr(currency)))
            continue
        if currency in totals:
            raise LedgerError(FORMAT_ERROR, f"two 'Total balance' rows for {currency}")
        nets = nets_of(line, row)
        if nets is not None:
            totals[currency] = nets

    rows: list[CsvRow] = []
    for (line, row), date_text in zip(data_lines, date_values, strict=True):
        cost_text = cell(row, index["Cost"])
        currency = cell(row, index["Currency"]).upper()
        problems = len(errors)
        try:
            cost = parse_amount(cost_text, pattern, thousands)
            if cost < 0:
                errors.append((line, "splitwise_amount", f"Cost {cost_text!r} is below zero"))
        except ValueError:
            errors.append((line, "splitwise_amount", f"Cost {cost_text!r}"))
        if not _CURRENCY.match(currency):
            errors.append((line, "invalid_currency", repr(currency)))
        nets = nets_of(line, row)
        if len(errors) != problems or nets is None:
            continue
        rows.append(
            CsvRow(
                line=line,
                date=datetime.datetime.strptime(date_text, fmt).date(),
                description=cell(row, index["Description"]),
                category=cell(row, index["Category"]),
                cost_cents=cost,
                currency=currency,
                nets=nets,
            )
        )
    return CsvFile(
        people=[name for _, name in people],
        rows=rows,
        totals=totals,
        date_format=label,
        date_ambiguous=ambiguous,
        decimal=decimal,
        errors=sorted(errors),
    )
