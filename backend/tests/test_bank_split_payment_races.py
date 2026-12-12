"""Ticket 061 (review round 2): two uploads holding two parts of one payment at the same time.

Committed setup (`transaction=True`); the second upload runs in a thread on its own connection.
"""

import threading

import pytest
from django.db import connection, transaction

from importers.banks import staging
from ledger.models import Group
from tests.bank_formats_kit import make_format, read, upload

pytestmark = [pytest.mark.serial, pytest.mark.django_db(transaction=True, serialized_rollback=True)]

VND_REF = "CARD_TRANSACTION-3781165441"


def lines_of(*numbers: int) -> bytes:
    text = read("wise_split_payments.csv").decode().splitlines()
    return ("\n".join([text[0], *(text[n - 1] for n in numbers)]) + "\n").encode()


def in_thread(fn) -> tuple[threading.Thread, dict]:
    out: dict = {}

    def run():
        try:
            out["result"] = fn()
        except Exception as exc:  # reported by the assertions, never swallowed
            out["error"] = exc
        finally:
            connection.close()

    t = threading.Thread(target=run)
    t.start()
    return t, out


def test_concurrent_uploads_of_two_parts_both_stage(world):
    """Connection 1 stages the EUR-only file and holds its transaction open; connection 2's
    VND-only upload must wait on the group row, then see the EUR row and stage its part on its
    own. Without the lock both read "nothing held", both insert `bkref:` and the VND part is
    absorbed by ON CONFLICT as a duplicate."""
    me = world.member(world.a, world.home)
    fmt = make_format(world.a, "wise_split")
    with transaction.atomic():
        first = staging.stage_bank_file(world.home, me, fmt, upload("eur.csv", lines_of(3)))
        t, out = in_thread(
            lambda: staging.stage_bank_file(world.home, me, fmt, upload("vnd.csv", lines_of(2)))
        )
        t.join(timeout=1.5)
        assert t.is_alive(), "the second upload did not wait for the first one's lock"
    t.join(timeout=30)
    assert "error" not in out, out.get("error")
    second = out["result"]
    assert (first.created, second.created, second.duplicate, second.joined_earlier) == (1, 1, 0, 1)
    assert second.batch.bank_rows.get().external_id == f"bkpart:{fmt.pk}:VND:2257100:{VND_REF}"


def test_uploads_without_a_reference_column_take_no_lock(world):
    """Pair: a format without a Bank row id stages while another transaction holds the group."""
    me = world.member(world.a, world.home)
    fmt = make_format(world.a, "revolut")
    with transaction.atomic():
        # The lock a reference upload takes (NO KEY UPDATE): an FK insert's KEY SHARE passes.
        Group.objects.select_for_update(no_key=True).get(pk=world.home.pk)
        t, out = in_thread(
            lambda: staging.stage_bank_file(world.home, me, fmt, upload("revolut_2026_09.csv"))
        )
        t.join(timeout=30)
        assert not t.is_alive()
    assert "error" not in out, out.get("error")
    assert out["result"].created > 0
