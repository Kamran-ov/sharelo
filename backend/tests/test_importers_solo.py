"""Solo groups (036) in the importers: bank review offers Add/Skip only; a one-person Splitwise
CSV imports every row as that person's personal expense."""

import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from importers.banks import review, shop_rules, staging
from importers.splitwise.csv import parse_csv
from importers.splitwise.csv_import import import_file, prepare
from importers.splitwise.csv_mapper import _row_key, external_id_for
from ledger.errors import LedgerError
from ledger.models import Category, ExchangeRate, Expense, Group, Member
from ledger.services.balances import net_balances
from ledger.services.groups import create_group

pytestmark = pytest.mark.django_db

BANKS = Path(__file__).parent / "fixtures" / "banks"
SPLITWISE = Path(__file__).parent / "fixtures" / "splitwise_csv"


# ---- bank review ----


@pytest.fixture
def solo_bank(world):
    group = create_group(world.a, "Me", "EUR")
    ann = world.member(world.a, group)
    data = (BANKS / "revolut_review.csv").read_bytes()
    batch = staging.stage_bank_file(
        group, ann, SimpleUploadedFile("revolut_review.csv", data)
    ).batch
    return group, ann, {r.description: r for r in batch.bank_rows.all()}


def test_solo_bank_row_add_is_personal_expense(world, solo_bank):
    group, ann, rows = solo_bank
    row = rows["Esselunga"]
    done = review.resolve_row(row, ann, review.PERSONAL)
    expense = done.expense
    assert expense is not None and expense.split_type == "personal"
    assert {p.member_id: p.paid_cents for p in expense.payers.all()} == {ann.id: 4520}
    assert {s.member_id: s.owed_cents for s in expense.splits.all()} == {ann.id: 4520}


def test_solo_bank_row_shared_is_refused(world, solo_bank):
    group, ann, rows = solo_bank
    with pytest.raises(LedgerError) as err:
        review.resolve_row(rows["Esselunga"], ann, review.SHARED)
    assert err.value.code == "solo_group_no_split"
    assert not Expense.all_objects.filter(group=group).exists()


def test_solo_bank_row_shared_via_api_is_400(world, api_a, solo_bank):
    group, ann, rows = solo_bank
    res = api_a.post(
        f"/api/groups/{group.id}/bank-rows/{rows['Esselunga'].id}/resolve",
        {"decision": "shared"},
        format="json",
    )
    assert res.status_code == 400 and res.json()["code"] == "solo_group_no_split"
    ok = api_a.post(
        f"/api/groups/{group.id}/bank-rows/{rows['Esselunga'].id}/resolve",
        {"decision": "personal"},
        format="json",
    )
    assert ok.status_code == 200, ok.content


def test_solo_suggestions_are_personal(world, api_a, solo_bank):
    group, ann, rows = solo_bank
    groceries = Category.objects.get(name="Groceries")
    shop_rules.save_rule(
        group, ann, match_text="Esselunga", category=groceries, preset="equal", params=None
    )
    hint = review.suggest(rows["Esselunga"])
    assert hint.decision == review.PERSONAL and hint.category == groceries
    listed = api_a.get(f"/api/groups/{group.id}/bank-rows/").json()
    assert listed["category_splits"] == {}
    assert {r["suggestion"]["decision"] for r in listed["rows"]} == {"personal"}


def test_shared_group_suggestions_still_offer_shared(world, api_a):
    ann = world.member(world.a, world.home)
    data = (BANKS / "revolut_review.csv").read_bytes()
    batch = staging.stage_bank_file(
        world.home, ann, SimpleUploadedFile("revolut_review.csv", data)
    ).batch
    rows = {r.description: r for r in batch.bank_rows.all()}
    groceries = Category.objects.get(name="Groceries")
    shop_rules.save_rule(
        world.home, ann, match_text="Esselunga", category=groceries, preset="equal", params=None
    )
    assert review.suggest(rows["Esselunga"]).decision == review.SHARED
    assert api_a.get(f"/api/groups/{world.home.id}/bank-rows/").json()["category_splits"] != {}


# ---- Splitwise CSV, one person column ----


def solo_group() -> tuple[Group, Member]:
    group = Group.objects.create(name="Me", currency="EUR")
    return group, Member.objects.create(group=group, display_name="Alex")


@pytest.fixture
def usd_rate(db):
    ExchangeRate.objects.create(
        date=datetime.date(2026, 1, 8), currency="USD", rate_to_eur=Decimal("1.25")
    )


def test_one_person_csv_imports_personal_expenses(usd_rate):
    group, alex = solo_group()
    data = (SPLITWISE / "solo.csv").read_bytes()
    preview = prepare(group, data, people={"Alex": alex.pk})
    assert preview.refusal_code is None, preview.refusal
    # The group currency is compared exactly; a foreign currency is reported, not compared (035).
    assert {(b.currency, b.status) for b in preview.balances} == {
        ("EUR", "ok"),
        ("USD", "not_compared"),
    }
    outcome = import_file(group, alex, data, "solo.csv", people={"Alex": alex.pk})
    assert outcome.created_expenses == 3
    rows = list(Expense.objects.filter(group=group).order_by("date", "id"))
    assert [r.amount_cents for r in rows] == [1234, 1234, 1600]
    for r in rows:
        assert r.split_type == "personal"
        assert {p.member_id: p.paid_cents for p in r.payers.all()} == {alex.pk: r.amount_cents}
        assert {s.member_id: s.owed_cents for s in r.splits.all()} == {alex.pk: r.amount_cents}
    museum = rows[2]
    assert (museum.original_amount_cents, museum.original_currency) == (2000, "USD")
    assert museum.rate_used == Decimal("0.80000000")
    assert not any(net_balances(group).values())


def test_one_person_csv_person_must_be_matched(usd_rate):
    group, alex = solo_group()
    data = (SPLITWISE / "solo.csv").read_bytes()
    preview = prepare(group, data, people={"Alex": "ignore"})
    assert preview.refusal_code == "unmapped_person"


def test_one_person_csv_row_ids_follow_frozen_recipe(usd_rate):
    group, alex = solo_group()
    data = (SPLITWISE / "solo.csv").read_bytes()
    import_file(group, alex, data, "solo.csv", people={"Alex": alex.pk})
    file = parse_csv(data, None)
    first = file.rows[0]
    key = _row_key(first, {}, group.pk)
    assert key.endswith("\x1f")  # item 6, the people part, is empty
    held = set(Expense.objects.filter(group=group).values_list("external_id", flat=True))
    assert external_id_for(key, 0, "EUR") in held
    assert external_id_for(key, 1, "EUR") in held  # the identical second row
    again = import_file(group, alex, data, "solo.csv", people={"Alex": alex.pk})
    assert (again.created_expenses, again.created_payments) == (0, 0)


def test_multi_person_all_zero_row_needs_a_decision(db):
    # Re-aimed by 045 (was test_multi_person_all_zero_row_still_skipped): the row is no longer
    # dropped silently; it blocks the import until someone is chosen or it is skipped.
    group = Group.objects.create(name="Casa", currency="EUR")
    alex = Member.objects.create(group=group, display_name="Alex")
    sam = Member.objects.create(group=group, display_name="Sam")
    data = (
        b"Date,Description,Category,Cost,Currency,Alex,Sam\n\n"
        b"2026-01-03,Groceries,Groceries,50.00,EUR,25.00,-25.00\n"
        b"2026-01-04,Mine,General,9.00,EUR,0.00,0.00\n\n"
        b"2026-01-31,Total balance, , ,EUR,25.00,-25.00\n"
    )
    people = {"Alex": alex.pk, "Sam": sam.pk}
    preview = prepare(group, data, people=people)
    assert preview.refusal_code == "personal_rows_unresolved"
    assert preview.personal["unresolved"] == 1
    skip = {"4": "skip"}  # file line of "Mine"
    assert prepare(group, data, people=people, personal=skip).skipped["personal_skipped"] == 1
    assert (
        import_file(group, alex, data, "x.csv", people=people, personal=skip).created_expenses == 1
    )
