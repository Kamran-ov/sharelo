"""094: what each change does to what is at home, once, whatever happened meanwhile (ADR 042)."""

import threading
import uuid

import pytest
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from pantry.models import PantryItem, Product, ShoppingChange, ShoppingItem
from pantry.services.names import name_key
from tests.conftest import World
from tests.pantry_kit import (
    CASES,
    DAYS,
    arrival,
    finish,
    iso,
    mark,
    pack,
    pack_state,
    typed,
    used_up,
)
from tests.shared_world import shared
from tests.shopping_kit import change, put, rows, send, state_of, uid
from tests.test_shopping_changes import fill, outcome

pytestmark = pytest.mark.django_db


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


def relist(*packs: str, item: str) -> dict:
    return change("relist", *packs, item=uid(item))


def listed() -> list[str]:
    """Every row of the list there ever was."""
    return list(ShoppingItem.all_objects.order_by("id").values_list("name", flat=True))


# ---- KEY 3 ----


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.serial
@pytest.mark.parametrize("always", [True, False], ids=["always have", "the offer"])
def test_used_up_on_both_phones_at_the_same_moment_lists_it_once(always):
    world = World()
    pack(world.home, "p")
    if always:
        mark(world.home, "Milk", always_have=True)
    barrier, answers = threading.Barrier(4), []

    def run(person, item: str):
        client, member = world.login(person), world.member(person, world.home)
        sent = [used_up("p", item=item)]
        if not always:
            sent.append(relist("p", item=item))
        barrier.wait(timeout=10)
        answers.append(send(client, world.home, member, *sent))
        connection.close()

    phones = [(world.a, "a"), (world.b, "b"), (world.a, "c"), (world.b, "d")]
    threads = [threading.Thread(target=run, args=p) for p in phones]
    _ = [t.start() for t in threads]
    _ = [t.join(20) for t in threads]
    assert [a.status_code for a in answers] == [200] * 4
    assert (listed(), pack_state("p")) == (["Milk"], "used up")


@pytest.mark.parametrize("always", [True, False], ids=["always have", "the offer"])
@pytest.mark.parametrize("into", [True, False], ids=["into the pantry", "left out"])
def test_used_up_on_a_late_second_phone_does_not_list_what_was_bought_again(
    home, ann, bea, always, into
):
    """ "Left out": no other pack is there that could hide a second listing."""
    pack(home.home, "p")
    if always:
        mark(home.home, "Milk", always_have=True)
    ann(used_up("p", item="a"), *([] if always else [relist("p", item="a")]))
    assert listed() == ["Milk"]
    ann(change("tick", "a"), finish("a", put=[arrival("q", "a")] if into else []))
    bea(used_up("p", item="b"), *([] if always else [relist("p", item="b")]))
    assert listed() == ["Milk"]
    assert PantryItem.objects.count() == into


def test_used_up_two_packs_list_the_product_once(home, ann, bea):
    pack(home.home, "p")
    pack(home.home, "q", "milk")
    ann(used_up("p", item="a"), relist("p", item="a"))
    bea(used_up("q", item="b"), relist("q", item="b"))
    assert listed() == ["Milk"]


# ---- back on the list ----


def test_always_have_goes_on_the_list_only_with_the_last_pack(home, ann):
    mark(home.home, "Milk", always_have=True)
    for letter in ("p", "q", "r"):
        pack(home.home, letter, amount_milli=500_000, unit="ml")
    ann(change("pantry_remove", "r"), used_up("p", item="a"))
    assert listed() == []
    answer = ann(used_up("q", item="b")).json()
    assert rows(answer["list"]) == [("Milk", None, "", False)]  # by name only


def test_a_removed_pack_lists_nothing_and_an_ordinary_one_neither(home, ann):
    mark(home.home, "Milk", always_have=True)
    pack(home.home, "p")
    pack(home.home, "q", "Eggs")
    ann(change("pantry_remove", "p"), used_up("q", item="a"))
    assert (listed(), pack_state("p"), pack_state("q")) == ([], "removed", "used up")


@pytest.mark.parametrize("state", ["open", "ticked"])
def test_a_product_on_the_list_is_not_doubled(home, ann, state):
    mark(home.home, "Milk", always_have=True)
    pack(home.home, "p")
    put(home.home, "a", "MILK", state)
    ann(used_up("p", item="b"), relist("p", item="c"))
    assert listed() == ["MILK"]


def test_undo_takes_both_back_and_it_can_be_used_up_again(home, ann):
    mark(home.home, "Milk", always_have=True)
    pack(home.home, "p")
    ann(used_up("p", item="a"))
    ann(change("back", "p"), change("remove", "a"))
    assert (pack_state("p"), state_of("a")) == ("there", "removed")
    ann(used_up("p", item="b"))
    assert state_of("b") == "open"


def test_a_pack_that_somebody_brought_back_is_not_listed(home, ann, bea):
    pack(home.home, "p")
    ann(used_up("p", item="a"))
    bea(change("back", "p"))
    ann(relist("p", item="a"))
    assert listed() == []


def test_used_up_is_never_refused_by_a_full_list(home, ann):
    mark(home.home, "Milk", always_have=True)
    pack(home.home, "p")
    fill(home.home, 300)
    assert outcome(ann(used_up("p", item="a"))) == [("done", None)]
    assert state_of("a") == "open"


def test_a_row_id_of_another_group_is_refused_for_the_list(home, ann):
    pack(home.home, "p")
    put(home.rome, "a")
    answer = ann(used_up("p", item="a"), used_up("p", item="b"), relist("p", item="a"))
    assert [c for _, c in outcome(answer)] == ["client_id_used", None, "client_id_used"]


# ---- every change, whatever the pack is now ----


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_cases_the_device_predicts(home, ann, case):
    """`lib/pantry.test.ts` runs the same file against the device's own prediction."""
    for r in case.get("rows", []):
        values = {k: v for k, v in r.items() if k in ("amount_milli", "unit")}
        put(home.home, r["uid"], r["name"], "ticked" if r.get("ticked") else "open", **values)
    for p in case.get("packs", []):
        pack(home.home, p["uid"], **{k: v for k, v in p.items() if k != "uid"})
    for p in case.get("products_before", []):
        mark(home.home, **p)
    sent = [_sendable(c) for c in case["changes"]]
    answer = ann(*sent)
    assert [r for r, _ in outcome(answer)] == case["results"]
    got = answer.json()
    blank = {"amount_milli": None, "unit": "", "ticked": False}
    assert [{k: r[k] for k in ("uid", "name", *blank)} for r in got["list"]["items"]] == [
        {**blank, **r, "uid": uid(r["uid"])} for r in case.get("list", [])
    ]
    plain = {**blank, "little": False, "place": "fridge", "since": 0}
    plain |= {"best_before": None, "opened_on": None, "touched_on": None}
    del plain["ticked"]
    wanted = [{**plain, **p, "uid": uid(p["uid"])} for p in case["pantry"]]
    for p, w in zip(got["pantry"]["items"], wanted, strict=True):
        w |= {k: iso(w[k]) for k in DAYS}
        assert {k: p[k] for k in w} == w
    assert got["pantry"]["products"] == case.get("products", [])


def _sendable(c: dict) -> dict:
    c = {k: iso(v) if k in ("on", *DAYS) else v for k, v in c.items()}
    if "put" in c:
        c["put"] = [_sendable(a) for a in c["put"]]
    if "item" in c:
        c["item"] = uid(c["item"])
    if "items" in c:
        c["items"] = [uid(x) for x in c["items"]]
    return {"id": str(uuid.uuid4()), **c} if "type" in c else c


STATES = ("there", "used up", "removed")
# kind → what it makes of each of the STATES, in that order
BECOMES = {
    "used_up": ("used up", "used up", "removed"),
    "back": ("there", "there", "there"),
    "left": ("there", "used up", "removed"),
    "opened": ("there", "used up", "removed"),
    "seen": ("there", "used up", "removed"),
    "pantry_edit": ("there", "used up", "removed"),
    "pantry_remove": ("removed", "used up", "removed"),
    "relist": ("there", "used up", "removed"),
}
VALUES = {
    "used_up": {"item": uid("x")},
    "relist": {"item": uid("x")},
    "left": {"little": True},
    "opened": {"opened_on": "2026-12-01"},
    "pantry_edit": {"name": "Cream"},
}


@pytest.mark.parametrize("kind", BECOMES)
@pytest.mark.parametrize("state", STATES)
def test_every_change_in_every_state(home, ann, kind, state):
    pack(home.home, "p", state=state)
    found_nothing = kind == "pantry_edit" and state != "there"
    sent = change(kind, "p", **VALUES.get(kind, {}))
    assert outcome(ann(sent)) == [("gone" if found_nothing else "done", None)]
    assert pack_state("p") == BECOMES[kind][STATES.index(state)]
    after = PantryItem.all_objects.get()
    untouched = state != "there" or kind in ("back", "relist")
    assert (after.touched_on is None) == untouched
    assert after.name == ("Cream" if kind == "pantry_edit" and not found_nothing else "Milk")
    assert listed() == (["Milk"] if (kind, state) == ("relist", "used up") else [])


@pytest.mark.parametrize("kind", BECOMES)
def test_a_pack_of_another_group_is_like_an_unknown_one(home, ann, kind):
    pack(home.rome, "p")
    before = PantryItem.all_objects.values().get()
    values = VALUES.get(kind, {})
    theirs = outcome(ann(change(kind, "p", **values)))
    assert theirs == outcome(ann(change(kind, "z", **values)))
    assert PantryItem.all_objects.values().get() == before
    assert listed() == []


# kind → the change, what somebody else does then, and what must stay
REPEATS = {
    "put": (lambda: typed("n"), lambda: change("pantry_remove", "n"), {"deleted_at": False}),
    "used_up": (lambda: used_up("p", item="x"), lambda: change("back", "p"), {"used_up_at": True}),
    "back": (
        lambda: change("back", "p"),
        lambda: used_up("p", item="x"),
        {"used_up_at": False},
    ),
    "left": (
        lambda: change("left", "p", little=True),
        lambda: change("left", "p", little=False),
        {"little": False},
    ),
    "opened": (
        lambda: change("opened", "p", opened_on=iso(0)),
        lambda: change("opened", "p", opened_on=None),
        {"opened_on": True},
    ),
    "pantry_edit": (
        lambda: change("pantry_edit", "p", name="Cream"),
        lambda: change("pantry_edit", "p", name="Soy"),
        {"name": "Soy"},
    ),
    "pantry_remove": (
        lambda: change("pantry_remove", "p"),
        lambda: change("back", "p"),
        {"deleted_at": True},
    ),
    "relist": (
        lambda: relist("u", item="x"),
        lambda: change("remove", "x"),
        {},
    ),
}


@pytest.mark.parametrize("kind", REPEATS)
def test_a_repeated_change_does_nothing(home, ann, bea, kind):
    pack(home.home, "p")
    pack(home.home, "u", "Eggs", "used up")
    make, theirs, stays = REPEATS[kind]
    mine = make()
    assert outcome(ann(mine)) == [("done", None)]
    assert outcome(bea(theirs())) == [("done", None)]

    def everything():
        models = (PantryItem, ShoppingItem)
        return [list(m.all_objects.order_by("pk").values()) for m in models]

    before = everything()
    assert outcome(ann(mine)) == [("done", None)]
    assert everything() == before
    row = PantryItem.all_objects.get(uid=uid("n" if kind == "put" else "p"))
    for field, value in stays.items():  # the second person's word, so the repeat had a chance
        now = getattr(row, field)
        assert (now is None) == value if field.endswith(("_at", "_on")) else now == value


def test_halving_twice_from_the_same_view_leaves_half(home, ann, bea):
    pack(home.home, "p", amount_milli=2_000_000, unit="ml")
    for person in (ann, bea):
        person(change("left", "p", amount_milli=1_000_000, unit="ml"))
    assert PantryItem.objects.get().amount_milli == 1_000_000


# ---- refusals ----

BAD = {
    "no name": ({"name": " "}, "invalid_name"),
    "long name": ({"name": "x" * 101}, "invalid_name"),
    "zero": ({"amount_milli": 0, "unit": "g"}, "invalid_amount"),
    "no unit": ({"amount_milli": 5}, "invalid_amount"),
    "unknown place": ({"place": "moon"}, "invalid_place"),
    "not food": ({"name": "SOAP"}, "not_food"),
}


@pytest.mark.parametrize("why", BAD)
def test_a_refused_change_writes_nothing_and_stops_no_other(home, ann, why):
    over, code = BAD[why]
    mark(home.home, "Soap", food=False)
    pack(home.home, "q", "Salt")
    answer = ann(
        typed("p", **{"name": "Rice", **over}),
        change("pantry_edit", "q", **{"name": "Rice", **over}),
        typed("r", "Flour"),
    )
    assert outcome(answer) == [("refused", code), ("refused", code), ("done", None)]
    assert list(PantryItem.all_objects.order_by("id").values_list("name", flat=True)) == [
        "Salt",
        "Flour",
    ]
    assert ShoppingChange.objects.count() == 1


def test_an_amount_and_little_left_exclude_each_other(home, ann):
    pack(home.home, "p")
    amount = {"amount_milli": 5, "unit": "g"}
    answer = ann(
        change("left", "p", little=True, **amount),
        change("left", "p", little=True),
        change("left", "p", **amount),
    )
    assert [c for _, c in outcome(answer)] == ["invalid_amount", None, None]
    assert PantryItem.objects.values_list("amount_milli", "little").get() == (5, False)


def test_typing_what_only_its_section_calls_not_food_is_meant(home, ann):
    assert outcome(ann(typed("p", "Toilet paper"))) == [("done", None)]
    assert PantryItem.objects.get().place == "cupboard"


def test_it_is_food_after_all(home, ann):
    mark(home.home, "Soap", food=False)
    answer = ann(change("product", name="Soap", food=True), typed("p", "Soap"))
    assert outcome(answer) == [("done", None)] * 2


def test_a_pantry_takes_500_typed_packs_and_every_finished_shopping(home, ann):
    PantryItem.objects.bulk_create(
        PantryItem(
            group=home.home,
            uid=uuid.uuid4(),
            name=f"P{i}",
            name_key=f"p{i}",
            place="fridge",
            since=timezone.localdate(),
        )
        for i in range(499)
    )
    last, over = typed("p"), typed("q")
    assert outcome(ann(last, over)) == [("done", None), ("refused", "pantry_full")]
    put(home.home, "a", "Milk", "ticked")
    assert outcome(ann(finish("a", put=[arrival("r", "a")]))) == [("done", None)]
    assert PantryItem.objects.count() == 501
    ann(change("pantry_remove", "p"), used_up("r", item="x"))
    assert outcome(ann(over)) == [("done", None)]


SHAPES = {
    "put without a pack id": [change("put", name="Milk")],
    "used up without a row id": [change("used_up", "p")],
    "relist without a row id": [change("relist", "p")],
    "opened without a day": [change("opened", "p")],
    "a day that is none": [change("opened", "p", opened_on="soon")],
    "the year 1": [change("opened", "p", opened_on="0001-01-01")],
    "product without a mark": [change("product", name="Milk")],
    "food as text": [change("product", name="Milk", food="no")],
    "food is null": [change("product", name="Milk", food=None)],
    "little as a number": [change("left", "p", little=1)],
    "an arrival without rows": [change("finish", "a", put=[{"item": uid("p"), "name": "Milk"}])],
    "301 arrivals": [change("finish", "a", put=[arrival("p", "a")] * 301)],
}


@pytest.mark.parametrize("shape", SHAPES)
def test_a_wrong_shape_is_a_400_for_all(home, ann, shape):
    pack(home.home, "p")
    r = ann(typed("q", "Bread"), *SHAPES[shape])
    assert r.status_code == 400, r.content
    assert PantryItem.all_objects.count() == 1


# ---- the database ----


@pytest.mark.parametrize(
    "wrong",
    [
        {"amount_milli": 5, "unit": ""},
        {"amount_milli": 0, "unit": "g"},
        {"amount_milli": 5, "unit": "g", "little": True},
        {"place": "moon"},
        {"place": ""},
        {"name_key": ""},
    ],
    ids=["no unit", "zero", "amount and little", "unknown place", "no place", "no key"],
)
def test_the_database_refuses_what_the_service_never_writes(home, wrong):
    row = pack(home.home, "p")
    with pytest.raises(IntegrityError), transaction.atomic():
        PantryItem.all_objects.filter(pk=row.pk).update(**wrong)
    PantryItem.all_objects.filter(pk=row.pk).update(little=True, place="freezer")


def test_a_renamed_pack_has_the_marks_of_its_new_name(home, ann):
    Product.objects.create(group=home.home, name_key=name_key("Milk"), always_have=True)
    pack(home.home, "p")
    ann(change("pantry_edit", "p", name="Cream"), used_up("p", item="a"))
    assert listed() == []
