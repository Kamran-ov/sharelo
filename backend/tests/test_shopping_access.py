"""093 KEY 2: the list of a group is for the people in it, now. The three access tables have the
routes too; here every kind of change is tried by everybody who must not."""

import pytest
from rest_framework.test import APIClient

from pantry.models import ProductSection, ShoppingChange, ShoppingItem
from tests.conftest import World
from tests.former_members import KINDS, leave, open_sessions
from tests.shared_world import shared
from tests.shopping_kit import change, put, send, url

pytestmark = pytest.mark.django_db
MARK = "Zqxmark"

CHANGES = {
    "add": lambda: change("add", "n", name="Bread"),
    "tick": lambda: change("tick", "a"),
    "untick": lambda: change("untick", "b"),
    "edit": lambda: change("edit", "a", name="Cream"),
    "remove": lambda: change("remove", "a"),
    "restore": lambda: change("restore", "c"),
    "finish": lambda: change("finish", "b"),
    "section": lambda: change("section", name="Milk", section="frozen"),
}


@shared
def rome():
    world = World()
    sessions = open_sessions(world)
    # As each of them was: the member id is the one their device wrote down.
    ids = {kind: member for kind, (_, member) in sessions.items()}
    leave(world, sessions)
    put(world.rome, "a", MARK)
    put(world.rome, "b", MARK, "ticked")
    put(world.rome, "c", MARK, "removed")
    clients = {kind: client for kind, (client, _) in sessions.items()}
    clients["outsider"], ids["outsider"] = world.login(world.c), world.gus
    clients["nobody"], ids["nobody"] = APIClient(), world.gus
    return world, clients, ids


def everything() -> tuple:
    return tuple(
        list(getattr(m, "all_objects", m._default_manager).order_by("pk").values())
        for m in (ShoppingItem, ProductSection, ShoppingChange)
    )


@pytest.mark.parametrize("who", [*KINDS, "outsider", "nobody"])
def test_outsiders_and_former_members_reach_nothing(rome, who):
    world, clients, ids = rome
    client, before = clients[who], everything()
    missing = type(world.rome)(id=999_999)
    for tail in ("", "suggestions/"):
        gone = client.get(url(missing, tail))
        r = client.get(url(world.rome, tail))
        assert (r.status_code, r.content) == (404, gone.content), tail
    for kind, make in CHANGES.items():
        gone = send(client, missing, ids[who], make())
        r = send(client, world.rome, ids[who], make())
        assert (r.status_code, r.content) == (404, gone.content), kind
    assert everything() == before


@pytest.mark.parametrize("who", ["member", "guest"])
@pytest.mark.parametrize("kind", CHANGES)
def test_people_of_the_group_reach_it(rome, who, kind):
    world, *_ = rome
    client = world.login(world.a) if who == "member" else world.guest_client()
    member = world.member(world.a, world.rome) if who == "member" else world.gus
    assert MARK in client.get(url(world.rome)).content.decode()
    assert MARK in client.get(url(world.rome, "suggestions/")).content.decode()
    before = everything()
    r = send(client, world.rome, member, CHANGES[kind]())
    assert r.json()["results"][0]["result"] == "done"
    assert everything() != before
