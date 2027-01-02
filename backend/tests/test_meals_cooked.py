"""096 KEY 4: "We cooked this" lowers the pantry once. And what it does to each pack."""

import threading

import pytest
from django.db import connection

from pantry import models
from tests.ai_kit import ready
from tests.conftest import World
from tests.meals_kit import G500, answers, ask_twice, cooked, ing, meal, plan, read
from tests.pantry_kit import mark, pack, pack_state
from tests.shopping_kit import uid

pytestmark = pytest.mark.django_db
KILO = {"amount_milli": 1_000_000, "unit": "g"}


def grams(n: int, *letters: str) -> dict:
    return {"packs": [uid(x) for x in letters], "amount_milli": n * 1000, "unit": "g"}


def left(letter: str) -> int | None:
    return models.PantryItem.all_objects.get(uid=uid(letter)).amount_milli


def penne(world, claude, **over) -> str:
    """A meal with 300 g of our penne: its id."""
    ready(world.a)
    answers(
        claude,
        [meal(t, ing("pasta", "Penne", "300", "g")) for t in ("Plain penne", "More penne")],
    )
    return ask_twice(world.login(world.a), world.home, **over)["round"]["meals"][0]["uid"]


@pytest.fixture
def one(world, claude) -> str:
    pack(world.home, "p", "Penne", place="cupboard", **KILO)
    return penne(world, claude)


# ---- KEY 4 ----


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.serial
def test_cooking_lowers_the_pantry_once_from_two_phones_at_the_same_moment(claude):
    world = World()
    pack(world.home, "p", "Penne", place="cupboard", **KILO)
    one = penne(world, claude)
    start = threading.Barrier(2)
    found = []

    def run(profile):
        client = world.login(profile)
        start.wait(timeout=20)
        answer = cooked(client, world.home, one, grams(300, "p"))
        found.append((answer.status_code, answer.json().get("already")))
        connection.close()

    threads = [threading.Thread(target=run, args=(p,)) for p in (world.a, world.b)]
    _ = [t.start() for t in threads]
    _ = [t.join(30) for t in threads]
    assert sorted(found) == [(200, False), (200, True)]
    assert left("p") == 700_000
    assert models.Meal.objects.get(uid=one).times_cooked == 1


def test_cooking_lowers_the_pantry_once(world, one):
    ann, bea = world.login(world.a), world.login(world.b)
    first = cooked(ann, world.home, one, grams(300, "p")).json()
    assert (first["already"], left("p")) == (False, 700_000)
    # The same phone again, and the other one, whose screen was opened before.
    for client in (ann, bea):
        again = cooked(client, world.home, one, grams(400, "p")).json()
        assert (again["already"], left("p")) == (True, 700_000)
    # The companion: cooked again, with the number both phones see now.
    [shown] = [m for m in read(bea, world.home)["round"]["meals"] if m["uid"] == one]
    assert shown["times_cooked"] == 1
    second = cooked(bea, world.home, one, grams(300, "p"), after=1).json()
    assert (second["already"], left("p")) == (False, 400_000)


def test_a_screen_from_days_ago_can_be_opened_again(world, one):
    """ "Already" comes with the current number; with it the second cooking counts."""
    ann, bea = world.login(world.a), world.login(world.b)
    cooked(ann, world.home, one, grams(300, "p"))
    old = cooked(bea, world.home, one, grams(300, "p")).json()
    [shown] = [m for m in old["meals"]["round"]["meals"] if m["uid"] == one]
    assert (old["already"], shown["times_cooked"]) == (True, 1)
    new = cooked(bea, world.home, one, grams(300, "p"), after=shown["times_cooked"]).json()
    assert (new["already"], left("p")) == (False, 400_000)


def test_a_number_from_the_future_is_refused(world, one):
    answer = cooked(world.login(world.a), world.home, one, grams(300, "p"), after=1)
    assert (answer.status_code, answer.json()["code"]) == (409, "other_number")
    assert left("p") == 1_000_000


# ---- what it does ----


def test_what_was_used_is_taken_from_what_is_there_now(world, one):
    """Somebody took 200 g while the screen was open: they stay taken."""
    models.PantryItem.objects.filter(uid=uid("p")).update(amount_milli=800_000)
    cooked(world.login(world.a), world.home, one, grams(300, "p"))
    assert left("p") == 500_000


def test_more_than_there_is_uses_it_up(world, one):
    models.PantryItem.objects.filter(uid=uid("p")).update(amount_milli=200_000)
    cooked(world.login(world.a), world.home, one, grams(300, "p"))
    assert pack_state("p") == "used up"


def test_opened_packs_first_then_the_date_then_the_oldest(world, claude):
    cupboard = {"place": "cupboard", **G500}
    pack(world.home, "p", "Penne", **cupboard)
    pack(world.home, "q", "Penne", best_before=5, **cupboard)
    pack(world.home, "r", "Penne", opened_on=0, **cupboard)
    one, ann = penne(world, claude), world.login(world.a)
    every = ("p", "q", "r")
    cooked(ann, world.home, one, grams(600, *every))
    assert [pack_state(x) for x in every] == ["there", "there", "used up"]
    assert [left(x) for x in ("p", "q")] == [500_000, 400_000]
    cooked(ann, world.home, one, grams(500, *every), after=1)
    assert (pack_state("q"), left("p")) == ("used up", 400_000)


def test_without_an_amount_a_person_says_what_is_left(world, claude):
    pack(world.home, "p", "Penne")
    pack(world.home, "q", "Rice")
    pack(world.home, "r", "Oil")
    one = penne(world, claude)
    used = [{"packs": [uid("p")], "left": "none"}, {"packs": [uid("q")], "left": "little"}]
    cooked(world.login(world.a), world.home, one, *used)
    assert [pack_state(x) for x in "pqr"] == ["used up", "there", "there"]
    assert [models.PantryItem.all_objects.get(uid=uid(x)).little for x in "qr"] == [True, False]


def test_an_always_have_product_goes_on_the_list(world, one):
    mark(world.home, "Penne", always_have=True)
    ann = world.login(world.a)
    cooked(ann, world.home, one, grams(300, "p"))
    assert not models.ShoppingItem.objects.exists()
    answer = cooked(ann, world.home, one, grams(700, "p"), after=1).json()
    assert [r["name"] for r in answer["list"]["items"]] == ["Penne"]
    assert answer["pantry"]["items"] == []


def test_the_earliest_plan_of_the_meal_is_done(world, one):
    ann = world.login(world.a)
    _ = [plan(ann, world.home, one, day) for day in (4, 2)]
    cooked(ann, world.home, one, grams(300, "p"))
    assert [p.cooked_at is None for p in models.PlannedMeal.objects.order_by("day")] == [
        False,
        True,
    ]
    assert len(read(ann, world.home)["plan"]) == 1
    meal_row = models.Meal.objects.get(uid=one)
    assert meal_row.last_cooked_on is not None


@pytest.mark.parametrize(
    "used",
    [
        {"amount_milli": 0, "unit": "g"},
        {"amount_milli": 5, "unit": "stone"},
        {"left": "all"},
        {},
        {"amount_milli": 5, "unit": "g", "left": "none"},
    ],
)
def test_a_wrong_amount_changes_nothing(world, one, used):
    answer = cooked(world.login(world.a), world.home, one, {"packs": [uid("p")], **used})
    assert answer.status_code == 400
    assert (left("p"), models.Meal.objects.get(uid=one).times_cooked) == (1_000_000, 0)


def test_a_device_cannot_send_this_kind_of_change(world, one):
    from tests.shopping_kit import change, send

    sent = change("cooked", "p", on="2027-01-02")
    member = world.member(world.a, world.home)
    assert send(world.login(world.a), world.home, member, sent).status_code == 400
