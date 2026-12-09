"""Ticket 053: `POST groups/{id}/expenses/bulk/` — desktop bulk bar, one transaction."""

import datetime

import pytest

from ledger.models import Category, Expense
from ledger.services.balances import net_balances
from ledger.services.expenses import create_expense_from_preset

pytestmark = pytest.mark.django_db


def add(world, cents, group=None):
    group = group or world.home
    return create_expense_from_preset(
        group,
        preset="equal",
        payer_id=world.member(world.a, group).id,
        description="Row",
        currency="EUR",
        date=datetime.date(2026, 10, 1),
        category=world.groceries,
        amount_cents=cents,
    )


def bulk(client, group, **body):
    return client.post(f"/api/groups/{group.id}/expenses/bulk/", body, format="json")


def shape(expense):
    expense.refresh_from_db()
    return (
        expense.amount_cents,
        expense.split_type,
        expense.description,
        expense.date,
        sorted((p.member_id, p.paid_cents) for p in expense.payers.all()),
        sorted((s.member_id, s.owed_cents) for s in expense.splits.all()),
    )


def other_category():
    return Category.objects.exclude(name="Groceries").filter(parent__isnull=False).first()


def test_bulk_set_category_changes_only_category(world, api_a):
    rows = [add(world, 1000 + i) for i in range(3)]
    untouched = add(world, 999)
    before = {e.id: shape(e) for e in rows}
    balances = net_balances(world.home)
    target = other_category()
    response = bulk(
        api_a, world.home, ids=[e.id for e in rows], action="set_category", category=target.id
    )
    assert response.status_code == 200 and response.json() == {"updated": 3}
    for e in rows:
        assert shape(e) == before[e.id]
        assert e.category_id == target.id
    untouched.refresh_from_db()
    assert untouched.category_id == world.groceries.id
    assert net_balances(world.home) == balances


def test_bulk_delete_soft_deletes_every_id(world, api_a):
    gone = [add(world, 1000), add(world, 2000)]
    kept = add(world, 3000)
    response = bulk(api_a, world.home, ids=[e.id for e in gone], action="delete")
    assert response.status_code == 200 and response.json() == {"deleted": 2}
    assert not Expense.objects.filter(pk__in=[e.id for e in gone]).exists()
    assert all(
        e.deleted_at is not None for e in Expense.all_objects.filter(pk__in=[e.id for e in gone])
    )
    assert Expense.objects.filter(pk=kept.id).exists()
    assert sum(net_balances(world.home).values()) == 0
    ann, bea = world.member(world.a, world.home), world.member(world.b, world.home)
    assert net_balances(world.home)[ann.id] == 1500 and net_balances(world.home)[bea.id] == -1500


def test_bulk_with_an_id_of_another_group_writes_nothing(world, api_a):
    mine = [add(world, 1000), add(world, 2000)]
    foreign = add(world, 500, group=world.rome)
    for action, extra in (("set_category", {"category": other_category().id}), ("delete", {})):
        ids = [*(e.id for e in mine), foreign.id]
        response = bulk(api_a, world.home, ids=ids, action=action, **extra)
        assert response.status_code == 404, response.json()
        assert response.json()["code"] == "not_found"
        assert str(foreign.id) in response.json()["detail"]
        for e in mine:
            e.refresh_from_db()
            assert e.category_id == world.groceries.id and e.deleted_at is None
    foreign.refresh_from_db()
    assert foreign.deleted_at is None and foreign.category_id == world.groceries.id


def test_bulk_with_an_already_deleted_id_writes_nothing(world, api_a):
    live, dead = add(world, 1000), add(world, 2000)
    bulk(api_a, world.home, ids=[dead.id], action="delete")
    response = bulk(api_a, world.home, ids=[live.id, dead.id], action="delete")
    assert response.status_code == 404 and response.json()["code"] == "not_found"
    assert Expense.objects.filter(pk=live.id).exists()


def test_bulk_set_category_without_category_is_400(world, api_a):
    e = add(world, 1000)
    assert bulk(api_a, world.home, ids=[e.id], action="set_category").status_code == 400
    e.refresh_from_db()
    assert e.category_id == world.groceries.id


def test_bulk_rejects_more_than_500_ids(world, api_a):
    e = add(world, 1000)
    ids = [e.id, *range(10_000, 10_500)]
    assert bulk(api_a, world.home, ids=ids, action="delete").status_code == 400
    assert Expense.objects.filter(pk=e.id).exists()


def test_bulk_needs_membership(world, api_c):
    e = add(world, 1000)
    assert bulk(api_c, world.home, ids=[e.id], action="delete").status_code == 404
    assert Expense.objects.filter(pk=e.id).exists()
