"""055: the groups overview columns on `GET groups/` (member count, my net, last activity).

`my_net_cents` is a second route to a net balance (`balances.nets_for_members`); these tests
put every kind of row that `net_balances` treats specially next to it, so a manager or filter
that differs between the two routes shows up as a mismatch."""

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from ledger.services import balances, expenses, groups

pytestmark = pytest.mark.django_db

D = datetime.date


def _expense(world, group, payer, splits, cents, day, split_type="exact"):
    return expenses.create_expense(
        group,
        description="Row",
        amount_cents=cents,
        currency=group.currency,
        date=day,
        category=world.groceries,
        payers={payer.id: cents},
        splits=splits,
        split_type=split_type,
    )


@pytest.fixture
def busy(world):
    """Every kind of row net_balances must handle, in both shared groups."""
    a_home, b_home = world.member(world.a, world.home), world.member(world.b, world.home)
    a_rome, b_rome = world.member(world.a, world.rome), world.member(world.b, world.rome)
    gus = world.gus
    _expense(world, world.home, a_home, {a_home.id: 3000, b_home.id: 3000}, 6000, D(2026, 10, 1))
    # personal: zero effect on balances, still a live row
    _expense(world, world.home, b_home, {b_home.id: 1234}, 1234, D(2026, 10, 2), "personal")
    # a later soft-deleted expense must not count (and must not move last_activity)
    gone = _expense(world, world.home, b_home, {a_home.id: 9000}, 9000, D(2026, 11, 30))
    expenses.delete_expense(gone)
    _expense(
        world,
        world.rome,
        gus,
        {a_rome.id: 2000, b_rome.id: 2000, gus.id: 2000},
        6000,
        D(2026, 10, 5),
    )
    _expense(world, world.rome, a_rome, {b_rome.id: 4000}, 4000, D(2026, 10, 6))
    # a soft-deleted settlement must not count
    dead = balances.record_settlement(world.rome, b_rome, gus, 777, D(2026, 12, 1))
    balances.delete_settlement(world.rome, dead.id)
    # Move to Home: a twin pair, one row in each group
    groups.move_debt_to_home(world.rome, world.b, world.a, 1500, D(2026, 10, 20))
    return world


def _rows(client):
    return {g["id"]: g for g in client.get("/api/groups/").json()}


def test_group_list_my_net_equals_net_balances(busy, api_a, api_b):
    world = busy
    for profile, client in ((world.a, api_a), (world.b, api_b)):
        rows = _rows(client)
        for group in (world.home, world.rome):
            me = world.member(profile, group)
            assert rows[group.id]["my_net_cents"] == balances.net_balances(group)[me.id]
    guest_rows = _rows(world.guest_client())
    assert (
        guest_rows[world.rome.id]["my_net_cents"] == balances.net_balances(world.rome)[world.gus.id]
    )
    # the second route also balances to zero over a whole group
    for group in (world.home, world.rome):
        ids = list(group.members.values_list("id", flat=True))
        nets = balances.nets_for_members(ids)
        assert sum(nets.values()) == 0
        assert nets == balances.net_balances(group)
    # not a vacuous match: the fixture moves money
    assert any(v != 0 for v in balances.net_balances(world.rome).values())


def test_group_list_solo_and_empty_groups_have_zero_net(world, api_a):
    solo = groups.create_group(world.a, "Me", "EUR")
    me = world.member(world.a, solo)
    _expense(world, solo, me, {me.id: 4200}, 4200, D(2026, 10, 1), "personal")
    empty = groups.create_group(world.a, "Empty", "EUR")
    rows = _rows(api_a)
    assert rows[solo.id]["my_net_cents"] == 0
    assert rows[empty.id]["my_net_cents"] == 0
    assert rows[empty.id]["last_activity"] is None
    assert rows[solo.id]["last_activity"] == "2026-10-01"


def test_group_list_last_activity_is_latest_live_expense_or_settlement(busy, api_a):
    rows = _rows(api_a)
    # the deleted expense (Nov 30) is ignored; the latest live Home row is the twin (Oct 20)
    assert rows[busy.home.id]["last_activity"] == "2026-10-20"
    # in Rome the deleted settlement (Dec 1) is ignored; the twin (Oct 20) beats every expense
    assert rows[busy.rome.id]["last_activity"] == "2026-10-20"
    a_home = busy.member(busy.a, busy.home)
    _expense(busy, busy.home, a_home, {a_home.id: 100}, 100, D(2026, 11, 2), "personal")
    assert _rows(api_a)[busy.home.id]["last_activity"] == "2026-11-02"


def test_group_list_member_count(world, api_a):
    groups.add_placeholder_member(world.rome, "Pia", world.member(world.a, world.rome))
    rows = _rows(api_a)
    assert rows[world.home.id]["member_count"] == 2
    assert rows[world.rome.id]["member_count"] == 4  # Ann, Bea, guest Gus, placeholder Pia


def test_group_list_query_count_is_constant_with_balances(busy, api_a):
    def count() -> int:
        with CaptureQueriesContext(connection) as ctx:
            assert api_a.get("/api/groups/").status_code == 200
        return len(ctx)

    few = count()
    for i in range(4):
        g = groups.create_group(busy.a, f"T{i}", "EUR")
        me = busy.member(busy.a, g)
        _expense(busy, g, me, {me.id: 100}, 100, D(2026, 10, 1), "personal")
    assert count() == few
