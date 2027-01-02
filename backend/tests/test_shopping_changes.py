"""093: what a change does to the shared list, once, whatever happened meanwhile (ADR 041)."""

import threading
import uuid

import pytest
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from accounts.models import NoLimits, Profile
from ledger.models import Group, Member
from pantry.models import Product, ShoppingChange, ShoppingItem
from tests.conftest import World
from tests.limits_kit import newcomer
from tests.shared_world import shared
from tests.shopping_kit import CASES, change, put, rows, send, state_of, uid, url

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


def outcome(response) -> list[tuple]:
    assert response.status_code == 200, response.content
    return [(r["result"], r["code"]) for r in response.json()["results"]]


# ---- KEY 3 ----

# kind → (the rows before, the change, what somebody else does then, and the list that must stay)
REPEATS = {
    "add": ((), change("add", "a", name="Milk"), ("remove", "a"), "removed"),
    "tick": (("open",), change("tick", "a"), ("untick", "a"), "open"),
    "untick": (("ticked",), change("untick", "a"), ("tick", "a"), "ticked"),
    "remove": (("open",), change("remove", "a"), ("restore", "a"), "open"),
    "restore": (("removed",), change("restore", "a"), ("remove", "a"), "removed"),
    "finish": (("ticked",), change("finish", "a"), ("untick", "a"), "open"),
}


@pytest.mark.parametrize("kind", REPEATS)
def test_a_repeated_change_does_nothing(home, ann, bea, kind):
    before, mine, theirs, stays = REPEATS[kind]
    for state in before:
        put(home.home, "a", state=state)
    assert outcome(ann(mine)) == [("done", None)]
    assert outcome(bea(change(*theirs))) == [("done", None)]
    assert state_of("a") == stays
    again = ann(mine)
    assert outcome(again) == [("done", None)]
    assert state_of("a") == stays
    assert ShoppingItem.all_objects.count() == 1
    # "finish" named a ticked row; ticked again by somebody, a repeat must still not finish it.
    if kind == "finish":
        bea(change("tick", "a"))
        ann(mine)
        assert state_of("a") == "ticked"


def test_a_repeated_edit_does_not_bring_the_old_text_back(home, ann, bea):
    put(home.home, "a")
    mine = change("edit", "a", name="Oat milk")
    ann(mine)
    bea(change("edit", "a", name="Soy milk"))
    assert outcome(ann(mine)) == [("done", None)]
    assert ShoppingItem.objects.get().name == "Soy milk"


def test_a_repeated_section_does_not_win_again(ann, bea):
    mine = change("section", name="Tofu", section="frozen")
    ann(mine)
    bea(change("section", name="tofu", section="dairy"))
    assert outcome(ann(mine)) == [("done", None)]
    assert Product.objects.get().section == "dairy"


def test_a_repeated_edit_that_found_nothing_says_so_again(home, ann):
    """The first answer may be the one that got lost, and with it what the person typed."""
    put(home.home, "a", state="removed")
    mine = change("edit", "a", name="Oat milk")
    assert outcome(ann(mine)) == [("gone", None)]
    assert outcome(ann(mine)) == [("gone", None)]


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.serial
def test_the_same_request_twice_at_the_same_moment_is_one():
    world = World()
    member = world.member(world.a, world.home)
    put(world.home, "a")
    mine = [change("add", "b", name="Bread"), change("tick", "a")]
    barrier, answers = threading.Barrier(4), []

    def run():
        client = world.login(world.a)
        barrier.wait(timeout=10)
        answers.append(send(client, world.home, member, *mine))
        connection.close()

    threads = [threading.Thread(target=run) for _ in range(4)]
    _ = [t.start() for t in threads]
    _ = [t.join(20) for t in threads]
    assert [outcome(a) for a in answers] == [[("done", None)] * 2] * 4
    assert sorted(ShoppingItem.objects.values_list("name", flat=True)) == ["Bread", "Milk"]
    assert ShoppingChange.objects.count() == 2


# ---- KEY 4 ----


def test_a_tick_takes_only_what_was_seen(home, ann, bea):
    litres = {"unit": "ml", "name": "Milk"}
    ann(change("add", "a", amount_milli=2_000_000, **litres))
    bea(change("add", "b", amount_milli=1_000_000, **litres))
    # Ann was offline: she saw 2 l and has 2 l in the basket.
    answer = ann(change("tick", "a")).json()["list"]
    assert rows(answer) == [("Milk", 2_000_000, "ml", True), ("Milk", 1_000_000, "ml", False)]


# ---- every change, whatever the row is now ----


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_cases_the_device_predicts(home, ann, case):
    """`lib/shopping.test.ts` runs the same file against the device's own prediction."""
    for r in case["rows"]:
        over = {"amount_milli": r.get("amount_milli"), "unit": r.get("unit", "")}
        put(
            home.home,
            r["uid"],
            r["name"],
            "ticked" if r.get("ticked") else "open",
            note=r.get("note", ""),
            **over,
        )
    sent = []
    for c in case["changes"]:
        c = dict(c)
        letters = c.pop("items", None) or [x for x in [c.pop("item", None)] if x]
        sent.append(change(c.pop("type"), *letters, **c))
    answer = ann(*sent)
    assert [r for r, _ in outcome(answer)] == case["results"]
    about = ("section", "food", "place")  # of the product, not of the row
    shown = [{k: v for k, v in r.items() if k not in about} for r in answer.json()["list"]["items"]]
    blank = {"amount_milli": None, "unit": "", "note": "", "ticked": False}
    assert shown == [
        {**blank, **{k: v for k, v in r.items() if k != "section"}, "uid": uid(r["uid"])}
        for r in case["after"]
    ]
    for got, r in zip(answer.json()["list"]["items"], case["after"], strict=True):
        assert got["section"] == r.get("section", got["section"])


STATES = ("open", "ticked", "finished", "removed")
# kind → what it makes of each of the STATES, in that order
BECOMES = {
    "tick": ("ticked", "ticked", "finished", "ticked"),
    "untick": ("open", "open", "open", "removed"),
    "edit": ("open", "ticked", "finished", "removed"),
    "remove": ("removed", "ticked", "finished", "removed"),
    "restore": ("open", "ticked", "finished", "open"),
    "finish": ("open", "finished", "finished", "removed"),
}


@pytest.mark.parametrize("kind", BECOMES)
@pytest.mark.parametrize("state", STATES)
def test_every_change_in_every_state(home, ann, kind, state):
    put(home.home, "a", state=state)
    values = {"name": "Cream"} if kind == "edit" else {}
    found_nothing = kind == "edit" and state in ("finished", "removed")
    assert outcome(ann(change(kind, "a", **values))) == [
        ("gone" if found_nothing else "done", None)
    ]
    assert state_of("a") == BECOMES[kind][STATES.index(state)]
    edited = kind == "edit" and not found_nothing
    assert ShoppingItem.all_objects.get().name == ("Cream" if edited else "Milk")


@pytest.mark.parametrize("kind", BECOMES)
def test_a_row_of_another_group_is_like_an_unknown_one(home, ann, kind):
    put(home.rome, "a")
    values = {"name": "Cream"} if kind == "edit" else {}
    theirs = outcome(ann(change(kind, "a", **values)))
    assert theirs == outcome(ann(change(kind, "z", **values)))
    assert (state_of("a"), ShoppingItem.all_objects.get().name) == ("open", "Milk")


def test_a_change_id_known_in_another_group_is_still_carried_out_here(home, ann):
    """Answered "done" without doing it, the device would drop the change."""
    put(home.home, "a")
    mine = change("tick", "a")
    ShoppingChange.objects.create(group=home.rome, uid=mine["id"])
    assert outcome(ann(mine)) == [("done", None)]
    assert state_of("a") == "ticked"


def test_a_tick_keeps_the_time_of_the_first_one(home, ann, bea):
    put(home.home, "a")
    ann(change("tick", "a"))
    first = ShoppingItem.objects.get().ticked_at
    bea(change("tick", "a"))
    assert ShoppingItem.objects.get().ticked_at == first


# ---- refusals ----

BAD = {
    "no name": ({"name": " "}, "invalid_name"),
    "only an accent": ({"name": "\u0301"}, "invalid_name"),
    "long name": ({"name": "x" * 101}, "invalid_name"),
    "a name that grows": ({"name": "\ufdfa" * 100}, "invalid_name"),
    "long note": ({"note": "x" * 201}, "invalid_note"),
    "zero": ({"amount_milli": 0, "unit": "g"}, "invalid_amount"),
    "negative": ({"amount_milli": -1, "unit": "g"}, "invalid_amount"),
    "too much": ({"amount_milli": 1_000_000_000, "unit": "g"}, "invalid_amount"),
    "no unit": ({"amount_milli": 5}, "invalid_amount"),
    "no amount": ({"unit": "g"}, "invalid_amount"),
    "unknown unit": ({"amount_milli": 5, "unit": "kg"}, "invalid_amount"),
}
GOOD = {
    "longest name": {"name": "x" * 100},
    "longest note": {"note": "x" * 200},
    "smallest": {"amount_milli": 1, "unit": "piece"},
    "largest": {"amount_milli": 999_999_999, "unit": "g"},
    "null": {"amount_milli": None, "unit": ""},
}


@pytest.mark.parametrize("values", BAD)
def test_a_refused_change_writes_nothing_and_stops_no_other(home, ann, values):
    over, code = BAD[values]
    put(home.home, "b")
    answer = ann(
        change("add", "a", **{"name": "Salt", **over}),
        change("edit", "b", **{"name": "Salt", **over}),
        change("add", "c", name="Bread"),
    )
    assert outcome(answer) == [("refused", code), ("refused", code), ("done", None)]
    assert list(ShoppingItem.all_objects.order_by("id").values_list("name", flat=True)) == [
        "Milk",
        "Bread",
    ]
    assert ShoppingChange.objects.count() == 1


@pytest.mark.parametrize("values", GOOD)
def test_the_last_values_that_fit(home, ann, values):
    put(home.home, "b")
    over = {"name": "Salt", **GOOD[values]}
    assert (
        outcome(ann(change("add", "a", **over), change("edit", "b", **over)))
        == [("done", None)] * 2
    )


def test_a_section_needs_a_name_and_one_of_the_list(ann):
    sent = [("Tofu", "moon"), (" ", "dairy"), ("Tofu", "dairy")]
    answer = ann(*(change("section", name=n, section=s) for n, s in sent))
    assert outcome(answer) == [
        ("refused", "invalid_section"),
        ("refused", "invalid_name"),
        ("done", None),
    ]


def test_a_row_id_of_another_group_is_refused(home, ann):
    put(home.rome, "a")
    answer = ann(change("add", "a", name="Milk"), change("add", "b", name="Milk"))
    assert outcome(answer) == [("refused", "client_id_used"), ("done", None)]


def fill(group: Group, n: int) -> None:
    ShoppingItem.objects.bulk_create(
        ShoppingItem(group=group, uid=uuid.uuid4(), name=f"P{i}", name_key=f"p{i}")
        for i in range(n)
    )


def test_a_list_takes_300_and_the_refused_one_fits_later(home, ann):
    fill(home.home, 299)
    last, over = change("add", "a", name="Milk"), change("add", "b", name="Bread")
    assert outcome(ann(last, over)) == [("done", None), ("refused", "list_full")]
    ann(change("remove", "a"))
    assert outcome(ann(over)) == [("done", None)]


def test_changes_of_somebody_else_are_not_taken(home, ann):
    theirs = home.member(home.b, home.home)
    client = home.login(home.a)
    r = send(client, home.home, theirs, change("add", "a", name="Milk"))
    assert (r.status_code, r.json()["code"]) == (409, "other_member")
    assert not ShoppingItem.all_objects.exists()
    assert ann(change("add", "a", name="Milk")).status_code == 200


SHAPES = {
    "no changes": [],
    "51 changes": [change("tick", "a") for _ in range(51)],
    "no kind": [{"id": str(uuid.uuid4())}],
    "unknown kind": [{**change("tick", "a"), "type": "steal"}],
    "no id": [{"type": "tick", "items": [uid("a")]}],
    "tick without rows": [{"id": str(uuid.uuid4()), "type": "tick"}],
    "no rows": [change("tick", items=[])],
    "add without a row id": [{"id": str(uuid.uuid4()), "type": "add", "name": "Milk"}],
    "a row id that is none": [{**change("tick", "a"), "items": ["a"]}],
    "amount as text": [change("add", "a", name="Milk", amount_milli="5", unit="g")],
    "amount as a float": [change("add", "a", name="Milk", amount_milli=5.0, unit="g")],
    "a null character": [change("add", "a", name="Mi\0lk")],
}


@pytest.mark.parametrize("shape", SHAPES)
def test_a_wrong_shape_is_a_400_for_all(ann, shape):
    good = change("add", "b", name="Bread")
    sent = SHAPES[shape]
    r = ann(*(sent if len(sent) != 1 else [good, *sent]))
    assert r.status_code == 400, r.content
    assert not ShoppingItem.all_objects.exists()


def test_fifty_changes_fit(ann):
    answer = ann(*(change("add", chr(200 + i), name=f"P{i}") for i in range(50)))
    assert outcome(answer) == [("done", None)] * 50


# ---- the day's limit ----


def test_the_days_limit_of_a_group(settings):
    settings.LIMIT_SHOPPING_PER_DAY = 2
    s = newcomer()
    client = World.login(s.profile)
    first, second = change("add", "a", name="Milk"), change("add", "b", name="Bread")
    assert send(client, s.group, s.member, first, second).status_code == 200
    third = send(client, s.group, s.member, change("tick", "a"))
    assert (third.status_code, third.json()["code"]) == (429, "limit_shopping")
    assert state_of("a") == "open"
    # A repeat adds nothing, and yesterday does not count.
    assert send(client, s.group, s.member, first).status_code == 200
    yesterday = timezone.now() - timezone.timedelta(days=1)
    ShoppingChange.objects.update(created_at=yesterday)
    assert send(client, s.group, s.member, change("tick", "a")).status_code == 200


def test_an_account_without_limits_has_no_days_limit(settings):
    settings.LIMIT_SHOPPING_PER_DAY = 1
    s = newcomer()
    Profile.objects.filter(pk=s.profile.pk).update(no_limits=NoLimits.OPERATOR)
    client = World.login(s.profile)
    sent = [change("add", "a", name="Milk"), change("add", "b", name="Bread")]
    assert send(client, s.group, s.member, *sent).status_code == 200


# ---- the database ----


@pytest.mark.parametrize(
    "wrong",
    [
        {"amount_milli": 5, "unit": ""},
        {"amount_milli": None, "unit": "g"},
        {"amount_milli": 0, "unit": "g"},
        {"amount_milli": 5, "unit": "kg"},
        {"name_key": ""},
        {"finished_at": timezone.now()},
    ],
    ids=["no unit", "no amount", "zero", "unknown unit", "no key", "finished but not ticked"],
)
def test_the_database_refuses_what_the_service_never_writes(home, wrong):
    row = put(home.home, "a")
    with pytest.raises(IntegrityError), transaction.atomic():
        ShoppingItem.all_objects.filter(pk=row.pk).update(**wrong)
    ShoppingItem.all_objects.filter(pk=row.pk).update(amount_milli=5, unit="g")


def test_switched_off_the_list_is_kept_and_late_changes_are_taken(home, ann):
    assert not Group.objects.get(pk=home.home.pk).pantry_on
    ann(change("add", "a", name="Milk"))
    client = home.login(home.a)
    assert rows(client.get(url(home.home)).json()) == [("Milk", None, "", False)]
    assert Member.objects.filter(group=home.home).count() == 2
