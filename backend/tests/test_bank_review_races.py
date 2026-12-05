"""Ticket 040: two writers on one bank row or one hand-typed expense, and bulk commit boundaries.

Committed setup (`transaction=True`); each thread has its own database connection.
"""

import threading

import pytest
from django.db import connection

from importers.banks import review
from importers.models import PendingBankRow
from ledger.models import Expense
from tests.test_api_races import race, status_and_code
from tests.test_importers_bank_duplicates import bank_row, esselunga_rule, nov, typed

pytestmark = [pytest.mark.serial, pytest.mark.django_db(transaction=True, serialized_rollback=True)]


def url(world, tail):
    return f"/api/groups/{world.home.id}/{tail}"


def test_concurrent_resolve_of_one_row_creates_one_expense(world):
    row = bank_row(world, 4210, nov(13))
    clients = [world.login(world.a) for _ in range(4)]
    path = url(world, f"bank-rows/{row.id}/resolve")
    outcomes = race(
        [
            lambda c=c: status_and_code(c.post(path, {"decision": "shared"}, format="json"))
            for c in clients
        ]
    )
    assert sorted(outcomes) == [(200, None)] + [(409, "row_already_resolved")] * 3
    assert Expense.all_objects.filter(external_id=row.external_id).count() == 1


def test_concurrent_link_of_one_expense_links_one_row(world):
    expense = typed(world, 4210, nov(12))
    rows = [bank_row(world, 4210, nov(12)), bank_row(world, 4210, nov(13))]
    clients = [world.login(world.a) for _ in rows]
    outcomes = race(
        [
            lambda c=c, r=r: status_and_code(
                c.post(url(world, f"bank-rows/{r.id}/link"), {"expense": expense.id}, format="json")
            )
            for c, r in zip(clients, rows, strict=True)
        ]
    )
    assert sorted(outcomes) == [(200, None), (409, "expense_already_linked")]
    assert PendingBankRow.objects.filter(status="linked", expense=expense).count() == 1


def test_concurrent_bulk_and_single_resolve_create_one_expense(world):
    esselunga_rule(world)
    row = bank_row(world, 4210, nov(13))
    bulk, single = world.login(world.a), world.login(world.a)
    outcomes = race(
        [
            lambda: (
                "bulk",
                bulk.post(
                    url(world, "bank-rows/resolve-suggested"), {"row_ids": [row.id]}, format="json"
                ).json(),
            ),
            lambda: (
                "single",
                status_and_code(
                    single.post(
                        url(world, f"bank-rows/{row.id}/resolve"),
                        {"decision": "personal"},
                        format="json",
                    )
                ),
            ),
        ]
    )
    got = dict(outcomes)
    bulk_won = len(got["bulk"]["created"]) == 1
    if bulk_won:
        assert got["single"] == (409, "row_already_resolved")
    else:
        assert got["single"] == (200, None)
        assert got["bulk"]["refused"][0]["code"] == "not_pending"
    assert Expense.all_objects.filter(external_id=row.external_id).count() == 1


def test_bulk_rows_commit_one_by_one(world, monkeypatch):
    esselunga_rule(world)
    rows = [bank_row(world, 1000 + i, nov(1 + i)) for i in range(5)]
    real = review.create_expense_from_preset
    calls = {"n": 0}

    def third_one_breaks(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 3:
            raise RuntimeError("planted: not a LedgerError")
        return real(*args, **kwargs)

    monkeypatch.setattr(review, "create_expense_from_preset", third_one_breaks)
    client = world.login(world.a)
    client.raise_request_exception = False
    res = client.post(
        url(world, "bank-rows/resolve-suggested"), {"row_ids": [r.id for r in rows]}, format="json"
    )
    assert res.status_code == 500

    seen: dict = {}

    def other_connection():
        try:
            seen["status"] = dict(
                PendingBankRow.objects.filter(pk__in=[r.id for r in rows]).values_list(
                    "id", "status"
                )
            )
            seen["expenses"] = Expense.objects.filter(
                external_id__in=[r.external_id for r in rows]
            ).count()
        finally:
            connection.close()

    t = threading.Thread(target=other_connection)
    t.start()
    t.join(timeout=30)
    assert seen["status"] == {
        rows[0].id: "shared",
        rows[1].id: "shared",
        rows[2].id: "pending",
        rows[3].id: "pending",
        rows[4].id: "pending",
    }
    assert seen["expenses"] == 2
