"""Ticket 053: desktop bank review Import — `POST bank-rows/resolve-chosen`."""

import datetime
import itertools

import pytest

from importers.banks import review
from importers.models import PendingBankRow, ShopRule
from ledger.models import Category, Expense, ImportBatch
from ledger.services import groups
from ledger.services.balances import net_balances
from ledger.services.expenses import create_expense_from_preset

pytestmark = pytest.mark.django_db

_ids = itertools.count(1)


def nov(day: int) -> datetime.date:
    return datetime.date(2026, 11, day)


def url(group) -> str:
    return f"/api/groups/{group.id}/bank-rows/resolve-chosen"


def bank_row(world, cents=None, day=None, text=None, group=None, profile=None, batch=None):
    group = group or world.home
    member = world.member(profile or world.a, group)
    n = next(_ids)
    # Distinct amounts by default: equal date+amount in an earlier batch is a 041 re-import flag.
    cents = cents if cents is not None else 1000 + n
    return PendingBankRow.objects.create(
        group=group,
        uploaded_by=member,
        source="revolut",
        import_batch=batch or ImportBatch.objects.create(group=group, source="revolut"),
        date=day or nov(3),
        amount_cents=cents,
        currency="EUR",
        description=text or f"SHOP {n}",
        merchant=text or f"SHOP {n}",
        external_id=f"rv:chosen-{n}",
        raw={},
    )


def typed(world, cents, day):
    """An expense Ann typed by hand: makes her bank row of the same amount 'possibly added'."""
    return create_expense_from_preset(
        world.home,
        preset="equal",
        payer_id=world.member(world.a, world.home).id,
        description="Typed by hand",
        currency="EUR",
        date=day,
        category=world.groceries,
        amount_cents=cents,
    )


def post(client, group, items):
    return client.post(url(group), {"items": items}, format="json")


def test_resolve_chosen_creates_each_expense_with_the_chosen_category(world, api_a):
    supermarket = Category.objects.get(name="Groceries")
    batch = ImportBatch.objects.create(group=world.home, source="revolut")
    rows = [bank_row(world, cents=100 + i, batch=batch) for i in range(50)]
    items = [{"row": r.id, "decision": "shared", "category": supermarket.id} for r in rows]
    response = post(api_a, world.home, items)
    assert response.status_code == 200, response.json()
    body = response.json()
    assert len(body["created"]) == 50 and body["refused"] == [] and body["skipped"] == []
    assert body["totals"] == [{"currency": "EUR", "cents": sum(100 + i for i in range(50))}]
    created = Expense.objects.filter(pk__in=[c["expense"] for c in body["created"]])
    assert {e.category_id for e in created} == {supermarket.id}
    ann = world.member(world.a, world.home)
    assert all([p.member_id for p in e.payers.all()] == [ann.id] for e in created)


def test_resolve_chosen_personal_and_shared_splits(world, api_a):
    shared, personal = bank_row(world, cents=1000), bank_row(world, cents=500)
    items = [
        {"row": shared.id, "decision": "shared", "category": world.groceries.id},
        {"row": personal.id, "decision": "personal", "category": world.groceries.id},
    ]
    body = post(api_a, world.home, items).json()
    by_row = {c["row"]: Expense.objects.get(pk=c["expense"]) for c in body["created"]}
    assert by_row[personal.id].split_type == "personal"
    assert by_row[shared.id].split_type != "personal"
    assert sum(s.owed_cents for s in by_row[shared.id].splits.all()) == 1000
    assert len(by_row[shared.id].splits.all()) == 2


def test_resolve_chosen_skip_marks_the_row_skipped_and_creates_nothing(world, api_a):
    row = bank_row(world)
    count = Expense.objects.count()
    body = post(api_a, world.home, [{"row": row.id, "decision": "skip"}]).json()
    assert body["skipped"] == [row.id] and body["created"] == []
    row.refresh_from_db()
    assert row.status == "skipped" and Expense.objects.count() == count


def test_resolve_chosen_accepts_a_flagged_row(world, api_a):
    typed(world, 4210, nov(12))
    row = bank_row(world, cents=4210, day=nov(13))
    assert review.suggest(row).possibly_recorded is not None
    item = {"row": row.id, "decision": "personal", "add_anyway": True}
    body = post(api_a, world.home, [item]).json()
    assert [c["row"] for c in body["created"]] == [row.id] and body["refused"] == []


def test_resolve_chosen_refuses_a_row_flagged_after_the_read(world, api_a):
    """KEY: the page read the row clean; a matching manual expense appears before Import. The
    item carries no add_anyway, so the re-check under the row lock refuses it."""
    row = bank_row(world, cents=4210, day=nov(13))
    other = bank_row(world, cents=999, day=nov(20))
    assert review.suggest(row).possibly_recorded is None  # what the page saw
    typed(world, 4210, nov(12))  # typed on the phone while the desktop page was open
    count, before = Expense.objects.count(), net_balances(world.home)
    items = [
        {"row": row.id, "decision": "shared", "category": world.groceries.id},
        {"row": other.id, "decision": "personal"},
    ]
    body = post(api_a, world.home, items).json()
    assert [(r["row"], r["code"]) for r in body["refused"]] == [(row.id, "possibly_recorded")]
    assert [c["row"] for c in body["created"]] == [other.id]
    row.refresh_from_db()
    assert row.status == "pending" and row.expense_id is None
    assert Expense.objects.count() == count + 1
    after = net_balances(world.home)
    assert after == before  # the one created row is personal: no balance effect


def test_resolve_chosen_refuses_a_reimported_row_without_add_anyway(world, api_a):
    first = bank_row(world, cents=120, text="Bar Roma")
    review.resolve_row(first, world.member(world.a, world.home), "personal")
    again = bank_row(world, cents=120, text="BAR ROMA SRL")
    assert review.suggest(again).possibly_reimported is not None
    body = post(api_a, world.home, [{"row": again.id, "decision": "personal"}]).json()
    assert [(r["row"], r["code"]) for r in body["refused"]] == [(again.id, "possibly_reimported")]
    # Passing companion: the same row with add_anyway is added.
    item = {"row": again.id, "decision": "personal", "add_anyway": True}
    assert [c["row"] for c in post(api_a, world.home, [item]).json()["created"]] == [again.id]


def test_single_resolve_still_adds_a_flagged_row(world, api_a):
    """The phone's "Add anyway" is the single resolve; check_flags stays off there."""
    typed(world, 4210, nov(12))
    row = bank_row(world, cents=4210, day=nov(13))
    response = api_a.post(
        f"/api/groups/{world.home.id}/bank-rows/{row.id}/resolve",
        {"decision": "personal"},
        format="json",
    )
    assert response.status_code == 200 and response.json()["expense"] is not None


def test_resolve_chosen_refuses_an_already_resolved_row_and_keeps_the_others(world, api_a):
    done, fresh = bank_row(world), bank_row(world)
    review.resolve_row(done, world.member(world.a, world.home), "personal")
    items = [{"row": done.id, "decision": "personal"}, {"row": fresh.id, "decision": "personal"}]
    body = post(api_a, world.home, items).json()
    assert [(r["row"], r["code"]) for r in body["refused"]] == [(done.id, "not_pending")]
    assert [c["row"] for c in body["created"]] == [fresh.id]


def test_resolve_chosen_remember_creates_the_shop_rule(world, api_a):
    row = bank_row(world, text="Farmacia Centrale")
    item = {
        "row": row.id,
        "decision": "shared",
        "category": world.groceries.id,
        "remember": True,
    }
    body = post(api_a, world.home, [item]).json()
    assert len(body["created"]) == 1
    assert ShopRule.objects.filter(group=world.home, deleted_at__isnull=True).count() == 1


def test_resolve_chosen_duplicate_row_is_400_and_writes_nothing(world, api_a):
    row = bank_row(world)
    count = Expense.objects.count()
    items = [{"row": row.id, "decision": "personal"}, {"row": row.id, "decision": "skip"}]
    assert post(api_a, world.home, items).status_code == 400
    row.refresh_from_db()
    assert row.status == "pending" and Expense.objects.count() == count


def test_resolve_chosen_other_uploaders_row_is_refused_not_found(world, api_a):
    beas = bank_row(world, profile=world.b)
    mine = bank_row(world)
    items = [{"row": beas.id, "decision": "personal"}, {"row": mine.id, "decision": "personal"}]
    body = post(api_a, world.home, items).json()
    assert [(r["row"], r["code"]) for r in body["refused"]] == [(beas.id, "not_found")]
    assert [c["row"] for c in body["created"]] == [mine.id]
    beas.refresh_from_db()
    assert beas.status == "pending"


def _solo(world):
    return groups.create_group(world.c, "Just me", "EUR")


def test_resolve_chosen_shared_in_a_solo_group_is_refused(world, api_c):
    solo = _solo(world)
    shared = bank_row(world, group=solo, profile=world.c)
    personal = bank_row(world, group=solo, profile=world.c)
    items = [
        {"row": shared.id, "decision": "shared", "category": world.groceries.id},
        {"row": personal.id, "decision": "personal"},
    ]
    response = post(api_c, solo, items)
    assert response.status_code == 200
    body = response.json()
    assert [(r["row"], r["code"]) for r in body["refused"]] == [(shared.id, "solo_group_no_split")]
    assert [c["row"] for c in body["created"]] == [personal.id]


def test_resolve_chosen_personal_in_a_solo_group_is_created(world, api_c):
    solo = _solo(world)
    row = bank_row(world, group=solo, profile=world.c)
    body = post(api_c, solo, [{"row": row.id, "decision": "personal"}]).json()
    assert [c["row"] for c in body["created"]] == [row.id]
    assert Expense.objects.get(pk=body["created"][0]["expense"]).split_type == "personal"


def test_resolve_chosen_needs_membership(world, api_c):
    row = bank_row(world)
    assert post(api_c, world.home, [{"row": row.id, "decision": "personal"}]).status_code == 404
    row.refresh_from_db()
    assert row.status == "pending"


def test_resolve_chosen_rejects_more_than_500_items(world, api_a):
    items = [{"row": i + 1, "decision": "skip"} for i in range(501)]
    assert post(api_a, world.home, items).status_code == 400
