"""Archive and hide (058): out of the pickers, still on every row that has it; and the 0018
migration that keeps every existing row a default."""

import datetime

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from ledger.models import Category, Expense, RecurringRule
from ledger.services import budgets, categories, recurring

pytestmark = pytest.mark.django_db

CATS = "/api/categories/"


def _node(tree, cid):
    return next(n for root in tree for n in [root, *root["children"]] if n["id"] == cid)


@pytest.fixture
def vet(world):
    pets = categories.create_category(world.home.id, "Pets")
    return categories.create_category(world.home.id, "Vet", pets.id)


def test_archived_category_leaves_the_picker_but_old_expenses_keep_it(world, api_a, vet):
    url = f"/api/groups/{world.home.id}/expenses/"
    body = world.expense_body(world.home, world.a, category=vet.id)
    expense = api_a.post(url, body, format="json").json()["id"]
    today = datetime.date(2026, 10, 1)
    budget = budgets.create_budget(world.home, vet, 5000, world.a, today)
    rule = recurring.create_rule(
        world.home,
        description="Vet plan",
        amount_cents=500,
        payer=world.member(world.a, world.home),
        split_type="equal",
        split_params={},
        category=vet,
        frequency="monthly",
        day_of_month=3,
        start_date=today,
    )
    res = api_a.patch(f"{CATS}{vet.id}/", {"archived": True}, format="json")
    assert res.status_code == 200 and res.json()["archived"] is True
    node = _node(api_a.get(CATS).json(), vet.id)
    assert (node["archived"], node["name"]) == (True, "Vet")  # flagged: pickers drop it
    assert Expense.objects.get(pk=expense).category_id == vet.id
    rows = api_a.get(url).json()["results"]
    assert next(r for r in rows if r["id"] == expense)["category"] == vet.id
    analytics = api_a.get(
        f"/api/groups/{world.home.id}/analytics/",
        {"by": "category", "level": 2, "from": "2026-10-01", "to": "2026-10-31"},
    ).json()["rows"]
    assert {r["key"]: r["label"] for r in analytics}[str(vet.id)].endswith("Vet")
    assert budget.category_id == vet.id
    assert RecurringRule.objects.get(pk=rule.pk).category_id == vet.id
    # Archive is not a refusal (ADR 018): an edit may still file under it.
    again = api_a.post(url, body, format="json")
    assert again.status_code == 201, again.content


def test_archived_parent_archives_children_in_the_tree(world, api_a, vet):
    api_a.patch(f"{CATS}{vet.parent_id}/", {"archived": True}, format="json")
    tree = api_a.get(CATS).json()
    assert _node(tree, vet.parent_id)["archived"] is True
    assert _node(tree, vet.id)["archived"] is True
    assert Category.objects.get(pk=vet.id).archived_at is None  # derived, not stored


def test_unarchive_restores(world, api_a, vet):
    api_a.patch(f"{CATS}{vet.id}/", {"archived": True}, format="json")
    res = api_a.patch(f"{CATS}{vet.id}/", {"archived": False}, format="json")
    assert res.status_code == 200 and res.json()["archived"] is False
    assert Category.objects.get(pk=vet.id).archived_at is None


def test_hidden_default_parent_hides_its_children_and_refuses_new_ones(world, api_a):
    food = Category.objects.get(is_default=True, name="Food and drink")
    api_a.patch(f"{CATS}{food.id}/", {"hidden": True}, format="json")
    assert _node(api_a.get(CATS).json(), world.groceries.id)["hidden"] is True
    res = api_a.post(CATS, {"name": "Bakery", "parent": food.id}, format="json")
    assert res.status_code == 400 and res.json()["code"] == "category_parent_hidden"
    api_a.patch(f"{CATS}{food.id}/", {"hidden": False}, format="json")
    assert api_a.post(CATS, {"name": "Bakery", "parent": food.id}, format="json").status_code == 201


@pytest.mark.serial  # migrates the shared test database back and forth
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_migration_0018_keeps_existing_categories_default():
    executor = MigrationExecutor(connection)
    before = [("ledger", "0017_group_kind")]
    executor.migrate(before)
    old = executor.loader.project_state(before).apps.get_model("ledger", "Category")
    # A row written before 058 outside the seed (none exist in production; ops check).
    old.objects.create(name="Written by hand", is_default=False)
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())
    assert not Category.objects.filter(is_default=False).exists()
    assert not Category.objects.filter(owner__isnull=False).exists()
    assert Category.objects.filter(name="Written by hand", is_default=True).exists()
