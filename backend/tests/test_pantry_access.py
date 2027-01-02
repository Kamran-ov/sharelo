"""094 KEY 2: what is at home is for the people in the group, now."""

import pytest
from rest_framework.test import APIClient

from pantry.models import PantryItem, Product, ShoppingChange, ShoppingItem
from tests import pantry_kit
from tests.conftest import World
from tests.former_members import KINDS, leave, open_sessions
from tests.pantry_kit import arrival, finish, mark, pack, typed, used_up
from tests.shared_world import shared
from tests.shopping_kit import change, put, send, uid

pytestmark = pytest.mark.django_db
MARK = "Zqxmark"

CHANGES = {
    "finish": lambda: finish("a", put=[arrival("n", "a")]),
    "put": lambda: typed("n", "Bread"),
    "used_up": lambda: used_up("p", item="x"),
    "relist": lambda: change("relist", "u", item=uid("x")),
    "back": lambda: change("back", "u"),
    "left": lambda: change("left", "p", little=True),
    "opened": lambda: change("opened", "p", opened_on="2026-12-01"),
    "seen": lambda: change("seen", "p"),
    "pantry_edit": lambda: change("pantry_edit", "p", name="Cream"),
    "pantry_remove": lambda: change("pantry_remove", "p"),
    "product": lambda: change("product", name=MARK, food=False),
}


@shared
def rome():
    world = World()
    sessions = open_sessions(world)
    # As each of them was: the member id is the one their device wrote down.
    ids = {kind: member for kind, (_, member) in sessions.items()}
    leave(world, sessions)
    put(world.rome, "a", MARK, "ticked")
    pack(world.rome, "p", MARK)
    pack(world.rome, "u", MARK, "used up")
    mark(world.rome, MARK, always_have=True)
    clients = {kind: client for kind, (client, _) in sessions.items()}
    clients["outsider"], ids["outsider"] = world.login(world.c), world.gus
    clients["nobody"], ids["nobody"] = APIClient(), world.gus
    return world, clients, ids


def everything() -> tuple:
    return tuple(
        list(getattr(m, "all_objects", m._default_manager).order_by("pk").values())
        for m in (PantryItem, ShoppingItem, Product, ShoppingChange)
    )


def test_every_kind_of_change_is_tried():
    from pantry.services import pantry

    assert set(CHANGES) == set(pantry.KINDS)


@pytest.mark.parametrize("who", [*KINDS, "outsider", "nobody"])
def test_outsiders_and_former_members_reach_no_pantry(rome, who):
    world, clients, ids = rome
    client, before = clients[who], everything()
    missing = type(world.rome)(id=999_999)
    gone = client.get(pantry_kit.url(missing))
    r = client.get(pantry_kit.url(world.rome))
    assert (r.status_code, r.content) == (404, gone.content)
    for kind, make in CHANGES.items():
        gone = send(client, missing, ids[who], make())
        r = send(client, world.rome, ids[who], make())
        # The answer to a change would carry the pantry too.
        assert (r.status_code, r.content) == (404, gone.content), kind
        assert "pantry" not in r.json() and MARK not in r.content.decode()
    assert everything() == before


@pytest.mark.parametrize("who", ["member", "guest"])
@pytest.mark.parametrize("kind", CHANGES)
def test_people_of_the_group_reach_it(rome, who, kind):
    world, *_ = rome
    client = world.login(world.a) if who == "member" else world.guest_client()
    member = world.member(world.a, world.rome) if who == "member" else world.gus
    assert MARK in client.get(pantry_kit.url(world.rome)).content.decode()
    before = everything()
    answer = send(client, world.rome, member, CHANGES[kind]()).json()
    assert answer["results"][0]["result"] == "done"
    assert MARK in str(answer["pantry"])  # the product's mark at least
    assert everything() != before
