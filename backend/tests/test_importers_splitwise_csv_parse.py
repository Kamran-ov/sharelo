import csv as stdlib_csv
import datetime
import re
from pathlib import Path

import pytest

from importers.splitwise import csv as sw_csv
from importers.splitwise.csv import parse_csv
from ledger.errors import LedgerError

FIXTURES = Path(__file__).parent / "fixtures" / "splitwise_csv"
MODULES = Path(__file__).parent.parent / "importers" / "splitwise"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def refused(data: bytes, fragment: str) -> None:
    with pytest.raises(LedgerError) as exc:
        parse_csv(data)
    assert exc.value.code == "splitwise_csv_format"
    assert fragment in exc.value.message


def summary(parsed) -> list[tuple]:
    return [
        (r.date, r.description, r.category, r.cost_cents, r.currency, r.nets) for r in parsed.rows
    ]


def test_columns_read_by_name_in_any_order():
    data = (
        b"Description,Currency,Category,Date,Cost,Alex,Sam\n"
        b"Groceries,EUR,Groceries,2026-01-03,50.00,25.00,-25.00\n"
        b"Total balance,EUR, ,2026-01-31, ,25.00,-25.00\n"
    )
    parsed = parse_csv(data)
    assert parsed.people == ["Alex", "Sam"]
    assert summary(parsed) == [
        (
            datetime.date(2026, 1, 3),
            "Groceries",
            "Groceries",
            5000,
            "EUR",
            {"Alex": 2500, "Sam": -2500},
        )
    ]
    assert parsed.totals == {"EUR": {"Alex": 2500, "Sam": -2500}}


def test_missing_required_column_refused():
    refused(b"Date,Description,Cost,Currency,Alex\n", "missing column(s): Category")
    assert parse_csv(fixture("home.csv")).people == ["Alex", "Sam"]


def test_no_person_columns_or_duplicate_person_refused():
    refused(b"Date,Description,Category,Cost,Currency\n", "no person columns")
    refused(b"Date,Description,Category,Cost,Currency,Alex,Alex\n", "given twice: Alex")


def test_amounts_become_integer_cents_from_text():
    dot = re.compile(sw_csv._amount_pattern(".").pattern)
    comma = sw_csv._amount_pattern(",")
    assert sw_csv.parse_amount("25.00", dot, ",") == 2500
    assert sw_csv.parse_amount("-480.00", dot, ",") == -48000
    assert sw_csv.parse_amount("1,200.00", dot, ",") == 120000
    assert sw_csv.parse_amount("45.5", dot, ",") == 4550
    assert sw_csv.parse_amount("0.07", dot, ",") == 7
    assert sw_csv.parse_amount("12", dot, ",") == 1200
    assert sw_csv.parse_amount("1.200,00", comma, ".") == 120000
    assert sw_csv.parse_amount("-22,75", comma, ".") == -2275
    for bad in ("12.345", "1e3", "12,5,0", "", "abc", "1,20.00", "--1"):
        with pytest.raises(ValueError):
            sw_csv.parse_amount(bad, dot, ",")


def test_decimal_comma_file_parses_to_same_rows_as_dot_file():
    dot = parse_csv(fixture("home.csv"))
    comma = parse_csv(fixture("home_decimal_comma.csv"))
    assert comma.decimal == "," and dot.decimal == "."
    assert summary(comma) == summary(dot)
    assert comma.totals == dot.totals == {"EUR": {"Alex": -35625, "Sam": 35625}}


def test_mixed_decimal_marks_refused():
    data = (
        b"Date,Description,Category,Cost,Currency,Alex,Sam\n"
        b'2026-01-03,A,General,10.50,EUR,"5,25","-5,25"\n'
        b"2026-01-31,Total balance, , ,EUR,5.25,-5.25\n"
    )
    refused(data, "ambiguous decimal separator")


def test_bad_thousands_grouping_is_a_row_error():
    data = (
        b"Date,Description,Category,Cost,Currency,Alex,Sam\n"
        b'2026-01-03,A,General,"1,20.00",EUR,0.60,-0.60\n'
        b"2026-01-04,B,General,2.00,EUR,1.00,-1.00\n"
        b"2026-01-31,Total balance, , ,EUR,1.60,-1.60\n"
    )
    parsed = parse_csv(data)
    assert parsed.errors == [(2, "splitwise_amount", "Cost '1,20.00'")]
    assert [r.description for r in parsed.rows] == ["B"]


@pytest.mark.parametrize(
    ("dates", "label"),
    [
        (("2026-01-03", "2026-01-15"), "YYYY-MM-DD"),
        (("03/01/2026", "15/01/2026"), "DD/MM/YYYY"),
        (("01/03/2026", "01/15/2026"), "MM/DD/YYYY"),
        (("03.01.2026", "15.01.2026"), "DD.MM.YYYY"),
    ],
)
def test_date_format_detected_from_every_row(dates, label):
    rows = "".join(f"{d},X,General,2.00,EUR,1.00,-1.00\n" for d in dates)
    head = "Date,Description,Category,Cost,Currency,Alex,Sam\n"
    data = f"{head}{rows}x,Total balance,,,EUR,2.00,-2.00\n"
    parsed = parse_csv(data.encode())
    assert parsed.date_format == label and parsed.date_ambiguous is False
    assert [r.date for r in parsed.rows] == [datetime.date(2026, 1, 3), datetime.date(2026, 1, 15)]


def test_ambiguous_dates_default_day_first_and_date_order_switches():
    data = (
        b"Date,Description,Category,Cost,Currency,Alex,Sam\n"
        b"03/01/2026,X,General,2.00,EUR,1.00,-1.00\n"
        b"x,Total balance,,,EUR,1.00,-1.00\n"
    )
    parsed = parse_csv(data)
    assert (parsed.date_ambiguous, parsed.date_format) == (True, "DD/MM/YYYY")
    assert parsed.rows[0].date == datetime.date(2026, 1, 3)
    parsed = parse_csv(data, "mdy")
    assert (parsed.date_ambiguous, parsed.date_format) == (True, "MM/DD/YYYY")
    assert parsed.rows[0].date == datetime.date(2026, 3, 1)


def test_unknown_date_format_refused():
    data = (
        b"Date,Description,Category,Cost,Currency,Alex,Sam\n"
        b"3 Jan 2026,X,General,2.00,EUR,1.00,-1.00\n"
        b"x,Total balance,,,EUR,1.00,-1.00\n"
    )
    refused(data, "unknown date format: '3 Jan 2026'")


def test_total_balance_rows_read_per_currency_and_not_rows():
    parsed = parse_csv(fixture("multi_currency.csv"))
    assert [r.description for r in parsed.rows] == ["Groceries", "Museum"]
    assert parsed.totals == {
        "EUR": {"Alex": 2500, "Sam": -2500},
        "USD": {"Alex": -1000, "Sam": 1000},
    }
    assert parsed.currencies == ["EUR", "USD"]


def test_missing_total_row_refused():
    refused(
        b"Date,Description,Category,Cost,Currency,Alex\n2026-01-03,X,General,1.00,EUR,0\n",
        "no 'Total balance' row",
    )
    refused(b"", "the file is empty")
    refused(b"\xff\xfe\x00", "not UTF-8")


def test_bom_blank_lines_and_semicolons_tolerated():
    base = summary(parse_csv(fixture("home.csv")))
    assert summary(parse_csv(fixture("home_bom.csv"))) == base
    assert summary(parse_csv(fixture("home_semicolon.csv"))) == base
    assert len(base) == 6


def test_person_names_with_commas_are_read_from_quoted_cells():
    data = (
        b'Date,Description,Category,Cost,Currency,"Doe, Alex",Sam\n'
        b'2026-01-03,"Pizza, large",Dining out,2.00,EUR,1.00,-1.00\n'
        b"x,Total balance,,,EUR,1.00,-1.00\n"
    )
    parsed = parse_csv(data)
    assert parsed.people == ["Doe, Alex", "Sam"]
    assert parsed.rows[0].description == "Pizza, large"


def test_row_errors_collected_not_raised_one_by_one():
    data = (
        b"Date,Description,Category,Cost,Currency,Alex,Sam\n"
        b"2026-01-03,A,General,ten,EUR,1.00,-1.00\n"
        b"2026-01-04,B,General,2.00,EURO,1.00,-1.00\n"
        b"2026-01-05,C,General,2.00,EUR,one,-1.00\n"
        b"2026-01-06,D,General,-2.00,EUR,1.00,-1.00\n"
        b"2026-01-07,E\n"
        b"x,Total balance,,,EUR,0,0\n"
    )
    parsed = parse_csv(data)
    assert [line for line, _, _ in parsed.errors] == [2, 3, 4, 5, 6]
    assert {code for _, code, _ in parsed.errors} == {
        "splitwise_amount",
        "invalid_currency",
        "splitwise_csv_row",
    }
    assert parsed.rows == []


def test_parser_uses_stdlib_csv():
    assert sw_csv.csv is stdlib_csv
    assert sw_csv.csv.__file__ != sw_csv.__file__


def test_no_float_in_csv_import_modules():
    for name in ("csv.py", "csv_mapper.py", "csv_import.py"):
        source = (MODULES / name).read_text()
        assert "float(" not in source, name
        assert "round(" not in source, name
