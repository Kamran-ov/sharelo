"""Ticket 071, KEY 1: `ledger 0023` leaves every existing budget's figures as they were."""

import os

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor

from ledger.models import Budget, BudgetLimit, Expense
from tests import budgets_before_071 as before
from tests.insights_world import InsightsWorld


@pytest.mark.skipif("RECORD_071" not in os.environ, reason="recorded once, on develop")
@pytest.mark.django_db
def test_record_the_figures_before_071():
    world = InsightsWorld()
    before.make_budgets(Budget.all_objects.model, BudgetLimit, world)
    before.record(world)


@pytest.mark.serial  # migrates the shared test database back and forth
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_existing_budgets_keep_their_numbers_through_the_migration():
    """KEY 1. Budgets written in the 0022 schema (two levels, a changed limit, a deleted and
    re-created one, a foreign trip) answer after the migration what develop answered before."""
    world = InsightsWorld()
    executor = MigrationExecutor(connection)
    old = [("ledger", "0022_receipt")]
    executor.migrate(old)
    apps = executor.loader.project_state(old).apps
    before.make_budgets(
        apps.get_model("ledger", "Budget"), apps.get_model("ledger", "BudgetLimit"), world
    )
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())

    was, now = before.recorded(), before.figures(world)
    assert now["months"] == was["months"]
    assert now["alerts"] == was["alerts"]
    assert (Budget.all_objects.count(), BudgetLimit.objects.count()) == (5, 7)
    assert set(Budget.all_objects.values_list("period", "owner", "visible_to_others")) == {
        ("monthly", None, False)
    }
    assert Expense.objects.exists()  # the figures above are not zeros from an empty database


@pytest.mark.django_db
def test_database_refuses_what_the_service_would():
    world = InsightsWorld()

    def make(**extra):
        with transaction.atomic():
            return Budget.objects.create(group=world.home, category=world.food, **extra)

    make()
    make(period="yearly")  # another period, another person: allowed
    make(owner=world.a)
    make(owner=world.b, visible_to_others=True)
    for again in ({}, {"period": "yearly"}, {"owner": world.a}):
        with pytest.raises(IntegrityError):
            make(**again)
    with pytest.raises(IntegrityError, match="budget_only_personal_is_shared"):
        Budget.objects.create(group=world.home, category=world.rent, visible_to_others=True)
