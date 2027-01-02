"""093: reading the list, the sections, the suggestions, the switch, and everywhere else the new
tables have to be known."""

import json

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from accounts.services import account, clean_up
from ledger.models import Group, Member
from ledger.services import db_figures, groups
from pantry.models import Product, Section, ShoppingChange, ShoppingItem
from pantry.services import sections, shopping
from pantry.services.names import name_key
from tests.conftest import World
from tests.export_kit import export_text
from tests.interleave import sweep
from tests.shared_world import shared
from tests.shopping_kit import NAME_KEYS, change, put, rows, send, url

pytestmark = pytest.mark.django_db


@shared
def home():
    return World()


def test_the_list_shows_open_and_ticked_rows_only(home):
    for letter, state in zip("abcd", ("open", "ticked", "finished", "removed"), strict=True):
        put(home.home, letter, f"P {state}", state)
    put(home.rome, "e", "Of Rome")
    answer = home.login(home.a).get(url(home.home)).json()
    assert [(name, ticked) for name, *_, ticked in rows(answer)] == [
        ("P open", False),
        ("P ticked", True),
    ]


def test_the_revision_grows_with_every_change(home):
    client, member = home.login(home.a), home.member(home.a, home.home)
    seen = [client.get(url(home.home)).json()["revision"]]
    put(home.home, "a")
    for kind in ("tick", "untick", "remove"):
        answer = send(client, home.home, member, change(kind, "a")).json()["list"]
        seen.append(answer["revision"])
        assert client.get(url(home.home)).json() == answer
    assert seen == sorted(set(seen))


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.serial
def test_the_answer_is_never_older_than_its_revision():
    """A change commits after each statement of a read. The answer may say the old revision with
    the new rows; the new revision with the old rows would be kept as the newest list."""
    world = World()
    member = world.member(world.a, world.home)

    def read():
        shown = shopping.read(world.home)
        return shown.revision > 0, [r.ticked for r in shown.items]

    def prepare():
        ShoppingItem.all_objects.all().delete()
        ShoppingChange.objects.all().delete()
        put(world.home, "a")
        return lambda: send(world.login(world.a), world.home, member, change("tick", "a"))

    steps = sweep(read, prepare)
    assert len(steps) == 3
    assert (True, [False]) not in [s.during for s in steps]


def test_the_list_needs_the_same_queries_for_more_rows(home):
    client = home.login(home.a)

    def queries(tail: str) -> int:
        with CaptureQueriesContext(
            connection,
        ) as found:
            assert client.get(url(home.home, tail)).status_code == 200
        return len(found)

    def fill(start: int, n: int) -> None:
        for i in range(start, start + n):
            put(home.home, chr(500 + i), f"Product {i}", "ticked" if i % 2 else "open")

    fill(0, 10)
    few = [queries(tail) for tail in ("", "suggestions/")]
    fill(10, 190)
    assert [queries(tail) for tail in ("", "suggestions/")] == few


# ---- names and sections ----


@pytest.mark.parametrize(("name", "key"), NAME_KEYS)
def test_one_product_under_every_spelling(name, key):
    assert name_key(name) == key


@pytest.mark.parametrize(
    ("name", "section"),
    [
        ("Carrots", "produce"),
        ("2 red onions", "produce"),
        ("Boxes", "other"),
        ("Milk 3.5%", "dairy"),
        ("Butter", "dairy"),
        ("Peanut butter", "dry"),  # the phrase before the word
        ("Ice-cream", "frozen"),
        ("Apple juice", "drinks"),  # the last of two
        ("Latte di mandorla", "dairy"),
        ("Pomodori pelati", "dry"),
        ("Caffè", "drinks"),
        ("Carta igienica", "household"),
        ("Cat food", "baby"),
        ("Toothpaste", "care"),
        ("Crackers", "snacks"),
        ("Chicken", "meat"),
        ("Pane", "bakery"),
        ("Xyzzy", "other"),
    ],
)
def test_the_built_in_sections(name, section):
    assert sections.section_of(name_key(name), {}) == section


def test_every_section_has_words_and_no_word_has_two():
    words = [(name_key(w), s) for s, text in sections._WORDS.items() for w in text.split(",")]
    assert {s for _, s in words} == set(Section) - {Section.OTHER}
    twice = {w for w, _ in words if sum(w == other for other, _ in words) > 1}
    assert twice == set()
    assert max(len(w.split()) for w, _ in words) <= sections.LONGEST_PHRASE


def test_a_section_is_remembered_for_the_product_in_this_group_only(home):
    client = home.login(home.a)
    mine, theirs = home.member(home.a, home.home), home.member(home.a, home.rome)
    send(client, home.home, mine, change("section", name="Milk", section="frozen"))
    for group, member in ((home.home, mine), (home.rome, theirs)):
        letter = "a" if group == home.home else "b"
        send(client, group, member, change("add", letter, name="MILK"), change("tick", letter))
    found = [
        (
            client.get(url(g)).json()["items"][0]["section"],
            client.get(url(g, "suggestions/")).json()[0]["section"],
        )
        for g in (home.home, home.rome)
    ]
    assert found == [("frozen", "frozen"), ("dairy", "dairy")]


# ---- suggestions ----


def test_suggestions_are_what_was_bought_the_most_often_first(home):
    for letter, name, state in (
        ("a", "milk", "finished"),
        ("b", "Bread", "finished"),
        ("c", "Milk", "ticked"),
        ("d", "Salt", "open"),
        ("e", "Sugar", "removed"),
    ):
        put(home.home, letter, name, state)
    put(home.rome, "f", "Of Rome", "finished")
    answer = home.login(home.a).get(url(home.home, "suggestions/")).json()
    assert answer == [
        {"name": "Milk", "section": "dairy", "food": True, "place": "fridge"},
        {"name": "Bread", "section": "bakery", "food": True, "place": "cupboard"},
    ]


def test_at_most_200_suggestions(home):
    for i in range(201):
        put(home.home, chr(500 + i), f"Product {i}", "finished")
    assert len(home.login(home.a).get(url(home.home, "suggestions/")).json()) == 200


# ---- the switch ----


def test_the_switch(home):
    client, path = home.login(home.a), f"/api/groups/{home.home.id}/"
    kind = Group.objects.get(pk=home.home.pk).kind
    assert client.get(path).json()["pantry_on"] is False
    on = client.patch(path, {"pantry_on": True}, format="json")
    assert (on.status_code, on.json()["pantry_on"], on.json()["kind"]) == (200, True, kind)
    listed = {g["id"]: g["pantry_on"] for g in client.get("/api/groups/").json()}
    assert listed == {home.home.id: True, home.rome.id: False}
    for bad in (
        {},
        {"pantry_on": "yes"},
        {"pantry_on": None},
        {"kind": "moon", "pantry_on": True},
    ):
        assert client.patch(path, bad, format="json").status_code == 400, bad
    assert client.get(path).json()["pantry_on"] is True
    assert client.patch(path, {"kind": "other"}, format="json").json()["pantry_on"] is True
    assert client.patch(path, {"pantry_on": False}, format="json").json()["pantry_on"] is False


def test_a_guest_cannot_switch(home):
    path = f"/api/groups/{home.rome.id}/"
    r = home.guest_client().patch(path, {"pantry_on": True}, format="json")
    assert r.status_code == 401
    assert home.login(home.b).patch(path, {"pantry_on": True}, format="json").status_code == 200


@pytest.mark.parametrize(("sent", "on"), [({}, False), ({"pantry_on": True}, True)])
def test_a_new_group_has_it_only_when_asked(home, sent, on):
    body = {"name": "Flat", "currency": "EUR", **sent}
    r = home.login(home.a).post("/api/groups/", body, format="json")
    assert (r.status_code, r.json()["pantry_on"]) == (201, on)
    assert Group.objects.get(name="Flat").pantry_on is on


# ---- export, deletion, clean-up, backup ----


def test_the_export_has_the_list_without_what_was_removed(home):
    put(home.home, "a", "Milk", amount_milli=2_000_000, unit="ml", note="oat")
    put(home.home, "b", "Bread", "finished")
    put(home.home, "c", "Secret", "removed")
    Product.objects.create(group=home.home, name_key="milk", section="frozen")
    text = export_text(home.login(home.b).get("/api/account/export"))
    part = next(g for g in json.loads(text)["groups"] if g["id"] == home.home.id)
    shown = part["shopping_list"]
    assert [(i["name"], i["amount_milli"], i["unit"], i["note"]) for i in shown["items"]] == [
        ("Milk", 2_000_000, "ml", "oat"),
        ("Bread", None, "", ""),
    ]
    assert [i["finished_at"] is not None for i in shown["items"]] == [False, True]
    assert shown["sections"] == [{"product": "milk", "section": "frozen"}]
    assert shown["switched_on"] is False
    assert b"Secret" not in text
    outsider = export_text(home.login(home.c).get("/api/account/export"))
    assert b"oat" not in outsider


def test_a_deleted_account_takes_its_own_list_and_leaves_the_shared_one(home):
    flat = groups.create_group(home.a, "Flat", "EUR")
    for group, letter in ((flat, "a"), (home.home, "b")):
        put(group, letter)
        Product.objects.create(group=group, name_key="milk", section="frozen")
        ShoppingChange.objects.create(group=group, uid=put(group, letter.upper()).uid)
    account.delete_account(home.a, [flat.id])
    for model in (ShoppingItem, Product, ShoppingChange):
        left = set(model._default_manager.values_list("group_id", flat=True))
        assert left == {home.home.id}, model


def test_a_shopping_list_counts_as_a_use_of_an_account():
    used = {(m._meta.label, f) for m, f in clean_up.uses()}
    assert {
        ("pantry.ShoppingItem", "group"),
        ("pantry.Product", "group"),
        ("pantry.ShoppingChange", "group"),
    } <= used


def test_the_backup_check_sees_a_missing_row(home):
    put(home.home, "a")
    put(home.home, "b")
    before = db_figures.collect()
    ShoppingItem.all_objects.first().delete()
    found = db_figures.compare(before, db_figures.collect())
    assert found == ["pantry_shoppingitem: 2 -> 1 rows"]
    assert Member.objects.filter(group=home.home).count() == 2
