"""096 KEY 3: a "never use" product removes the meal. Too much is removed rather than too little."""

import pytest

from tests.ai_kit import ready
from tests.meals_kit import answers, ask_twice, favourite, ing, meal, read, request_of, rule, titles
from tests.pantry_kit import pack

pytestmark = pytest.mark.django_db


@pytest.fixture
def ann(world, claude):
    ready(world.a)
    pack(world.home, "p", "Penne")
    return world.login(world.a)


PLAIN = [meal("Plain penne", ing("pasta", "Penne")), meal("More penne", ing("pasta", "Penne"))]
PENNE = ing("pasta", "Penne")

# The rule, and a meal that must go.
REMOVED = {
    "capital letters": ("nuts", meal("Tried", PENNE, ing("NUTS"))),
    "the plural in the rule": ("nuts", meal("Tried", PENNE, ing("Nut"))),
    "the plural in the meal": ("Nut", meal("Tried", PENNE, ing("nuts"))),
    "two words": ("nuts", meal("Tried", PENNE, ing("pine nuts"))),
    "the end of a word": ("nuts", meal("Tried", PENNE, ing("Walnut"))),
    "berries": ("berry", meal("Tried", PENNE, ing("Berries"))),
    "the Italian plural": ("Uovo", meal("Tried", PENNE, ing("uova"))),
    "accents": ("Crème fraîche", meal("Tried", PENNE, ing("creme fraiche"))),
    "a rule of two words": ("soy sauce", meal("Tried", PENNE, ing("dark soy sauce"))),
    "only in the title": ("nuts", meal("Penne with walnuts", PENNE)),
    "only in a step": ("nuts", meal("Tried", PENNE, steps=["Put some walnuts on top."])),
}


@pytest.mark.parametrize("case", REMOVED)
def test_a_never_use_product_removes_the_meal(world, ann, claude, case):
    name, tried = REMOVED[case]
    answers(claude, [*PLAIN, tried])
    # The companion first: without the rule it is there.
    assert tried["title"] in titles(ask_twice(ann, world.home, buy=3))
    assert rule(ann, world.home, "never", name).status_code == 200
    shown = ask_twice(ann, world.home, buy=3)
    assert tried["title"] not in titles(shown)
    assert sorted(titles(shown)) == ["More penne", "Plain penne"]
    assert shown["round"]["left_out"]["never"] == [{"name": name, "meals": 1}]


def test_a_never_use_product_removes_the_meal_in_two_languages(world, ann, claude):
    """Claude says "walnuts" and points to our "Noci": our name is compared too."""
    pack(world.home, "q", "Noci")
    tried = meal("Tried", PENNE, ing("walnuts", 1))
    answers(claude, [*PLAIN, tried])
    assert "Tried" in titles(ask_twice(ann, world.home, buy=3))
    sent = {p["name"]: p["line"] for p in request_of(claude)["products"]}

    def reply_during_the_call(request):
        """The rule comes while Claude is asked, so the product was still sent."""
        from tests import ai_kit

        rule(ann, world.home, "never", "noci")
        pointing = {**tried, "ingredients": [{**PENNE, "line": sent["Penne"]}]}
        pointing["ingredients"].append(ing("walnuts", sent["Noci"]))
        plain = [{**m, "ingredients": [{**PENNE, "line": sent["Penne"]}]} for m in PLAIN]
        return ai_kit.message({"meals": [*plain, pointing]})

    claude.answers(reply_during_the_call)
    shown = ask_twice(ann, world.home, buy=3)
    assert sorted(titles(shown)) == ["More penne", "Plain penne"]
    assert shown["round"]["left_out"]["never"] == [{"name": "noci", "meals": 1}]


def test_the_known_gap_a_rule_in_another_language_without_a_line(world, ann, claude):
    """Pinned, not wanted: the page tells people to add their words in every language they use."""
    rule(ann, world.home, "never", "noci")
    answers(claude, [*PLAIN, meal("Tried", PENNE, ing("walnuts"))])
    assert "Tried" in titles(ask_twice(ann, world.home, buy=3))


STAYS = {
    "egg": meal("Tried", PENNE, ing("Eggplant")),
    "nuts": meal("Tried", PENNE, steps=["Boil for 10 minutes. Wait a minute."]),
    "oats": meal("Tried", PENNE, steps=["Coat the pan with oil."]),
    "pane": meal("Tried", PENNE, steps=["Heat the pan."]),
    "ice": meal("Tried", PENNE, steps=["Cut it into slices."]),
    "soy sauce": meal("Tried", PENNE, ing("Tomato sauce")),
}


@pytest.mark.parametrize("name", STAYS)
def test_ordinary_words_do_not_remove_a_meal(world, ann, claude, name):
    rule(ann, world.home, "never", name)
    answers(claude, [*PLAIN, STAYS[name]])
    assert "Tried" in titles(ask_twice(ann, world.home, buy=3))


def test_a_product_that_is_never_used_is_not_offered(world, ann, claude):
    pack(world.home, "q", "Walnuts")
    rule(ann, world.home, "never", "nuts")
    answers(claude, PLAIN)
    ask_twice(ann, world.home)
    assert [p["name"] for p in request_of(claude)["products"]] == ["Penne"]


def test_a_newer_rule_counts_for_favourites(world, ann, claude):
    answers(claude, PLAIN)
    for shown in ask_twice(ann, world.home)["round"]["meals"]:
        favourite(ann, world.home, shown["uid"])
    rule(ann, world.home, "never", "penne")
    found = read(ann, world.home)
    assert [(m["can_cook"], m["forbidden"]) for m in found["favourites"]] == [(False, "penne")] * 2
    rule(ann, world.home, "never", "penne", on=False)
    found = read(ann, world.home)
    assert [(m["can_cook"], m["forbidden"]) for m in found["favourites"]] == [(True, "")] * 2


# ---- the rules themselves ----


def test_rules_are_changed_one_word_at_a_time(world, ann):
    bea = world.login(world.b)
    assert read(ann, world.home)["basics"] == [
        *("Salt", "Pepper", "Oil", "Water", "Sugar", "Flour", "Vinegar"),
    ]
    # Two people who both saw the empty list.
    rule(ann, world.home, "never", "Peanuts")
    rule(bea, world.home, "never", " Shrimps ")
    rule(ann, world.home, "diet", "Vegetarian")
    rule(ann, world.home, "dislike", "Olives")
    rule(ann, world.home, "basic", "flour", on=False)
    rule(ann, world.home, "basic", "Soy sauce")
    shown = read(bea, world.home)
    assert (shown["never"], shown["diet"], shown["dislikes"]) == (
        ["Peanuts", "Shrimps"],
        ["Vegetarian"],
        ["Olives"],
    )
    assert shown["basics"] == ["Salt", "Pepper", "Oil", "Water", "Sugar", "Vinegar", "Soy sauce"]
    rule(ann, world.home, "basic", "Flour")
    rule(bea, world.home, "never", "PEANUTS", on=False)
    shown = read(ann, world.home)
    assert "Flour" in shown["basics"] and shown["never"] == ["Shrimps"]


def test_rules_have_limits(world, ann):
    from pantry.models import FoodRule

    for name, code in (("", "invalid_name"), ("x" * 101, "invalid_name")):
        answer = rule(ann, world.home, "never", name)
        assert (answer.status_code, answer.json()["code"]) == (400, code)
    assert rule(ann, world.home, "sometimes", "Nuts").status_code == 400
    FoodRule.objects.bulk_create(
        FoodRule(group=world.home, kind="never", name=f"P{n}", name_key=f"p{n}") for n in range(100)
    )
    full = rule(ann, world.home, "never", "One more")
    assert (full.status_code, full.json()["code"]) == (409, "too_many_rules")
    assert rule(ann, world.home, "never", "P7", on=False).status_code == 200
    assert rule(ann, world.home, "never", "One more").status_code == 200


def test_rules_are_seen_by_the_group_only(world, ann):
    rule(ann, world.home, "never", "Peanuts")
    assert world.login(world.c).get(f"/api/groups/{world.home.id}/meals/").status_code == 404
    assert "Peanuts" not in str(read(ann, world.rome))
    assert read(world.login(world.b), world.home)["never"] == ["Peanuts"]
