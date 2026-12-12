"""Ticket 060: bank formats belong to a person, files are read only with a picked format, and
nothing becomes an expense before review."""

import json

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from importers.banks import formats, review, staging
from importers.models import BankFormat, BankUpload, PendingBankRow
from ledger.errors import LedgerError
from ledger.models import Category, Expense, MerchantMemory
from ledger.services.expenses import create_expense_from_preset
from tests.bank_formats_kit import make_format, mapping, read, stage, upload

# 061 added two preview counts; these files never hold repeated bank row ids.
NO_PARTS = {"identical": 0, "payment_groups": 0}

pytestmark = pytest.mark.django_db

# wise_2026_12.csv, counted by hand: 18 lines; OUT·COMPLETED 8 EUR + 2 GBP.
WISE_OUT_EUR_CENTS = 2340 + 1250 + 350 + 80000 + 123456 + 999 + 2780 + 640
WISE_OUT_GBP_CENTS = 4500 + 1820
WISE_SKIPPED = {
    "direction:NEUTRAL": 2,
    "money_in": 3,
    "status:CANCELLED": 2,
    "status:REFUNDED": 1,
}


def url(world, tail):
    return f"/api/groups/{world.home.id}/{tail}"


def post_file(client, path, filename, data, **fields):
    return client.post(
        path, {"file": SimpleUploadedFile(filename, data), **fields}, format="multipart"
    )


def no_bank_rows():
    return not PendingBankRow.objects.exists()


# ---- KEY ----


def test_no_builtin_preset_reads_any_file(world, api_a):
    """KEY (060): the real-shaped Wise export and a pre-060 Revolut file, uploaded by someone
    with no formats, are refused; with an unrelated format of their own, both are mismatches.
    No bank row of any source is written. Before 060 both staged through the presets."""
    for name in ("wise_2026_12.csv", "revolut_2026_09.csv", "wise_2026_09.csv"):
        res = post_file(api_a, url(world, "bank-imports/"), name, read(name))
        assert (res.status_code, res.json()["code"]) == (400, "format_required"), name
    other = make_format(world.a, "xlsx", name="Made-up Bank")
    for name in ("wise_2026_12.csv", "revolut_2026_09.csv", "wise_2026_09.csv"):
        res = post_file(api_a, url(world, "bank-imports/"), name, read(name), format=other.id)
        assert (res.status_code, res.json()["code"]) == (400, "bank_format_mismatch"), name
    assert no_bank_rows()
    # The legitimate path: the person's own Wise format reads the same file.
    wise = make_format(world.a, "wise")
    res = post_file(
        api_a, url(world, "bank-imports/"), "w.csv", read("wise_2026_12.csv"), format=wise.id
    )
    assert res.status_code == 201, res.content
    assert set(PendingBankRow.objects.values_list("source", flat=True)) == {"bank"}


# ---- the Wise acceptance ----


def test_wise_format_keeps_only_completed_money_out(world):
    member = world.member(world.a, world.home)
    result = stage(world.home, member, "wise_2026_12.csv")
    rows = list(PendingBankRow.objects.filter(import_batch=result.batch))
    assert len(rows) == 10
    assert {r.direction for r in rows} == {"out"}
    cents = {}
    for r in rows:
        cents[r.currency] = cents.get(r.currency, 0) + r.amount_cents
    assert cents == {"EUR": WISE_OUT_EUR_CENTS, "GBP": WISE_OUT_GBP_CENTS}
    assert sorted(r.raw["status"] for r in rows) == ["COMPLETED"] * 10
    assert result.skipped == WISE_SKIPPED
    assert BankUpload.objects.get(batch=result.batch).skipped == WISE_SKIPPED
    assert (result.created, result.duplicate) == (10, 0)
    # The bank's id is the row id; the hints ride along read-only.
    tesco = next(r for r in rows if r.merchant == "Tesco")
    assert tesco.external_id == f"bkref:{result.format.pk}:CARD-1003"
    assert tesco.hints == [{"column": "Category", "value": "Groceries"}]


def test_money_in_on_stages_in_rows_marked_in(world):
    member = world.member(world.a, world.home)
    fmt = make_format(world.a, "wise", money_in=True)
    result = stage(world.home, member, "wise_2026_12.csv", fmt=fmt)
    rows = PendingBankRow.objects.filter(import_batch=result.batch)
    ins = rows.filter(direction="in")
    assert sorted(r.amount_cents for r in ins) == [3000, 20000, 150000]
    assert rows.filter(direction="out").count() == 10
    assert "money_in" not in result.skipped


def test_money_in_row_cannot_become_an_expense(world):
    member = world.member(world.a, world.home)
    fmt = make_format(world.a, "wise", money_in=True)
    stage(world.home, member, "wise_2026_12.csv", fmt=fmt)
    refund = PendingBankRow.objects.get(direction="in", amount_cents=3000)
    for decision in ("shared", "personal"):
        with pytest.raises(LedgerError) as exc:
            review.resolve_row(refund, member, decision)
        assert exc.value.code == "money_in_row"
    assert not Expense.objects.exists()
    bulk = review.resolve_many(world.home, member, [refund.id])
    assert [r.code for r in bulk.refused] == ["money_in_row"]
    assert review.suggest(refund).bulk_eligible is False


def test_money_in_row_can_be_skipped_or_linked(world):
    member = world.member(world.a, world.home)
    fmt = make_format(world.a, "wise", money_in=True)
    stage(world.home, member, "wise_2026_12.csv", fmt=fmt)
    salary = PendingBankRow.objects.get(direction="in", amount_cents=150000)
    done = review.resolve_row(salary, member, "skip")
    assert done.row.status == "skipped" and done.expense is None


def test_unknown_direction_value_is_a_cell_error():
    data = read("wise_2026_12.csv")
    raw = mapping("wise")
    raw["amount"] = {**raw["amount"], "skip": []}  # NEUTRAL now in no list
    result = formats.preview_file(data, raw)
    assert not result.clean
    codes = {(p.column, p.value, p.code) for r in result.preview.lines for p in r.problems}
    assert codes == {("direction", "NEUTRAL", "direction_unknown")}


def test_unknown_direction_listed_value_passes():
    result = formats.preview_file(read("wise_2026_12.csv"), mapping("wise"))
    assert result.clean
    assert result.counts() == {
        "out": 10,
        "in": 0,
        "skipped": 8,
        "ignored": 0,
        "errors": 0,
        **NO_PARTS,
    }


def test_unknown_direction_at_import_names_the_format(world):
    member = world.member(world.a, world.home)
    fmt = make_format(world.a, "wise")
    text = read("wise_2026_12.csv").replace(b"COMPLETED,NEUTRAL", b"COMPLETED,SIDEWAYS", 1)
    with pytest.raises(LedgerError) as exc:
        staging.stage_bank_file(world.home, member, fmt, upload("w.csv", text))
    assert exc.value.code == "bad_bank_row"
    assert exc.value.data == {"format": {"id": fmt.pk, "name": "Wise"}}
    assert no_bank_rows()


def test_datetime_dates_keep_the_written_day(world):
    member = world.member(world.a, world.home)
    result = stage(world.home, member, "wise_2026_12.csv")
    taxi = PendingBankRow.objects.get(import_batch=result.batch, merchant="Taxi Milano")
    # 22:05 on the 19th stays the 19th: no time zone is applied to a bank's written date.
    assert taxi.date.isoformat() == "2026-11-19"


def test_saving_or_uploading_never_creates_expenses(world):
    member = world.member(world.a, world.home)
    fmt = make_format(world.a, "wise")
    assert Expense.objects.count() == 0
    stage(world.home, member, "wise_2026_12.csv", fmt=fmt)
    assert Expense.objects.count() == 0
    row = PendingBankRow.objects.filter(direction="out").first()
    review.resolve_row(row, member, "personal")
    assert Expense.objects.count() == 1


def test_reimport_through_bank_row_id_creates_nothing(world):
    member = world.member(world.a, world.home)
    first = stage(world.home, member, "wise_2026_12.csv")
    # Same rows, one blank line more: not byte-identical, so not the 041 409.
    again = stage(world.home, member, "wise_2026_12.csv", extra=b"\n")
    assert again.created == 0
    assert again.duplicate == first.created == 10
    assert PendingBankRow.objects.count() == 10


def test_byte_identical_reupload_still_409(world):
    member = world.member(world.a, world.home)
    stage(world.home, member, "wise_2026_12.csv")
    with pytest.raises(LedgerError) as exc:
        stage(world.home, member, "wise_2026_12.csv")
    assert exc.value.code == "file_already_uploaded"


def test_missing_or_extra_column_is_a_mismatch_with_both_lists(world, api_a):
    fmt = make_format(world.a, "wise")
    text = read("wise_2026_12.csv").decode()
    lines = text.splitlines()
    header = lines[0].split(",")
    status = header.index("Status")
    changed = [
        ",".join([c for i, c in enumerate(line.split(",")) if i != status] + ["x"])
        for line in lines
    ]
    changed[0] = changed[0][: -len("x")] + "Fee"
    res = post_file(
        api_a, url(world, "bank-imports/"), "w.csv", "\n".join(changed).encode(), format=fmt.id
    )
    body = res.json()
    assert (res.status_code, body["code"]) == (400, "bank_format_mismatch")
    assert body["data"] == {
        "format": {"id": fmt.id, "name": "Wise"},
        "missing": ["Status"],
        "added": ["Fee"],
        "sheet_missing": False,
    }
    assert "missing ‘Status’" in body["detail"] and "new ‘Fee’" in body["detail"]
    assert no_bank_rows()


def test_reordered_columns_import(world):
    member = world.member(world.a, world.home)
    fmt = make_format(world.a, "wise")
    lines = [line.split(",") for line in read("wise_2026_12.csv").decode().splitlines()]
    swapped = "\n".join(",".join([c[1], c[0], *c[2:]]) for c in lines).encode()
    result = staging.stage_bank_file(world.home, member, fmt, upload("w.csv", swapped))
    assert result.created == 10


# ---- formats are per profile ----


def test_formats_are_per_profile(world, api_a, api_b):
    kamran = make_format(world.a, "wise", name="Wise EUR")
    assert [f["name"] for f in api_a.get("/api/bank-formats/").json()] == ["Wise EUR"]
    assert api_b.get("/api/bank-formats/").json() == []
    data = read("wise_2026_12.csv")
    res = post_file(api_b, url(world, "bank-imports/"), "w.csv", data, format=kamran.id)
    assert res.status_code == 404
    assert (
        api_b.patch(f"/api/bank-formats/{kamran.id}/", {"name": "x"}, format="json").status_code
        == 404
    )
    assert api_b.delete(f"/api/bank-formats/{kamran.id}/").status_code == 404
    assert no_bank_rows()
    res = post_file(api_a, url(world, "bank-imports/"), "w.csv", data, format=kamran.id)
    assert res.status_code == 201
    assert (
        api_a.patch(f"/api/bank-formats/{kamran.id}/", {"name": "x"}, format="json").status_code
        == 200
    )


def test_guest_cannot_import_bank_file(world, api_a):
    fmt = make_format(world.a, "wise")
    guest = world.guest_client()
    path = f"/api/groups/{world.rome.id}/bank-imports/"
    res = post_file(guest, path, "w.csv", read("wise_2026_12.csv"), format=fmt.id)
    assert res.status_code == 401
    res = post_file(api_a, path, "w.csv", read("wise_2026_12.csv"), format=fmt.id)
    assert res.status_code == 201


def test_two_formats_may_share_a_header(world):
    make_format(world.a, "wise", name="Wise EUR")
    make_format(world.a, "wise", name="Wise GBP")
    assert BankFormat.objects.filter(owner=world.a).count() == 2


# ---- XLSX ----


def test_xlsx_format_imports_signed_amounts(world):
    member = world.member(world.a, world.home)
    result = stage(world.home, member, "madeup_signed.xlsx")
    rows = {r.description: r.amount_cents for r in result.batch.bank_rows.all()}
    assert rows == {
        "Esselunga Milano": 2340,
        "Bar Roma": 350,
        "Farmacia Centrale": 1205,
        "Ristorante Da Gino": 6400,
    }
    assert result.skipped == {"money_in": 1}
    assert result.ignored == 1  # the closing balance line


def test_xlsx_float_cell_becomes_exact_cents():
    from importers.banks.xlsx import cell_text

    assert cell_text(12.34) == "12.34"
    assert cell_text(-64.0) == "-64"
    assert cell_text(0.1 + 0.2) == "0.30000000000000004"  # refused by parse_cents, never rounded
    from importers.banks.common import CellError, parse_cents

    assert parse_cents(cell_text(-12.05)) == -1205
    with pytest.raises(CellError) as exc:
        parse_cents(cell_text(0.1 + 0.2))
    assert exc.value.code == "amount_too_many_decimals"


def test_xlsx_zip_bomb_refused(monkeypatch):
    from importers.banks import xlsx

    monkeypatch.setattr(xlsx, "MAX_UNPACKED_BYTES", 1000)
    with pytest.raises(LedgerError) as exc:
        xlsx.sheet_names(read("madeup_signed.xlsx"))
    assert exc.value.code == "file_unreadable"
    monkeypatch.undo()
    assert xlsx.sheet_names(read("madeup_signed.xlsx")) == ["Info", "Movements"]


def test_xlsx_missing_sheet_is_a_mismatch(world):
    member = world.member(world.a, world.home)
    fmt = make_format(world.a, "xlsx", sheet="Movements")
    BankFormat.objects.filter(pk=fmt.pk).update(mapping={**fmt.mapping, "sheet": "Bewegungen"})
    fmt.refresh_from_db()
    with pytest.raises(LedgerError) as exc:
        staging.stage_bank_file(
            world.home, member, fmt, upload("m.xlsx", read("madeup_signed.xlsx"))
        )
    assert exc.value.code == "bank_format_mismatch"
    assert exc.value.data["sheet_missing"] is True
    right = make_format(world.a, "xlsx", name="Made-up Bank 2")
    result = stage(world.home, member, "madeup_signed.xlsx", fmt=right)
    assert result.created == 4


# ---- ids ----


def test_in_and_out_rows_with_same_text_get_distinct_ids():
    from importers.banks import mapped
    from importers.banks.common import AmountSpec, CsvLine

    spec = mapped.MappedSpec(
        format_id=7,
        date_column="d",
        date_format="YYYY-MM-DD",
        default_currency="EUR",
        description_columns=("t",),
        amount=AmountSpec(),
        amount_column="a",
        money_in=True,
    )
    lines = [
        CsvLine(2, {"d": "2026-11-02", "a": "-5.00", "t": "Bar"}),
        CsvLine(3, {"d": "2026-11-02", "a": "5.00", "t": "Bar"}),
    ]
    out, back = mapped.parse(lines, spec).rows
    assert (out.direction, back.direction) == ("out", "in")
    assert out.external_id.startswith("bk:7:") and back.external_id.startswith("bkin:7:")
    assert out.external_id[3:] == back.external_id[5:]  # same recipe, own prefix
    # Pinned (ADR 010 addendum): the bkin recipe is frozen.
    assert back.external_id == "bkin:" + mapped.content_id(7, "2026-11-02", 500, "Bar", 0)[3:]


# ---- one column, one role ----


def test_one_column_one_role_server_side():
    raw = mapping("wise", hint_columns=["Category", "Target name"])
    with pytest.raises(LedgerError) as exc:
        formats.clean_mapping(raw)
    assert exc.value.code == "mapping_invalid"
    assert "target name" in exc.value.message
    assert formats.clean_mapping(mapping("wise"))["hint_columns"] == ["category", "note"]


def test_direction_value_in_two_lists_is_refused():
    raw = mapping("wise")
    raw["amount"] = {**raw["amount"], "skip": ["NEUTRAL", "out"]}
    with pytest.raises(LedgerError) as exc:
        formats.clean_mapping(raw)
    assert "more than one list" in exc.value.message


# ---- edit without a file ----


def test_patch_mapping_without_file_checks_stored_columns(world, api_a):
    fmt = make_format(world.a, "wise")
    raw = mapping("wise", money_in=True)
    res = api_a.patch(f"/api/bank-formats/{fmt.id}/", {"mapping": raw}, format="json")
    assert res.status_code == 200, res.content
    assert res.json()["mapping"]["money_in"] is True
    bad = mapping("wise", merchant_column="Shop")
    res = api_a.patch(f"/api/bank-formats/{fmt.id}/", {"mapping": bad}, format="json")
    assert (res.status_code, res.json()["code"]) == (400, "mapping_column_missing")
    fmt.refresh_from_db()
    assert fmt.mapping["merchant_column"] == "target name"


# ---- hints ----


def test_hint_matching_default_category_suggests_it_never_bulk(world):
    member = world.member(world.a, world.home)
    stage(world.home, member, "wise_2026_12.csv")
    tesco = PendingBankRow.objects.get(merchant="Tesco")
    hint = review.suggest(tesco)
    assert (hint.category.name, hint.basis, hint.bulk_eligible) == ("Groceries", "hint", False)
    netflix = PendingBankRow.objects.get(merchant="Netflix")  # "Entertainment" is a parent
    assert review.suggest(netflix).basis == "none"


# ---- duplicates across people (plan review round 1) ----


def test_partner_upload_of_same_statement_is_flagged(world):
    ann = world.member(world.a, world.home)
    bea = world.member(world.b, world.home)
    stage(world.home, ann, "wise_2026_12.csv")
    # Bea's own export of the joint account: same rows, not the same bytes (the identical
    # bytes are the 041 409 for anyone in the group).
    theirs = stage(world.home, bea, "wise_2026_12.csv", extra=b"\n")
    rows = list(PendingBankRow.objects.filter(import_batch=theirs.batch))
    assert len(rows) == 10  # different format ids, so new ids: the flag is the guard
    hints = review.suggest_many(world.home, rows)
    assert all(hints[r.id].possibly_reimported is not None for r in rows)
    assert not any(hints[r.id].bulk_eligible for r in rows)


def test_same_size_same_day_different_reference_is_not_flagged(world):
    ann = world.member(world.a, world.home)
    bea = world.member(world.b, world.home)
    stage(world.home, ann, "wise_2026_12.csv")
    text = read("wise_2026_12.csv").replace(b"CARD-", b"CARD-9")
    theirs = stage(world.home, bea, "wise_2026_12.csv", data=text)
    rows = list(PendingBankRow.objects.filter(import_batch=theirs.batch))
    hints = review.suggest_many(world.home, rows)
    flagged = {r.external_id.split(":", 2)[2] for r in rows if hints[r.id].possibly_reimported}
    assert flagged == {"TRANSFER-2002"}  # the only reference both files share


def test_two_partners_same_coffee_without_reference_is_flagged(world):
    """Accepted edge case (plan review round 2): without a bank reference, two partners' real
    purchases of one size on one day look like one statement uploaded twice. A flag, never a
    refusal: Add anyway keeps both."""
    ann = world.member(world.a, world.home)
    bea = world.member(world.b, world.home)
    no_ref = {"reference_column": None}
    one = (
        "Created on,Source amount (after fees),Source currency,Target name,Reference,Status,"
        "Direction,ID,Category,Note\n"
    )
    mine = (one + "2026-11-09 07:55:12,3.50,EUR,Bar Roma,coffee,COMPLETED,OUT,A1,,\n").encode()
    hers = (one + "2026-11-09 09:01:00,3.50,EUR,Bar Sport,cappuccino,COMPLETED,OUT,B7,,\n").encode()
    fa = formats.create_format(world.a, "Mine", mine, mapping("wise", **no_ref))
    fb = formats.create_format(world.b, "Hers", hers, mapping("wise", **no_ref))
    staging.stage_bank_file(world.home, ann, fa, upload("a.csv", mine))
    second = staging.stage_bank_file(world.home, bea, fb, upload("b.csv", hers))
    row = second.batch.bank_rows.get()
    hint = review.suggest(row)
    assert hint.possibly_reimported is not None
    done = review.resolve_row(row, bea, "personal")  # Add anyway
    assert done.expense is not None


def test_same_statement_in_another_group_is_not_flagged(world):
    ann = world.member(world.a, world.home)
    bea_rome = world.member(world.b, world.rome)
    stage(world.home, ann, "wise_2026_12.csv")
    theirs = stage(world.rome, bea_rome, "wise_2026_12.csv")
    rows = list(PendingBankRow.objects.filter(import_batch=theirs.batch))
    hints = review.suggest_many(world.rome, rows)
    assert not any(hints[r.id].possibly_reimported for r in rows)


def test_legacy_revolut_row_flags_new_bank_row_as_possibly_reimported(world):
    ann = world.member(world.a, world.home)
    first = stage(world.home, ann, "revolut_2026_09.csv")
    # As if staged by the pre-060 Revolut preset: source revolut, an `rv:` id.
    PendingBankRow.objects.filter(import_batch=first.batch).update(source="revolut")
    for r in PendingBankRow.objects.filter(import_batch=first.batch):
        PendingBankRow.objects.filter(pk=r.pk).update(external_id="rv:" + r.external_id[-64:])
    again = stage(world.home, ann, "revolut_2026_09.csv", extra=b"\n")
    rows = list(PendingBankRow.objects.filter(import_batch=again.batch))
    assert rows
    hints = review.suggest_many(world.home, rows)
    assert all(hints[r.id].possibly_reimported is not None for r in rows)


# ---- refund link (plan review round 1) ----


def _purchase(world, member, cents, day="2026-11-08", payer=None):
    return create_expense_from_preset(
        world.home,
        preset="equal",
        payer_id=(payer or member).id,
        params={},
        description="Amazon order",
        date=day,
        category=Category.objects.get(name="Groceries"),
        currency="EUR",
        amount_cents=cents,
    )


def _refund_row(world, member):
    fmt = make_format(member.profile, "wise", name="Wise refunds", money_in=True)
    stage(world.home, member, "wise_2026_12.csv", fmt=fmt)
    return PendingBankRow.objects.get(direction="in", amount_cents=3000)


def test_refund_links_to_purchase_already_linked_by_out_row(world):
    ann = world.member(world.a, world.home)
    purchase = _purchase(world, ann, 3000)
    # An out row already linked to it (040): a refund may still link.
    out_row = PendingBankRow.objects.create(
        group=world.home,
        uploaded_by=ann,
        source="bank",
        import_batch=stage(world.home, ann, "revolut_2026_09.csv").batch,
        date=purchase.date,
        amount_cents=3000,
        currency="EUR",
        description="Amazon",
        external_id="bk:1:test",
        raw={},
        status="linked",
        expense=purchase,
    )
    assert out_row.pk
    refund = _refund_row(world, ann)
    done = review.link_row(refund, ann, purchase.id)
    assert (done.row.status, done.expense.id) == ("linked", purchase.id)
    second = PendingBankRow.objects.create(
        group=world.home,
        uploaded_by=ann,
        source="bank",
        import_batch=refund.import_batch,
        date=refund.date,
        amount_cents=1000,
        currency="EUR",
        description="partial refund",
        external_id="bkin:1:second",
        raw={},
        direction="in",
    )
    assert review.link_row(second, ann, purchase.id).row.status == "linked"
    assert Expense.objects.count() == 1


def test_refund_link_refused_for_other_payers_or_smaller_expense(world):
    ann = world.member(world.a, world.home)
    bea = world.member(world.b, world.home)
    refund = _refund_row(world, ann)
    smaller = _purchase(world, ann, 2999)
    beas = _purchase(world, ann, 5000, payer=bea)
    later = _purchase(world, ann, 5000, day="2026-11-20")
    for expense in (smaller, beas, later):
        with pytest.raises(LedgerError) as exc:
            review.link_row(refund, ann, expense.id)
        assert exc.value.code == "link_target_invalid"
    refund.refresh_from_db()
    assert (refund.status, refund.expense_id) == ("pending", None)
    fits = _purchase(world, ann, 4500)
    assert review.link_row(refund, ann, fits.id).row.status == "linked"


def test_refund_link_teaches_no_shop_memory(world):
    ann = world.member(world.a, world.home)
    refund = _refund_row(world, ann)
    purchase = _purchase(world, ann, 3000)
    before = list(MerchantMemory.objects.values_list("id", "times_used"))
    review.link_row(refund, ann, purchase.id)
    assert list(MerchantMemory.objects.values_list("id", "times_used")) == before
    refund.refresh_from_db()
    assert refund.merchant_memory_id is None


def test_out_row_link_still_one_per_expense(world):
    from django.db import IntegrityError, transaction

    ann = world.member(world.a, world.home)
    purchase = _purchase(world, ann, 3000)
    batch = stage(world.home, ann, "revolut_2026_09.csv").batch
    common = dict(
        group=world.home,
        uploaded_by=ann,
        source="bank",
        import_batch=batch,
        date=purchase.date,
        amount_cents=3000,
        currency="EUR",
        description="Amazon",
        raw={},
        status="linked",
        expense=purchase,
    )
    PendingBankRow.objects.create(external_id="bk:1:a", **common)
    with pytest.raises(IntegrityError), transaction.atomic():
        PendingBankRow.objects.create(external_id="bk:1:b", **common)
    PendingBankRow.objects.create(external_id="bkin:1:c", direction="in", **common)


def test_link_targets_lists_what_link_row_accepts(world, api_a):
    ann = world.member(world.a, world.home)
    refund = _refund_row(world, ann)
    fits = _purchase(world, ann, 4500)
    _purchase(world, ann, 2999)
    res = api_a.get(url(world, f"bank-rows/{refund.id}/link-targets"))
    assert [e["id"] for e in res.json()] == [fits.id]


# ---- the API surface ----


def test_upload_response_counts_and_format(world, api_a):
    fmt = make_format(world.a, "wise")
    res = post_file(
        api_a, url(world, "bank-imports/"), "w.csv", read("wise_2026_12.csv"), format=fmt.id
    )
    body = res.json()
    assert body["format"] == {"id": fmt.id, "name": "Wise"}
    assert (body["created"], body["duplicate"], body["skipped"]) == (10, 0, WISE_SKIPPED)
    listed = api_a.get("/api/bank-formats/").json()[0]
    assert (listed["imports_count"], listed["column_count"], listed["file_type"]) == (1, 21, "csv")
    assert listed["last_used_at"] is not None


def test_sniff_guesses_datetime_format_and_wise_roles(api_a):
    res = post_file(api_a, "/api/bank-formats/sniff", "w.csv", read("wise_2026_12.csv"))
    body = res.json()
    g = body["guesses"]
    assert g["date_column"] == "Created on"
    assert g["date_format"] == "YYYY-MM-DD HH:MM:SS"
    assert (g["amount_mode"], g["amount_column"]) == ("direction", "Source amount (after fees)")
    assert (g["direction_column"], g["direction_out"], g["direction_in"]) == (
        "Direction",
        ["OUT"],
        ["IN"],
    )
    assert (g["status_column"], g["status_keep"]) == ("Status", ["COMPLETED"])
    assert g["reference_column"] == "ID"
    direction = next(c for c in body["columns"] if c["name"] == "Direction")
    assert direction["values"] == ["OUT", "IN", "NEUTRAL"]
    assert body["diff"] is None


def test_sniff_with_format_shows_new_and_missing_columns(world, api_a):
    fmt = make_format(world.a, "wise")
    text = read("wise_2026_12.csv").replace(b"Status,", b"State,", 1)
    res = post_file(api_a, "/api/bank-formats/sniff", "w.csv", text, format=fmt.id)
    assert res.json()["diff"] == {"missing": ["Status"], "added": ["State"]}


def test_sniff_reads_xlsx_sheets(api_a):
    res = post_file(api_a, "/api/bank-formats/sniff", "m.xlsx", read("madeup_signed.xlsx"))
    body = res.json()
    assert (body["file_type"], body["sheets"], body["sheet"]) == (
        "xlsx",
        ["Info", "Movements"],
        "Info",
    )
    res = post_file(
        api_a, "/api/bank-formats/sniff", "m.xlsx", read("madeup_signed.xlsx"), sheet="Movements"
    )
    body = res.json()
    assert [c["name"] for c in body["columns"]] == ["Booking date", "Text", "Amount", "Currency"]
    assert body["guesses"]["date_format"] == "YYYY-MM-DD HH:MM:SS"


def test_preview_shows_skip_reasons_and_group_currency(api_a):
    raw = mapping("wise", currency_column=None)
    res = post_file(
        api_a,
        "/api/bank-formats/preview",
        "w.csv",
        read("wise_2026_12.csv"),
        mapping=json.dumps(raw),
    )
    body = res.json()
    assert body["clean"] is True
    assert body["skipped"] == WISE_SKIPPED
    rows = body["rows"]
    assert len(rows) == 10
    assert rows[0]["currency"] is None  # the group's currency, decided at import
    reasons = [r["skip_reason"] for r in rows if r["kind"] == "skipped"]
    assert reasons == ["money_in", "direction:NEUTRAL", "status:CANCELLED", "status:REFUNDED"]
    assert rows[0]["hints"] == [{"column": "Category", "value": "Groceries"}]


def test_create_format_needs_a_profile(world):
    guest = world.guest_client()
    res = post_file(
        guest,
        "/api/bank-formats/",
        "w.csv",
        read("wise_2026_12.csv"),
        name="W",
        mapping=json.dumps(mapping("wise")),
    )
    assert res.status_code == 401
    assert not BankFormat.objects.exists()


def test_create_then_delete_keeps_past_rows(world, api_a):
    res = post_file(
        api_a,
        "/api/bank-formats/",
        "w.csv",
        read("wise_2026_12.csv"),
        name="Wise",
        mapping=json.dumps(mapping("wise")),
    )
    assert res.status_code == 201, res.content
    fid = res.json()["id"]
    assert no_bank_rows()  # saving a format stages nothing
    res = post_file(
        api_a, url(world, "bank-imports/"), "w.csv", read("wise_2026_12.csv"), format=fid
    )
    assert res.status_code == 201
    assert api_a.delete(f"/api/bank-formats/{fid}/").status_code == 204
    assert api_a.get("/api/bank-formats/").json() == []
    assert PendingBankRow.objects.count() == 10
    assert BankFormat.all_objects.get(pk=fid).deleted_at is not None


# ---- fees (060 result review round 1) ----


def test_revolut_format_payment_with_fee_imports_amount_plus_fee(world):
    """A card payment with a fee is imported as what the bank debited (Amount + Fee), the 020
    preset's rule; without the Fee role the expense would be silently smaller than the debit."""
    member = world.member(world.a, world.home)
    result = stage(world.home, member, "revolut_2026_09.csv")
    rows = {r.description: r.amount_cents for r in result.batch.bank_rows.all()}
    assert rows["Taxi Milano"] == 1250 + 30  # -12.50 with a 0.30 fee
    assert rows["Metal plan fee"] == 199  # a fee-only line is a payment of the fee
    assert rows["Esselunga"] == 2340  # 0.00 fee changes nothing


def test_format_without_fee_role_imports_amount_only(world):
    """The companion: a format that maps no Fee reads Amount alone and skips a fee-only line."""
    member = world.member(world.a, world.home)
    fmt = make_format(world.a, "revolut", name="Revolut without fee", fee_column=None)
    result = stage(world.home, member, "revolut_2026_09.csv", fmt=fmt)
    rows = {r.description: r.amount_cents for r in result.batch.bank_rows.all()}
    assert rows["Taxi Milano"] == 1250
    assert "Metal plan fee" not in rows
    assert result.skipped["zero"] == 1


def test_unreadable_fee_is_a_cell_error():
    data = read("revolut_2026_09.csv").replace(b",0.30,", b",0.3x,", 1)
    result = formats.preview_file(data, mapping("revolut"), currency="EUR")
    assert not result.clean
    codes = {(p.column, p.code) for r in result.preview.lines for p in r.problems}
    assert codes == {("fee", "amount_invalid")}
