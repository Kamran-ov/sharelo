"""042: bank formats — mapping validation, preview, save guard, recognition, near match."""

import copy
import hashlib
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from importers.banks import formats, mapped, review, shop_rules, staging
from importers.banks.common import normalise_header
from importers.models import BankFormat, PendingBankRow
from ledger.errors import LedgerError
from ledger.models import Expense, Group, Source

FIXTURES = Path(__file__).parent / "fixtures" / "banks"

pytestmark = pytest.mark.django_db

INTESA = {
    "date_column": "Data contabile",
    "date_format": "DD/MM/YYYY",
    "amount": {"mode": "debit_credit", "debit": "Dare", "credit": "Avere"},
    "decimal": ",",
    "thousands": ".",
    "description_columns": ["Descrizione", "Causale"],
    "merchant_column": None,
    "reference_column": None,
    "currency_column": None,
    "encoding": None,
    "delimiter": ";",
}
ENGLISH = {
    "date_column": "Date",
    "date_format": "YYYY-MM-DD",
    "amount": {"mode": "signed", "column": "Amount", "money_out": "negative"},
    "decimal": ".",
    "thousands": ",",
    "description_columns": ["Description"],
    "merchant_column": "Merchant",
    "reference_column": "Reference",
    "currency_column": "Currency",
    "encoding": None,
    "delimiter": ",",
}
SEMICOLON = {
    "date_column": "Data",
    "date_format": "DD.MM.YYYY",
    "amount": {"mode": "signed", "column": "Importo", "money_out": "negative"},
    "decimal": ",",
    "thousands": ".",
    "description_columns": ["Descrizione"],
    "merchant_column": None,
    "reference_column": None,
    "currency_column": None,
    "encoding": None,
    "delimiter": ";",
}
INTESA_OUT = [4530, 123456, 120, 120, 85000]


def read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def upload(data: bytes, name: str = "statement.csv") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, data, content_type="text/csv")


def mapping(base: dict, **over) -> dict:
    out = copy.deepcopy(base)
    out.update(over)
    return out


def save(group, member, data, raw=INTESA, name="Intesa Sanpaolo") -> BankFormat:
    return formats.create_format(group, member, name, data, raw)


def reorder(data: bytes) -> bytes:
    """The Intesa export with its columns in another order and a different period line."""
    text = data.decode()
    out = []
    for line in text.split("\r\n"):
        if line.startswith("Periodo"):
            line = "Periodo;01/11/2026 - 30/11/2026;;;;"
        cells = line.split(";")
        if len(cells) == 6 and not line.startswith(("Conto", "Periodo", "Saldo contabile")):
            cells = [cells[i] for i in (4, 5, 2, 0, 3, 1)]
        out.append(";".join(cells))
    return "\r\n".join(out).encode()


# ---- preview ----


@pytest.mark.parametrize(
    ("name", "raw", "expected"),
    [
        ("intesa_dare_avere.csv", INTESA, [("EUR", c) for c in INTESA_OUT]),
        ("intesa_blank_side.csv", INTESA, [("EUR", c) for c in INTESA_OUT]),
        (
            "english_signed.csv",
            ENGLISH,
            [("GBP", 1250), ("GBP", 450), ("GBP", 8520), ("EUR", 1250)],
        ),
        ("cp1252_semicolon.csv", SEMICOLON, [("EUR", 120), ("EUR", 2345), ("EUR", 680)]),
    ],
)
def test_preview_of_each_fixture_parses_to_the_expected_cents(group, name, raw, expected):
    result = formats.preview_file(group, read(name), raw)
    assert result.clean
    out = [(r.row.currency, r.row.amount_cents) for r in result.preview.lines if r.kind == "out"]
    assert out == expected
    totals: dict[str, int] = {}
    for currency, cents in expected:
        totals[currency] = totals.get(currency, 0) + cents
    assert result.cents_by_currency() == dict(sorted(totals.items()))


def test_preview_keeps_cp1252_descriptions_intact(group):
    result = formats.preview_file(group, read("cp1252_semicolon.csv"), SEMICOLON)
    descriptions = [r.row.description for r in result.preview.lines if r.row]
    assert descriptions[0] == "CAFFÈ CENTRALE"
    assert descriptions[1] == "Spesa €uro market"


def test_preview_and_upload_read_the_same_rows_and_ids(group, members):
    data = read("intesa_dare_avere.csv")
    fmt = save(group, members[0], data)
    result = formats.preview_file(group, data, INTESA, format_id=fmt.pk)
    previewed = [r.row for r in result.preview.lines if r.row]
    staged = staging.stage_bank_file(group, members[0], upload(data)).batch
    rows = list(staged.bank_rows.order_by("date", "id"))
    assert sorted(r.external_id for r in previewed) == sorted(r.external_id for r in rows)
    assert sorted(r.amount_cents for r in previewed) == sorted(r.amount_cents for r in rows)


def test_preview_is_unclean_when_an_error_is_past_the_first_ten_rows(group):
    lines = ["Date;Description;Amount"] + [f"2026-10-{d:02d};Bar;-1,20" for d in range(1, 21)]
    lines.append("2026-10-21;Bar;-1,2x")
    result = formats.preview_file(group, ("\n".join(lines) + "\n").encode(), SIMPLE)
    assert not result.clean
    shown = result.shown()
    assert len(shown) == 11  # the first ten and the error line
    assert shown[-1].kind == "error"
    assert shown[-1].problems[0].code == "amount_invalid"
    assert result.counts() == {"out": 20, "in_or_ignored": 0, "errors": 1}


SIMPLE = {
    "date_column": "Date",
    "date_format": "YYYY-MM-DD",
    "amount": {"mode": "signed", "column": "Amount", "money_out": "negative"},
    "decimal": ",",
    "thousands": ".",
    "description_columns": ["Description"],
    "merchant_column": None,
    "reference_column": None,
    "currency_column": None,
    "encoding": None,
    "delimiter": ";",
}


def test_preview_reports_a_repeated_reference_as_a_file_error(group):
    data = b"Date;Description;Amount;Ref\n2026-10-01;Bar;-1,20;R1\n2026-10-02;Bar;-1,20;R1\n"
    result = formats.preview_file(group, data, mapping(SIMPLE, reference_column="Ref"))
    assert not result.clean
    assert result.preview.file_errors[0][0] == "reference_not_unique"


# ---- the save guard (KEY) ----


def test_saving_a_format_refuses_while_the_preview_has_errors(group, members):
    """KEY: the server re-runs the preview on save. Decimal "." on an Italian file → errors."""
    wrong = mapping(INTESA, decimal=".", thousands=None)
    with pytest.raises(LedgerError) as exc:
        save(group, members[0], read("intesa_dare_avere.csv"), wrong)
    assert exc.value.code == "mapping_preview_errors"
    assert "amount_invalid" in exc.value.message
    assert BankFormat.all_objects.count() == 0


def test_fixing_the_mapping_lets_the_same_file_save(group, members):
    fmt = save(group, members[0], read("intesa_dare_avere.csv"))
    assert BankFormat.objects.count() == 1
    names = sorted(
        normalise_header(c)
        for c in ["Data contabile", "Data valuta", "Descrizione", "Causale", "Dare", "Avere"]
    )
    assert fmt.header_fingerprint == hashlib.sha256("\x1f".join(names).encode()).hexdigest()
    assert fmt.columns == [
        "Data contabile",
        "Data valuta",
        "Descrizione",
        "Causale",
        "Dare",
        "Avere",
    ]
    assert fmt.mapping["amount"] == {"mode": "debit_credit", "debit": "dare", "credit": "avere"}
    assert fmt.created_by == members[0]


def test_mapping_naming_a_missing_column_refuses(group):
    with pytest.raises(LedgerError) as exc:
        formats.preview_file(
            group, read("intesa_dare_avere.csv"), mapping(INTESA, date_column="Giorno")
        )
    assert exc.value.code == "mapping_column_missing"
    assert "'giorno'" in exc.value.message


def test_mapping_of_present_columns_validates(group):
    assert formats.preview_file(group, read("intesa_dare_avere.csv"), INTESA).clean


def test_one_column_mapped_to_two_fields_refuses():
    raw = mapping(INTESA, amount={"mode": "debit_credit", "debit": "Dare", "credit": "Dare"})
    with pytest.raises(LedgerError) as exc:
        formats.clean_mapping(raw)
    assert exc.value.code == "mapping_invalid"


def test_unknown_mapping_key_refuses():
    with pytest.raises(LedgerError) as exc:
        formats.clean_mapping(mapping(INTESA, extra=1))
    assert exc.value.code == "mapping_invalid"


def test_second_live_format_with_the_same_headers_refuses(group, members):
    save(group, members[0], read("intesa_dare_avere.csv"))
    with pytest.raises(LedgerError) as exc:
        save(group, members[1], read("intesa_blank_side.csv"), name="Again")
    assert exc.value.code == "bank_format_exists"


def test_deleted_format_frees_its_headers(group, members):
    first = save(group, members[0], read("intesa_dare_avere.csv"))
    formats.delete_format(first)
    second = save(group, members[0], read("intesa_dare_avere.csv"))
    assert second.pk != first.pk
    assert BankFormat.all_objects.get(pk=first.pk).deleted_at is not None


def test_builtin_revolut_header_cannot_be_saved_as_a_format(group, members):
    raw = {
        "date_column": "Completed Date",
        "date_format": "YYYY-MM-DD",
        "amount": {"mode": "signed", "column": "Amount", "money_out": "negative"},
        "decimal": ".",
        "thousands": None,
        "description_columns": ["Description"],
        "merchant_column": None,
        "reference_column": None,
        "currency_column": "Currency",
        "encoding": None,
        "delimiter": ",",
    }
    with pytest.raises(LedgerError) as exc:
        save(group, members[0], read("revolut_2026_09.csv"), raw)
    assert exc.value.code == "bank_format_builtin"


def test_invalid_name_refuses_and_a_trimmed_name_saves(group, members):
    with pytest.raises(LedgerError) as exc:
        save(group, members[0], read("intesa_dare_avere.csv"), name="   ")
    assert exc.value.code == "invalid_name"
    fmt = save(group, members[0], read("intesa_dare_avere.csv"), name="  Intesa  ")
    assert fmt.name == "Intesa"


def test_remap_keeps_the_format_id(group, members):
    fmt = save(group, members[0], read("intesa_dare_avere.csv"))
    renamed = read("intesa_dare_avere.csv").replace(b";Dare;", b";Addebito;")
    raw = mapping(INTESA, amount={"mode": "debit_credit", "debit": "Addebito", "credit": "Avere"})
    again = formats.remap_format(fmt, renamed, raw)
    assert again.pk == fmt.pk
    assert "Addebito" in again.columns
    assert BankFormat.all_objects.count() == 1


# ---- recognition through the upload ----


def test_second_upload_with_reordered_columns_is_recognised_without_the_wizard(group, members):
    fmt = save(group, members[0], read("intesa_dare_avere.csv"))
    result = staging.stage_bank_file(
        group, members[0], upload(reorder(read("intesa_dare_avere.csv")))
    )
    assert result.format == fmt
    rows = list(result.batch.bank_rows.order_by("date", "id"))
    assert [r.amount_cents for r in rows] == INTESA_OUT
    assert all(r.source == "bank" for r in rows)
    assert all(r.external_id.startswith(f"bk:{fmt.pk}:") for r in rows)
    assert result.batch.source == "bank"
    fmt.refresh_from_db()
    assert fmt.last_used_at is not None


def test_reordered_columns_give_the_same_ids(group, members):
    data = read("intesa_dare_avere.csv")
    save(group, members[0], data)
    first = staging.dry_run(group, members[0], upload(data))
    second = staging.dry_run(group, members[0], upload(reorder(data)))
    assert first.would_create == second.would_create == 5


def test_format_saved_from_ascii_file_recognises_a_later_cp1252_file(group, members):
    """Round 1 point 2: an ASCII-only first month must not pin utf-8."""
    fmt = save(group, members[0], read("ascii_semicolon.csv"), SEMICOLON, name="Bank X")
    assert fmt.mapping["encoding"] is None
    result = staging.stage_bank_file(group, members[0], upload(read("cp1252_semicolon.csv")))
    assert result.format == fmt
    assert sorted(result.batch.bank_rows.values_list("description", flat=True)) == [
        "CAFFÈ CENTRALE",
        "Pasticceria",
        "Spesa €uro market",
    ]


def test_explicit_encoding_that_does_not_decode_is_not_recognised(group, members):
    raw = mapping(SEMICOLON, encoding="utf-8")
    save(group, members[0], read("ascii_semicolon.csv"), raw, name="Bank X")
    with pytest.raises(LedgerError) as exc:
        staging.stage_bank_file(group, members[0], upload(read("cp1252_semicolon.csv")))
    assert exc.value.code == "bank_format_changed"
    assert exc.value.data["encoding"] == {"expected": "utf-8", "found": "cp1252"}
    assert "not utf-8 text" in exc.value.message


def test_renamed_header_is_refused_naming_the_column(group, members):
    fmt = save(group, members[0], read("intesa_dare_avere.csv"))
    renamed = read("intesa_dare_avere.csv").replace(b";Dare;", b";Addebito;")
    with pytest.raises(LedgerError) as exc:
        staging.stage_bank_file(group, members[0], upload(renamed))
    assert exc.value.code == "bank_format_changed"
    assert "Intesa Sanpaolo" in exc.value.message
    assert "'Dare'" in exc.value.message
    assert exc.value.data["format"] == {"id": fmt.pk, "name": "Intesa Sanpaolo"}
    assert exc.value.data["missing"] == ["Dare"]
    assert exc.value.data["added"] == ["Addebito"]
    assert PendingBankRow.objects.count() == 0


def test_edit_format_fixes_the_renamed_header(group, members):
    fmt = save(group, members[0], read("intesa_dare_avere.csv"))
    renamed = read("intesa_dare_avere.csv").replace(b";Dare;", b";Addebito;")
    raw = mapping(INTESA, amount={"mode": "debit_credit", "debit": "Addebito", "credit": "Avere"})
    formats.remap_format(fmt, renamed, raw)
    result = staging.stage_bank_file(group, members[0], upload(renamed))
    assert result.format.pk == fmt.pk
    assert result.batch.rows_created == 5


def test_near_match_never_has_an_empty_reason(group, members):
    """Same header set, another delimiter → the message names the delimiter."""
    save(group, members[0], read("english_signed.csv"), ENGLISH, name="UK bank")
    semicolons = read("english_signed.csv").replace(b",", b";").replace(b"-12.50", b"-12.50")
    with pytest.raises(LedgerError) as exc:
        staging.stage_bank_file(group, members[0], upload(semicolons))
    assert exc.value.code == "bank_format_changed"
    data = exc.value.data
    assert data["missing"] == [] and data["added"] == []
    assert data["delimiter"] == {"expected": ",", "found": ";"}
    assert "separated by ';' here, ',' in the format" in exc.value.message


def test_unrelated_file_is_not_a_near_match(group, members):
    save(group, members[0], read("intesa_dare_avere.csv"))
    with pytest.raises(LedgerError) as exc:
        staging.stage_bank_file(group, members[0], upload(read("english_signed.csv")))
    assert exc.value.code == "unknown_bank_format"
    assert exc.value.data is None


def test_recognised_format_parse_failure_offers_edit_format(group, members):
    """Round 1 point 3: saved with `thousands: null`, next month has 1.234,56."""
    fmt = save(group, members[0], read("intesa_small.csv"), mapping(INTESA, thousands=None))
    with pytest.raises(LedgerError) as exc:
        staging.stage_bank_file(group, members[0], upload(read("intesa_dare_avere.csv")))
    assert exc.value.code == "bad_bank_row"
    assert exc.value.data == {"format": {"id": fmt.pk, "name": "Intesa Sanpaolo"}}


def test_mapped_reupload_creates_no_duplicates(group, members):
    data = read("intesa_dare_avere.csv")
    save(group, members[0], data)
    first = staging.stage_bank_file(group, members[0], upload(data)).batch
    assert first.rows_created == 5  # the two identical coffees are two rows
    again = staging.stage_bank_file(group, members[0], upload(data + b"\r\n")).batch
    assert (again.rows_seen, again.rows_created, again.rows_skipped) == (5, 0, 5)
    with pytest.raises(LedgerError) as exc:
        staging.stage_bank_file(group, members[0], upload(data))
    assert exc.value.code == "file_already_uploaded"
    assert PendingBankRow.objects.filter(source="bank").count() == 5


def test_recreated_format_reupload_is_all_flagged_through_the_upload(group, members):
    data = read("intesa_dare_avere.csv")
    first = save(group, members[0], data)
    staging.stage_bank_file(group, members[0], upload(data))
    formats.delete_format(first)
    second = save(group, members[0], data)
    batch = staging.stage_bank_file(group, members[0], upload(data + b"\r\n")).batch
    rows = list(batch.bank_rows.all())
    assert len(rows) == 5
    assert all(r.external_id.startswith(f"bk:{second.pk}:") for r in rows)
    suggestions = review.suggest_many(group, rows)
    assert all(suggestions[r.id].possibly_reimported is not None for r in rows)
    for text in ("ESSELUNGA", "ENEL", "BAR CENTRALE", "AFFITTO"):
        shop_rules.save_rule(
            group, members[0], match_text=text, category=_category(), preset="personal"
        )
    result = review.resolve_many(group, members[0], [r.id for r in rows])
    assert result.created == []
    assert {r.code for r in result.refused} == {"possibly_reimported"}


def _category():
    from ledger.models import Category

    return Category.objects.get(name="Groceries")


def test_unknown_file_still_answers_unknown_bank_format(group, members):
    with pytest.raises(LedgerError) as exc:
        staging.stage_bank_file(group, members[0], upload(read("intesa_dare_avere.csv")))
    assert exc.value.code == "unknown_bank_format"
    assert exc.value.message.startswith("We don't know this bank yet")
    with pytest.raises(LedgerError) as exc:
        staging.stage_bank_file(group, members[0], upload(read("cp1252_semicolon.csv")))
    assert exc.value.code == "unknown_bank_format"


def test_formats_of_another_group_are_never_used(group, members):
    save(group, members[0], read("intesa_dare_avere.csv"))
    other = Group.objects.create(name="Other", currency="EUR")
    stranger = other.members.create(display_name="Zed")
    with pytest.raises(LedgerError) as exc:
        staging.stage_bank_file(other, stranger, upload(read("intesa_dare_avere.csv")))
    assert exc.value.code == "unknown_bank_format"


def test_dry_run_recognises_a_mapped_format_without_touching_last_used_at(group, members):
    fmt = save(group, members[0], read("intesa_dare_avere.csv"))
    result = staging.dry_run(group, members[0], upload(read("intesa_dare_avere.csv")))
    assert (result.source, result.would_create, result.format) == ("bank", 5, fmt)
    assert result.cents_by_currency == {"EUR": sum(INTESA_OUT)}
    fmt.refresh_from_db()
    assert fmt.last_used_at is None


def test_mapped_rows_resolve_to_expenses_with_source_bank(group, members):
    save(group, members[0], read("intesa_dare_avere.csv"))
    batch = staging.stage_bank_file(group, members[0], upload(read("intesa_dare_avere.csv"))).batch
    row = batch.bank_rows.order_by("date", "id").first()
    review.resolve_row(row, members[0], "personal", category=_category(), preset="personal")
    expense = Expense.objects.get(external_id=row.external_id)
    assert expense.source == Source.BANK == "bank"
    assert expense.amount_cents == 4530


def test_identical_coffees_through_the_upload_are_two_rows(group, members):
    save(group, members[0], read("intesa_dare_avere.csv"))
    batch = staging.stage_bank_file(group, members[0], upload(read("intesa_dare_avere.csv"))).batch
    coffees = batch.bank_rows.filter(amount_cents=120)
    assert coffees.count() == 2
    assert len(set(coffees.values_list("external_id", flat=True))) == 2


def test_mapped_parser_and_preview_agree_on_every_line():
    """The one per-line reader: parse's rows are exactly preview's `out` rows."""
    from importers.banks.common import AmountSpec, RawRow, keyed_lines

    rows = [RawRow(1, ["Date", "Description", "Amount"])] + [
        RawRow(i + 2, [f"2026-10-0{i + 1}", "Bar", "-1,20"]) for i in range(3)
    ]
    lines = keyed_lines(rows, 0)
    spec = mapped.MappedSpec(
        format_id=7,
        date_column="date",
        date_format="YYYY-MM-DD",
        default_currency="EUR",
        description_columns=("description",),
        amount=AmountSpec(",", "."),
        amount_column="amount",
    )
    parsed = mapped.parse(lines, spec).rows
    previewed = [r.row for r in mapped.preview(lines, spec).lines if r.row]
    assert parsed == previewed
