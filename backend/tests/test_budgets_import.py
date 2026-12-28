"""Ticket 071: 2,000 old rows through the real Splitwise CSV import, then the morning's job."""

import datetime

import pytest
import time_machine

from importers.splitwise import csv_import
from ledger.models import Expense
from ledger.services import notifications
from ledger.services.budgets import budget_status, create_budget
from tests.conftest import ROME
from tests.insights_world import InsightsWorld
from tests.push_stub import device

pytestmark = pytest.mark.django_db
D = datetime.date


def at(day: D) -> datetime.datetime:
    return datetime.datetime.combine(day, datetime.time(12), tzinfo=ROME)


def splitwise_file(rows: int) -> bytes:
    """Dinners of 10.00 that Ann paid and both share, August to October 2026."""
    lines = ["Date,Description,Category,Cost,Currency,Ann,Bea", ""]
    first = D(2026, 8, 1)
    for i in range(rows):
        day = first + datetime.timedelta(days=i % 90)
        lines.append(f"{day},Market {i},Groceries,10.00,EUR,5.00,-5.00")
    lines += ["", f"2026-10-31,Total balance, , ,EUR,{rows * 5}.00,-{rows * 5}.00"]
    return "\n".join(lines).encode()


def test_a_large_import_of_old_rows_sends_nothing(push):
    with time_machine.travel(at(D(2026, 11, 28)), tick=False) as clock:
        w = InsightsWorld()
        device(w.a, "ann")
        clock.move_to(at(D(2026, 8, 1)))
        create_budget(w.home, w.food, 100000, w.a, carry_over=True)
        create_budget(w.home, w.food, 100000, w.a, personal=True)
        clock.move_to(at(D(2026, 11, 28)))
        csv_import.import_file(
            w.home,
            w.ann,
            splitwise_file(2000),
            "old.csv",
            people={"Ann": w.ann.id, "Bea": w.bea.id},
        )
        assert Expense.objects.filter(source="splitwise").count() == 2000
        rows = budget_status(w.home, D(2026, 11, 1), viewer=w.a)
        assert {r.mine: r.state for r in rows} == {False: "over", True: "ok"}  # on screen
        for day in (D(2026, 11, 29), D(2026, 11, 30), D(2026, 12, 1), D(2026, 12, 2)):
            clock.move_to(at(day))
            assert notifications.send_budget_alerts(day) == 0, day

        # One row of this month that crosses the limit does send, once.
        w.spend(w.home, w.ann, 160000, w.groceries, D(2026, 12, 2), [w.ann, w.bea])
        assert notifications.send_budget_alerts(D(2026, 12, 3)) == 1
        assert push.bodies() == ["Your budget, Food and drink: 80% of 1,000.00 used"]
