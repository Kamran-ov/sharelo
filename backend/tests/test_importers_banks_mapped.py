"""041: the mapped-format parser and the ADR 010 row ids (pure; 042 stages mapped files)."""

import csv
import datetime
import io

import pytest

from importers.banks import mapped
from importers.banks.common import AmountSpec, CsvLine
from importers.banks.mapped import MappedSpec
from ledger.errors import LedgerError

SIGNED = MappedSpec(
    format_id=7,
    date_column="Date",
    date_format="DD/MM/YYYY",
    default_currency="EUR",
    description_columns=("Description",),
    amount=AmountSpec(".", ","),
    amount_column="Amount",
)

ITALIAN = MappedSpec(
    format_id=9,
    date_column="Data contabile",
    date_format="DD.MM.YYYY",
    default_currency="EUR",
    description_columns=("Descrizione", "Causale"),
    amount=AmountSpec(",", "."),
    debit_column="Dare",
    credit_column="Avere",
)


def read_lines(text: str) -> list[CsvLine]:
    """Lines keyed by the header as written (these specs name raw columns)."""
    reader = csv.reader(io.StringIO(text, newline=""))
    header = [c.strip() for c in next(reader)]
    return [
        CsvLine(
            reader.line_num, {n: (cells[i] if i < len(cells) else "") for i, n in enumerate(header)}
        )
        for cells in reader
        if any(c.strip() for c in cells)
    ]


def parse(text: str, spec: MappedSpec = SIGNED) -> mapped.MappedParse:
    return mapped.parse(read_lines(text), spec)


COFFEES = (
    "Date,Description,Amount\n"
    "03/11/2026,Bar Centrale,-1.20\n"
    "03/11/2026,Bar Centrale,-1.20\n"
    "03/11/2026,Esselunga,-42.10\n"
)


def test_two_identical_coffees_in_one_mapped_file_are_two_rows():
    rows = parse(COFFEES).rows
    assert [r.amount_cents for r in rows] == [120, 120, 4210]
    assert len({r.external_id for r in rows}) == 3
    assert all(r.external_id.startswith("bk:7:") for r in rows)


def test_same_mapped_file_parsed_twice_gives_identical_ids():
    assert [r.external_id for r in parse(COFFEES).rows] == [
        r.external_id for r in parse(COFFEES).rows
    ]


def test_description_case_and_spacing_do_not_change_the_id():
    variant = COFFEES.replace("Bar Centrale", "BAR   centrale")
    assert [r.external_id for r in parse(variant).rows] == [
        r.external_id for r in parse(COFFEES).rows
    ]


def test_content_id_recipe_is_frozen():
    # ADR 010: changing any part re-stages every mapped row ever imported.
    assert mapped.content_id(7, "2026-11-03", 120, "Bar  Centrale", 0) == (
        "bk:7:"
        + __import__("hashlib")
        .sha256("\x1f".join(["7", "2026-11-03", "120", "bar centrale", "0"]).encode())
        .hexdigest()
    )
    assert mapped.reference_id(7, "TX-1") == "bkref:7:TX-1"


def test_another_format_id_gives_other_ids():
    other = MappedSpec(**{**SIGNED.__dict__, "format_id": 8})
    ids7 = {r.external_id for r in parse(COFFEES).rows}
    ids8 = {r.external_id for r in parse(COFFEES, other).rows}
    assert ids7.isdisjoint(ids8)


WITH_REF = MappedSpec(**{**SIGNED.__dict__, "reference_column": "Ref"})


def test_unique_references_are_the_ids():
    rows = parse(
        "Date,Description,Amount,Ref\n"
        "03/11/2026,Bar,-1.20,A1\n"
        "03/11/2026,Bar,-1.20,A2\n"
        "04/11/2026,Salary,2000.00,A3\n",
        WITH_REF,
    ).rows
    assert [r.external_id for r in rows] == ["bkref:7:A1", "bkref:7:A2"]


def test_repeated_reference_refuses_the_file_naming_the_lines():
    with pytest.raises(LedgerError) as exc:
        parse(
            "Date,Description,Amount,Ref\n"
            "03/11/2026,Bar,-1.20,A1\n"
            "04/11/2026,Salary,2000.00,B7\n"
            "05/11/2026,Coop,-3.00,B7\n"
            "06/11/2026,Coop,-4.00,A1\n",
            WITH_REF,
        )
    assert exc.value.code == "reference_not_unique"
    assert "reference 'A1' on lines 2, 5" in exc.value.message
    # 060: line 3 is money in, so not a row: a reference shared with a skipped line is fine.
    assert "B7" not in exc.value.message


def test_blank_reference_on_money_out_is_a_bad_row():
    with pytest.raises(LedgerError) as exc:
        parse("Date,Description,Amount,Ref\n03/11/2026,Bar,-1.20,\n", WITH_REF)
    assert exc.value.code == "bad_bank_row"
    assert "line 2: Ref '' (reference_invalid)" in exc.value.message


def test_balance_and_total_lines_without_date_and_amount_are_ignored():
    result = parse("Date,Description,Amount\n,Saldo iniziale,\n03/11/2026,Bar,-1.20\n,Totale,\n")
    assert [r.description for r in result.rows] == ["Bar"]
    assert result.ignored == 2


def test_bad_cells_are_all_reported_with_their_codes():
    with pytest.raises(LedgerError) as exc:
        parse(
            "Date,Description,Amount\n"
            "31/02/2026,Bar,-1.20\n"
            "03/11/2026,Bar,-1.205\n"
            "03/11/2026,Bar,abc\n"
            "2026-11-03,Bar,-1.00\n"
            "04/11/2026,Ok,-2.00\n"
        )
    assert exc.value.code == "bad_bank_row"
    msg = exc.value.message
    assert "line 2: Date '31/02/2026' (date_invalid)" in msg
    assert "line 3: Amount '-1.205' (amount_too_many_decimals)" in msg
    assert "line 4: Amount 'abc' (amount_invalid)" in msg
    assert "line 5: Date '2026-11-03' (date_invalid)" in msg
    assert "line 6" not in msg


ITALIAN_FILE = (
    "Data contabile,Descrizione,Causale,Dare,Avere\n"
    '03.11.2026,ESSELUNGA MILANO,Pagamento POS,"1.234,56","0,00"\n'
    '04.11.2026,Stipendio,Bonifico,,"2.000,00"\n'
    '05.11.2026,Bar,  ,"1,20",\n'
    '06.11.2026,Nulla,,"0,00","0,00"\n'
)


def test_debit_credit_mapping_reads_italian_export():
    result = parse(ITALIAN_FILE, ITALIAN)
    assert [(r.date, r.amount_cents, r.description) for r in result.rows] == [
        (datetime.date(2026, 11, 3), 123456, "ESSELUNGA MILANO · Pagamento POS"),
        (datetime.date(2026, 11, 5), 120, "Bar"),
    ]
    # 060: the salary (money in) and the 0,00 / 0,00 line are skipped with their reasons.
    assert (result.ignored, result.skipped) == (0, {"money_in": 1, "zero": 1})
    assert {r.currency for r in result.rows} == {"EUR"}


def test_debit_column_mixing_signs_refuses_naming_the_lines():
    with pytest.raises(LedgerError) as exc:
        parse(
            "Data contabile,Descrizione,Causale,Dare,Avere\n"
            '03.11.2026,Coop,,"12,50",\n'
            '04.11.2026,Coop storno,,"-12,50",\n'
            '05.11.2026,Bar,,"1,20",\n',
            ITALIAN,
        )
    assert exc.value.code == "bad_bank_row"
    assert exc.value.message == "line 3: Dare '-12,50' (amount_mixed_signs)"


def test_debit_column_all_negative_is_read_as_money_out():
    rows = parse(
        "Data contabile,Descrizione,Causale,Dare,Avere\n"
        '03.11.2026,Coop,,"-12,50",\n'
        '04.11.2026,Stipendio,,,"2.000,00"\n'
        '05.11.2026,Bar,,"1,20-",\n',
        ITALIAN,
    ).rows
    assert [(r.description, r.amount_cents) for r in rows] == [("Coop", 1250), ("Bar", 120)]


def test_money_in_is_ignored_for_both_sign_conventions():
    file = "Date,Description,Amount\n03/11/2026,Out,-5.00\n03/11/2026,In,7.00\n"
    negative = parse(file)
    assert [(r.description, r.amount_cents) for r in negative.rows] == [("Out", 500)]
    positive = parse(file, MappedSpec(**{**SIGNED.__dict__, "money_out_negative": False}))
    assert [(r.description, r.amount_cents) for r in positive.rows] == [("In", 700)]


def test_currency_column_overrides_the_default_and_bad_currency_is_a_bad_row():
    spec = MappedSpec(**{**SIGNED.__dict__, "currency_column": "Cur"})
    rows = parse(
        "Date,Description,Amount,Cur\n03/11/2026,Bar,-1.20,usd\n04/11/2026,Coop,-2.00,\n", spec
    ).rows
    assert [r.currency for r in rows] == ["USD", "EUR"]
    with pytest.raises(LedgerError) as exc:
        parse("Date,Description,Amount,Cur\n03/11/2026,Bar,-1.20,EURO\n", spec)
    assert "(currency_invalid)" in exc.value.message


def test_spec_must_map_one_amount_shape():
    with pytest.raises(ValueError):
        MappedSpec(**{**SIGNED.__dict__, "debit_column": "Dare"})
    with pytest.raises(ValueError):
        MappedSpec(**{**ITALIAN.__dict__, "credit_column": None})
    with pytest.raises(ValueError):
        MappedSpec(**{**SIGNED.__dict__, "description_columns": ()})
