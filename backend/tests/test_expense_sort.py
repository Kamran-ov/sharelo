"""Ticket 053: `sort` on the expense lists (group and Home), server-side so paging stays true."""

import datetime

import pytest

from ledger.models import Expense
from ledger.services.expenses import create_expense_from_preset
from tests.insights_world import InsightsWorld

pytestmark = pytest.mark.django_db


def add(world, cents, day=1, description="Row"):
    return create_expense_from_preset(
        world.home,
        preset="equal",
        payer_id=world.member(world.a, world.home).id,
        description=description,
        currency="EUR",
        date=datetime.date(2026, 10, day),
        category=world.groceries,
        amount_cents=cents,
    )


def listing(client, group, **params):
    response = client.get(f"/api/groups/{group.id}/expenses/", params)
    assert response.status_code == 200, response.json()
    return response.json()


def all_pages(client, group, **params):
    rows, page = [], 1
    while True:
        body = listing(client, group, page=page, **params)
        rows += body["results"]
        if len(rows) >= body["count"]:
            return rows
        page += 1


def test_sort_amount_orders_by_amount_then_id(world, api_a):
    a, b, c = add(world, 500), add(world, 100), add(world, 500)
    ids = [r["id"] for r in listing(api_a, world.home, sort="amount")["results"]]
    assert ids == [b.id, a.id, c.id]
    ids = [r["id"] for r in listing(api_a, world.home, sort="-amount")["results"]]
    assert ids == [c.id, a.id, b.id]


def test_sort_date_ascending(world, api_a):
    late, early = add(world, 100, day=20), add(world, 100, day=2)
    assert [r["id"] for r in listing(api_a, world.home, sort="date")["results"]] == [
        early.id,
        late.id,
    ]


def test_default_sort_is_newest_first_unchanged(world, api_a):
    rows = [add(world, 100 + day, day=day) for day in (3, 9, 1)]
    newest_first = sorted(rows, key=lambda e: (e.date, e.id), reverse=True)
    body = listing(api_a, world.home)
    assert [r["id"] for r in body["results"]] == [e.id for e in newest_first]
    assert body["results"] == listing(api_a, world.home, sort="-date")["results"]


def test_sort_paging_is_stable_with_equal_amounts(world, api_a):
    for i in range(60):
        add(world, (100, 200, 300)[i % 3], day=1 + i % 28)
    rows = all_pages(api_a, world.home, sort="-amount")
    ids = [r["id"] for r in rows]
    assert len(ids) == 60 and len(set(ids)) == 60  # no duplicate, no gap across pages
    expected = Expense.objects.filter(group=world.home).order_by("-amount_cents", "-id")
    assert ids == [e.id for e in expected]


def test_unknown_sort_is_400_naming_sort(world, api_a):
    add(world, 100)
    response = api_a.get(f"/api/groups/{world.home.id}/expenses/", {"sort": "price"})
    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "invalid_parameter" and "sort" in body["detail"]
    home = api_a.get("/api/home/expenses/", {"sort": "price"})
    assert home.status_code == 400 and home.json()["code"] == "invalid_parameter"


@pytest.fixture
def iw(db):
    return InsightsWorld()


def test_home_sort_amount_uses_the_home_amount_for_foreign_rows(iw):
    from django.test import Client

    # A Home row between a Tokyo row's converted (6) and raw (1040) amount: a sort on the raw
    # digits would put the Tokyo rows after it.
    create_expense_from_preset(
        iw.home,
        preset="equal",
        payer_id=iw.ann.id,
        description="Between",
        currency="EUR",
        date=datetime.date(2026, 11, 2),
        category=iw.groceries,
        amount_cents=500,
    )
    client = Client()
    client.force_login(iw.a.user)
    span = {"from": "2025-01-01", "to": "2026-12-31"}
    rows, page = [], 1
    while True:
        body = client.get("/api/home/expenses/", {**span, "sort": "amount", "page": page}).json()
        rows += body["results"]
        if len(rows) >= body["count"]:
            break
        page += 1
    home_cents = [r["home_amount_cents"] for r in rows]
    assert home_cents == sorted(home_cents)
    tokyo = [r for r in rows if r["group_name"] == "Tokyo"]
    assert tokyo and any(
        r["group_name"] != "Tokyo"
        and t["home_amount_cents"] < r["amount_cents"] < t["amount_cents"]
        for r in rows
        for t in tokyo
    )
    keys = [(r["home_amount_cents"], r["id"]) for r in rows]
    assert keys == sorted(keys)
    down = client.get("/api/home/expenses/", {**span, "sort": "-amount"}).json()["results"]
    assert [r["home_amount_cents"] for r in down] == sorted(home_cents, reverse=True)[: len(down)]
