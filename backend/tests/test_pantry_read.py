"""094: reading the pantry, what the group said about its products, and everywhere else the new
table has to be known."""

import importlib
import json

import pytest
from django.apps import apps
from django.db import connection
from django.db.migrations.loader import MigrationLoader
from django.test.utils import CaptureQueriesContext

from accounts.services import account, clean_up
from ledger.services import db_figures, groups
from pantry.models import PantryItem, Place, Product, Section, ShoppingChange
from pantry.services import pantry, sections, typical
from pantry.services.names import name_key
from tests.conftest import World
from tests.export_kit import export_text
from tests.interleave import sweep
from tests.pantry_kit import at_home, mark, pack, typed, url, used_up
from tests.shared_world import shared
from tests.shopping_kit import change, put, send

pytestmark = pytest.mark.django_db


@shared
def home():
    return World()


def test_the_pantry_shows_what_is_there(home):
    for letter, state in (("p", "there"), ("u", "used up"), ("r", "removed")):
        pack(home.home, letter, f"P {state}", state)
    pack(home.rome, "x", "Of Rome")
    mark(home.home, "Milk", always_have=True)
    mark(home.home, "Soap", food=False)
    mark(home.home, "Tofu", section="frozen", place="fridge")  # nothing to take back
    mark(home.rome, "Salt", always_have=True)
    answer = home.login(home.a).get(url(home.home)).json()
    assert at_home(answer) == [("P there", None, "")]
    assert answer["products"] == [
        {"name": "Milk", "food": None, "always_have": True},
        {"name": "Soap", "food": False, "always_have": False},
    ]
    assert {t["section"] for t in answer["typical"]} == {t.section for t in typical.TYPICAL}


def test_list_and_pantry_have_one_revision(home):
    client, member = home.login(home.a), home.member(home.a, home.home)
    answer = send(client, home.home, member, typed("p")).json()
    assert answer["pantry"] == client.get(url(home.home)).json()
    assert answer["pantry"]["revision"] == answer["list"]["revision"] > 0
    # A tick cannot touch the pantry, so its answer does not carry it.
    put(home.home, "a")
    assert send(client, home.home, member, change("tick", "a")).json()["pantry"] is None


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.serial
def test_the_pantry_is_never_older_than_its_revision():
    world = World()
    member = world.member(world.a, world.home)

    def read():
        shown = pantry.read(world.home)
        return shown.revision > 0, len(shown.items)

    def prepare():
        PantryItem.all_objects.all().delete()
        ShoppingChange.objects.all().delete()
        pack(world.home, "p")
        return lambda: send(world.login(world.a), world.home, member, used_up("p", item="x"))

    steps = sweep(read, prepare)
    assert len(steps) == 3
    assert (True, 1) not in [s.during for s in steps]


def test_the_pantry_needs_the_same_queries_for_more_packs(home):
    client, member = home.login(home.a), home.member(home.a, home.home)

    def queries() -> list[int]:
        found = []
        for ask in (
            lambda: client.get(url(home.home)),
            lambda: send(client, home.home, member, change("seen", *letters)),
        ):
            with CaptureQueriesContext(connection) as captured:
                assert ask().status_code == 200
            found.append(len(captured))
        return found

    letters = [chr(500 + i) for i in range(10)]
    _ = [pack(home.home, x, f"Product {x}") for x in letters]
    few = queries()
    more = [chr(600 + i) for i in range(190)]
    _ = [pack(home.home, x, f"Product {x}") for x in more]
    letters += more
    assert queries() == few


# ---- where a product belongs ----


@pytest.mark.parametrize(
    ("name", "food", "place"),
    [
        ("Milk", True, "fridge"),
        ("Carrots", True, "fridge"),
        ("Chicken", True, "fridge"),
        ("Frozen peas", True, "freezer"),
        ("Pasta", True, "cupboard"),
        ("Bread", True, "cupboard"),
        ("Xyzzy", True, "cupboard"),
        ("Washing powder", False, "cupboard"),
        ("Toothpaste", False, "cupboard"),
        ("Cat food", False, "cupboard"),
    ],
)
def test_food_and_place_by_the_section(name, food, place):
    key = name_key(name)
    assert (sections.is_food(key, None), sections.place_of(key, None)) == (food, place)


def test_the_groups_word_counts_and_only_in_this_group(home):
    mark(home.home, "Milk", food=False, place="cupboard")
    put(home.home, "a", "milk", "ticked")
    put(home.rome, "b", "milk", "ticked")
    client = home.login(home.a)

    def about(group, tail=""):
        answer = client.get(f"/api/groups/{group.id}/shopping/{tail}").json()
        found = (answer["items"] if isinstance(answer, dict) else answer)[0]
        return found["food"], found["place"]

    for tail in ("", "suggestions/"):
        assert about(home.home, tail) == (False, "cupboard")
        assert about(home.rome, tail) == (True, "fridge")


def test_a_changed_section_changes_food_and_place(home):
    mark(home.home, "Milk", section="household")
    mark(home.home, "Soap", section="frozen")
    said = {p.name_key: p for p in Product.objects.all()}
    assert sections.is_food("milk", said["milk"]) is False
    assert sections.is_food("soap", said["soap"]) is True
    assert sections.place_of("soap", said["soap"]) == "freezer"


def test_every_section_has_typical_days_or_is_named_as_without():
    with_days = [t.section for t in typical.TYPICAL]
    assert len(with_days) == len(set(with_days))
    assert set(with_days) | {s.value for s in typical.WITHOUT} == set(Section.values)
    assert not set(with_days) & {s.value for s in typical.WITHOUT}
    for t in typical.TYPICAL:
        assert min(t.opened, *(getattr(t, p) for p in Place.values)) >= 1


# ---- the migration ----


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.serial
def test_the_migration_keeps_the_sections_of_093():
    """The whole way: the old table with a row, the migration, the same row in the new table."""
    from django.db.migrations.executor import MigrationExecutor

    world = World()
    group_id = world.home.id
    try:
        executor = MigrationExecutor(connection)
        executor.migrate([("pantry", "0001_shopping_list")])
        old = executor.loader.project_state([("pantry", "0001_shopping_list")]).apps
        old.get_model("pantry", "ProductSection").objects.create(
            group_id=group_id, name_key="tofu", section="frozen"
        )
        old.get_model("pantry", "ShoppingItem").objects.create(
            group_id=group_id, uid="0" * 32, name="Milk", name_key="milk"
        )
    finally:
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
    said = Product.objects.get()
    assert (said.name_key, said.section, said.food, said.place) == ("tofu", "frozen", None, "")
    assert apps.get_model("pantry", "ShoppingItem").objects.get().arrived_in is None
    assert MigrationLoader(connection).applied_migrations.keys() >= {("pantry", "0002_pantry")}
    assert importlib.import_module("pantry.migrations.0002_pantry")


# ---- export, deletion, clean-up, backup ----


def test_the_export_has_the_pantry_without_what_was_removed(home):
    pack(home.home, "p", "Milk", amount_milli=2_000_000, unit="ml", best_before=3, place="fridge")
    pack(home.home, "u", "Eggs", "used up")
    pack(home.home, "r", "Secret", "removed")
    mark(home.home, "Salt", always_have=True)
    mark(home.home, "Tofu", section="frozen")
    text = export_text(home.login(home.b).get("/api/account/export"))
    part = next(g for g in json.loads(text)["groups"] if g["id"] == home.home.id)
    items = part["pantry"]["items"]
    assert [(i["name"], i["amount_milli"], i["used_up_at"] is None) for i in items] == [
        ("Milk", 2_000_000, True),
        ("Eggs", None, False),
    ]
    assert items[0]["best_before"] and items[1]["best_before"] is None
    assert part["pantry"]["products"] == [
        {"product": "salt", "food": None, "place": "", "always_have": True}
    ]
    assert b"Secret" not in text
    outsider = export_text(home.login(home.c).get("/api/account/export"))
    assert b"2000000" not in outsider


def test_a_deleted_account_takes_its_own_pantry_and_leaves_the_shared_one(home):
    flat = groups.create_group(home.a, "Flat", "EUR")
    for group, letter in ((flat, "p"), (home.home, "q")):
        row = put(group, letter.upper(), "Milk", "finished")
        row.arrived_in = pack(group, letter)
        row.save()
        mark(group, "Milk", always_have=True)
    account.delete_account(home.a, [flat.id])
    for rows in (PantryItem.all_objects, Product.objects):
        assert set(rows.values_list("group_id", flat=True)) == {home.home.id}


def test_a_pantry_counts_as_a_use_of_an_account():
    used = {(m._meta.label, f) for m, f in clean_up.uses()}
    assert {("pantry.PantryItem", "group"), ("pantry.Product", "group")} <= used


def test_the_backup_check_sees_a_missing_pack(home):
    pack(home.home, "p")
    pack(home.home, "q")
    before = db_figures.collect()
    PantryItem.all_objects.first().delete()
    found = db_figures.compare(before, db_figures.collect())
    assert found == ["pantry_pantryitem: 2 -> 1 rows"]
