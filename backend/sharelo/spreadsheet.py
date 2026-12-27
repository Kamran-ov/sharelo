"""The only writer of CSV and XLSX files (072). It takes tables with typed columns and knows nothing
about expenses.

Money comes in as integer cents and leaves as decimal text made with integer arithmetic, in both
formats: never a float, a Decimal or a `/ 100`. In a CSV every text passes `safe_cell` (067); an
XLSX cell has a type, so its text stays exactly as typed and only carries Excel's "this is text"
mark where `safe_cell` would have added a sign.
"""

import csv
import datetime
import io
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Literal

Kind = Literal["text", "date", "cents", "rate", "count"]
Separator = Literal["comma", "semicolon"]

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV_MEDIA = "text/csv"
CSV_TYPE = f"{CSV_MEDIA}; charset=utf-8"

_STARTS = ("=", "+", "-", "@", "\t", "\r")
# What XML 1.0 cannot hold; Excel calls a file with one of these damaged.
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_FORMATS = {"date": "yyyy-mm-dd", "cents": "#,##0.00", "rate": "0.00000000", "count": "0"}


def safe_cell(text: str) -> str:
    """A text a spreadsheet would run as a formula gets a leading `'`. For text only: a number
    column writes numbers."""
    if text.startswith(_STARTS) or text.lstrip().startswith(_STARTS):
        return "'" + text
    return text


@dataclass(frozen=True)
class Column:
    header: str
    kind: Kind = "text"
    width: int = 14


@dataclass(frozen=True)
class Table:
    """`rows` hold one value per column: str, date, integer cents, a Decimal rate or None."""

    title: str
    columns: Sequence[Column]
    rows: Sequence[Sequence[Any]]


@dataclass(frozen=True)
class Sheet:
    """One XLSX sheet. A single table starts in the first row, which stays in view; several
    tables stand below each other, each under its title."""

    title: str
    tables: Sequence[Table]


def digits(cents: int) -> str:
    """1234567 → "12345.67", −1230 → "-12.30"."""
    units, rest = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{units}.{rest:02d}"


def _number(value: Any, kind: Kind) -> str:
    if kind == "cents":
        return digits(value)
    if kind == "rate":
        return format(value, "f")  # the stored digits, never an exponent
    return str(int(value))


def _clean(text: str) -> str:
    return _NOT_XML.sub("", text)


# ---- CSV ----


def to_csv(tables: Sequence[Table], separator: Separator) -> bytes:
    """One table, or several with their titles and an empty line in between. A semicolon file has
    decimal commas: an Excel that expects semicolons would read 12.30 as a time or a text."""
    comma = separator == "semicolon"
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";" if comma else ",", lineterminator="\r\n")

    def text(value: str) -> str:
        return safe_cell(_clean(value))

    def cell(value: Any, kind: Kind) -> str:
        if value is None:
            return ""
        if kind == "text":
            return text(value)
        if kind == "date":
            return value.isoformat()
        number = _number(value, kind)
        return number.replace(".", ",") if comma else number

    for i, table in enumerate(tables):
        if len(tables) > 1:
            if i:
                writer.writerow([])
            writer.writerow([text(table.title)])
        writer.writerow([text(c.header) for c in table.columns])
        kinds = [c.kind for c in table.columns]
        writer.writerows(
            [cell(v, k) for v, k in zip(row, kinds, strict=True)] for row in table.rows
        )
    return out.getvalue().encode("utf-8-sig")


# ---- XLSX ----


def to_xlsx(sheets: Sequence[Sheet]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    book = Workbook(write_only=True)
    bold = Font(bold=True)

    def text_cell(ws, value: str, *, header: bool = False):
        text = _clean(value)
        cell = WriteOnlyCell(ws, text)
        cell.data_type = "s"  # openpyxl takes a leading "=" for a formula
        if safe_cell(text) != text:
            cell.quotePrefix = True  # Excel's own mark: stays text when somebody edits the cell
        if header:
            cell.font = bold
        return cell

    def value_cell(ws, value: Any, kind: Kind):
        if value is None:
            return None
        if kind == "text":
            return text_cell(ws, value)
        if kind == "date":
            assert isinstance(value, datetime.date)
            cell = WriteOnlyCell(ws, value)
        else:
            # The digits go into the file as they are: openpyxl writes a text value unchanged into
            # <v> once the cell's type is "n" (tests read the XML, so an upgrade cannot change it).
            cell = WriteOnlyCell(ws, _number(value, kind))
            cell.data_type = "n"
        cell.number_format = _FORMATS[kind]
        return cell

    def lines(ws, sheet: Sheet) -> Iterator[list]:
        for i, table in enumerate(sheet.tables):
            if len(sheet.tables) > 1:
                if i:
                    yield []
                yield [text_cell(ws, table.title, header=True)]
            yield [text_cell(ws, c.header, header=True) for c in table.columns]
            kinds = [c.kind for c in table.columns]
            for row in table.rows:
                yield [value_cell(ws, v, k) for v, k in zip(row, kinds, strict=True)]

    for sheet in sheets:
        ws = book.create_sheet(sheet.title)
        # Before the first row: a write-only sheet writes these at its top.
        widest = max(sheet.tables, key=lambda t: len(t.columns)).columns
        for n, column in enumerate(widest, 1):
            ws.column_dimensions[get_column_letter(n)].width = column.width
        if len(sheet.tables) == 1:
            ws.freeze_panes = "A2"
            last = get_column_letter(len(widest))
            ws.auto_filter.ref = f"A1:{last}{len(sheet.tables[0].rows) + 1}"
        for line in lines(ws, sheet):
            ws.append(line)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
