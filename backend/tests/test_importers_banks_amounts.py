"""041: amounts, debit/credit, dates and headers the way European bank exports write them."""

import datetime
from pathlib import Path

import pytest

from importers.banks import revolut
from importers.banks.common import (
    THOUSANDS,
    AmountSpec,
    CellError,
    CsvLine,
    canonical_lines,
    column_signs,
    debit_credit,
    detect,
    normalise_header,
    parse_cents,
    parse_date,
    read_csv,
)
from ledger.errors import LedgerError

FIXTURES = Path(__file__).parent / "fixtures" / "banks"
IT = {"decimal": ",", "thousands": "."}
DE = IT
CH = {"decimal": ".", "thousands": "'"}
FR = {"decimal": ",", "thousands": " "}
EN = {"decimal": ".", "thousands": ","}
PLAIN: dict = {}
COMMA = {"decimal": ","}


def code_of(text: str, **spec) -> str:
    with pytest.raises(CellError) as exc:
        parse_cents(text, **spec)
    return exc.value.code


def test_decimal_comma_thousands_dot_parses_and_the_same_text_with_decimal_point_refuses():
    assert parse_cents("1.234,56", decimal=",", thousands=".") == 123456
    assert code_of("1.234,56") == "amount_invalid"


AMOUNTS = [
    # Italian
    ("1.234,56", IT, 123456),
    ("-12,50", IT, -1250),
    ("12,50-", IT, -1250),
    ("+0,99", IT, 99),
    ("1234,56", IT, 123456),
    ("0,5", IT, 50),
    ("12", IT, 1200),
    ("1.234", IT, 123400),
    ("  -1.000,00  ", IT, -100000),
    # German
    ("1.234.567,89", DE, 123456789),
    ("-1.234.567,89", DE, -123456789),
    # Swiss
    ("1'234.50", CH, 123450),
    ("1’234.50", CH, 123450),
    ("-1'234'567.05", CH, -123456705),
    # French / space-grouped
    ("1 234,56", FR, 123456),
    ("1 234,56", FR, 123456),
    ("1 234,56", FR, 123456),
    (" 12,30 ", COMMA, 1230),
    # English
    ("1,234.56", EN, 123456),
    ("-0.5", EN, -50),
    ("1,234,567", EN, 123456700),
    # Plain (Revolut / Wise defaults)
    ("12", PLAIN, 1200),
    ("12.5", PLAIN, 1250),
    ("-0.01", PLAIN, -1),
    ("+3.00", PLAIN, 300),
    ("3.00-", PLAIN, -300),
    ("21474836.47", PLAIN, 2147483647),
]


REFUSALS = [
    ("12.345", PLAIN, "amount_too_many_decimals"),
    ("1.234", PLAIN, "amount_too_many_decimals"),
    ("1,234", COMMA, "amount_too_many_decimals"),
    ("1.234,567", IT, "amount_too_many_decimals"),
    ("1.23,45", IT, "amount_invalid"),
    ("12.34.567,00", IT, "amount_invalid"),
    (",50", COMMA, "amount_invalid"),
    ("12,", COMMA, "amount_invalid"),
    ("--1", PLAIN, "amount_invalid"),
    ("-1-", PLAIN, "amount_invalid"),
    ("+1-", PLAIN, "amount_invalid"),
    ("- 1", PLAIN, "amount_invalid"),
    ("(12.50)", PLAIN, "amount_invalid"),
    ("€12", PLAIN, "amount_invalid"),
    ("12 EUR", PLAIN, "amount_invalid"),
    ("", PLAIN, "amount_invalid"),
    ("  ", PLAIN, "amount_invalid"),
    ("١٢", PLAIN, "amount_invalid"),  # Arabic-Indic digits: int() would accept them
    ("−12", PLAIN, "amount_invalid"),  # U+2212 minus sign
    ("1,234.56", COMMA, "amount_invalid"),
    ("1 234,56", COMMA, "amount_invalid"),  # thousands not allowed by this spec
    ("1.234,56", PLAIN, "amount_invalid"),
    ("1e3", PLAIN, "amount_invalid"),
    ("21474836.48", PLAIN, "amount_invalid"),  # above the Postgres integer column
    ("99999999999", PLAIN, "amount_invalid"),
]


@pytest.mark.parametrize(("text", "spec", "cents"), AMOUNTS)
def test_amount_table_gives_exact_cents(text, spec, cents):
    assert parse_cents(text, **spec) == cents
    assert AmountSpec(**spec).parse(text) == cents


@pytest.mark.parametrize(("text", "spec", "code"), REFUSALS)
def test_amount_table_refuses_with_the_named_error(text, spec, code):
    assert code_of(text, **spec) == code


def test_amount_table_has_at_least_forty_cases():
    assert len(AMOUNTS) + len(REFUSALS) >= 40


def test_cell_error_is_a_value_error_so_existing_parsers_still_catch_it():
    assert issubclass(CellError, ValueError)


@pytest.mark.parametrize(
    ("decimal", "thousands"), [(".", "."), (",", ","), (".", None), (";", None)]
)
def test_thousands_equal_to_decimal_is_a_programming_error(decimal, thousands):
    if (decimal, thousands) == (".", None):
        AmountSpec(decimal, thousands)
        return
    with pytest.raises(ValueError):
        AmountSpec(decimal, thousands)


def test_every_allowed_separator_pair_is_accepted():
    for decimal in (".", ","):
        for thousands in THOUSANDS:
            if thousands is not None and decimal in THOUSANDS[thousands]:
                continue
            assert AmountSpec(decimal, thousands).parse(f"1{decimal}05") == 105


# ---- debit / credit --------------------------------------------------------------------------

SPEC_IT = AmountSpec(",", ".")


def test_debit_credit_zero_on_unused_side_counts_as_empty():
    assert debit_credit("12,50", "0,00", SPEC_IT) == -1250
    assert debit_credit("0,00", "3,00", SPEC_IT) == 300
    assert debit_credit("", "3,00", SPEC_IT) == 300
    assert debit_credit("1.234,56", "", SPEC_IT) == -123456
    assert debit_credit("0", "", SPEC_IT) == 0
    assert debit_credit("0,00", "0,00", SPEC_IT) == 0
    assert debit_credit(" ", "", SPEC_IT) == 0


def test_debit_credit_both_sides_filled_refuses():
    with pytest.raises(CellError) as exc:
        debit_credit("12,50", "3,00", SPEC_IT)
    assert exc.value.code == "amount_invalid"


def test_debit_credit_reads_magnitude_once_column_signs_passed():
    assert debit_credit("-12,50", "", SPEC_IT) == -1250
    assert debit_credit("12,50-", "", SPEC_IT) == -1250
    assert debit_credit("", "-3,00", SPEC_IT) == 300


def test_debit_credit_bad_side_keeps_its_code():
    with pytest.raises(CellError) as exc:
        debit_credit("12,505", "", SPEC_IT)
    assert exc.value.code == "amount_too_many_decimals"


def lines_with(column: str, values: list[str]) -> list[CsvLine]:
    return [CsvLine(n + 2, {column: v}) for n, v in enumerate(values)]


def test_column_with_one_sign_convention_has_no_offenders():
    assert column_signs(lines_with("Dare", ["12,50", "", "0,00", "3,00"]), "Dare", SPEC_IT) == []
    assert column_signs(lines_with("Dare", ["-12,50", "", "3,00-"]), "Dare", SPEC_IT) == []


def test_column_mixing_signs_names_the_minority_lines_and_every_negative_on_a_tie():
    mixed = lines_with("Dare", ["12,50", "-12,50", "4,00", "0,00"])
    assert [ln.number for ln in column_signs(mixed, "Dare", SPEC_IT)] == [3]
    mostly_negative = lines_with("Dare", ["-1,00", "-2,00", "5,00"])
    assert [ln.number for ln in column_signs(mostly_negative, "Dare", SPEC_IT)] == [4]
    tie = lines_with("Dare", ["1,00", "-2,00", "3,00", "4,00-"])
    assert [ln.number for ln in column_signs(tie, "Dare", SPEC_IT)] == [3, 5]


# ---- dates -----------------------------------------------------------------------------------


def test_dates_follow_the_explicit_format_only():
    assert parse_date("03/04/2026", "DD/MM/YYYY") == datetime.date(2026, 4, 3)
    assert parse_date("03.04.2026", "DD.MM.YYYY") == datetime.date(2026, 4, 3)
    assert parse_date("3.4.2026", "DD.MM.YYYY") == datetime.date(2026, 4, 3)
    assert parse_date("2026-04-03", "YYYY-MM-DD") == datetime.date(2026, 4, 3)
    assert parse_date("26.11.26", "DD.MM.YY") == datetime.date(2026, 11, 26)
    assert parse_date(" 01.01.00 ", "DD.MM.YY") == datetime.date(2000, 1, 1)


@pytest.mark.parametrize(
    ("text", "fmt"),
    [
        ("31.02.2026", "DD.MM.YYYY"),
        ("2026-11-26", "DD.MM.YYYY"),
        ("26/11/2026", "DD.MM.YYYY"),
        ("26.11.2026", "DD.MM.YY"),
        ("26.11.26", "DD.MM.YYYY"),
        ("1.1.1899", "DD.MM.YYYY"),
        ("13/13/2026", "DD/MM/YYYY"),
        ("2026-11-26 10:00", "YYYY-MM-DD"),
        ("", "YYYY-MM-DD"),
        ("٢٠٢٦-01-01", "YYYY-MM-DD"),
    ],
)
def test_impossible_or_other_format_dates_refuse(text, fmt):
    with pytest.raises(CellError) as exc:
        parse_date(text, fmt)
    assert exc.value.code == "date_invalid"


# ---- headers ---------------------------------------------------------------------------------


def test_header_normalisation_matches_case_space_and_nfc_variants():
    assert normalise_header("Completed date") == normalise_header("Completed Date")
    assert normalise_header(" Started  Date ") == normalise_header("Started Date")
    assert normalise_header("Café") == normalise_header("Café")

    original = (FIXTURES / "revolut_2026_09.csv").read_bytes().decode("utf-8")
    first, rest = original.split("\n", 1)
    variant_header = (
        first.replace("Completed Date", "completed  date")
        .replace("Started Date", "Started Date")
        .replace("Description", "DESCRIPTION")
    )
    expected = parse_revolut(original.encode())
    header, lines = read_csv((variant_header + "\n" + rest).encode())
    assert detect(header) == "revolut"
    got = revolut.parse(canonical_lines("revolut", header, lines))
    assert [r.external_id for r in got] == [r.external_id for r in expected]
    assert [r.amount_cents for r in got] == [r.amount_cents for r in expected]


def parse_revolut(data: bytes):
    header, lines = read_csv(data)
    return revolut.parse(canonical_lines(detect(header), header, lines))


def test_two_columns_normalising_to_one_required_name_refuse():
    data = (
        b"Type,Product,Started Date,Completed Date,Description,Amount,amount,Fee,Currency,State,"
        b"Balance\n"
    )
    header, _ = read_csv(data)
    with pytest.raises(LedgerError) as exc:
        detect(header)
    assert exc.value.code == "unknown_bank_format"
    assert "'Amount', 'amount'" in exc.value.message
