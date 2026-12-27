"""Ticket 071, KEY 1: `ledger 0023` leaves every existing budget's figures as they were."""

import os

import pytest

from ledger.models import Budget, BudgetLimit
from tests import budgets_before_071 as before
from tests.insights_world import InsightsWorld


@pytest.mark.skipif("RECORD_071" not in os.environ, reason="recorded once, on develop")
@pytest.mark.django_db
def test_record_the_figures_before_071():
    world = InsightsWorld()
    before.make_budgets(Budget.all_objects.model, BudgetLimit, world)
    before.record(world)
