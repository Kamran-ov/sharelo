"""042: guessing how an unknown bank's CSV is written. Pure functions, plus one DB-count check."""

from pathlib import Path

import pytest

from importers.banks import sniff as sniff_mod
from importers.banks.common import CellError, parse_cents
from ledger.errors import LedgerError

FIXTURES = Path(__file__).parent / "fixtures" / "banks"


def read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


INTESA_GUESSES = sniff_mod.Guesses(
    date_column="data contabile",
    date_format="DD/MM/YYYY",
    amount_mode="debit_credit",
    debit_column="dare",
    credit_column="avere",
    decimal=",",
    thousands=".",
    description_columns=("descrizione", "causale"),
)


def test_sniff_guesses_every_field_of_the_italian_dare_avere_export():
    found = sniff_mod.sniff(read("intesa_dare_avere.csv"))
    assert (found.encoding, found.delimiter, found.header_row) == ("utf-8", ";", 4)
    assert found.columns == [
        "Data contabile",
        "Data valuta",
        "Descrizione",
        "Causale",
        "Dare",
        "Avere",
    ]
    assert found.guesses == INTESA_GUESSES


def test_header_with_more_cells_than_blank_side_data_lines_is_found():
    """Round 1 point 1: the unused Dare/Avere side blank → data lines have 5 non-blank cells,
    the header 6. The header is still line 4, the Periodo line is skipped, same guesses."""
    found = sniff_mod.sniff(read("intesa_blank_side.csv"))
    assert found.header_row == 4
    assert found.guesses == INTESA_GUESSES


def test_sample_without_thousands_still_guesses_the_thousands_separator():
    """Round 1 point 3: a month with no amount >= 1000 must not save `thousands: null`."""
    found = sniff_mod.sniff(read("intesa_small.csv"))
    assert (found.guesses.decimal, found.guesses.thousands) == (",", ".")


def test_sniff_guesses_every_field_of_the_english_signed_export():
    found = sniff_mod.sniff(read("english_signed.csv"))
    assert (found.encoding, found.delimiter, found.header_row) == ("utf-8", ",", 1)
    assert found.guesses == sniff_mod.Guesses(
        date_column="date",
        date_format="YYYY-MM-DD",
        amount_mode="signed",
        amount_column="amount",
        # Two-decimal amounts below 1000 (-4.50): the decimal is ".", never "," with "." thousands.
        decimal=".",
        thousands=",",
        description_columns=("description",),
        merchant_column="merchant",
        reference_column="reference",
        currency_column="currency",
    )


def test_two_decimal_point_amount_is_refused_under_comma_decimal_dot_thousands():
    """Round 2: a thousands group is exactly 3 digits, so `4.50` is never 450.00."""
    with pytest.raises(CellError) as exc:
        parse_cents("4.50", ",", ".")
    assert exc.value.code == "amount_invalid"
    with pytest.raises(CellError):
        parse_cents("-12.50", ",", ".")
    assert parse_cents("1.234,56", ",", ".") == 123456


def test_sniff_reads_cp1252_without_replacement_characters():
    found = sniff_mod.sniff(read("cp1252_semicolon.csv"))
    assert (found.encoding, found.delimiter, found.header_row) == ("cp1252", ";", 1)
    cells = [c for line in found.lines for c in line.cells]
    assert "CAFFÈ CENTRALE" in cells
    assert "Spesa €uro market" in cells
    assert "Rimborso caffè" in cells
    assert not any("�" in c for c in cells)
    assert found.guesses.date_format == "DD.MM.YYYY"
    assert found.guesses.amount_column == "importo"


def test_utf8_file_is_never_read_as_cp1252():
    data = "Data;Descrizione;Importo\n01.11.2026;CAFFÈ;-1,20\n".encode()
    found = sniff_mod.sniff(data)
    assert found.encoding == "utf-8"
    assert "CAFFÈ" in found.lines[1].cells
    assert "CAFFÃˆ" not in found.lines[1].cells


def test_sniff_skips_info_lines_above_the_header():
    found = sniff_mod.sniff(read("intesa_dare_avere.csv"))
    assert [line.number for line in found.lines[:4]] == [1, 2, 3, 4]
    assert found.lines[0].cells[0] == "Conto corrente"
    assert found.header_row == 4


@pytest.mark.django_db
def test_sniff_stores_nothing(django_assert_num_queries):
    with django_assert_num_queries(0):
        sniff_mod.sniff(read("intesa_dare_avere.csv"))


def test_duplicate_normalised_header_refuses_naming_both():
    data = b"Date;Amount;AMOUNT;Description\n2026-10-01;-1,00;-1,00;x\n"
    with pytest.raises(LedgerError) as exc:
        sniff_mod.sniff(data)
    assert exc.value.code == "duplicate_column"
    assert "'Amount'" in exc.value.message and "'AMOUNT'" in exc.value.message


def test_trailing_blank_header_cells_are_dropped():
    data = b"Date;Description;Amount;;\n2026-10-01;Bar;-1,20;;\n2026-10-02;Bar;-2,20;;\n"
    found = sniff_mod.sniff(data)
    assert found.columns == ["Date", "Description", "Amount"]


def test_overrides_replace_the_guessed_header_row_and_delimiter():
    data = read("intesa_dare_avere.csv")
    found = sniff_mod.sniff(data, delimiter=";", header_row=1)
    assert found.header_row == 1
    assert found.columns[0] == "Conto corrente"
    with pytest.raises(LedgerError) as exc:
        sniff_mod.sniff(data, header_row=99)
    assert exc.value.code == "header_row_invalid"


def test_unmatched_field_guess_is_null():
    data = b"Giorno,Testo,Valore\n2026-10-01,Bar,-1.20\n2026-10-02,Bar,-2.20\n"
    found = sniff_mod.sniff(data)
    assert found.header_row == 1
    assert found.guesses == sniff_mod.Guesses()
