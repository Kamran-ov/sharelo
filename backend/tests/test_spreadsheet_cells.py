"""067: the function every spreadsheet export must pass its text through (ticket 072)."""

import re

import pytest

from sharelo.spreadsheet import safe_cell
from tests.source_scan import BACKEND


@pytest.mark.parametrize(
    "text", ["=1+1", "+39 02", "-5", "@SUM(A1)", "\t=1", "\r=1", "  =1", " @x"]
)
def test_a_text_a_spreadsheet_would_run_gets_a_quote(text):
    assert safe_cell(text) == "'" + text


@pytest.mark.parametrize("text", ["Esselunga", "a=b", "", "1-2", "'=1", "Café – Roma", "e@mail"])
def test_ordinary_text_is_unchanged(text):
    assert safe_cell(text) == text


WRITER = re.compile(r"csv\.(writer|DictWriter)|\bWorkbook\(|text/csv|spreadsheetml")


def writers_without_safe_cell(files: dict[str, str]) -> list[str]:
    return [p for p, text in files.items() if WRITER.search(text) and "safe_cell" not in text]


def test_no_export_writes_cells_without_safe_cell():
    files = {
        str(p.relative_to(BACKEND)): p.read_text()
        for app in ("accounts", "importers", "ledger", "pantry", "sharelo")
        for p in (BACKEND / app).rglob("*.py")
        if "fixtures" not in p.parts
    }
    assert len(files) > 100
    assert writers_without_safe_cell(files) == []


def test_the_guard_catches_a_planted_writer():
    planted = {"ledger/services/new.py": "w = csv.writer(out)\nw.writerow([e.description])\n"}
    assert writers_without_safe_cell(planted) == ["ledger/services/new.py"]
    fixed = {"ledger/services/new.py": "w = csv.writer(out)\nw.writerow([safe_cell(e.d)])\n"}
    assert writers_without_safe_cell(fixed) == []
