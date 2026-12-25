"""An XLSX bank export → text rows (060). The only `openpyxl` caller.

Every cell becomes text here, so everything after this module is the CSV path: amounts are
parsed from text by `parse_cents`, never computed from a number. openpyxl parses the XML with
defusedxml (pinned next to it).
"""

import datetime
import io
import zipfile

from importers import limits
from importers.banks.common import RawRow
from ledger.errors import LedgerError

# A 2 MiB upload that unpacks past this is refused before any XML is parsed (zip bomb).
MAX_UNPACKED_BYTES = 20 * 1024 * 1024


def is_xlsx(data: bytes) -> bool:
    return data[:4] == b"PK\x03\x04"


def _unreadable(detail: str) -> LedgerError:
    return LedgerError("file_unreadable", f"this is not a readable XLSX file ({detail})")


def _workbook(data: bytes):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            unpacked = sum(info.file_size for info in zf.infolist())
    except zipfile.BadZipFile as exc:
        raise _unreadable("not a zip archive") from exc
    if unpacked > MAX_UNPACKED_BYTES:
        raise _unreadable(f"it unpacks to more than {MAX_UNPACKED_BYTES // (1024 * 1024)} MiB")
    from openpyxl import load_workbook

    try:
        return load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl raises many types for a broken file
        raise _unreadable(type(exc).__name__) from exc


def sheet_names(data: bytes) -> list[str]:
    wb = _workbook(data)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def cell_text(value: object) -> str:
    """One cell as the text a CSV export would hold. No arithmetic on numbers: a float becomes
    its shortest round-trip text, so 12.34 is "12.34" and 0.30000000000000004 stays visible
    (and is then refused as too many decimals)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, datetime.time):
        return value.strftime("%H:%M:%S")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return repr(value)  # an exponent form stays as is and reads as amount_invalid
    return str(value)


def read_rows(data: bytes, sheet: str) -> list[RawRow]:
    """Every non-blank row of `sheet` as text cells, numbered from 1 like spreadsheet rows."""
    wb = _workbook(data)
    try:
        if sheet not in wb.sheetnames:
            raise LedgerError("sheet_missing", f"the file has no sheet {sheet!r}")
        rows: list[RawRow] = []
        ws = wb[sheet]
        # Without this every row is padded to the width the file claims to have (067); with it a
        # row is as wide as its last cell, and the first over-wide row ends the reading.
        ws.reset_dimensions()
        for number, values in enumerate(ws.iter_rows(values_only=True), 1):
            beyond = values[limits.MAX_COLUMNS :]
            if beyond.count(None) == len(beyond):  # only formatted, empty cells out there
                values = values[: limits.MAX_COLUMNS]
            limits.check_row(number, len(values))
            cells = [cell_text(v) for v in values]
            while cells and not cells[-1].strip():
                cells.pop()
            if any(c.strip() for c in cells):
                rows.append(RawRow(number, cells))
        return rows
    finally:
        wb.close()
