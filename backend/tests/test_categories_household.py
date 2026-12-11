"""Household categories (058): who sees a category, who may file under it, names and styles.

World: A and B share Home as their main group (one household, like Kamran and Cami); C is
another household with its own main group; Gus is a guest in Rome.
"""

import pytest

from accounts.models import Profile
from ledger.models import Category, Expense
from ledger.services import groups

pytestmark = pytest.mark.django_db

CATS = "/api/categories/"


def _ids(tree: list[dict]) -> set[int]:
    return {n["id"] for root in tree for n in [root, *root["children"]]}


def _node(tree: list[dict], cid: int) -> dict:
    return next(n for root in tree for n in [root, *root["children"]] if n["id"] == cid)


def _pets_vet(client) -> tuple[int, int]:
    pets = client.post(CATS, {"name": "Pets", "icon": "paw", "color": "cat-3"}, format="json")
    assert pets.status_code == 201, pets.content
    vet = client.post(CATS, {"name": "Vet", "parent": pets.json()["id"]}, format="json")
    assert vet.status_code == 201, vet.content
    return pets.json()["id"], vet.json()["id"]


@pytest.fixture
def c_home(world):
    return groups.create_group(world.c, "C home", "EUR", as_main=True)


def test_household_category_is_visible_to_both_partners_and_no_one_else(
    world, api_a, api_b, api_c, c_home
):
    """KEY (058): visibility is by household. Fails if the tree stops filtering by owner (C and
    the guest would see Vet) or by household (B, A's partner, would not)."""
    pets, vet = _pets_vet(api_a)
    assert {pets, vet} <= _ids(api_b.get(CATS).json())
    assert {pets, vet} & _ids(api_c.get(CATS).json()) == set()
    assert {pets, vet} & _ids(world.guest_client().get(CATS).json()) == set()
    before = Expense.objects.count()
    body = {"description": "Vet", "amount_cents": 5000, "date": "2026-10-01", "category": vet}
    refused = api_c.post(f"/api/groups/{c_home.id}/expenses/", body, format="json")
    assert refused.status_code == 400, refused.content
    assert refused.json()["code"] == "category_not_available"
    assert Expense.objects.count() == before


def test_partner_creates_and_uses_category_with_expense(world, api_a, api_b):
    _, vet = _pets_vet(api_b)
    body = world.expense_body(world.home, world.a, category=vet)
    res = api_a.post(f"/api/groups/{world.home.id}/expenses/", body, format="json")
    assert res.status_code == 201, res.content
    assert Expense.objects.get(pk=res.json()["id"]).category_id == vet


def test_profile_without_main_group_cannot_create_category(world, api_c):
    res = api_c.post(CATS, {"name": "Garden"}, format="json")
    assert res.status_code == 400
    assert res.json()["code"] == "no_main_group"
    assert not Category.objects.filter(name="Garden").exists()


def test_profile_with_main_group_can_create_category(world, api_c, c_home):
    res = api_c.post(CATS, {"name": "Garden"}, format="json")
    assert res.status_code == 201, res.content
    row = Category.objects.get(pk=res.json()["id"])
    assert (row.owner_id, row.is_default, res.json()["own"]) == (c_home.id, False, True)


def test_guest_sees_only_defaults_and_cannot_create(world, api_a):
    _pets_vet(api_a)
    guest = world.guest_client()
    assert _ids(guest.get(CATS).json()) == set(
        Category.objects.filter(is_default=True).values_list("id", flat=True)
    )
    assert guest.post(CATS, {"name": "Garden"}, format="json").status_code == 401


def test_sibling_names_are_unique_per_household_case_and_accent_insensitive(
    world, api_a, api_b, api_c, c_home
):
    pets, _ = _pets_vet(api_a)
    for taken in ("vet", " VET ", "Vét"):
        res = api_b.post(CATS, {"name": taken, "parent": pets}, format="json")
        assert res.status_code == 409, (taken, res.content)
        assert res.json()["code"] == "category_name_taken"
    # A default sibling counts too: "groceries" under the default Food and drink.
    food = Category.objects.get(is_default=True, name="Food and drink").id
    res = api_a.post(CATS, {"name": "groceries", "parent": food}, format="json")
    assert res.status_code == 409
    assert api_a.post(CATS, {"name": "Home"}, format="json").status_code == 409
    # The same names pass elsewhere: another household, another parent.
    assert api_c.post(CATS, {"name": "Pets"}, format="json").status_code == 201
    other = api_a.post(CATS, {"name": "Garden"}, format="json").json()["id"]
    assert api_a.post(CATS, {"name": "Vet", "parent": other}, format="json").status_code == 201


def test_level_two_under_default_parent_is_allowed(world, api_a):
    food = Category.objects.get(is_default=True, name="Food and drink").id
    res = api_a.post(CATS, {"name": "Bakery", "parent": food}, format="json")
    assert res.status_code == 201, res.content
    node = _node(api_a.get(CATS).json(), res.json()["id"])
    assert (node["own"], node["foreign"]) == (True, False)


def test_level_three_is_refused(world, api_a):
    _, vet = _pets_vet(api_a)
    res = api_a.post(CATS, {"name": "Shots", "parent": vet}, format="json")
    assert res.status_code == 400
    assert res.json()["code"] == "category_depth"
    assert not Category.objects.filter(name="Shots").exists()


def test_parent_of_another_household_is_refused(world, api_a, api_c, c_home):
    pets, _ = _pets_vet(api_a)
    res = api_c.post(CATS, {"name": "Cat food", "parent": pets}, format="json")
    assert res.status_code == 400
    assert res.json()["code"] == "category_not_available"


def test_defaults_cannot_be_renamed_but_can_be_hidden_and_restored(world, api_a, api_b):
    groceries = world.groceries.id
    res = api_a.patch(f"{CATS}{groceries}/", {"name": "Food"}, format="json")
    assert res.status_code == 400
    assert res.json()["code"] == "category_not_own"
    assert Category.objects.get(pk=groceries).name == "Groceries"
    hidden = api_a.patch(f"{CATS}{groceries}/", {"hidden": True}, format="json")
    assert hidden.status_code == 200 and hidden.json()["hidden"] is True
    assert _node(api_b.get(CATS).json(), groceries)["hidden"] is True  # the partner too
    shown = api_b.patch(f"{CATS}{groceries}/", {"hidden": False}, format="json")
    assert shown.status_code == 200 and shown.json()["hidden"] is False


def test_own_category_cannot_be_hidden_only_archived(world, api_a):
    pets, _ = _pets_vet(api_a)
    res = api_a.patch(f"{CATS}{pets}/", {"hidden": True}, format="json")
    assert res.status_code == 400
    assert res.json()["code"] == "category_is_own"
    assert api_a.patch(f"{CATS}{pets}/", {"archived": True}, format="json").status_code == 200


def test_own_category_icon_and_colour_from_the_lists_only(world, api_a):
    pets, _ = _pets_vet(api_a)
    for bad in ({"icon": "rocket"}, {"color": "#ff0000"}, {"color": "cat-9"}):
        res = api_a.patch(f"{CATS}{pets}/", bad, format="json")
        assert res.status_code == 400, bad
    assert Category.objects.get(pk=pets).icon == "paw"
    res = api_a.patch(f"{CATS}{pets}/", {"icon": "gift", "color": "cat-8"}, format="json")
    assert res.status_code == 200
    assert (res.json()["icon"], res.json()["color"]) == ("gift", "cat-8")


def test_shared_group_shows_foreign_category_as_label_only(world, api_a, api_c, c_home):
    groups.join_group_by_token(world.rome.share_token, "Cyd", world.c)
    pets, vet = _pets_vet(api_a)
    body = world.expense_body(world.rome, world.a, category=vet, preset="equal")
    res = api_a.post(f"/api/groups/{world.rome.id}/expenses/", body, format="json")
    assert res.status_code == 201, res.content
    plain = api_c.get(CATS).json()
    assert vet not in _ids(plain)
    labelled = api_c.get(CATS, {"group": world.rome.id}).json()
    node, parent = _node(labelled, vet), _node(labelled, pets)
    assert (node["name"], node["foreign"], node["own"]) == ("Vet", True, False)
    assert (parent["name"], parent["foreign"]) == ("Pets", True)
    # For A the same group adds nothing foreign.
    assert not any(
        n["foreign"]
        for root in api_a.get(CATS, {"group": world.rome.id}).json()
        for n in [root, *root["children"]]
    )


def test_group_labels_need_membership(world, api_c, c_home):
    res = api_c.get(CATS, {"group": world.home.id})
    assert res.status_code == 404


def test_friend_may_keep_foreign_category_on_edit_but_not_pick_it(world, api_a, api_c, c_home):
    groups.join_group_by_token(world.rome.share_token, "Cyd", world.c)
    _, vet = _pets_vet(api_a)
    url = f"/api/groups/{world.rome.id}/expenses/"
    filed = api_a.post(
        url, world.expense_body(world.rome, world.a, category=vet, preset="equal"), format="json"
    )
    other = api_a.post(url, world.expense_body(world.rome, world.a, preset="equal"), format="json")
    kept = api_c.patch(
        f"{url}{filed.json()['id']}/", {"description": "Vet visit", "category": vet}, format="json"
    )
    assert kept.status_code == 200, kept.content
    picked = api_c.patch(f"{url}{other.json()['id']}/", {"category": vet}, format="json")
    assert picked.status_code == 400
    assert picked.json()["code"] == "category_not_available"
    assert Expense.objects.get(pk=other.json()["id"]).category_id == world.groceries.id


def test_own_child_under_default_parent_rolls_up_into_that_parent(world, api_a):
    food = Category.objects.get(is_default=True, name="Food and drink").id
    bakery = api_a.post(CATS, {"name": "Bakery", "parent": food}, format="json").json()["id"]
    url = f"/api/groups/{world.home.id}/expenses/"
    api_a.post(url, world.expense_body(world.home, world.a, category=bakery), format="json")
    api_a.post(url, world.expense_body(world.home, world.a, amount_cents=1000), format="json")
    rows = api_a.get(
        f"/api/groups/{world.home.id}/analytics/",
        {"by": "category", "from": "2026-10-01", "to": "2026-10-31"},
    ).json()["rows"]
    assert {r["key"]: r["cents"] for r in rows} == {str(food): 6000}


def test_household_follows_the_main_group_not_the_person(world, api_a, api_c, c_home):
    """A profile's household is its main group: a person who joins A's Home as their main sees
    A's categories (058: the household is the unit)."""
    pets, _ = _pets_vet(api_a)
    groups.join_group_by_token(world.home.share_token, "Cyd", world.c)
    groups.set_main_group(Profile.objects.get(pk=world.c.pk), world.home)
    assert pets in _ids(api_c.get(CATS).json())
