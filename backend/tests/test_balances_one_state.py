"""Ticket 078: every sum of one balance read sees the same state of the database.

The tests with `committed` data run a write on a second connection after each statement of a read.
"""

import datetime
import json

import pytest
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext

from ledger.errors import LedgerError
from ledger.models import Expense, ExpensePayer, ExpenseSplit, Settlement
from ledger.services import db_figures
from ledger.services.balances import (
    delete_settlement,
    member_summaries,
    member_summary,
    net_balances,
    nets_for_members,
    record_settlement,
)
from ledger.services.expenses import create_expense_from_preset, delete_expense
from ledger.services.groups import move_debt_to_home
from tests.interleave import count_statements, read_with_write, sweep

committed = pytest.mark.django_db(transaction=True, serialized_rollback=True)
DAY = datetime.date(2026, 10, 1)
WRITES = ("add_expense", "delete_expense", "record_payment", "delete_payment")


def expense(world, group, payer, cents, preset="equal") -> Expense:
    return create_expense_from_preset(
        group,
        preset=preset,
        payer_id=world.member(payer, group).id,
        description="Dinner",
        currency="EUR",
        date=DAY,
        category=world.groceries,
        amount_cents=cents,
    )


def payment(world, cents) -> Settlement:
    bea, ann = world.member(world.b, world.home), world.member(world.a, world.home)
    return record_settlement(world.home, bea, ann, cents, DAY)


def empty(world) -> None:
    Settlement.all_objects.update(twin=None)
    Settlement.all_objects.all().delete()
    Expense.all_objects.all().delete()


def writer(world, kind):
    """Home starts settled (10.00 shared, 5.00 paid back); the write opens or closes a debt."""

    def prepare():
        empty(world)
        expense(world, world.home, world.a, 1000)
        payment(world, 500)
        if kind == "add_expense":
            return lambda: expense(world, world.home, world.a, 3000)
        if kind == "record_payment":
            return lambda: payment(world, 700)
        if kind == "delete_expense":
            extra = expense(world, world.home, world.a, 3000)
            return lambda: delete_expense(Expense.objects.get(pk=extra.pk))
        row = payment(world, 700)
        return lambda: delete_settlement(world.home, row.pk)

    return prepare


def get(client, url):
    def read():
        res = client.get(url)
        return res.status_code, res.json()

    return read


def mixed(steps) -> list[str]:
    return [
        f"write after statement {s.position}: {s.before} | {s.during} | {s.after}"
        for s in steps
        if s.is_mixed
    ]


@committed
@pytest.mark.parametrize("write", WRITES)
def test_balances_answer_is_before_or_after_a_write_never_between(world, api_a, write):
    """KEY."""
    steps = sweep(get(api_a, f"/api/groups/{world.home.id}/balances/"), writer(world, write))
    assert mixed(steps) == []
    assert {s.during[0] for s in steps} == {200}


@committed
@pytest.mark.parametrize("write", WRITES)
def test_groups_list_balance_is_never_half_a_write(world, api_a, api_b, write):
    """KEY. The viewer is the person whose balance a half-read write gets wrong."""
    viewer = api_b if write == "record_payment" else api_a

    def read():
        res = viewer.get("/api/groups/")
        (row,) = (r for r in res.json() if r["id"] == world.home.id)
        return res.status_code, row["my_net_cents"], row["settled"]

    steps = sweep(read, writer(world, write))
    assert mixed(steps) == []
    assert {s.during[0] for s in steps} == {200}


@committed
@pytest.mark.parametrize("write", WRITES)
def test_share_summary_is_before_or_after_a_write_never_between(world, api_a, write):
    steps = sweep(get(api_a, f"/api/groups/{world.home.id}/summary/"), writer(world, write))
    assert mixed(steps) == []
    assert {s.during[0] for s in steps} == {200}


def net_reads(world) -> dict:
    ann = world.member(world.a, world.home)
    ids = list(world.home.members.values_list("id", flat=True))
    return {
        "net_balances": lambda: net_balances(world.home),
        "member_summaries": lambda: member_summaries(world.home),
        "member_summary": lambda: member_summary(world.home, ann),
        "nets_for_members": lambda: nets_for_members(ids),
    }


NET_READS = ("net_balances", "member_summaries", "member_summary", "nets_for_members")


@committed
@pytest.mark.parametrize("name", NET_READS)
def test_net_reads_do_not_see_a_write_after_their_first_statement(world, name):
    read = net_reads(world)[name]
    write = writer(world, "add_expense")()
    before = read()
    during = read_with_write(read, write, 0)
    assert during == before
    assert read() != before


@committed
def test_move_to_home_is_not_refused_by_a_delete_in_between(world):
    """The lock on the trip holds back a new expense, but not a delete."""

    def prepare():
        empty(world)
        expense(world, world.rome, world.a, 9000)  # Bea owes Ann 30.00
        return expense(world, world.rome, world.a, 700, preset="personal").pk

    def move():
        return move_debt_to_home(world.rome, world.b, world.a, 3000, DAY)

    prepare()
    for position in range(count_statements(move)):
        extra = prepare()

        def drop(extra=extra):
            delete_expense(Expense.objects.get(pk=extra))

        in_trip, in_home = read_with_write(move, drop, position)
        assert not Expense.objects.filter(pk=extra).exists()
        assert (in_trip.twin_id, in_home.twin_id) == (in_home.pk, in_trip.pk)
        assert Settlement.objects.count() == 2


@committed
@pytest.mark.parametrize("write", WRITES)
def test_backup_figures_are_before_or_after_a_write(world, tmp_path, write):
    out = tmp_path / "figures.json"

    def read():
        call_command("db_figures", out=str(out))
        figures = json.loads(out.read_text())
        del figures["taken_at"]
        return figures

    assert mixed(sweep(read, writer(world, write))) == []


# ---- a real mismatch in the data ----


def _break(world, kind) -> list:
    """Changes one row past the services; returns what puts it right again."""
    made = expense(world, world.home, world.a, 1000)
    ann, stranger = (world.member(world.a, g) for g in (world.home, world.rome))
    rows, wrong, right = {
        "owed": (ExpenseSplit.objects.filter(member=ann), {"owed_cents": 400}, {"owed_cents": 500}),
        "paid": (ExpensePayer.objects.all(), {"paid_cents": 900}, {"paid_cents": 1000}),
        "foreign_member": (ExpensePayer.objects.all(), {"member": stranger}, {"member": ann}),
    }[kind]
    rows = rows.model.objects.filter(pk=rows.get(expense=made).pk)
    rows.update(**wrong)
    return rows, right


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["owed", "paid", "foreign_member"])
def test_real_mismatch_is_still_balance_drift(world, api_a, kind):
    rows, right = _break(world, kind)
    urls = [f"/api/groups/{world.home.id}/{page}/" for page in ("balances", "summary")]
    for url in urls:
        res = api_a.get(url)
        assert (res.status_code, res.json()["code"]) == (400, "balance_drift")
    with pytest.raises(LedgerError) as exc:
        net_balances(world.home)
    assert exc.value.code == "balance_drift"
    rows.update(**right)
    assert [api_a.get(url).status_code for url in urls] == [200, 200]
    assert sorted(net_balances(world.home).values()) == [-500, 500]


@pytest.mark.django_db
def test_backup_figures_name_a_group_with_a_real_mismatch(world):
    rows, right = _break(world, "owed")
    assert db_figures.unbalanced_groups(db_figures.collect()) == [world.home.id]
    rows.update(**right)
    assert db_figures.unbalanced_groups(db_figures.collect()) == []


# ---- the number of statements ----


@pytest.mark.django_db
@pytest.mark.parametrize("name", NET_READS)
def test_each_net_read_is_one_statement(world, django_assert_num_queries, name):
    expense(world, world.home, world.a, 1000)
    read = net_reads(world)[name]
    with django_assert_num_queries(1):
        assert read()


@committed
def test_requests_need_no_more_statements_than_before(world, api_a):
    """Counted with BEGIN, SET TRANSACTION and COMMIT; the limits are develop's numbers."""
    expense(world, world.home, world.a, 1000)
    payment(world, 100)
    home = f"/api/groups/{world.home.id}/"
    limits = {f"{home}balances/": 19, f"{home}summary/": 20, "/api/groups/": 13}
    counts = {}
    for url in limits:
        with CaptureQueriesContext(connection) as ctx:
            assert api_a.get(url).status_code == 200
        counts[url] = len(ctx)
    print("statements:", counts)
    assert {url: n for url, n in counts.items() if n > limits[url]} == {}
