"""Ticket 061: one payment paid from several balances (same bank row id on several lines).

Fixture `wise_split_payments.csv` (anonymised, Wise's real header): four card payments each
written as two lines (one per balance), two ordinary lines, and line 12 repeating line 9.
"""

import datetime
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from importers.banks import formats, mapped, review, staging
from importers.models import BankUpload, PendingBankRow
from ledger.errors import LedgerError
from ledger.models import ExchangeRate, Expense, MerchantMemory, Source
from ledger.services import rates
from tests.bank_formats_kit import WISE_SPLIT, make_format, read, upload

pytestmark = pytest.mark.django_db

FIXTURE = "wise_split_payments.csv"
VND_REF = "CARD_TRANSACTION-3781165441"
D5, D6, D9, D12 = (datetime.date(2026, 11, d) for d in (5, 6, 9, 12))


def lines_of(*numbers: int) -> bytes:
    """The fixture's header plus the given data lines (file line numbers, header = 1)."""
    text = read(FIXTURE).decode().splitlines()
    return ("\n".join([text[0], *(text[n - 1] for n in numbers)]) + "\n").encode()


@pytest.fixture
def held_rates(db):
    for day in (D5, D6):
        ExchangeRate.objects.create(
            date=day, currency="VND", rate_to_eur=Decimal("30000"), source="secondary"
        )
    ExchangeRate.objects.create(date=D9, currency="THB", rate_to_eur=Decimal("36"), source="ecb")


@pytest.fixture
def me(world):
    return world.member(world.a, world.home)


@pytest.fixture
def fmt(world):
    return make_format(world.a, "wise_split")


def stage(world, me, fmt, data: bytes | None = None, name: str = FIXTURE, from_date=None):
    return staging.stage_bank_file(world.home, me, fmt, upload(name, data), from_date)


def pending(world, me):
    # Staging inserts in external_id order, so ids are not part order: sort by part.
    rows = list(
        PendingBankRow.objects.filter(group=world.home, uploaded_by=me).order_by(
            "payment_key", "payment_part", "id"
        )
    )
    for r in rows:
        r.group = world.home
    return rows


def lead_of(world, me, ref: str) -> PendingBankRow:
    return next(
        r for r in pending(world, me) if r.payment_key.endswith(ref) and r.payment_part == 1
    )


def parse(data: bytes, mapping=WISE_SPLIT, format_id: int = 9):
    file = formats.read_with(data, formats.clean_mapping(mapping), None)
    spec = formats.spec_for(formats.clean_mapping(mapping), file.columns, "EUR", format_id)
    return mapped.parse(file.lines, spec)


def url(world, tail):
    return f"/api/groups/{world.home.id}/{tail}"


# ---- §1 which lines form a payment (pure) ----


def test_lines_sharing_an_id_with_different_amounts_form_one_payment():
    rows = parse(read(FIXTURE)).rows
    parts = [r for r in rows if r.payment_part is not None]
    assert len(parts) == 8
    assert all(r.external_id.startswith("bkpart:9:") for r in parts)
    assert len({r.payment_key for r in parts}) == 4
    vnd = [r for r in parts if r.payment_key == f"bkref:9:{VND_REF}"]
    assert [(r.payment_part, r.payment_parts, r.currency, r.amount_cents) for r in vnd] == [
        (1, 2, "VND", 2_257_100),
        (2, 2, "EUR", 2071),  # 20.58 + the 0.13 fee
    ]
    assert vnd[1].external_id == f"bkpart:9:EUR:2071:{VND_REF}"
    assert (vnd[1].shop_amount_cents, vnd[1].shop_currency) == (63_742_900, "VND")


def test_part_ids_do_not_depend_on_line_order():
    forward = {r.external_id for r in parse(lines_of(2, 3)).rows}
    backward = {r.external_id for r in parse(lines_of(3, 2)).rows}
    assert (
        forward
        == backward
        == {
            f"bkpart:9:VND:2257100:{VND_REF}",
            f"bkpart:9:EUR:2071:{VND_REF}",
        }
    )


def test_a_reference_on_one_line_keeps_its_frozen_id():
    (row,) = parse(lines_of(10)).rows
    assert row.external_id == "bkref:9:CARD_TRANSACTION-1000000001"
    assert row.payment_key == row.external_id
    assert row.payment_part is None


def test_identical_line_is_skipped_not_refused():
    result = parse(read(FIXTURE))
    assert result.skipped == {"identical_line": 1}
    assert len(result.rows) == 10


def test_same_id_same_amount_different_columns_is_refused_naming_the_cause():
    text = read(FIXTURE).decode().splitlines()
    changed = text[8].replace("Sofia Market,12.00", "Sofia Market,11.00")  # line 9's shop amount
    data = ("\n".join([text[0], text[8], changed]) + "\n").encode()
    with pytest.raises(LedgerError) as exc:
        parse(data)
    assert exc.value.code == "reference_not_unique"
    assert exc.value.message == (
        "reference 'CARD_TRANSACTION-3232715661' on lines 2, 3 "
        "(same amount and currency, other columns differ)"
    )


def test_same_id_on_different_dates_is_still_refused():
    text = read(FIXTURE).decode().splitlines()
    later = text[2].replace("2026-11-05 19:42:10", "2026-11-07 19:42:10")
    with pytest.raises(LedgerError) as exc:
        parse(("\n".join([text[0], text[1], later]) + "\n").encode())
    assert exc.value.code == "reference_not_unique"
    assert exc.value.message == f"reference {VND_REF!r} on lines 2, 3 (different dates)"


def test_same_id_money_in_and_out_is_refused():
    text = read(FIXTURE).decode().splitlines()
    refund = text[2].replace(",OUT,", ",IN,")
    with pytest.raises(LedgerError) as exc:
        parse(
            ("\n".join([text[0], text[1], refund]) + "\n").encode(),
            {**WISE_SPLIT, "money_in": True},
        )
    assert exc.value.code == "reference_not_unique"
    assert exc.value.message == f"reference {VND_REF!r} on lines 2, 3 (money in and money out)"


def test_fixture_saves_and_previews_four_payment_groups_and_one_identical_line(world):
    result = formats.preview_file(read(FIXTURE), WISE_SPLIT)
    assert result.clean
    assert result.counts()["identical"] == 1
    assert result.counts()["payment_groups"] == 4
    identical = [r for r in result.shown() if r.kind == "identical"]
    assert [(r.line.number, r.same_as) for r in identical] == [(12, 9)]
    assert formats.create_format(world.a, "Wise", read(FIXTURE), WISE_SPLIT).pk

    # Pair: the "identical" line made different in a mapped column is a real refusal.
    text = read(FIXTURE).decode().splitlines()
    text[11] = text[11].replace(",Groceries,", ",Market,")
    with pytest.raises(LedgerError) as exc:
        formats.create_format(world.a, "Wise 2", ("\n".join(text) + "\n").encode(), WISE_SPLIT)
    assert exc.value.code == "mapping_preview_errors"


def test_shop_roles_are_one_column_one_role_and_stored_only_when_mapped():
    plain = formats.clean_mapping({**WISE_SPLIT})
    assert plain["shop_amount_column"] == "target amount (after fees)"
    assert "merge_parts" not in plain  # absent = on
    assert formats.clean_mapping({**WISE_SPLIT, "merge_parts": False})["merge_parts"] is False
    bare = {k: v for k, v in WISE_SPLIT.items() if not k.startswith("shop_")}
    assert "shop_amount_column" not in formats.clean_mapping(bare)
    with pytest.raises(LedgerError) as exc:
        formats.clean_mapping({**WISE_SPLIT, "shop_currency_column": "Source currency"})
    assert "more than one field" in exc.value.message


# ---- §3 merged amounts ----


def test_merged_amount_counts_every_part_converted_at_its_rate(world, me, fmt, held_rates):
    """KEY (ticket Acceptance): 20.71 EUR + 22,571 VND at that day's rate, original 660,000 VND.
    Fails if only the first part (75) or only the EUR part (2071) is kept, or if the shop total
    alone is converted (2200)."""
    stage(world, me, fmt)
    lead = lead_of(world, me, VND_REF)
    done = review.resolve_row(lead, me, "personal")
    expense = done.expense
    assert expense.amount_cents == 2071 + rates.convert(2_257_100, D5, "VND", "EUR")
    assert expense.amount_cents == 2146
    assert (expense.original_amount_cents, expense.original_currency) == (66_000_000, "VND")
    assert rates.convert_with_rate(66_000_000, expense.rate_used) == 2146
    assert expense.external_id == f"bkref:{fmt.pk}:{VND_REF}"
    assert Expense.objects.filter(group=world.home).count() == 1
    parts = PendingBankRow.objects.filter(payment_key=lead.payment_key)
    assert {(p.status, p.expense_id) for p in parts} == {("personal", expense.id)}


def test_bgn_and_thb_payments_merge_to_the_expected_totals(world, me, fmt, held_rates):
    stage(world, me, fmt)
    bgn = review.resolve_row(lead_of(world, me, "3232715661"), me, "personal").expense
    assert bgn.amount_cents == 409 + 617 == 1026  # 8.00 BGN at the fixed 1.95583, + 6.17 EUR
    assert (bgn.original_amount_cents, bgn.original_currency) == (2000, "BGN")
    thb = review.resolve_row(lead_of(world, me, "3499209450"), me, "personal").expense
    assert thb.amount_cents == rates.convert(1_024_103, D9, "THB", "EUR") + 165 == 28447 + 165
    assert (thb.original_amount_cents, thb.original_currency) == (1_030_116, "THB")


def test_merged_original_is_the_largest_part_without_shop_columns(world, me, held_rates):
    bare = {k: v for k, v in WISE_SPLIT.items() if not k.startswith("shop_")}
    fmt = formats.create_format(world.a, "No shop", read(FIXTURE), bare)
    stage(world, me, fmt)
    # THB 10,241.03 (≈ 284.47 EUR) is larger than 1.65 EUR: the original is THB, the EUR part
    # expressed in THB at the day's rate.
    thb = review.resolve_row(lead_of(world, me, "3499209450"), me, "personal").expense
    assert thb.original_currency == "THB"
    assert thb.original_amount_cents == 1_024_103 + rates.convert(165, D9, "EUR", "THB")
    assert thb.amount_cents == 28447 + 165


def test_merged_without_foreign_original_when_the_largest_part_is_in_group_currency(
    world, me, fmt, held_rates
):
    stage(world, me, fmt)
    # 30,672 VND ≈ 1.02 EUR is larger than 0.23 EUR, but the shop columns say VND: the shop
    # total 37,440 VND is the original. Without shop columns, the group-currency case:
    bare = {k: v for k, v in WISE_SPLIT.items() if not k.startswith("shop_")}
    lines = read(FIXTURE).decode().splitlines()
    small_vnd = lines[3].replace(",30672.00,VND,Banh", ",300.00,VND,Banh")
    data = ("\n".join([lines[0], small_vnd, lines[4]]) + "\n").encode()
    fmt2 = formats.create_format(world.a, "Bare", data, bare)
    stage(world, me, fmt2, data, name="small.csv")
    row = next(
        r
        for r in pending(world, me)
        if r.payment_key == f"bkref:{fmt2.pk}:CARD_TRANSACTION-3746132058" and r.payment_part == 1
    )
    expense = review.resolve_row(row, me, "personal").expense
    assert expense.amount_cents == 23 + rates.convert(30_000, D6, "VND", "EUR") == 24
    assert (expense.original_amount_cents, expense.original_currency) == (24, "EUR")
    assert expense.rate_used == 1


def test_reproducing_rate_falls_back_when_no_rate_reproduces_the_amount():
    assert rates.reproducing_rate(2146, 66_000_000) == Decimal("0.00003252")
    # 10^10 minor units: grid rates 1e-8 apart move the result by 100 cents; 12_345 is between.
    assert rates.reproducing_rate(12_345, 10_000_000_000) is None
    assert rates.reproducing_rate(10_000, 10_000_000_000) == Decimal("0.00000100")


def test_merged_group_without_rate_lists_null_amount_and_refuses_no_rate(world, me, fmt, api_a):
    stage(world, me, fmt)  # no VND/THB rate held
    body = api_a.get(url(world, "bank-rows/")).json()
    vnd = next(r for r in body["rows"] if r["payment"] and r["payment"]["key"].endswith(VND_REF))
    assert vnd["payment"]["merged"] is True
    assert vnd["payment"]["amount_cents"] is None
    res = api_a.post(url(world, f"bank-rows/{vnd['id']}/resolve"), {"decision": "personal"})
    assert res.status_code == 400
    assert res.json()["code"] == "no_rate"


# ---- review ----


def test_review_lists_four_merged_rows_and_counts_each_once(world, me, fmt, held_rates, api_a):
    stage(world, me, fmt)
    body = api_a.get(url(world, "bank-rows/")).json()
    assert body["counts"]["to_review"] == 6
    assert len(body["rows"]) == 6
    merged = [r for r in body["rows"] if r["payment"]]
    assert len(merged) == 4
    vnd = next(r for r in merged if r["payment"]["key"].endswith(VND_REF))
    assert vnd["payment"] == {
        "key": f"bkref:{fmt.pk}:{VND_REF}",
        "merged": True,
        "part": 1,
        "of": 2,
        "parts": [
            {
                "id": vnd["id"],
                "part": 1,
                "amount_cents": 2_257_100,
                "currency": "VND",
                "shop_amount_cents": 2_257_100,
                "shop_currency": "VND",
            },
            {
                "id": PendingBankRow.objects.get(
                    payment_key=f"bkref:{fmt.pk}:{VND_REF}", payment_part=2
                ).id,
                "part": 2,
                "amount_cents": 2071,
                "currency": "EUR",
                "shop_amount_cents": 63_742_900,
                "shop_currency": "VND",
            },
        ],
        "amount_cents": 2146,
        "original_amount_cents": 66_000_000,
        "original_currency": "VND",
    }


def test_review_list_reports_the_last_upload_skips_after_reload(world, me, fmt, api_a):
    stage(world, me, fmt)
    body = api_a.get(url(world, "bank-rows/")).json()  # a fresh request, as after a reload
    assert body["last_upload"]["skipped"] == {"identical_line": 1}
    assert body["last_upload"]["joined_earlier"] == 0
    assert body["last_upload"]["label"] == FIXTURE
    # Only my own uploads: Bea has none in this group.
    assert world.login(world.b).get(url(world, "bank-rows/")).json()["last_upload"] is None


def test_reupload_of_the_fixture_is_all_duplicate(world, me, fmt, held_rates, api_a):
    first = stage(world, me, fmt, from_date=datetime.date(2026, 11, 2))
    assert (first.created, first.duplicate) == (10, 0)
    again = stage(world, me, fmt, from_date=datetime.date(2026, 11, 1))  # passes the 041 guard
    assert (again.created, again.duplicate, again.joined_earlier) == (0, 10, 0)
    # A re-export read by a recreated format (new format id → new ids): every merged row is
    # flagged possibly re-imported.
    formats.delete_format(fmt)
    fmt2 = make_format(world.a, "wise_split", name="Wise again")
    stage(world, me, fmt2, read(FIXTURE), name="again.csv")
    body = api_a.get(url(world, "bank-rows/?state=to_review")).json()
    fresh = [
        r
        for r in body["rows"]
        if r["payment"] and r["payment"]["key"].startswith(f"bkref:{fmt2.pk}:")
    ]
    assert len(fresh) == 4
    assert all(r["possibly_reimported"] is not None for r in fresh)


def test_split_then_decide_makes_one_expense_per_part(world, me, fmt, held_rates):
    stage(world, me, fmt)
    lead = lead_of(world, me, VND_REF)
    parts = review.split_payment(lead, me)
    assert {p.merged for p in PendingBankRow.objects.filter(pk__in=[p.pk for p in parts])} == {
        False
    }
    made = []
    for p in pending(world, me):
        if p.payment_key == lead.payment_key:
            made.append(review.resolve_row(p, me, "personal").expense)
    assert sorted((e.original_amount_cents, e.original_currency) for e in made) == [
        (2071, "EUR"),
        (2_257_100, "VND"),
    ]
    assert sorted(e.external_id for e in made) == sorted(
        [f"bkpart:{fmt.pk}:VND:2257100:{VND_REF}", f"bkpart:{fmt.pk}:EUR:2071:{VND_REF}"]
    )


def test_merge_back_after_split(world, me, fmt, held_rates):
    stage(world, me, fmt)
    lead = lead_of(world, me, VND_REF)
    review.split_payment(lead, me)
    review.merge_payment(lead, me)
    expense = review.resolve_row(lead_of(world, me, VND_REF), me, "personal").expense
    assert expense.amount_cents == 2146


def test_split_refused_once_a_part_is_decided(world, me, fmt, held_rates, api_a):
    stage(world, me, fmt)
    lead = lead_of(world, me, VND_REF)
    res = api_a.post(url(world, f"bank-rows/{lead.id}/split"))  # pair: a pending group splits
    assert res.status_code == 200, res.content
    assert len(res.json()) == 2
    review.resolve_row(lead_of(world, me, VND_REF), me, "skip")
    res = api_a.post(url(world, f"bank-rows/{lead.id}/merge"))
    assert res.status_code == 409
    assert res.json()["code"] == "row_already_resolved"


def test_merge_off_imports_parts_separately_labelled_part_n_of_N(world, me, held_rates):
    fmt = formats.create_format(
        world.a, "No merge", read(FIXTURE), {**WISE_SPLIT, "merge_parts": False}
    )
    stage(world, me, fmt)
    rows = [r for r in pending(world, me) if r.payment_key.endswith(VND_REF)]
    assert [r.merged for r in rows] == [False, False]
    made = [review.resolve_row(r, me, "personal").expense for r in rows]
    assert [e.description for e in made] == ["Pho Corner (part 1/2)", "Pho Corner (part 2/2)"]


def test_part_decision_teaches_the_shop_its_clean_description(world, me, held_rates):
    fmt = formats.create_format(
        world.a, "No merge", read(FIXTURE), {**WISE_SPLIT, "merge_parts": False}
    )
    stage(world, me, fmt)
    part1, part2 = (r for r in pending(world, me) if r.payment_key.endswith(VND_REF))
    expense = review.resolve_row(part1, me, "personal").expense
    assert expense.description == "Pho Corner (part 1/2)"  # pair: the expense has the label
    memory = MerchantMemory.objects.get(group=world.home)
    assert memory.description == "Pho Corner"
    # A later ordinary row of the same shop is suggested without the label ...
    later = stage(
        world,
        me,
        fmt,
        lines_of(10).replace(b"Bar Roma", b"Pho Corner").replace(b"1000000001", b"1000000099"),
        name="b.csv",
    )
    ordinary = later.batch.bank_rows.get()
    ordinary.group = world.home
    assert review.suggest(ordinary).description == "Pho Corner"
    # ... and after deciding then undoing it, the part is the newest linked row again: the
    # relearned memory is still clean.
    review.resolve_row(ordinary, me, "personal", description="Pho Corner")
    review.undo_row(ordinary, me)
    memory.refresh_from_db()
    assert memory.description == "Pho Corner"
    del part2


def test_part_label_is_added_once_to_an_edited_description(world, me, held_rates):
    fmt = formats.create_format(
        world.a, "No merge", read(FIXTURE), {**WISE_SPLIT, "merge_parts": False}
    )
    stage(world, me, fmt)
    part1, part2 = (r for r in pending(world, me) if r.payment_key.endswith(VND_REF))
    edited = review.resolve_row(part1, me, "personal", description="Dinner").expense
    assert edited.description == "Dinner (part 1/2)"
    once = review.resolve_row(part2, me, "personal", description="Dinner (part 2/2)").expense
    assert once.description == "Dinner (part 2/2)"


def test_decision_on_a_non_lead_part_of_a_merged_group_is_refused(world, me, fmt, held_rates):
    stage(world, me, fmt)
    lead = lead_of(world, me, VND_REF)
    second = PendingBankRow.objects.get(payment_key=lead.payment_key, payment_part=2)
    second.group = world.home
    with pytest.raises(LedgerError) as exc:
        review.resolve_row(second, me, "personal")
    assert exc.value.code == "payment_merged"
    assert review.resolve_row(lead, me, "personal").expense is not None  # pair


def test_undo_of_a_merged_decision_undoes_every_part(world, me, fmt, held_rates):
    stage(world, me, fmt)
    lead = lead_of(world, me, VND_REF)
    expense = review.resolve_row(lead, me, "personal").expense
    second = PendingBankRow.objects.get(payment_key=lead.payment_key, payment_part=2)
    review.undo_row(second, me)
    assert set(
        PendingBankRow.objects.filter(payment_key=lead.payment_key).values_list("status", flat=True)
    ) == {"pending"}
    assert Expense.all_objects.get(pk=expense.pk).deleted_at is not None


def test_redecide_after_undo_revives_the_merged_expense(world, me, fmt, held_rates):
    stage(world, me, fmt)
    lead = lead_of(world, me, VND_REF)
    first = review.resolve_row(lead, me, "personal").expense
    review.undo_row(lead, me)
    again = review.resolve_row(lead_of(world, me, VND_REF), me, "personal").expense
    assert again.pk == first.pk
    assert again.deleted_at is None
    assert again.amount_cents == 2146


def test_merged_resolve_refuses_when_its_key_is_held_by_another_expense(world, me, fmt, held_rates):
    stage(world, me, fmt)
    lead = lead_of(world, me, VND_REF)
    ordinary = next(r for r in pending(world, me) if r.payment_key.endswith("1000000001"))
    other = review.resolve_row(ordinary, me, "personal").expense
    Expense.objects.filter(pk=other.pk).update(external_id=lead.payment_key)
    with pytest.raises(LedgerError) as exc:
        review.resolve_row(lead, me, "personal")
    assert exc.value.code == "payment_key_held"
    # Pair: the group's own earlier decision is revived (test above) — and with the stranger
    # gone the merge succeeds.
    Expense.objects.filter(pk=other.pk).update(external_id="bkref:x:elsewhere")
    assert review.resolve_row(lead, me, "personal").expense.external_id == lead.payment_key


def test_bulk_and_chosen_resolve_a_merged_group_as_one_expense(world, me, fmt, held_rates):
    stage(world, me, fmt)
    vnd, bgn = lead_of(world, me, VND_REF), lead_of(world, me, "3232715661")
    result = review.resolve_chosen(world.home, me, [review.Chosen(row=vnd.id, decision="personal")])
    assert [d.expense.amount_cents for d in result.created] == [2146]
    from importers.banks import shop_rules

    shop_rules.save_rule(
        world.home,
        me,
        match_text="Sofia Market",
        category=world.groceries,
        preset="personal",
        params={},
    )
    bulk = review.resolve_many(world.home, me, None)
    assert [d.row.id for d in bulk.created] == [bgn.id]
    assert bulk.created[0].expense.amount_cents == 1026
    # Parts 2..N were never offered on their own, so nothing refused them.
    assert all(r.code != "payment_merged" for r in bulk.refused)


def test_link_merged_group_links_every_part(world, me, fmt, held_rates, api_a):
    from ledger.services.expenses import create_expense

    typed = create_expense(
        world.home,
        description="Pho",
        amount_cents=2146,
        currency="EUR",
        date=D5,
        category=world.groceries,
        payers={me.id: 2146},
        splits={me.id: 2146},
        split_type="personal",
        source=Source.MANUAL,
        original_amount_cents=66_000_000,
        original_currency="VND",
        rate_used=Decimal("0.00003252"),
    )
    stage(world, me, fmt)
    lead = lead_of(world, me, VND_REF)
    body = api_a.get(url(world, "bank-rows/")).json()
    row = next(r for r in body["rows"] if r["id"] == lead.id)
    assert row["possibly_recorded"]["expense"] == typed.id
    review.link_row(lead, me, typed.id)
    assert set(
        PendingBankRow.objects.filter(payment_key=lead.payment_key).values_list(
            "status", "expense_id"
        )
    ) == {("linked", typed.id)}


def test_two_unmerged_parts_cannot_link_to_one_expense(world, me, held_rates):
    from ledger.services.expenses import create_expense

    fmt = formats.create_format(
        world.a, "No merge", read(FIXTURE), {**WISE_SPLIT, "merge_parts": False}
    )
    typed = create_expense(
        world.home,
        description="Snack",
        amount_cents=23,
        currency="EUR",
        date=D6,
        category=world.groceries,
        payers={me.id: 23},
        splits={me.id: 23},
        split_type="personal",
        source=Source.MANUAL,
    )
    stage(world, me, fmt)
    part1, part2 = (r for r in pending(world, me) if r.payment_key.endswith("3746132058"))
    review.link_row(part2, me, typed.id)  # the 0.23 EUR part matches the typed expense
    with pytest.raises(LedgerError) as exc:
        review.link_row(part1, me, typed.id)
    assert exc.value.code == "expense_already_linked"
    # The DB index keeps the guard when the service check is bypassed.
    with pytest.raises(IntegrityError), transaction.atomic():
        PendingBankRow.objects.filter(pk=part1.pk).update(status="linked", expense=typed)


def test_incomplete_group_shows_its_parts_singly(world, me, fmt, held_rates, api_a):
    stage(world, me, fmt)
    lead = lead_of(world, me, VND_REF)
    # A part lost (as after a from_date cut): the other part stands alone, labelled.
    PendingBankRow.objects.filter(payment_key=lead.payment_key, payment_part=2).update(
        status="skipped"
    )
    body = api_a.get(url(world, "bank-rows/")).json()
    row = next(r for r in body["rows"] if r["id"] == lead.id)
    assert row["payment"]["merged"] is False
    assert row["payment"]["parts"] == []
    res = api_a.post(url(world, f"bank-rows/{lead.id}/resolve"), {"decision": "personal"})
    assert res.status_code == 200, res.content
    assert Expense.objects.get(pk=res.json()["expense"]).description == "Pho Corner (part 1/2)"


# ---- one payment spread over two files (review round 1, point 1) ----


def test_other_part_in_a_later_file_is_staged_not_counted_duplicate(world, me, fmt):
    eur = stage(world, me, fmt, lines_of(3), name="eur.csv")
    assert (eur.created, eur.joined_earlier) == (1, 0)
    assert eur.batch.bank_rows.get().external_id == f"bkref:{fmt.pk}:{VND_REF}"
    vnd = stage(world, me, fmt, lines_of(2), name="vnd.csv", from_date=datetime.date(2026, 11, 1))
    assert (vnd.created, vnd.duplicate, vnd.joined_earlier) == (1, 0, 1)
    row = vnd.batch.bank_rows.get()
    assert row.external_id == f"bkpart:{fmt.pk}:VND:2257100:{VND_REF}"
    assert row.payment_key == f"bkref:{fmt.pk}:{VND_REF}"  # kept: a third file finds it
    assert row.payment_part is None
    assert BankUpload.objects.get(batch=vnd.batch).joined_earlier == 1
    again = stage(world, me, fmt, lines_of(2), name="vnd.csv", from_date=datetime.date(2026, 1, 1))
    assert (again.created, again.duplicate) == (0, 1)


def test_one_balance_file_after_the_full_statement_dedupes_by_identity(world, me, fmt):
    full = stage(world, me, fmt, lines_of(2, 3), name="full.csv")
    assert full.created == 2
    eur = stage(world, me, fmt, lines_of(3), name="eur.csv")
    assert (eur.created, eur.duplicate, eur.joined_earlier) == (0, 1, 0)


def test_full_statement_after_one_part_stages_only_the_missing_part(world, me, fmt, api_a):
    stage(world, me, fmt, lines_of(3), name="eur.csv")
    full = stage(world, me, fmt, lines_of(2, 3), name="full.csv")
    assert (full.created, full.duplicate, full.joined_earlier) == (1, 1, 1)
    body = api_a.get(url(world, "bank-rows/")).json()
    assert all(r["payment"] is None for r in body["rows"])  # no merged group formed
    assert len(body["rows"]) == 2


def test_dry_run_counts_the_joined_part(world, me, fmt):
    stage(world, me, fmt, lines_of(3), name="eur.csv")
    dry = staging.dry_run(world.home, me, fmt, upload("vnd.csv", lines_of(2)))
    assert (dry.would_create, dry.joined_earlier) == (1, 1)


def test_payment_fields_constraint(world, me, fmt):
    stage(world, me, fmt, lines_of(10), name="one.csv")
    row = PendingBankRow.objects.get(group=world.home)
    with pytest.raises(IntegrityError), transaction.atomic():
        PendingBankRow.objects.filter(pk=row.pk).update(
            payment_key="", payment_part=1, payment_parts=2
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        PendingBankRow.objects.filter(pk=row.pk).update(merged=True)
    PendingBankRow.objects.filter(pk=row.pk).update(payment_part=1, payment_parts=2, merged=True)
