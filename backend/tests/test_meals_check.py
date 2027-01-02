"""096 KEY 1: what is not at home is missing, whatever the answer says. And the whole check."""

import pytest

from tests.ai_kit import ready
from tests.meals_kit import (
    G500,
    answers,
    ask,
    ask_twice,
    cooked,
    favourite,
    ing,
    meal,
    read,
    request_of,
    results,
    titles,
)
from tests.pantry_kit import iso, mark, pack

pytestmark = pytest.mark.django_db


@pytest.fixture
def ann(world, claude):
    ready(world.a)
    pack(world.home, "p", "Penne", place="cupboard", **G500)
    pack(world.home, "q", "Spinach", best_before=1)
    return world.login(world.a)


GOOD = meal("Penne with spinach", ing("pasta", "Penne", "300", "g"), ing("Spinach", "Spinach"))
PLAIN = meal("Plain penne", ing("pasta", "Penne", "200", "g"), ing("salt"))


# ---- KEY 1 ----

NOT_THERE = {
    "line 0": ing("Cream"),
    "a number that was not sent": ing("Cream", 99),
    "a negative number": ing("Cream", -1),
    "called a basic, but it is none here": ing("Soy sauce"),
}


@pytest.mark.parametrize("why", NOT_THERE)
def test_what_is_not_at_home_is_missing(world, ann, claude, why):
    wrong = NOT_THERE[why]
    odd = meal("Creamy penne", ing("pasta", "Penne", "300", "g"), wrong)
    answers(claude, [GOOD, odd, PLAIN])
    only_home = ask_twice(ann, world.home, buy=0)
    assert titles(only_home) == ["Penne with spinach", "Plain penne"]
    assert only_home["round"]["left_out"]["missing"] == 1
    shopping = ask_twice(ann, world.home, buy=3)
    assert "Creamy penne" in titles(shopping)
    [shown] = [m for m in shopping["round"]["meals"] if m["title"] == "Creamy penne"]
    assert results(shown) == {"pasta": "home", wrong["word"]: "missing"}
    assert shown["missing"] == 1


# ---- amounts ----


def one(ann, world, claude, *ingredients, buy: int = 3) -> dict:
    """The meal made of these, as it is shown."""
    answers(claude, [meal("Tried", *ingredients), GOOD, PLAIN])
    shown = ask_twice(ann, world.home, buy=buy)
    return next(m for m in shown["round"]["meals"] if m["title"] == "Tried")


@pytest.mark.parametrize(
    ("size", "unit", "result", "lacks"),
    [
        ("500", "g", "home", None),
        ("0.5", "kg", "home", None),
        ("500.001", "g", "short", 1),
        ("700", "g", "short", 200_000),
        ("2", "piece", "home", None),  # another family: nothing shows that it is too little
        ("", "none", "home", None),
        ("a lot", "g", "home", None),  # not an amount
    ],
)
def test_too_little_is_said_only_when_it_is_known(world, ann, claude, size, unit, result, lacks):
    [shown] = one(ann, world, claude, ing("pasta", "Penne", size, unit))["ingredients"]
    assert (shown["result"], shown["lacks_milli"]) == (result, lacks)
    assert shown["name"] == "Penne"


def test_packs_of_one_product_are_added_up(world, ann, claude):
    pack(world.home, "r", "penne", place="cupboard", **G500)
    shown = one(ann, world, claude, ing("pasta", "Penne", "700", "g"))
    assert results(shown) == {"pasta": "home"}
    assert request_of(claude)["products"][1]["amount"] == "1 kg"


def test_a_pack_without_an_amount_can_be_enough(world, ann, claude):
    pack(world.home, "r", "Penne", place="cupboard")
    assert results(one(ann, world, claude, ing("pasta", "Penne", "2", "kg"))) == {"pasta": "home"}


def test_one_product_twice_in_a_meal_is_added_up(world, ann, claude):
    first, second = ing("pasta", "Penne", "300", "g"), ing("more pasta", "Penne", "300", "g")
    shown = one(ann, world, claude, first, second)
    assert results(shown) == {"pasta": "short", "more pasta": "short"}
    assert [i["lacks_milli"] for i in shown["ingredients"]] == [100_000, None]
    assert shown["missing"] == 1  # one product to buy


# ---- basics, names ----


def test_basics_are_at_home_by_their_own_name_only(world, ann, claude):
    shown = one(ann, world, claude, ing("SALT"), ing("Bell pepper"), ing("Pepper"), ing("water"))
    assert results(shown) == {
        "SALT": "basic",
        "Bell pepper": "missing",
        "Pepper": "basic",
        "water": "basic",
    }


def test_a_product_is_found_by_its_name_without_a_number(world, ann, claude):
    pack(world.home, "r", "Eggs", place="fridge", amount_milli=6_000, unit="piece")
    shown = one(ann, world, claude, ing("egg", 0, "2", "piece"), ing("Eggplant"))
    assert results(shown) == {"egg": "home", "Eggplant": "missing"}


def test_our_name_is_shown_beside_the_word_of_the_answer(world, ann, claude):
    [shown] = one(ann, world, claude, ing("pasta", "Penne"))["ingredients"]
    assert (shown["name"], shown["word"]) == ("Penne", "pasta")


# ---- dates ----


def test_a_typed_date_that_is_past_is_left_out(world, ann, claude):
    pack(world.home, "r", "Yogurt", best_before=-1)
    pack(world.home, "s", "Cheese", best_before=0)
    answers(claude, [GOOD, PLAIN])
    shown = ask_twice(ann, world.home)
    assert shown["past"] == [{"name": "Yogurt", "best_before": iso(-1)}]
    assert [p["name"] for p in request_of(claude)["products"]] == ["Cheese", "Spinach", "Penne"]
    # By its name neither.
    assert results(one(ann, world, claude, ing("Yogurt"), ing("Cheese", "Cheese"))) == {
        "Yogurt": "missing",
        "Cheese": "home",
    }


def test_an_estimate_that_is_past_still_counts_and_is_not_use_soon(world, ann, claude):
    pack(world.home, "r", "Milk", since=-60)
    shown = one(ann, world, claude, ing("Milk", "Milk"))
    assert results(shown) == {"Milk": "home"}
    assert shown["soon"] == []


def test_use_soon_comes_first_and_gives_the_reason(world, ann, claude):
    pack(world.home, "r", "Cream", best_before=2)
    both = meal("Green cream penne", ing("x", "Spinach"), ing("y", "Cream"), ing("z", "Penne"))
    cream = meal("Cream penne", ing("y", "Cream"), ing("z", "Penne"))
    answers(claude, [PLAIN, cream, GOOD, both])
    shown = ask_twice(ann, world.home)
    assert titles(shown) == [
        "Green cream penne",
        "Penne with spinach",
        "Cream penne",
        "Plain penne",
    ]
    assert shown["round"]["meals"][0]["soon"] == [
        {"name": "Spinach", "date": iso(1), "estimate": False},
        {"name": "Cream", "date": iso(2), "estimate": False},
    ]


# ---- what else drops a meal ----


def test_a_meal_that_takes_longer_or_comes_twice_is_dropped(world, ann, claude):
    slow = {**GOOD, "title": "Slow penne", "minutes": 31}
    answers(claude, [GOOD, slow, {**GOOD, "title": "PENNE  with spinach"}, PLAIN])
    shown = ask_twice(ann, world.home, minutes=30)
    assert titles(shown) == ["Penne with spinach", "Plain penne"]
    assert (shown["round"]["left_out"]["time"], shown["round"]["left_out"]["same"]) == (1, 1)
    answers(claude, [GOOD, slow])
    assert "Slow penne" in titles(ask_twice(ann, world.home, minutes=None))


def test_at_most_three_things_to_buy(world, ann, claude):
    words = ["Cream", "Ham", "Basil", "Leek"]
    three = meal("Three", ing("pasta", "Penne"), *map(ing, words[:3]))
    four = meal("Four", ing("pasta", "Penne"), *map(ing, words))
    answers(claude, [GOOD, three, four])
    assert titles(ask_twice(ann, world.home, buy=3)) == ["Penne with spinach", "Three"]


def test_a_meal_with_too_many_ingredients_is_dropped_and_not_cut(world, ann, claude):
    """A missing product could be hidden in what was cut."""
    long = meal("Long", *[ing("pasta", "Penne")] * 25, ing("Cream"))
    fits = meal("Fits", *[ing("pasta", "Penne")] * 25)
    answers(claude, [GOOD, long, fits])
    assert titles(ask_twice(ann, world.home, buy=3)) == ["Penne with spinach", "Fits"]


def test_not_enough_at_home_gives_the_nearest_idea(world, ann, claude):
    far = meal("Far", ing("pasta", "Penne"), ing("Cream"), ing("Ham"))
    near = meal("Near", ing("pasta", "Penne"), ing("Cream"))
    answers(claude, [far, near], [GOOD, far])
    shown = ask_twice(ann, world.home)["round"]
    assert (shown["short"], shown["again"]) == (True, False)
    assert [(m["title"], m["nearest"]) for m in shown["meals"]] == [
        ("Penne with spinach", False),
        ("Near", True),
    ]
    # The companion: with enough ideas nothing else is added.
    answers(claude, [GOOD, PLAIN, near])
    shown = ask_twice(ann, world.home)["round"]
    assert (shown["short"], [m["nearest"] for m in shown["meals"]]) == (False, [False, False])


def test_the_verdict_follows_the_pantry(world, ann, claude):
    """Only the recipe is stored: what is at home is worked out at each read."""
    answers(claude, [GOOD, PLAIN])
    shown = ask_twice(ann, world.home)
    used = shown["round"]["meals"][0]
    cooked(ann, world.home, used["uid"], {"packs": [world_pack("q")], "left": "none"})
    now = next(m for m in read(ann, world.home)["round"]["meals"] if m["uid"] == used["uid"])
    assert results(now) == {"pasta": "home", "Spinach": "missing"}
    assert [i["name"] for i in now["ingredients"]] == ["Penne", "Spinach"]


def world_pack(letter: str) -> str:
    from tests.shopping_kit import uid

    return uid(letter)


def test_what_changed_during_the_call_counts(world, ann, claude):
    from pantry.models import PantryItem
    from tests.meals_kit import numbered

    def reply(request):
        import json

        from tests import ai_kit

        sent = json.loads(json.loads(request.content)["messages"][0]["content"][0]["text"])
        PantryItem.objects.filter(name="Spinach").delete()
        return ai_kit.message({"meals": numbered([GOOD, PLAIN, PLAIN], sent["products"])})

    claude.answers(reply)
    answer = ask(ann, world.home, buy=3).json()
    shown = next(m for m in answer["round"]["meals"] if m["title"] == "Penne with spinach")
    assert results(shown) == {"pasta": "home", "Spinach": "missing"}


# ---- favourites ----


def test_favourites_that_can_be_cooked_make_no_call(world, ann, claude, settings):
    creamy = meal("Creamy penne", ing("pasta", "Penne"), ing("Cream"))
    answers(claude, [GOOD, creamy])
    for shown in ask_twice(ann, world.home, buy=3)["round"]["meals"]:
        assert favourite(ann, world.home, shown["uid"]).status_code == 200
    before = len(claude.requests)
    settings.ANTHROPIC_API_KEY = ""
    for client in (ann, world.login(world.b)):  # Bea was never switched on
        found = {m["title"]: m["can_cook"] for m in read(client, world.home)["favourites"]}
        assert found == {"Penne with spinach": True, "Creamy penne": False}
    assert len(claude.requests) == before
    pack(world.home, "r", "Cream")
    assert all(m["can_cook"] for m in read(ann, world.home)["favourites"])


def test_what_is_marked_not_food_does_not_matter_here(world, ann, claude):
    """A pack in the pantry is food for the group, whatever its section says."""
    pack(world.home, "r", "Baking soda")
    mark(world.home, "Dish soap", food=False)
    answers(claude, [GOOD, PLAIN])
    ask_twice(ann, world.home)
    assert "Dish soap" not in [p["name"] for p in request_of(claude)["products"]]
