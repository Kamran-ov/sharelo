"""Name-based mapping reads the shipped tree only (058): a household's own "Groceries" never
changes what a Splitwise import (API or CSV) or the bank review picks."""

import pytest

from importers.banks import review
from ledger.models import Category, Expense, Group
from ledger.services import categories
from tests.test_importers_splitwise_csv_import import data, make_group, matched, prepare
from tests.test_importers_splitwise_import import casa, fake, run, usd_rate  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def other_household_groceries(db):
    """A child "Groceries" under another household's own root: the name stops being unique
    across all rows, so any mapper that still read every row would no longer pick the default."""
    elsewhere = Group.objects.create(name="Elsewhere", currency="EUR")
    shopping = categories.create_category(elsewhere.id, "Shopping")
    return categories.create_category(elsewhere.id, "Groceries", shopping.id)


def test_csv_import_maps_to_the_default_category_by_name(other_household_groceries):
    group, members = make_group("Alex", "Sam")
    pre = prepare(group, data("home.csv"), people=matched(members))
    default = Category.objects.get(is_default=True, name="Groceries")
    mapped = {r.category_id for r in pre.to_create if getattr(r, "description", "") == "Groceries"}
    assert mapped == {default.id}


def test_api_import_maps_to_the_default_category_by_name(
    other_household_groceries,
    casa,  # noqa: F811
    usd_rate,  # noqa: F811
    fake,  # noqa: F811
):
    group, a, b, c = casa
    run(group, (a, b, c))
    default = Category.objects.get(is_default=True, name="Groceries")
    row = Expense.objects.get(group=group, source="splitwise", external_id="1")
    assert row.category_id == default.id


def test_bank_review_offers_only_the_households_leaves(world, other_household_groceries):
    own = categories.create_category(world.home.id, "Bakery", world.groceries.parent_id)
    mine = {c.id for c in review.leaf_categories(world.home.id)}
    assert own.id in mine and world.groceries.id in mine
    assert other_household_groceries.id not in mine
    assert review.default_category().is_default
