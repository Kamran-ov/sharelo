"""Ticket 064 §2: always skip a shop. The rule matches the whole shop, and money out only."""

import dataclasses

import pytest

from importers.banks import formats, review, shop_rules, staging
from importers.models import PendingBankRow, ShopRule
from ledger.errors import LedgerError
from ledger.models import Category, Expense, MerchantMemory
from ledger.services import merchants
from tests.bank_formats_kit import make_format, read, upload
from tests.test_bank_resolve_chosen import bank_row
from tests.test_importers_bank_split_payments import FIXTURE, VND_REF
from tests.test_importers_bank_split_payments import stage as stage_split
from tests.tipo_kit import csv, line, make, rows_of, stage

pytestmark = pytest.mark.django_db


@pytest.fixture
def me(world):
    return world.member(world.a, world.home)


@pytest.fixture
def fmt(world):
    return make(world.a, money_in=True)


def base(world) -> str:
    return f"/api/groups/{world.home.id}/"


def skip_and_remember(api, world, row):
    items = [{"row": row.id, "decision": "skip", "remember": True}]
    res = api.post(base(world) + "bank-rows/resolve-chosen", {"items": items}, format="json")
    assert res.status_code == 200 and res.json()["skipped"] == [row.id], res.content


def add_rule(world, me, text, category=None):
    return shop_rules.save_rule(
        world.home, me, match_text=text, category=category or world.groceries, preset="equal"
    )


def test_second_import_arrives_skipped_with_the_reason(world, api_a, fmt):
    row = rows_of(stage(world, line("Satispay 111"), fmt=fmt))["Satispay 111"]
    skip_and_remember(api_a, world, row)
    rows = rows_of(stage(world, line("SATISPAY 222", day=2), line("Bar", day=2), fmt=fmt))
    skipped = rows["SATISPAY 222"]
    assert (skipped.status, skipped.skip_reason) == ("skipped", "always_skip")
    assert rows["Bar"].status == "pending"
    body = api_a.get(base(world) + "bank-rows/?state=skipped").json()
    assert {r["description"]: r["skip_reason"] for r in body["rows"]} == {
        "SATISPAY 222": "always_skip",
        "Satispay 111": "",
    }
    assert body["last_upload"]["always_skipped"] == 1


def test_stop_skipping_brings_the_shop_back_next_time(world, api_a, fmt):
    row = rows_of(stage(world, line("Satispay"), fmt=fmt))["Satispay"]
    skip_and_remember(api_a, world, row)
    url = base(world) + "shop-rules/"
    (rule,) = api_a.get(url).json()
    assert (rule["action"], rule["match_text"], rule["category"]) == ("skip", "Satispay", None)
    assert api_a.delete(f"{url}{rule['id']}/").status_code == 204
    again = rows_of(stage(world, line("Satispay", day=2), fmt=fmt))["Satispay"]
    assert again.status == "pending" and review.suggest(again).decision == "shared"


def test_undo_returns_one_skipped_row_to_review(world, api_a, me, fmt):
    shop_rules.save_skip_rule(world.home, me, "Satispay")
    rows = rows_of(stage(world, line("Satispay"), line("Satispay 2", day=2), fmt=fmt))
    one, other = rows["Satispay"], rows["Satispay 2"]
    assert api_a.post(base(world) + f"bank-rows/{one.id}/undo").status_code == 200
    one.refresh_from_db()
    other.refresh_from_db()
    assert (one.status, one.skip_reason, other.status) == ("pending", "", "skipped")
    assert review.suggest(one).skip_reason == "always_skip"


def test_created_does_not_count_always_skipped_rows(world, api_a, me, fmt):
    shop_rules.save_skip_rule(world.home, me, "Satispay")
    file = upload("m.csv", csv(line("Satispay"), line("Bar")))
    body = api_a.post(
        base(world) + "bank-imports/", {"file": file, "format": fmt.id}, format="multipart"
    ).json()
    assert (body["created"], body["always_skipped"], body["duplicate"]) == (1, 1, 0)


def test_a_remembered_skip_creates_no_expense_and_no_memory(world, api_a, fmt):
    before = Expense.objects.count()
    row = rows_of(stage(world, line("Satispay"), fmt=fmt))["Satispay"]
    skip_and_remember(api_a, world, row)
    assert Expense.objects.count() == before
    assert not MerchantMemory.objects.filter(group=world.home).exists()


def test_skip_rule_for_bar_leaves_barber_alone(world, me, fmt):
    shop_rules.save_skip_rule(world.home, me, "Bar")
    rows = rows_of(stage(world, line("Barber"), line("Bar Roma Centro"), fmt=fmt))
    assert {r.status for r in rows.values()} == {"pending"}


def test_skip_rule_matches_the_shop_with_another_card_number(world, me, fmt):
    shop_rules.save_skip_rule(world.home, me, "BAR *1234")
    assert rows_of(stage(world, line("Bar *9876"), fmt=fmt))["Bar *9876"].status == "skipped"


def test_a_refund_from_an_always_skipped_shop_is_still_reviewed(world, me, fmt):
    shop_rules.save_skip_rule(world.home, me, "Amazon")
    rows = rows_of(stage(world, line("Amazon", "15.00"), line("Amazon 2", "-15.00"), fmt=fmt))
    assert (rows["Amazon"].direction, rows["Amazon"].status) == ("in", "pending")
    assert rows["Amazon 2"].status == "skipped"


def test_a_refund_is_never_remembered_but_can_be_skipped(world, me, fmt):
    row = rows_of(stage(world, line("Amazon", "15.00"), fmt=fmt))["Amazon"]
    with pytest.raises(LedgerError) as exc:
        review.resolve_row(row, me, "skip", remember=True)
    assert exc.value.code == "money_in_row"
    assert not ShopRule.objects.exists()
    assert review.resolve_row(row, me, "skip").row.status == "skipped"


def test_remembering_shared_ends_the_skip_rule(world, me, fmt):
    skip = shop_rules.save_skip_rule(world.home, me, "Satispay 111")
    row = rows_of(stage(world, line("Satispay 222"), fmt=fmt))["Satispay 222"]
    review.undo_row(row, me)
    review.resolve_row(row, me, "shared", remember=True)
    assert not ShopRule.objects.filter(pk=skip.pk).exists()
    assert [(r.action, r.match_text) for r in ShopRule.objects.all()] == [("add", "Satispay 222")]


def test_saving_skip_ends_add_rules_of_the_same_key(world, me):
    old = add_rule(world, me, "Esselunga Milano")
    skip = shop_rules.save_skip_rule(world.home, me, "ESSELUNGA 1234")
    assert list(ShopRule.objects.all()) == [skip]
    assert ShopRule.all_objects.get(pk=old.pk).deleted_at is not None


def test_saving_skip_leaves_other_shops_rules_alone(world, me):
    other = add_rule(world, me, "Esselunga Bio")
    shop_rules.save_skip_rule(world.home, me, "ESSELUNGA 1234")
    assert ShopRule.objects.filter(pk=other.pk).exists()


def test_same_text_turns_into_a_skip_and_back(world, me):
    add_rule(world, me, "Coop")
    shop_rules.save_skip_rule(world.home, me, "Coop")
    assert [r.action for r in ShopRule.objects.all()] == ["skip"]
    add_rule(world, me, "Coop")
    assert [r.action for r in ShopRule.objects.all()] == ["add"]


def test_a_refused_add_rule_keeps_the_skip_rule(world, me):
    shop_rules.save_skip_rule(world.home, me, "Coop")
    parent = Category.objects.filter(children__isnull=False).first()
    with pytest.raises(LedgerError):
        add_rule(world, me, "Coop", category=parent)
    assert [r.action for r in ShopRule.objects.all()] == ["skip"]


def _both(world, me) -> ShopRule:
    """An add and a skip rule of one shop, past save_rule: two saves at the same moment."""
    shop_rules.save_skip_rule(world.home, me, "ESSELUNGA 1234")
    return ShopRule.objects.create(
        group=world.home,
        match_text="Esselunga Milano",
        category=world.groceries,
        preset="equal",
        created_by=me,
    )


def test_an_exact_add_rule_beats_a_same_key_skip_rule_at_staging_and_in_review(world, me, fmt):
    rule = _both(world, me)
    row = rows_of(stage(world, line("Esselunga Milano"), fmt=fmt))["Esselunga Milano"]
    assert row.status == "pending"
    hint = review.suggest(row)
    assert (hint.decision, hint.rule) == ("shared", rule)


def test_a_same_key_row_without_an_exact_add_rule_is_skipped(world, me, fmt):
    _both(world, me)
    row = rows_of(stage(world, line("Esselunga 77"), fmt=fmt))["Esselunga 77"]
    assert row.status == "skipped"
    review.undo_row(row, me)
    row.refresh_from_db()
    assert review.suggest(row).skip_reason == "always_skip"


def _blank_row(world, fmt) -> PendingBankRow:
    """A bank line without any shop or description text."""
    (row,) = rows_of(stage(world, line(""), fmt=fmt)).values()
    return row


def test_skip_rule_is_refused_for_a_row_without_a_shop_key(world, me, fmt):
    row = _blank_row(world, fmt)
    with pytest.raises(LedgerError) as exc:
        review.resolve_row(row, me, "skip", remember=True)
    assert exc.value.code == "no_shop_text"
    row.refresh_from_db()
    assert row.status == "pending" and not ShopRule.all_objects.exists()


def test_skip_rule_is_saved_for_a_row_with_one(world, me, fmt):
    row = rows_of(stage(world, line("Satispay"), fmt=fmt))["Satispay"]
    assert review.resolve_row(row, me, "skip", remember=True).rule.match_text == "Satispay"


def test_an_empty_key_never_matches(world, me, fmt):
    ShopRule.objects.create(
        group=world.home, match_text=" ", action="skip", category=None, preset="", created_by=me
    )
    assert merchants.merchant_key(" ") == ""
    row = _blank_row(world, fmt)
    assert row.status == "pending" and review.suggest(row).decision == "shared"


def test_a_waiting_row_is_only_suggested_as_skip(world, me, fmt):
    rows = rows_of(stage(world, line("Satispay 1"), line("Satispay 2", day=2), fmt=fmt))
    review.resolve_row(rows["Satispay 1"], me, "skip", remember=True)
    rows["Satispay 2"].refresh_from_db()
    assert rows["Satispay 2"].status == "pending"
    assert review.suggest(rows["Satispay 2"]).decision == "skip"


def test_skip_rule_cannot_be_edited(world, api_a, me):
    rule = shop_rules.save_skip_rule(world.home, me, "Coop")
    url = base(world) + f"shop-rules/{rule.id}/"
    res = api_a.patch(url, {"match_text": "Conad"}, format="json")
    assert (res.status_code, res.json()["code"]) == (400, "skip_rule_not_editable")
    rule.refresh_from_db()
    assert rule.match_text == "Coop"


def test_add_rule_can(world, api_a, me):
    url = base(world) + f"shop-rules/{add_rule(world, me, 'Coop').id}/"
    assert api_a.patch(url, {"match_text": "Conad"}, format="json").status_code == 200


def test_another_group_is_not_skipped(world, me, fmt):
    shop_rules.save_skip_rule(world.home, me, "Satispay")
    rows = rows_of(stage(world, line("Satispay"), fmt=fmt, group=world.rome))
    assert rows["Satispay"].status == "pending"


def test_the_category_tree_loads_with_a_skip_rule(world, api_a, me):
    shop_rules.save_skip_rule(world.home, me, "Satispay")
    assert api_a.get(f"/api/categories/?group={world.home.id}").status_code == 200


# ---- payments paid from several balances (061) ----


@pytest.fixture
def split_fmt(world):
    return make_format(world.a, "wise_split")


@pytest.fixture
def parts(split_fmt):
    parsed = formats.parse_for_import(split_fmt, read(FIXTURE), "EUR")
    rows = [r for r in parsed.rows if r.payment_key.endswith(VND_REF)]
    assert len(rows) == 2
    return rows


def test_merged_payment_is_skipped_only_when_every_part_matches(world, me, parts):
    shop_rules.save_skip_rule(world.home, me, parts[0].merchant)
    assert staging.always_skipped(world.home, parts, True) == {r.external_id for r in parts}
    other = [parts[0], dataclasses.replace(parts[1], merchant="Another shop")]
    assert staging.always_skipped(world.home, other, True) == set()
    # Shown part by part, each part answers for itself.
    assert staging.always_skipped(world.home, other, False) == {parts[0].external_id}


def test_a_skipped_payment_is_listed_once_and_undone_whole(world, api_a, me, split_fmt, parts):
    shop_rules.save_skip_rule(world.home, me, parts[0].merchant)
    stage_split(world, me, split_fmt)
    held = PendingBankRow.objects.filter(payment_key__endswith=VND_REF)
    assert [p.status for p in held] == ["skipped", "skipped"]
    listed = api_a.get(base(world) + "bank-rows/?state=skipped").json()["rows"]
    lead = held.get(payment_part=1)
    ids = {r["id"] for r in listed}
    assert lead.id in ids and held.get(payment_part=2).id not in ids
    assert api_a.post(base(world) + f"bank-rows/{lead.id}/undo").status_code == 200
    assert [p.status for p in held.all()] == ["pending", "pending"]


def test_undo_of_a_skip_by_hand_brings_back_every_part(world, me, split_fmt):
    stage_split(world, me, split_fmt)
    held = PendingBankRow.objects.filter(payment_key__endswith=VND_REF).order_by("payment_part")
    review.resolve_row(held[0], me, "skip")
    assert [p.status for p in held.all()] == ["skipped", "skipped"]
    review.undo_row(held.all()[0], me)
    assert [p.status for p in held.all()] == ["pending", "pending"]


# ---- a longer rule on the description keeps deciding after Remember (021) ----


def _row_with_text(world, api_a, merchant: str, description: str) -> tuple[PendingBankRow, dict]:
    row = bank_row(world, text=merchant)
    PendingBankRow.objects.filter(pk=row.pk).update(description=description)
    row.refresh_from_db()
    rows = api_a.get(base(world) + "bank-rows/").json()["rows"]
    return row, next(r for r in rows if r["id"] == row.id)


def test_saved_rule_outranks_when_a_longer_rule_matches_the_description(world, api_a, me):
    longer = add_rule(world, me, "issued by esselunga")
    row, shown = _row_with_text(world, api_a, "Esselunga", "Card transaction issued by Esselunga")
    assert shown["saved_rule"]["match_text"] == "issued by esselunga"
    assert (shown["saved_rule"]["outranks"], shown["saved_rule"]["exact"]) == (True, False)
    # What the page then says is true: Remember saves a rule, and the next row still ignores it.
    saved = review.resolve_row(row, me, "personal", remember=True).rule
    assert (saved.match_text, saved.preset) == ("Esselunga", "personal")
    later, again = _row_with_text(world, api_a, "Esselunga", "Card issued by Esselunga 7")
    assert review.suggest(later).rule == longer
    assert again["saved_rule"]["outranks"] is True


def test_saved_rule_does_not_outrank_when_only_the_exact_rule_matches(world, api_a, me):
    add_rule(world, me, "Esselunga")
    row, shown = _row_with_text(world, api_a, "Esselunga", "Card transaction issued by Esselunga")
    assert (shown["saved_rule"]["outranks"], shown["saved_rule"]["exact"]) == (False, True)
    saved = review.resolve_row(row, me, "personal", remember=True).rule
    later, _ = _row_with_text(world, api_a, "Esselunga", "Card issued by Esselunga 7")
    assert review.suggest(later).rule == saved
