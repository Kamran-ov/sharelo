"""How large an uploaded table may be (067), checked while it is read, never after."""

from ledger.errors import LedgerError

MAX_ROWS = 20_000
MAX_COLUMNS = 200
CODE = "file_too_large"


def check_row(count: int, width: int) -> None:
    if count > MAX_ROWS:
        raise LedgerError(CODE, f"the file has more than {MAX_ROWS:,} rows")
    if width > MAX_COLUMNS:
        raise LedgerError(CODE, f"the file has more than {MAX_COLUMNS} columns")
