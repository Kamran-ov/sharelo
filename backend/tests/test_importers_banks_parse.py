"""Bank text → integer cents, and the bad-row report. Since 060 every file is read through a
person's format (`mapped`); the Revolut/Wise parsers and their frozen ADR 002 ids are retired
(no new row gets an `rv:`/`wise:` id; old rows keep theirs untouched)."""

import re
from pathlib import Path

import pytest

from importers.banks import mapped
from importers.banks.common import CsvLine, parse_cents
from ledger.errors import LedgerError

BANKS_PKG = Path(__file__).resolve().parents[1] / "importers" / "banks"

SPEC = mapped.MappedSpec(
    format_id=1,
    date_column="date",
    date_format="YYYY-MM-DD",
    default_currency="EUR",
    description_columns=("description",),
    amount_column="amount",
)


def line(number, amount="-1.00", date="2026-09-01"):
    return CsvLine(number, {"date": date, "amount": amount, "description": "Shop"})


@pytest.mark.parametrize(
    ("text", "cents"), [("-12.5", -1250), ("0.10", 10), ("1000", 100000), ("-0.01", -1)]
)
def test_amount_text_parses_to_exact_cents(text, cents):
    assert parse_cents(text) == cents


@pytest.mark.parametrize("text", ["1,234.56", "12.345", "1e3", "", "abc"])
def test_malformed_amount_text_is_a_bad_row(text):
    with pytest.raises(LedgerError) as exc:
        mapped.parse([line(2), line(3, amount=text)], SPEC)
    assert exc.value.code == "bad_bank_row"
    assert "line 3: amount" in str(exc.value)


def test_every_bad_row_is_listed_together():
    with pytest.raises(LedgerError) as exc:
        mapped.parse([line(2, amount="-1,00"), line(3), line(4, date="31/02/2026")], SPEC)
    assert "line 2: amount" in str(exc.value)
    assert "line 4: date" in str(exc.value)


def test_banks_package_has_no_float_or_round():
    pattern = re.compile(r"\bfloat\(|\bround\(|\bDecimal\b")
    offenders = [
        f"{path.name}:{n}"
        for path in sorted(BANKS_PKG.rglob("*.py"))
        for n, line in enumerate(path.read_text().splitlines(), 1)
        if pattern.search(line)
    ]
    assert offenders == []
