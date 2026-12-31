"""Ticket 071, KEY 1: budgets as they were made before the migration, and what the app said about
them. `fixtures/071_budgets_before.json` was written by this module on develop at 235037c, with
no line of 071's code in the tree:

    cd backend && RECORD_071=1 python -m pytest tests/test_budgets_migration.py

It must never be recorded again: the file is the proof that the numbers did not move.
"""

import datetime
import json
import pathlib

from ledger.services import notifications
from ledger.services.budgets import budget_status

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "071_budgets_before.json"
D = datetime.date
TODAY = D(2026, 11, 28)
MONTHS = (D(2026, 10, 1), D(2026, 11, 1), D(2026, 12, 1))
# What 029 knew about a row; 071 may add fields, never change these.
FIELDS = (
    "category_label",
    "level",
    "limit_cents",
    "spent_cents",
    "remaining_cents",
    "over_by_cents",
    "percent_tenths",
    "state",
)
# Recorded too, but no longer compared: 080 gave both a new meaning (spent + known + everyday
# instead of 027's total × days / days passed). What loses its guard here is only that the
# migration left the OLD forecast alone; the new one is pinned in `test_ledger_budgets.py`
# (section "expected end").
REPLACED_BY_080 = {"projected_cents", "projected_over"}


def make_budgets(Budget, BudgetLimit, world) -> None:
    """Rows as 029 writes them, through whichever model state the caller has."""

    def budget(category, limits, deleted_at=None):
        row = Budget.objects.create(group_id=world.home.id, category_id=category.id)
        if deleted_at is not None:
            Budget.objects.filter(pk=row.pk).update(deleted_at=deleted_at)
        for month, cents in limits:
            BudgetLimit.objects.create(budget_id=row.pk, valid_from=month, amount_cents=cents)

    sep, oct_, nov, dec = (D(2026, m, 1) for m in (9, 10, 11, 12))
    gone = datetime.datetime(2026, 11, 3, 12, tzinfo=datetime.UTC)
    budget(world.food, [(sep, 50000), (nov, 45000)])  # level 1, limit lowered in November
    budget(world.groceries, [(oct_, 30000), (dec, 60000)])  # over in November (with Tokyo's JPY)
    budget(world.taxi, [(oct_, 3000)], deleted_at=gone)  # over in October, deleted in November
    budget(world.taxi, [(nov, 7000)])  # and made again
    budget(world.rent, [(oct_, 100000)])  # exactly 100 %


def figures(world) -> dict:
    months = {
        f"{m:%Y-%m}": [
            {f: getattr(row, f) for f in FIELDS}
            for row in budget_status(world.home, m, TODAY, viewer=world.a)
        ]
        for m in MONTHS
    }
    alerts = [
        f"{m.title}: {m.body}"
        for row in budget_status(world.home, D(2026, 11, 1), TODAY, viewer=world.a)
        if row.state != "ok"
        for m in [notifications.budget_message(world.home, row)]
    ]
    return {"months": months, "alerts": alerts}


def record(world) -> None:
    FIXTURE.write_text(json.dumps(figures(world), indent=1, ensure_ascii=False) + "\n")


def recorded() -> dict:
    found = json.loads(FIXTURE.read_text())
    for rows in found["months"].values():
        for row in rows:
            for field in REPLACED_BY_080:
                del row[field]
    return found
