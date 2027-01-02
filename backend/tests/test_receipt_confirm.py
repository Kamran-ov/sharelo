"""095 KEY 7: a receipt comes home once, and what a confirmed line does."""

import threading
import uuid

import pytest
from django.db import connection

from pantry.models import PantryItem, Product
from tests import ai_kit
from tests.ai_kit import line, message, ready, receipt, send_photo
from tests.conftest import World
from tests.pantry_kit import arrival, finish, iso, mark, pack
from tests.shopping_kit import change, put, send, state_of, uid

pytestmark = pytest.mark.django_db
LITRE = {"amount_milli": 1_000_000, "unit": "ml"}


def packs() -> list[tuple]:
    return list(PantryItem.objects.order_by("id").values_list("name", "amount_milli", "unit"))


def entry(name: str, *rows: str, **values) -> dict:
    """A line of the review screen; `rows` are those of the list it takes."""
    return {"item": str(uuid.uuid4()), "items": [uid(r) for r in rows], "name": name, **values}


def confirm(client, group, reading: str, *entries: dict, done=()):
    body = {"on": iso(0), "put": list(entries), "finish": [uid(r) for r in done]}
    return client.post(ai_kit.confirm_url(group, reading), body, format="json")


@pytest.fixture
def ann(world, claude):
    ready(world.a)
    return world.login(world.a)


@pytest.fixture
def bea(world):
    return world.login(world.b)


@pytest.fixture
def reading(world, ann) -> str:
    return send_photo(ann, world.home).json()["uid"]


# ---- KEY 7 ----


def test_a_receipt_comes_home_once(world, ann, bea, reading):
    first = confirm(ann, world.home, reading, entry("Milk", **LITRE), entry("Basil"))
    assert (first.status_code, first.json()["already"]) == (200, False)
    once = [("Milk", 1_000_000, "ml"), ("Basil", None, "")]
    assert packs() == once
    # The same person again, the other phone with other ids and another correction.
    for client in (ann, bea):
        again = confirm(client, world.home, reading, entry("Oat milk", **LITRE), entry("Basil"))
        assert (again.status_code, again.json()["already"]) == (200, True)
        assert [p["name"] for p in again.json()["pantry"]["items"]] == ["Milk", "Basil"]
    assert packs() == once


def test_a_receipt_comes_home_once_also_when_its_lines_are_gone(world, ann, reading):
    from pantry.models import ReceiptReading

    confirm(ann, world.home, reading, entry("Milk"))
    ReceiptReading.objects.update(lines=None, total_cents=None, currency="")
    shown = send_photo(ann, world.home).json()
    assert (shown["uid"], shown["already"], shown["lines"]) == (reading, True, [])
    assert confirm(ann, world.home, reading, entry("Milk")).json()["already"] is True
    assert packs() == [("Milk", None, "")]


def test_a_receipt_comes_home_once_what_the_other_phone_finished(world, ann, bea, reading):
    """Bea finishes the shopping while Ann looks at the review screen."""
    put(world.home, "a", "Milk", "ticked", **LITRE)
    member = world.member(world.b, world.home)
    send(bea, world.home, member, finish("a", put=[arrival("p", "a", **LITRE)]))
    confirm(ann, world.home, reading, entry("Milk", "a", **LITRE), entry("Basil"))
    assert packs() == [("Milk", 1_000_000, "ml"), ("Basil", None, "")]


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.serial
def test_a_receipt_comes_home_once_from_two_phones_at_the_same_moment(claude):
    world = World()
    ready(world.a)
    reading = send_photo(world.login(world.a), world.home).json()["uid"]
    barrier, answers = threading.Barrier(4), []

    def run(person):
        client = world.login(person)
        barrier.wait(timeout=10)
        answers.append(confirm(client, world.home, reading, entry("Milk")).json()["already"])
        connection.close()

    threads = [threading.Thread(target=run, args=(p,)) for p in (world.a, world.b) * 2]
    _ = [t.start() for t in threads]
    _ = [t.join(20) for t in threads]
    assert sorted(answers) == [False, True, True, True]
    assert packs() == [("Milk", None, "")]


# ---- what a line does ----


def test_a_line_takes_its_rows_off_the_list(world, ann, reading):
    put(world.home, "a", "Milk", "ticked", amount_milli=500_000, unit="ml")
    put(world.home, "b", "Bread", "ticked")
    put(world.home, "c", "Eggs", "ticked")
    answer = confirm(
        ann, world.home, reading, entry("Milk", "a", **LITRE), entry("Bread", "b"), done="c"
    ).json()
    assert [state_of(x) for x in "abc"] == ["finished"] * 3
    # The receipt's amount counts; eggs were finished without going home.
    assert packs() == [("Milk", 1_000_000, "ml"), ("Bread", None, "")]
    assert answer["list"]["items"] == []


def test_a_line_without_an_amount_has_the_one_of_the_list(world, ann, reading):
    put(world.home, "a", "Milk", "ticked", **LITRE)
    confirm(ann, world.home, reading, entry("Milk", "a"))
    assert packs() == [("Milk", 1_000_000, "ml")]


def test_a_tick_that_has_not_arrived_yet_does_not_matter(world, ann, reading):
    put(world.home, "a", "Milk")
    confirm(ann, world.home, reading, entry("Milk", "a"), entry("Salt", "z"))
    # "z" is a row that so far only the phone knows.
    assert (state_of("a"), packs()) == ("finished", [("Milk", None, ""), ("Salt", None, "")])


def test_only_what_the_group_marked_stays_out(world, ann, reading):
    mark(world.home, "Candle wax", food=False)
    confirm(
        ann,
        world.home,
        reading,
        entry("Candle wax"),
        entry("Washing powder"),  # its section says "not food", the person says otherwise
    )
    assert packs() == [("Washing powder", None, "")]


def test_it_is_food_is_remembered(world, ann, reading):
    mark(world.home, "Candle wax", food=False)
    confirm(ann, world.home, reading, entry("Candle wax", food=True))
    assert packs() == [("Candle wax", None, "")]
    assert Product.objects.get().food is True


def test_a_full_pantry_refuses_the_whole(world, ann, reading, monkeypatch):
    from pantry.services import pantry

    put(world.home, "a", "Milk", "ticked")
    pack(world.home, "p", "Rice")
    monkeypatch.setattr(pantry, "MAX_PACKS", 2)
    full = confirm(ann, world.home, reading, entry("Milk", "a"), entry("Salt"))
    assert (full.status_code, full.json()["code"]) == (400, "pantry_full")
    assert (packs(), state_of("a")) == ([("Rice", None, "")], "ticked")
    # Nothing is used up by the refusal: with fewer lines it works.
    assert confirm(ann, world.home, reading, entry("Milk", "a")).json()["already"] is False
    assert packs() == [("Rice", None, ""), ("Milk", None, "")]


@pytest.mark.parametrize(
    ("bad", "code"),
    [
        ({"name": " "}, "invalid_name"),
        ({"amount_milli": 5}, "invalid_amount"),
        ({"place": "moon"}, "invalid_place"),
    ],
)
def test_a_bad_line_refuses_the_whole(world, ann, reading, bad, code):
    answer = confirm(ann, world.home, reading, entry("Salt"), {**entry("Milk"), **bad})
    assert (answer.status_code, answer.json()["code"]) == (400, code)
    assert packs() == []
    assert confirm(ann, world.home, reading, entry("Salt")).status_code == 200


def test_the_changes_route_does_not_take_a_receipt(world, ann):
    """It is made by the server only, or a device could send one that nobody has read."""
    member = world.member(world.a, world.home)
    answer = send(ann, world.home, member, change("receipt", "a"))
    assert answer.status_code == 400


# ---- what is remembered ----


def test_a_corrected_name_is_used_next_time_in_this_group_only(world, ann, claude, reading):
    from ledger.services import groups

    cyds = groups.create_group(world.c, "Cyd's", "EUR", as_main=True)
    ready(world.c)
    # Line 2 is "BASILICO", read as "Basil" and unsure.
    confirm(ann, world.home, reading, entry("Thai basil", line=2), entry("Milk", line=0))
    claude.answers(message(receipt([line("Basil", "Basilico", sure=False), line("Milk")])))
    from tests.receipts_kit import photo

    claude.requests.clear()
    next_time = send_photo(ann, world.home, photo(1000, 1300)).json()["lines"]
    assert [(x["name"], x["sure"]) for x in next_time] == [("Thai basil", True), ("Milk", True)]
    elsewhere = send_photo(world.login(world.c), cyds, photo(1000, 1300)).json()["lines"]
    assert [(x["name"], x["sure"]) for x in elsewhere] == [("Basil", False), ("Milk", True)]
    assert "BASILICO" not in claude.requests[0].content.decode().upper()
