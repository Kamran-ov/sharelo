"""Ticket 064: a late autosave against the Import of the same row, on two connections."""

import pytest

from importers.models import BankRowDraft, PendingBankRow, ShopRule
from tests.test_api_races import race, status_and_code
from tests.test_bank_resolve_chosen import bank_row

pytestmark = [pytest.mark.serial, pytest.mark.django_db(transaction=True, serialized_rollback=True)]


def test_a_late_save_on_a_decided_row_is_refused_and_leaves_nothing(world):
    rows = [bank_row(world, text=f"Shop {'abcdef'[i]}") for i in range(6)]
    base = f"/api/groups/{world.home.id}/bank-rows/"
    for row in rows:
        saver, importer = world.login(world.a), world.login(world.a)
        item = {"row": row.id, "description": "late"}
        chosen = {"row": row.id, "decision": "personal"}
        got = race(
            [
                lambda c=saver, i=item: (
                    c.post(base + "drafts", {"items": [i]}, format="json").status_code
                ),
                lambda c=importer, i=chosen: (
                    c.post(base + "resolve-chosen", {"items": [i]}, format="json").status_code
                ),
            ]
        )
        assert got == [200, 200]
    # Whichever came first, no imported row keeps a draft.
    assert {r.status for r in PendingBankRow.objects.all()} == {"personal"}
    assert not BankRowDraft.objects.exists()
    late = world.login(world.a).post(
        base + "drafts", {"items": [{"row": rows[0].id, "description": "x"}]}, format="json"
    )
    assert late.json()["refused"][0]["code"] == "not_pending"
    assert not BankRowDraft.objects.exists()


def test_two_people_always_skipping_one_shop_make_one_rule(world):
    pairs = [(p, bank_row(world, text="Satispay", profile=p)) for p in (world.a, world.b)]
    base = f"/api/groups/{world.home.id}/bank-rows/"
    clients = [(world.login(p), r) for p, r in pairs]
    outcomes = race(
        [
            lambda c=c, r=r: status_and_code(
                c.post(
                    f"{base}{r.id}/resolve", {"decision": "skip", "remember": True}, format="json"
                )
            )
            for c, r in clients
        ]
    )
    assert outcomes == [(200, None), (200, None)]
    assert [r.action for r in ShopRule.objects.all()] == ["skip"]
