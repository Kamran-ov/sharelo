"""Prints an exported file (072) as JSON for the browser tests: {sheet: [[cell, …], …]}.

Every cell is a text: a number with the decimals of its format, a date as YYYY-MM-DD. The type of a
cell is checked in backend/tests/test_exports.py; here only what somebody reads counts.
"""

import csv
import json
import sys


def text(cell) -> str:
    if cell.value is None:
        return ""
    if cell.is_date:
        return cell.value.date().isoformat()
    if cell.data_type == "n" and cell.number_format == "#,##0.00":
        return f"{cell.value:.2f}"
    return str(cell.value)


def main(path: str, separator: str) -> None:
    if path.endswith(".xlsx"):
        from openpyxl import load_workbook

        out = {
            ws.title: [[text(c) for c in row] for row in ws.iter_rows()]
            for ws in load_workbook(path).worksheets
        }
    else:
        with open(path, encoding="utf-8-sig", newline="") as f:
            out = {"csv": list(csv.reader(f, delimiter=separator))}
    json.dump(out, sys.stdout)


main(sys.argv[1], sys.argv[2])
