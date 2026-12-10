"""Ticket 054: the desktop "Fixed" figure opens the expense list filtered by `source=recurring`.

That list is the same set as `fixed` (expenses with a `recurring_rule`) only because rule
generation is the one writer of `recurring_rule` and writes `source=recurring` with it; these
tests keep both halves of that claim true.
"""

import re
from pathlib import Path

import pytest
from rest_framework.test import APIClient

from ledger.api import views
from ledger.models import Expense, Source
from ledger.services import recurring
from tests.insights_world import D, InsightsWorld

pytestmark = pytest.mark.django_db

BACKEND = Path(__file__).resolve().parent.parent
MONTH = {"from": "2026-11-01", "to": "2026-11-30"}
TODAY = D(2026, 11, 28)

# Every place outside tests and migrations that may write `recurring_rule`, with the reason.
ALLOWED_WRITERS = {
    # the field itself
    ("ledger/models.py", "recurring_rule = models.ForeignKey("),
    # create_expense passes its parameter through; its only caller with a rule is generate_due
    ("ledger/services/expenses.py", "recurring_rule=recurring_rule,"),
    # generate_due: writes source=RECURRING in the same call
    ("ledger/services/recurring.py", "recurring_rule=rule,"),
    # e2e fixture: sets source="recurring" in the same UPDATE (the exact line is the check)
    (
        "ledger/management/commands/e2e_reset.py",
        'Expense.objects.filter(pk=expense.pk).update(recurring_rule=rent, source="recurring")',
    ),
}
WRITE = re.compile(r"recurring_rule(_id)?\s*=(?!=)")


def _writers() -> set[tuple[str, str]]:
    found = set()
    for path in BACKEND.rglob("*.py"):
        rel = path.relative_to(BACKEND).as_posix()
        if rel.startswith(("tests/", ".venv/")) or "/migrations/" in rel or "site-packages" in rel:
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if WRITE.search(line):
                found.add((rel, line.strip()))
    return found


def test_only_rule_generation_sets_recurring_rule_and_it_sets_source_recurring():
    w = InsightsWorld()
    recurring.generate_due(today=D(2026, 12, 1))
    generated = Expense.objects.filter(external_id__startswith=f"rule:{w.rule.pk}:")
    assert generated.exists()
    assert all(e.source == Source.RECURRING and e.recurring_rule_id == w.rule.pk for e in generated)
    assert _writers() == ALLOWED_WRITERS


@pytest.fixture
def w(monkeypatch):
    monkeypatch.setattr(views, "today", lambda: TODAY)
    world = InsightsWorld()
    # The fixture marks its rule rows with an UPDATE; production rows also carry the source.
    Expense.all_objects.filter(recurring_rule__isnull=False).update(source=Source.RECURRING)
    return world


def _get(w, path, **params):
    client = APIClient()
    client.force_login(w.a.user)
    response = client.get(f"/api/{path}", params)
    assert response.status_code == 200, response.json()
    return response.json()


def _fixed(body) -> int:
    return next(r["cents"] for r in body["rows"] if r["key"] == "fixed")


@pytest.mark.parametrize("trips", ["lines", "spread"])
def test_home_recurring_list_our_share_equals_home_fixed(w, trips):
    # Tokyo's mixed cell (one rule-created and one manual 1040 JPY-cents on the same date, member
    # and category) makes fixed = 100000 + 6, not a share of the whole cell's 13.
    fixed = _fixed(_get(w, "home/analytics/", **MONTH, by="fixed_flexible", trips=trips))
    listed = _get(w, "home/expenses/", **MONTH, source="recurring")
    assert fixed == 100006
    assert listed["summary"]["our_share_cents"] == fixed


def test_group_recurring_list_total_equals_group_fixed(w):
    fixed = _fixed(_get(w, f"groups/{w.home.id}/analytics/", **MONTH, by="fixed_flexible"))
    listed = _get(w, f"groups/{w.home.id}/expenses/", **MONTH, source="recurring")
    assert fixed == 100000
    assert listed["summary"]["total_cents"] == fixed
