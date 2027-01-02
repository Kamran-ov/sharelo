"""096 KEY 2: nothing of another group gets into a meal, and no meal of another group is reached."""

import pytest

from ledger.services import groups
from pantry import models
from tests.ai_kit import ready
from tests.meals_kit import G500, answers, ask_twice, cooked, favourite, ing, meal, plan, read, url
from tests.pantry_kit import pack, pack_state
from tests.shopping_kit import uid

pytestmark = pytest.mark.django_db
SECRET = "Zqxsecret truffle"


@pytest.fixture
def cyds(world, claude):
    """Cyd's own group; Ann is not in it."""
    found = groups.create_group(world.c, "Cyd's", "EUR", as_main=True)
    ready(world.a, world.c)
    # Before Ann's pack, so that no number of hers can be the key of his.
    _ = [pack(found, x, "Filler") for x in "uvwxyz"]
    pack(found, "s", SECRET, **G500)
    pack(world.home, "p", "Penne", **G500)
    return found


PLAIN = meal("Plain penne", ing("pasta", "Penne"))


def test_a_pantry_line_of_another_group_is_missing(world, cyds, claude):
    ann = world.login(world.a)
    foreign = models.PantryItem.objects.get(uid=uid("s")).pk
    assert foreign > 1  # Ann's only product has line 1
    odd = meal("Foreign", ing("pasta", "Penne"), ing("mushroom", foreign))
    answers(claude, [PLAIN, {**PLAIN, "title": "Penne again"}, odd])
    answer = ask_twice(ann, world.home, buy=3)
    shown = next(m for m in answer["round"]["meals"] if m["title"] == "Foreign")
    assert [(i["name"], i["result"]) for i in shown["ingredients"]] == [
        ("Penne", "home"),
        ("mushroom", "missing"),
    ]
    assert shown["uses"] == [u for u in shown["uses"] if u["name"] == "Penne"]
    rows = str(list(models.Meal.objects.values()))
    ask_twice(ann, world.home, buy=3)
    for where in (str(answer), str(read(ann, world.home)), rows, str(claude.bodies)):
        assert SECRET not in where
    # The companion: in Cyd's group the same product is there.
    answers(claude, [meal("His", ing("mushroom", SECRET)), meal("His 2", ing("x", SECRET))])
    own = ask_twice(world.login(world.c), cyds)
    assert own["round"]["meals"][0]["ingredients"][0]["name"] == SECRET


def test_a_meal_of_another_group_is_not_found(world, cyds, claude):
    ann, cyd = world.login(world.a), world.login(world.c)
    answers(claude, [meal("His", ing("x", "Filler")), meal("His 2", ing("x", "Filler"))])
    his = ask_twice(cyd, cyds)["round"]["meals"][0]["uid"]
    missing = ann.patch(url(world.home, f"{uid('a')}/"), {"favourite": True}, format="json")
    assert missing.status_code == 404
    for group in (world.home, cyds):
        for answer in (
            favourite(ann, group, his),
            plan(ann, group, his),
            cooked(ann, group, his),
        ):
            assert (answer.status_code, answer.content) == (404, missing.content)
    assert models.Meal.objects.get(uid=his).favourite_at is None
    # The companion.
    assert favourite(cyd, cyds, his).status_code == 200
    assert plan(cyd, cyds, his).status_code == 200
    assert cooked(cyd, cyds, his).status_code == 200


def test_cooking_does_not_touch_a_pack_of_another_group(world, cyds, claude):
    ann = world.login(world.a)
    answers(claude, [PLAIN, {**PLAIN, "title": "Penne again"}])
    mine = ask_twice(ann, world.home)["round"]["meals"][0]["uid"]
    used = [{"packs": [uid("s")], "left": "none"}, {"packs": [uid("p")], "left": "none"}]
    assert cooked(ann, world.home, mine, *used).status_code == 200
    assert (pack_state("s"), pack_state("p")) == ("there", "used up")
