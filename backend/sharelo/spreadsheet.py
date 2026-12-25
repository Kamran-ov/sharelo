"""Text for a cell of a CSV or XLSX export (067). Nothing exports a spreadsheet yet: ticket 072
does, and tests/test_spreadsheet_cells.py fails for a writer that does not use this."""

_STARTS = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(text: str) -> str:
    """A text a spreadsheet would run as a formula gets a leading `'`. For text only: a number
    column writes numbers."""
    if text.startswith(_STARTS) or text.lstrip().startswith(_STARTS):
        return "'" + text
    return text
