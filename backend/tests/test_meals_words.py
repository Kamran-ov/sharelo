"""096: the rules without a database: dates, names, and amounts as text."""

import json

import pytest

from pantry.models import PantryItem
from pantry.services.amounts import amount_text
from pantry.services.food_words import mentions, same_product
from pantry.services.typical import use_by
from tests.pantry_kit import day
from tests.shopping_kit import FIXTURES

USE_BY = json.loads((FIXTURES / "096_use_by.json").read_text())


@pytest.mark.parametrize("case", USE_BY, ids=lambda c: c["name"])
def test_the_date_of_a_pack_is_the_one_the_device_shows(case):
    days = {k: day(case[k]) for k in ("best_before", "since", "opened_on")}
    found = use_by(PantryItem(place=case["place"], **days), case["section"])
    wanted = case["expected"]
    assert (found and (found.date, found.estimate)) == (
        wanted and (day(wanted["date"]), wanted["estimate"])
    )


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("Eggs", "egg", True),
        ("Tomatoes", "tomato", True),
        ("Berries", "berry", True),
        ("Cherry tomatoes", "cherry tomato", True),
        ("CRÈME fraîche", "creme fraiche", True),
        ("Eggs", "Eggplant", False),
        ("Pepper", "Bell pepper", False),
        ("Pesce", "Pesca", False),  # fish and peach: only `mentions` may join them
        ("Oil", "Olive oil", False),
        ("", "", False),
    ],
)
def test_the_same_product_only_for_the_same_name(one, other, same):
    assert same_product(one, other) is same_product(other, one) is same


@pytest.mark.parametrize(
    ("text", "rule", "found"),
    [
        ("Walnuts, chopped", "nuts", True),
        ("hazelnut cream", "Nut", True),
        ("coconut", "nuts", True),  # too much, on purpose
        ("buttermilk", "milk", True),
        ("uova", "uovo", True),
        ("le noci", "noce", True),
        ("in 10 minutes", "nuts", False),
        ("nutmeg", "nuts", False),
        ("soy milk", "soy sauce", False),
        ("sauce of soy", "soy sauce", False),
        ("parmesan", "cheese", False),  # it knows words, not recipes
        ("anything", "", False),
        ("", "nuts", False),
    ],
)
def test_a_never_use_word_is_found_too_often_rather_than_too_seldom(text, rule, found):
    assert mentions(text, rule) is found


@pytest.mark.parametrize(
    ("milli", "unit", "text"),
    [
        (500_000, "g", "500 g"),
        (1_500_000, "g", "1.5 kg"),
        (1_000_000, "ml", "1 l"),
        (1_234_567, "ml", "1.234567 l"),
        (2_500, "piece", "2.5 pcs"),
        (12_000_000, "piece", "12000 pcs"),
        (1, "g", "0.001 g"),
        (None, "", ""),
    ],
)
def test_an_amount_as_text(milli, unit, text):
    assert amount_text(milli, unit) == text
