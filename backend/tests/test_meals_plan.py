"""096: a meal on a day keeps its products for itself."""

import uuid

import pytest

from pantry import models
from tests.ai_kit import ready
from tests.meals_kit import (
    G500,
    answers,
    ask_twice,
    cooked,
    ing,
    meal,
    plan,
    read,
    request_of,
    results,
    url,
)
from tests.pantry_kit import day, iso, pack

pytestmark = [pytest.mark.django_db, pytest.mark.calendar_matrix]


def penne(title: str, grams: int) -> dict:
    return meal(title, ing("pasta", "Penne", str(grams), "g"), ing("salt"))


@pytest.fixture
def ann(world, claude):
    ready(world.a)
    pack(world.home, "p", "Penne", place="cupboard", **G500)
    return world.login(world.a)


def asked(ann, world, claude, *meals: dict) -> dict[str, str]:
    """The ids of these meals, by their titles."""
    answers(claude, list(meals))
    return {m["title"]: m["uid"] for m in ask_twice(ann, world.home)["round"]["meals"]}


def planned(shown: dict) -> list[tuple[str, str, str]]:
    return [(p["day"], p["meal"]["title"], results(p["meal"])["pasta"]) for p in shown["plan"]]


def test_two_planned_meals_cannot_both_use_the_last_pasta(world, ann, claude):
    found = asked(ann, world, claude, penne("Carbonara", 500), penne("Pesto", 400))
    plan(ann, world.home, found["Pesto"], 3)
    shown = plan(ann, world.home, found["Carbonara"], 1).json()
    # The earlier one has it, whichever was planned first.
    assert planned(shown) == [(iso(1), "Carbonara", "home"), (iso(3), "Pesto", "kept")]
    [pasta, _] = shown["plan"][1]["meal"]["ingredients"]
    assert (pasta["kept_for"], pasta["lacks_milli"]) == ("Carbonara", 400_000)
    assert shown["plan"][1]["meal"]["can_cook"] is False
    assert shown["at_home"] == 0
    # Without the other one it has it again.
    [first, _] = shown["plan"]
    shown = ann.delete(url(world.home, f"plan/{first['uid']}/")).json()
    assert planned(shown) == [(iso(3), "Pesto", "home")]


def test_what_is_left_is_offered_for_the_next_question(world, ann, claude):
    pack(world.home, "r", "Rice", place="cupboard")
    with_rice = meal("Both", ing("pasta", "Penne", "300", "g"), ing("Rice", "Rice"))
    found = asked(ann, world, claude, with_rice, penne("Pesto", 400))
    shown = plan(ann, world.home, found["Both"], 2).json()
    # Rice has no amount, so nobody knows what would be left of it.
    assert shown["kept"] == [
        {"name": "Penne", "amount_milli": 300_000, "unit": "g"},
        {"name": "Rice", "amount_milli": None, "unit": ""},
    ]
    answers(claude, [penne("Small", 200), penne("Large", 201), penne("Small two", 100)])
    answer = ask_twice(ann, world.home)
    assert [(p["name"], p["amount"]) for p in request_of(claude)["products"]] == [
        ("Penne", "200 g")
    ]
    assert [m["title"] for m in answer["round"]["meals"]] == ["Small", "Small two"]


def test_a_planned_meal_does_not_take_from_itself(world, ann, claude):
    found = asked(ann, world, claude, penne("Carbonara", 500), penne("Pesto", 400))
    shown = plan(ann, world.home, found["Carbonara"], 0).json()
    by_title = {m["title"]: results(m)["pasta"] for m in shown["round"]["meals"]}
    assert by_title == {"Carbonara": "home", "Pesto": "kept"}


def test_days_of_the_plan(world, ann, claude):
    one = asked(ann, world, claude, penne("Carbonara", 500), penne("Pesto", 400))["Carbonara"]
    for wrong in (-1, 7):
        answer = plan(ann, world.home, one, wrong)
        assert (answer.status_code, answer.json()["code"]) == (400, "invalid_day")
    for good in (0, 6):
        assert plan(ann, world.home, one, good).status_code == 200


def test_a_day_that_is_over_keeps_nothing(world, ann, claude):
    found = asked(ann, world, claude, penne("Carbonara", 500), penne("Pesto", 400))
    plan(ann, world.home, found["Carbonara"], 0)
    models.PlannedMeal.objects.update(day=day(-1))
    shown = read(ann, world.home)
    assert (shown["at_home"], shown["kept"]) == (1, [])
    assert planned(shown) == [(iso(-1), "Carbonara", "home")]  # "Cooked?"
    models.PlannedMeal.objects.update(day=day(-8))
    assert read(ann, world.home)["plan"] == []


def test_the_same_id_moves_the_meal(world, ann, claude):
    one = asked(ann, world, claude, penne("Carbonara", 500), penne("Pesto", 400))["Carbonara"]
    uid = str(uuid.uuid4())
    _ = [plan(ann, world.home, one, d, uid) for d in (1, 1, 4)]
    assert [p["day"] for p in read(ann, world.home)["plan"]] == [iso(4)]


def test_a_cooked_meal_gives_its_products_free(world, ann, claude):
    found = asked(ann, world, claude, penne("Carbonara", 300), penne("Pesto", 400))
    plan(ann, world.home, found["Carbonara"], 1)
    used = {"packs": [pack_uid("p")], "amount_milli": 300_000, "unit": "g"}
    shown = cooked(ann, world.home, found["Carbonara"], used).json()["meals"]
    assert (shown["plan"], shown["kept"], shown["at_home"]) == ([], [], 1)


def pack_uid(letter: str) -> str:
    from tests.shopping_kit import uid

    return uid(letter)
