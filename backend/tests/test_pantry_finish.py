"""094: what a finished shopping brings into the pantry, once (ADR 042)."""

import threading

import pytest
from django.db import connection

from pantry.models import PantryItem, Product, ShoppingItem
from tests.conftest import World
from tests.pantry_kit import arrival, at_home, day, finish, iso, mark, pack_state, url
from tests.shared_world import shared
from tests.shopping_kit import change, put, send, state_of
from tests.test_shopping_changes import outcome

pytestmark = pytest.mark.django_db
LITRE = {"amount_milli": 1_000_000, "unit": "ml"}
TWO = {"amount_milli": 2_000_000, "unit": "ml"}


@shared
def home():
    return World()


@pytest.fixture
def ann(home):
    client, member = home.login(home.a), home.member(home.a, home.home)
    return lambda *changes: send(client, home.home, member, *changes)


@pytest.fixture
def bea(home):
    client, member = home.login(home.b), home.member(home.b, home.home)
    return lambda *changes: send(client, home.home, member, *changes)


def packs() -> list[tuple]:
    return list(PantryItem.objects.order_by("id").values_list("name", "amount_milli", "unit"))


# ---- KEY 1 ----


def test_finishing_twice_brings_each_product_once(home, ann, bea):
    """Another phone: another change, other ids for the packs."""
    put(home.home, "a", "Milk", "ticked", **LITRE)
    put(home.home, "b", "Eggs", "ticked")
    mine = finish("a", "b", put=[arrival("p", "a", **LITRE), arrival("q", "b", name="Eggs")])
    theirs = finish("a", "b", put=[arrival("r", "a", **TWO), arrival("s", "b", name="Eggs")])
    once = [("Milk", 1_000_000, "ml"), ("Eggs", None, "")]
    assert at_home(ann(mine).json()["pantry"]) == once
    assert at_home(ann(mine).json()["pantry"]) == once  # the same request again
    assert at_home(bea(theirs).json()["pantry"]) == once
    assert packs() == once


def test_finishing_twice_the_second_brings_only_what_is_new(home, ann, bea):
    """Bea ticked one more litre, so her line says 3 l; one of them is at home already."""
    put(home.home, "a", "Milk", "ticked", **LITRE)
    put(home.home, "b", "Milk", "ticked", **TWO)
    ann(finish("a", put=[arrival("p", "a", **LITRE)]))
    bea(finish("a", "b", put=[arrival("q", "a", "b", amount_milli=3_000_000, unit="ml")]))
    assert packs() == [("Milk", 1_000_000, "ml"), ("Milk", 2_000_000, "ml")]


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.serial
def test_finishing_twice_at_the_same_moment_brings_each_product_once():
    world = World()
    put(world.home, "a", "Milk", "ticked", **LITRE)
    put(world.home, "b", "Eggs", "ticked")
    barrier, answers = threading.Barrier(4), []

    def run(person, letters: str):
        client, member = world.login(person), world.member(person, world.home)
        sent = finish(
            "a",
            "b",
            put=[arrival(letters[0], "a", **LITRE), arrival(letters[1], "b", name="Eggs")],
        )
        barrier.wait(timeout=10)
        answers.append(send(client, world.home, member, sent))
        connection.close()

    phones = [(world.a, "pq"), (world.b, "rs"), (world.a, "tu"), (world.b, "vw")]
    threads = [threading.Thread(target=run, args=p) for p in phones]
    _ = [t.start() for t in threads]
    _ = [t.join(20) for t in threads]
    assert [outcome(a) for a in answers] == [[("done", None)]] * 4
    assert packs() == [("Milk", 1_000_000, "ml"), ("Eggs", None, "")]


# ---- KEY 4 ----


def test_what_is_not_food_does_not_arrive_this_time_and_the_next(home, ann):
    for first, second in (("a", "p"), ("b", "q")):
        put(home.home, first, "Candle wax", "ticked")
        sent = [change("product", name="candle WAX", food=False)] if first == "a" else []
        # The second time this phone believes it is food, as if it had never heard of the mark.
        ann(*sent, finish(first, put=[arrival(second, first, name="Candle wax")]))
        assert (packs(), state_of(first)) == ([], "finished")


def test_what_is_not_food_by_the_other_phone_does_not_arrive(home, ann, bea):
    put(home.home, "a", "Candle wax", "ticked")
    bea(change("product", name="Candle wax", food=False))
    assert outcome(ann(finish("a", put=[arrival("p", "a", name="Candle wax")]))) == [("done", None)]
    assert packs() == []


def test_what_is_not_food_by_its_section_does_not_arrive_until_somebody_says_so(home, ann):
    for letter in ("a", "b"):
        put(home.home, letter, "Washing powder", "ticked")
    shown = ann(change("tick", "a")).json()["list"]["items"]
    assert [i["food"] for i in shown] == [False, False]
    ann(finish("a", put=[arrival("p", "a", name="Washing powder")]))
    assert packs() == []
    ann(
        change("product", name="Washing powder", food=True),
        finish("b", put=[arrival("q", "b", name="Washing powder")]),
    )
    assert packs() == [("Washing powder", None, "")]


# ---- the sheet ----


def test_a_line_comes_home_as_it_was_corrected(home, ann):
    put(home.home, "a", "Milk", "ticked", **LITRE)
    corrected = arrival("p", "a", name=" Oat  milk ", place="cupboard", best_before=iso(9), **TWO)
    shown = ann(finish("a", put=[corrected])).json()["pantry"]["items"]
    assert shown == [
        {
            "uid": shown[0]["uid"],
            "name": "Oat milk",
            **TWO,
            "little": False,
            "place": "cupboard",
            "best_before": iso(9),
            "since": iso(0),
            "opened_on": None,
            "touched_on": None,
            "section": "dairy",
        }
    ]
    assert home.login(home.b).get(url(home.home)).json()["items"] == shown


def test_what_is_left_out_is_finished_all_the_same(home, ann):
    put(home.home, "a", "Milk", "ticked")
    ann(finish("a"))
    assert (packs(), state_of("a")) == ([], "finished")


def test_the_app_of_093_finishes_without_a_pantry(home, ann):
    put(home.home, "a", "Milk", "ticked")
    assert outcome(ann(change("finish", "a"))) == [("done", None)]
    assert (packs(), state_of("a")) == ([], "finished")


def test_a_chosen_place_is_remembered_and_a_guessed_one_is_not(home, ann):
    put(home.home, "a", "Bread", "ticked")
    put(home.home, "b", "Milk", "ticked")
    sent = [arrival("p", "a", name="Bread", place="freezer"), arrival("q", "b")]
    ann(finish("a", "b", put=sent))
    put(home.home, "c", "bread")
    put(home.home, "d", "Milk")
    shown = home.login(home.b).get(f"/api/groups/{home.home.id}/shopping/").json()["items"]
    assert [i["place"] for i in shown] == ["freezer", "fridge"]
    assert list(Product.objects.values_list("name", "place")) == [("Bread", "freezer")]
    assert set(PantryItem.objects.values_list("place", flat=True)) == {"freezer", "fridge"}


BAD = {
    "no name": ({"name": " "}, "invalid_name"),
    "amount": ({"amount_milli": 5}, "invalid_amount"),
    "place": ({"place": "moon"}, "invalid_place"),
}


@pytest.mark.parametrize("why", BAD)
def test_a_refused_finish_changes_nothing(home, ann, why):
    over, code = BAD[why]
    put(home.home, "a", "Milk", "ticked")
    put(home.home, "b", "Eggs", "ticked")
    bad = {**arrival("q", "b", name="Eggs"), **over}
    assert outcome(ann(finish("a", "b", put=[arrival("p", "a"), bad]))) == [("refused", code)]
    assert (packs(), state_of("a"), state_of("b")) == ([], "ticked", "ticked")
    assert outcome(ann(finish("a", "b", put=[arrival("p", "a")]))) == [("done", None)]
    assert packs() == [("Milk", None, "")]


def test_a_pack_id_of_another_group_is_refused(home, ann):
    from tests.pantry_kit import pack

    pack(home.rome, "p")
    put(home.home, "a", "Milk", "ticked")
    assert outcome(ann(finish("a", put=[arrival("p", "a")]))) == [("refused", "client_id_used")]
    assert outcome(ann(finish("a", put=[arrival("q", "a")]))) == [("done", None)]


def test_an_offline_finish_keeps_the_day_it_was_done(home, ann):
    for letter, on, since in (("a", -3, -3), ("b", 1, 1), ("c", -61, 0), ("d", 2, 0)):
        put(home.home, letter, "Milk", "ticked")
        sent = {**finish(letter, put=[arrival(letter.upper(), letter)]), "on": iso(on)}
        ann(sent)
        assert PantryItem.objects.order_by("-id").first().since == day(since), on


# ---- an untick after it was finished ----


def test_an_untick_takes_the_pack_out_again(home, ann, bea):
    put(home.home, "a", "Milk", "ticked")
    ann(finish("a", put=[arrival("p", "a")]))
    answer = bea(change("untick", "a")).json()
    assert (state_of("a"), pack_state("p"), answer["pantry"]["items"]) == ("open", "removed", [])
    # Bought after all: it comes home again.
    ann(change("tick", "a"), finish("a", put=[arrival("q", "a")]))
    assert (pack_state("p"), pack_state("q")) == ("removed", "there")


def test_an_untick_leaves_a_pack_that_somebody_has_touched(home, ann, bea):
    """Also on the day it came in: a date alone could not tell the two apart."""
    put(home.home, "a", "Milk", "ticked")
    ann(finish("a", put=[arrival("p", "a")]), change("seen", "p", on=iso(0)))
    bea(change("untick", "a"))
    assert (state_of("a"), pack_state("p")) == ("open", "there")


def test_an_untick_of_one_of_two_rows_leaves_their_pack(home, ann, bea):
    for letter in ("a", "b"):
        put(home.home, letter, "Milk", "ticked", **LITRE)
    ann(finish("a", "b", put=[arrival("p", "a", "b", **TWO)]))
    bea(change("untick", "a"))
    assert pack_state("p") == "there"
    bea(change("untick", "b"))
    assert pack_state("p") == "removed"
    assert ShoppingItem.objects.filter(arrived_in__isnull=False).count() == 0


def test_a_product_that_is_marked_keeps_its_section(home, ann):
    mark(home.home, "Tofu", section="frozen")
    ann(change("product", name="tofu", always_have=True))
    product = Product.objects.get()
    assert (product.section, product.always_have, product.food) == ("frozen", True, None)
