"""Solo groups (036): a one-member group is a personal tracker — no payer, no split, no balances."""

import datetime
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from ledger.models import ExchangeRate, Expense, RecurringRule, Settlement
from ledger.services import expenses, groups, home, recurring

pytestmark = pytest.mark.django_db

DAY = datetime.date(2026, 10, 1)


@pytest.fixture
def solo(world):
    """Ann's personal tracker: a sub-group with only Ann, auto-linked to her Home."""
    return groups.create_group(world.a, "Me", "EUR")


def g_url(group, suffix=""):
    return f"/api/groups/{group.id}/{suffix}"


def four_fields(world, **over):
    body = {
        "description": "Book",
        "amount_cents": 1999,
        "date": "2026-10-01",
        "category": world.groceries.id,
    }
    body.update(over)
    return body


def rows_of(expense: Expense) -> tuple[dict[int, int], dict[int, int]]:
    payers = {p.member_id: p.paid_cents for p in expense.payers.all()}
    splits = {s.member_id: s.owed_cents for s in expense.splits.all()}
    return payers, splits


# ---- KEY pair ----


def test_solo_expense_needs_only_four_fields_and_is_personal(world, api_a, solo):
    ann = world.member(world.a, solo)
    res = api_a.post(g_url(solo, "expenses/"), four_fields(world), format="json")
    assert res.status_code == 201, res.content
    body = res.json()
    assert body["split_type"] == "personal"
    assert body["payers"] == [{"member": ann.id, "paid_cents": 1999}]
    assert [(s["member"], s["owed_cents"]) for s in body["splits"]] == [(ann.id, 1999)]


@pytest.mark.parametrize(
    "extra",
    [
        {"payer_member": "ANN", "preset": "half"},
        {"payer_member": "ANN"},
        {"preset": "personal"},
        {"params": {}},
        {"payers": {"ANN": 1999}, "splits": {"ANN": 1999}, "split_type": "personal"},
    ],
)
def test_solo_expense_with_split_body_is_refused(world, api_a, solo, extra):
    ann = world.member(world.a, solo)
    extra = {
        k: (ann.id if v == "ANN" else {str(ann.id): 1999} if isinstance(v, dict) and v else v)
        for k, v in extra.items()
    }
    res = api_a.post(g_url(solo, "expenses/"), four_fields(world, **extra), format="json")
    assert res.status_code == 400 and res.json()["code"] == "solo_group_no_split", res.content
    assert not Expense.all_objects.filter(group=solo).exists()


# ---- the flag ----


def test_is_solo_true_with_one_member_false_with_two(world, api_a, solo):
    rows = {g["id"]: g for g in api_a.get("/api/groups/").json()}
    assert rows[solo.id]["is_solo"] is True
    assert rows[world.home.id]["is_solo"] is False and rows[world.rome.id]["is_solo"] is False
    assert api_a.get(g_url(solo)).json()["is_solo"] is True
    # A placeholder (017) is a member too.
    groups.add_placeholder_member(solo, "Zoe", world.member(world.a, solo))
    rows = {g["id"]: g for g in api_a.get("/api/groups/").json()}
    assert rows[solo.id]["is_solo"] is False
    assert api_a.get(g_url(solo)).json()["is_solo"] is False


def test_group_list_is_solo_costs_no_extra_query(world, api_a, solo):
    def count() -> int:
        with CaptureQueriesContext(connection) as ctx:
            assert api_a.get("/api/groups/").status_code == 200
        return len(ctx)

    few = count()
    for i in range(5):
        groups.create_group(world.a, f"S{i}", "EUR")
    assert count() == few


# ---- edits ----


def test_solo_expense_amount_edit_keeps_personal_split(world, api_a, solo):
    ann = world.member(world.a, solo)
    eid = api_a.post(g_url(solo, "expenses/"), four_fields(world), format="json").json()["id"]
    res = api_a.patch(g_url(solo, f"expenses/{eid}/"), {"amount_cents": 2500}, format="json")
    assert res.status_code == 200, res.content
    assert rows_of(Expense.objects.get(pk=eid)) == ({ann.id: 2500}, {ann.id: 2500})
    assert res.json()["split_type"] == "personal"


def test_solo_patch_with_split_key_is_refused(world, api_a, solo):
    ann = world.member(world.a, solo)
    eid = api_a.post(g_url(solo, "expenses/"), four_fields(world), format="json").json()["id"]
    res = api_a.patch(
        g_url(solo, f"expenses/{eid}/"),
        {"amount_cents": 2500, "payer_member": ann.id, "preset": "personal"},
        format="json",
    )
    assert res.status_code == 400 and res.json()["code"] == "solo_group_no_split"
    assert Expense.objects.get(pk=eid).amount_cents == 1999


def _legacy(world, group, split_type, amount, **extra) -> Expense:
    """An expense written before 036 (or by an importer) while the group had one member."""
    ann = world.member(world.a, group)
    return expenses.create_expense(
        group,
        description="Old",
        amount_cents=amount,
        currency=group.currency,
        date=DAY,
        category=world.groceries,
        payers={ann.id: amount},
        splits={ann.id: amount},
        split_type=split_type,
        **extra,
    )


def test_solo_amount_edit_on_legacy_equal_expense_keeps_splits_summing_to_total(world, api_a, solo):
    ann = world.member(world.a, solo)
    old = _legacy(world, solo, "equal", 1000)
    res = api_a.patch(g_url(solo, f"expenses/{old.id}/"), {"amount_cents": 1234}, format="json")
    assert res.status_code == 200, res.content
    fresh = Expense.objects.get(pk=old.id)
    assert fresh.amount_cents == 1234
    assert rows_of(fresh) == ({ann.id: 1234}, {ann.id: 1234})
    assert fresh.split_type == "personal"


def test_solo_amount_edit_on_foreign_legacy_exact_expense_reconverts_on_one_member(
    world, api_a, solo
):
    ann = world.member(world.a, solo)
    ExchangeRate.objects.create(date=DAY, currency="USD", rate_to_eur=Decimal("1.2"))
    ExchangeRate.objects.create(
        date=datetime.date(2026, 10, 10), currency="USD", rate_to_eur=Decimal("1.5")
    )
    old = _legacy(
        world,
        solo,
        "exact",
        1000,
        original_amount_cents=1200,
        original_currency="USD",
        rate_used=Decimal("0.83333333"),
    )
    res = api_a.patch(g_url(solo, f"expenses/{old.id}/"), {"date": "2026-10-10"}, format="json")
    assert res.status_code == 200, res.content
    fresh = Expense.objects.get(pk=old.id)
    assert fresh.amount_cents == 800 and fresh.original_amount_cents == 1200
    assert rows_of(fresh) == ({ann.id: 800}, {ann.id: 800})
    assert fresh.split_type == "personal"


def test_solo_description_edit_leaves_stored_split_type(world, api_a, solo):
    old = _legacy(world, solo, "equal", 1000)
    res = api_a.patch(g_url(solo, f"expenses/{old.id}/"), {"description": "Renamed"}, format="json")
    assert res.status_code == 200, res.content
    assert Expense.objects.get(pk=old.id).split_type == "equal"


def test_shared_group_amount_edit_on_equal_expense_still_needs_split(world, api_a):
    ann, bea = world.member(world.a, world.rome), world.member(world.b, world.rome)
    gus = world.gus
    old = expenses.create_expense(
        world.rome,
        description="Old",
        amount_cents=900,
        currency="EUR",
        date=DAY,
        category=world.groceries,
        payers={ann.id: 900},
        splits={ann.id: 400, bea.id: 300, gus.id: 200},
        split_type="exact",
    )
    res = api_a.patch(
        g_url(world.rome, f"expenses/{old.id}/"), {"amount_cents": 1000}, format="json"
    )
    assert res.status_code == 400
    assert Expense.objects.get(pk=old.id).amount_cents == 900


# ---- balances, settlements, summary, move-to-home ----


def test_solo_balances_get_is_empty_and_valid(world, api_a, solo):
    api_a.post(g_url(solo, "expenses/"), four_fields(world), format="json")
    res = api_a.get(g_url(solo, "balances/"))
    assert res.status_code == 200
    assert res.json() == {"currency": "EUR", "nets": {}, "transfers": [], "members": []}
    settlements = api_a.get(g_url(solo, "settlements/"))
    assert settlements.status_code == 200 and settlements.json() == []


def test_solo_settlement_post_is_refused(world, api_a, solo):
    ann = world.member(world.a, solo)
    body = {"from_member": ann.id, "to_member": ann.id, "amount_cents": 100, "date": "2026-10-01"}
    res = api_a.post(g_url(solo, "settlements/"), body, format="json")
    assert res.status_code == 400 and res.json()["code"] == "solo_group"
    assert not Settlement.all_objects.filter(group=solo).exists()


def test_shared_group_settlement_post_still_works(world, api_a):
    ann, bea = world.member(world.a, world.home), world.member(world.b, world.home)
    body = {"from_member": bea.id, "to_member": ann.id, "amount_cents": 100, "date": "2026-10-01"}
    res = api_a.post(g_url(world.home, "settlements/"), body, format="json")
    assert res.status_code == 201, res.content


@pytest.mark.parametrize(
    "method,suffix",
    [
        ("get", "summary/"),
        ("post", "move-to-home"),
        ("delete", "settlements/1/"),
    ],
)
def test_solo_summary_and_move_to_home_and_settlement_delete_are_refused(
    world, api_a, solo, method, suffix
):
    body = {"to_profile": world.b.pk, "amount_cents": 100, "date": "2026-10-01"}
    call = getattr(api_a, method)
    res = (
        call(g_url(solo, suffix), body, format="json")
        if method == "post"
        else call(g_url(solo, suffix))
    )
    assert res.status_code == 400 and res.json()["code"] == "solo_group", res.content


def test_shared_group_summary_still_works(world, api_a):
    assert api_a.get(g_url(world.home, "summary/")).status_code == 200


# ---- becoming shared ----


def test_second_member_keeps_old_expenses_personal_and_allows_half_split(world, api_a, solo):
    ann = world.member(world.a, solo)
    first = api_a.post(g_url(solo, "expenses/"), four_fields(world), format="json").json()
    zoe = groups.add_placeholder_member(solo, "Zoe", ann)
    assert api_a.get(g_url(solo)).json()["is_solo"] is False
    old = Expense.objects.get(pk=first["id"])
    assert old.split_type == "personal" and rows_of(old) == ({ann.id: 1999}, {ann.id: 1999})
    res = api_a.post(
        g_url(solo, "expenses/"),
        four_fields(world, amount_cents=1000, payer_member=ann.id, preset="half"),
        format="json",
    )
    assert res.status_code == 201, res.content
    assert rows_of(Expense.objects.get(pk=res.json()["id"]))[1] == {ann.id: 500, zoe.id: 500}
    balances = api_a.get(g_url(solo, "balances/")).json()
    assert balances["nets"] == {str(ann.id): 500, str(zoe.id): -500}


def test_shared_group_still_requires_payer_member(world, api_a):
    res = api_a.post(g_url(world.home, "expenses/"), four_fields(world), format="json")
    assert res.status_code == 400 and "payer_member" in str(res.content)


# ---- recurring ----


def rule_body(world, **over):
    body = {
        "description": "Gym",
        "amount_cents": 3000,
        "category": world.groceries.id,
        "frequency": "monthly",
        "day_of_month": 5,
        "start_date": "2026-10-01",
    }
    body.update(over)
    return body


def test_solo_rule_without_payer_or_split_is_personal(world, api_a, solo):
    ann = world.member(world.a, solo)
    res = api_a.post(g_url(solo, "recurring/"), rule_body(world), format="json")
    assert res.status_code == 201, res.content
    rule = RecurringRule.objects.get(pk=res.json()["id"])
    assert rule.payer_id == ann.id and rule.split_type == "personal" and rule.split_params == {}


@pytest.mark.parametrize("extra", [{"split_type": "personal"}, {"payer": 0}, {"split_params": {}}])
def test_solo_rule_with_split_is_refused(world, api_a, solo, extra):
    res = api_a.post(g_url(solo, "recurring/"), rule_body(world, **extra), format="json")
    assert res.status_code == 400 and res.json()["code"] == "solo_group_no_split"
    assert not RecurringRule.all_objects.filter(group=solo).exists()


def test_shared_rule_without_payer_is_refused(world, api_a):
    res = api_a.post(g_url(world.home, "recurring/"), rule_body(world), format="json")
    assert res.status_code == 400
    assert "payer" in res.json()["detail"] and "split_type" in res.json()["detail"]
    ok = api_a.post(
        g_url(world.home, "recurring/"),
        rule_body(world, payer=world.member(world.a, world.home).id, split_type="equal"),
        format="json",
    )
    assert ok.status_code == 201, ok.content


def test_solo_rule_generates_personal_expense(world, api_a, solo):
    ann = world.member(world.a, solo)
    api_a.post(g_url(solo, "recurring/"), rule_body(world), format="json")
    recurring.generate_due(datetime.date(2026, 10, 5))
    made = Expense.objects.get(group=solo)
    assert made.split_type == "personal" and rows_of(made) == ({ann.id: 3000}, {ann.id: 3000})


# ---- Home ----


def test_linked_solo_group_counts_in_home_and_unlinking_removes_exactly_it(world, api_a, solo):
    month = (datetime.date(2026, 10, 1), datetime.date(2026, 10, 31))
    api_a.post(
        g_url(world.home, "expenses/"),
        world.expense_body(world.home, world.a, amount_cents=4000),
        format="json",
    )
    api_a.post(g_url(solo, "expenses/"), four_fields(world, amount_cents=1999), format="json")
    api_a.post(g_url(solo, "expenses/"), four_fields(world, amount_cents=501), format="json")
    linked = home.home_total(world.home, *month, viewer=world.a)
    groups.set_link_active(world.a, solo, False)
    unlinked = home.home_total(world.home, *month, viewer=world.a)
    assert linked - unlinked == 1999 + 501
    assert unlinked == 4000
