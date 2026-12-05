"""Splitwise import: people matched to existing accounts, and remembered matches (050).

World: Ann and Bea share Home and Rome; Cyd shares nothing with anyone. Splitwise is the
`MultiFakeClient`: Casa (Alice = the key owner, Bea, Carl) and Lisbon (Alice, Bea)."""

import datetime
import json
from decimal import Decimal

import pytest

from importers.api import splitwise_api_views
from importers.models import SplitwisePersonMap
from importers.splitwise import importer, person_map
from importers.splitwise.mapper import MappedExpense
from ledger.errors import LedgerError
from ledger.models import (
    ExchangeRate,
    Expense,
    Group,
    GroupLink,
    ImportBatch,
    Member,
    Settlement,
)
from ledger.services import groups
from tests.splitwise_fakes import ALICE, BEA, CARL, SW_GROUP_ID, TRIP_ID, MultiFakeClient
from tests.test_api_splitwise_csv import home_csv
from tests.test_api_splitwise_csv import post as csv_post

pytestmark = pytest.mark.django_db

KEY = "sw-test-key-050-a1b2c3"


@pytest.fixture
def sw(monkeypatch):
    # Casa has one USD row on 2021-08-10.
    ExchangeRate.objects.create(
        date=datetime.date(2021, 8, 10), currency="USD", rate_to_eur=Decimal("1.25")
    )
    client = MultiFakeClient()

    def client_for(key: str):
        if key != KEY:
            raise LedgerError("splitwise_key_invalid", "Splitwise did not accept this API key")
        return client

    monkeypatch.setattr(splitwise_api_views, "client_for", client_for)
    return client


def call(client, route: str, body: dict):
    return client.post(f"/api/splitwise/{route}/", body, format="json", HTTP_X_SPLITWISE_KEY=KEY)


def lisbon(people: dict, target: dict | None = None) -> dict:
    return {
        "splitwise_group_id": TRIP_ID,
        "target": target or {"new": {"name": "Lisbon", "currency": "EUR"}},
        "people": {str(k): v for k, v in people.items()},
    }


def casa(people: dict, target: dict | None = None) -> dict:
    return {
        "splitwise_group_id": SW_GROUP_ID,
        "target": target or {"new": {"name": "Casa", "currency": "EUR"}},
        "people": {str(k): v for k, v in people.items()},
    }


def counts() -> dict[str, int]:
    return {
        "groups": Group.objects.count(),
        "members": Member.objects.count(),
        "batches": ImportBatch.objects.count(),
        "expenses": Expense.all_objects.count(),
        "settlements": Settlement.all_objects.count(),
        "links": GroupLink.objects.count(),
        "memory": SplitwisePersonMap.objects.count(),
    }


def flat_of(world, *placeholders: str) -> Group:
    """A group of Ann's alone (plus placeholders): Bea is not in it."""
    flat = groups.create_group(world.a, "Flat", "EUR")
    me = world.member(world.a, flat)
    for name in placeholders:
        groups.add_placeholder_member(flat, name, me)
    return flat


def people(api, group: Group | None = None) -> dict:
    url = "/api/splitwise/people/" + (f"?group={group.id}" if group is not None else "")
    res = api.get(url)
    assert res.status_code == 200, res.content
    return res.json()


def remembered(api, group: Group | None = None) -> dict[int, dict]:
    return {r["splitwise_user_id"]: r for r in people(api, group)["remembered"]}


def memory_of(profile) -> dict[str, tuple]:
    return {
        r.sw_key: (r.profile_id, r.placeholder_name)
        for r in SplitwisePersonMap.objects.filter(owner=profile)
    }


# ---- KEY pair ----


def test_account_choice_adds_that_profile_as_member_not_a_placeholder(world, api_a, api_b, sw):
    """KEY (050): Bea already shares Home with Ann. Importing Lisbon with Bea matched to her
    account makes her a member with her own profile — no placeholder — linked into her Home, and
    the group is in her list."""
    res = call(api_a, "import", lisbon({ALICE: "me", BEA: {"profile": world.b.pk}}))
    assert res.status_code == 201, res.content
    group = Group.objects.get(pk=res.json()["group_id"])
    bea = Member.objects.exclude(profile=world.a).get(group=group)
    assert bea.profile_id == world.b.pk
    assert bea.display_name == "Bea"
    assert not Member.objects.filter(group=group, profile__isnull=True).exists()
    assert res.json()["accounts_added"] == [{"id": bea.pk, "display_name": "Bea"}]
    assert res.json()["members_created"] == []
    assert GroupLink.objects.filter(profile=world.b, sub_group=group, active=True).exists()
    assert group.id in [g["id"] for g in api_b.get("/api/groups/").json()]


def test_new_choice_still_creates_a_placeholder(world, api_a, api_b, sw):
    res = call(api_a, "import", lisbon({ALICE: "me", BEA: "new"}))
    assert res.status_code == 201, res.content
    group = Group.objects.get(pk=res.json()["group_id"])
    bea = Member.objects.get(group=group, display_name="Bea Bianchi")
    assert (bea.profile_id, bea.claim_state) == (None, "unclaimed")
    assert res.json()["accounts_added"] == []
    assert group.id not in [g["id"] for g in api_b.get("/api/groups/").json()]


# ---- privacy ----


def test_stranger_profile_is_not_offered(world, api_a):
    body = people(api_a)
    assert [a["profile_id"] for a in body["accounts"]] == [world.b.pk]
    assert body["accounts"] == [
        {"profile_id": world.b.pk, "display_name": "Bea", "via_group": "Home"}
    ]


def test_stranger_profile_submitted_is_400_and_nothing_written(world, api_a, sw):
    before = counts()
    for route in ("preview", "import"):
        res = call(api_a, route, lisbon({ALICE: "me", BEA: {"profile": world.c.pk}}))
        assert res.status_code == 400, res.content
        assert res.json()["code"] == "profile_not_shared"
    flat = flat_of(world)
    before = counts()
    choice = {"Ann": world.member(world.a, flat).id, "Bea": {"profile": world.c.pk}}
    for action in ("preview", "import"):
        res = csv_post(api_a, flat, action, home_csv(), choice)
        assert res.status_code == 400, res.content
        assert res.json()["code"] == "profile_not_shared"
    assert counts() == before


def test_unknown_profile_id_gets_the_same_answer(world, api_a, sw):
    stranger = call(api_a, "preview", lisbon({ALICE: "me", BEA: {"profile": world.c.pk}}))
    nobody = call(api_a, "preview", lisbon({ALICE: "me", BEA: {"profile": 987654}}))
    assert nobody.status_code == stranger.status_code == 400
    assert nobody.json() == stranger.json()


@pytest.mark.parametrize(
    "choice", [{"profile": True}, {"profile": "3"}, {"profile": 3, "extra": 1}, {}]
)
def test_malformed_account_choice_is_invalid_request_on_both_routes(world, api_a, sw, choice):
    flat = flat_of(world)
    before = counts()
    res = call(api_a, "preview", lisbon({ALICE: "me", BEA: choice}))
    assert (res.status_code, res.json()["code"]) == (400, "invalid_request")
    res = csv_post(api_a, flat, "preview", home_csv(), {"Ann": "new", "Bea": choice})
    assert (res.status_code, res.json()["code"]) == (400, "invalid_request")
    assert counts() == before


# ---- resolution ----


def test_account_already_in_target_resolves_to_that_member(world, api_a, sw):
    members = Member.objects.filter(group=world.home).count()
    body = lisbon({ALICE: "me", BEA: {"profile": world.b.pk}}, {"group_id": world.home.id})
    res = call(api_a, "import", body)
    assert res.status_code == 201, res.content
    assert res.json()["accounts_added"] == []
    assert Member.objects.filter(group=world.home).count() == members


def test_two_people_on_one_account_refuse_map_not_one_to_one(world, api_a, sw):
    on_bea = {"profile": world.b.pk}
    res = call(api_a, "preview", casa({ALICE: "me", BEA: on_bea, CARL: on_bea}))
    assert res.status_code == 200, res.content
    assert res.json()["refusal_code"] == "map_not_one_to_one"
    bea_home = world.member(world.b, world.home).id
    target = {"group_id": world.home.id}
    res = call(api_a, "preview", casa({ALICE: "me", BEA: on_bea, CARL: bea_home}, target))
    assert res.json()["refusal_code"] == "map_not_one_to_one"


def test_account_name_taken_by_a_placeholder_refuses_name_taken(world, api_a, sw):
    flat = flat_of(world, "Bea")
    body = lisbon({ALICE: "me", BEA: {"profile": world.b.pk}}, {"group_id": flat.id})
    res = call(api_a, "preview", body)
    assert res.json()["refusal_code"] == "name_taken"
    assert "Bea is already a member" in res.json()["refusal"]


def test_account_with_a_free_name_imports_beside_a_placeholder(world, api_a, sw):
    flat = flat_of(world, "Bianca")
    body = lisbon({ALICE: "me", BEA: {"profile": world.b.pk}}, {"group_id": flat.id})
    res = call(api_a, "import", body)
    assert res.status_code == 201, res.content
    assert Member.objects.get(group=flat, display_name="Bea").profile_id == world.b.pk


def test_own_profile_as_account_is_me(world, api_a, sw):
    res = call(api_a, "import", lisbon({ALICE: {"profile": world.a.pk}, BEA: "new"}))
    assert res.status_code == 201, res.content
    group = Group.objects.get(pk=res.json()["group_id"])
    assert Member.objects.filter(group=group, profile=world.a).count() == 1
    assert res.json()["accounts_added"] == []


def test_csv_account_choice_adds_the_profile(world, api_a, api_b):
    flat = flat_of(world)
    choice = {"Ann": world.member(world.a, flat).id, "Bea": {"profile": world.b.pk}}
    res = csv_post(api_a, flat, "import", home_csv(), choice)
    assert res.status_code == 201, res.content
    bea = Member.objects.get(group=flat, display_name="Bea")
    assert bea.profile_id == world.b.pk
    assert res.json()["accounts_added"] == [{"id": bea.pk, "display_name": "Bea"}]
    assert flat.id in [g["id"] for g in api_b.get("/api/groups/").json()]


# ---- memory ----


def test_import_remembers_every_matched_person(world, api_a, sw):
    SplitwisePersonMap.objects.create(owner=world.a, sw_key="id:424242", placeholder_name="Old")
    res = call(api_a, "import", casa({ALICE: "me", BEA: {"profile": world.b.pk}, CARL: "new"}))
    assert res.status_code == 201, res.content
    assert memory_of(world.a) == {
        f"id:{ALICE}": (world.a.pk, ""),
        f"id:{BEA}": (world.b.pk, ""),
        f"id:{CARL}": (None, "Carl Verdi"),
        "id:424242": (None, "Old"),
    }


def test_member_without_profile_is_remembered_by_name(world, api_a, sw):
    flat = flat_of(world, "Bee")
    bee = Member.objects.get(group=flat, display_name="Bee").id
    res = call(api_a, "import", lisbon({ALICE: "me", BEA: bee}, {"group_id": flat.id}))
    assert res.status_code == 201, res.content
    assert memory_of(world.a)[f"id:{BEA}"] == (None, "Bee")


def test_third_group_preselects_both_people_from_memory(world, api_a, sw):
    first = call(api_a, "import", casa({ALICE: "me", BEA: {"profile": world.b.pk}, CARL: "new"}))
    assert first.status_code == 201, first.content
    casa_group = Group.objects.get(pk=first.json()["group_id"])
    # The second group starts from what the first saved: Bea is her account.
    assert remembered(api_a)[BEA] == {
        "splitwise_user_id": BEA,
        "member_id": None,
        "profile_id": world.b.pk,
        "new": False,
    }
    second = call(api_a, "import", lisbon({ALICE: "me", BEA: {"profile": world.b.pk}}))
    assert second.status_code == 201, second.content
    # A third, new group: Bea → her account, Carl → a new person; Alice is "me" on the page.
    third = remembered(api_a)
    assert (third[BEA]["profile_id"], third[CARL]["new"]) == (world.b.pk, True)
    assert ALICE not in third
    # Into the first group: everyone is already a member there.
    into_casa = remembered(api_a, casa_group)
    assert into_casa[BEA]["member_id"] == world.member(world.b, casa_group).id
    assert (
        into_casa[CARL]["member_id"]
        == Member.objects.get(group=casa_group, display_name="Carl Verdi").id
    )
    assert into_casa[ALICE]["member_id"] == world.member(world.a, casa_group).id
    # A group holding a placeholder of Carl's name gets that member.
    flat = flat_of(world, "carl verdi")
    carl = Member.objects.get(group=flat, display_name="carl verdi").id
    assert remembered(api_a, flat)[CARL]["member_id"] == carl


def test_memory_to_a_no_longer_shared_profile_is_not_suggested(world, api_a):
    SplitwisePersonMap.objects.create(owner=world.a, sw_key=f"id:{BEA}", profile=world.c)
    SplitwisePersonMap.objects.create(owner=world.a, sw_key=f"id:{CARL}", profile=world.b)
    got = remembered(api_a)
    assert BEA not in got
    assert got[CARL]["profile_id"] == world.b.pk


def test_refused_import_remembers_nothing(world, api_a, sw, monkeypatch):
    real = importer.map_expense

    def wrong_payer(raw, **kw):
        row = real(raw, **kw)
        if isinstance(row, MappedExpense) and len(row.splits) > 1:
            payer = min(row.payers)
            other = next(m for m in sorted(row.splits) if m != payer)
            row.payers = {other: row.amount_cents}
        return row

    monkeypatch.setattr(importer, "map_expense", wrong_payer)
    before = counts()
    res = call(api_a, "import", lisbon({ALICE: "me", BEA: {"profile": world.b.pk}}))
    assert res.status_code == 400, res.content
    assert res.json()["code"] == "balance_mismatch"
    assert counts() == before


def test_remember_twice_updates_in_place(world):
    home_bea = world.member(world.b, world.home).id
    home_ann = world.member(world.a, world.home).id
    person_map.remember_members(world.a, {"id:7": home_bea})
    person_map.remember_members(world.a, {"id:7": home_ann})
    assert memory_of(world.a) == {"id:7": (world.a.pk, "")}
    assert SplitwisePersonMap.objects.count() == 1


def test_csv_route_remembers_and_suggests_by_name(world, api_a):
    flat = flat_of(world)
    choice = {"Ann": world.member(world.a, flat).id, "Bea": {"profile": world.b.pk}}
    assert csv_post(api_a, flat, "import", home_csv(), choice).status_code == 201
    assert memory_of(world.a) == {"name:ann": (world.a.pk, ""), "name:bea": (world.b.pk, "")}
    flat2 = flat_of(world)
    res = csv_post(api_a, flat2, "preview", home_csv())
    by_name = {p["name"]: p for p in res.json()["file"]["people"]}
    assert by_name["Bea"] == {
        "name": "Bea",
        "has_amounts": True,
        "suggested_member_id": None,
        "suggested_profile_id": world.b.pk,
        "suggested_new": False,
        "remembered": True,
    }
    assert by_name["Ann"]["suggested_member_id"] == world.member(world.a, flat2).id
    assert by_name["Ann"]["remembered"] is True


def test_csv_route_without_memory_still_matches_exact_names(world, api_a):
    res = csv_post(api_a, world.home, "preview", home_csv())
    by_name = {p["name"]: p for p in res.json()["file"]["people"]}
    assert by_name["Bea"]["suggested_member_id"] == world.member(world.b, world.home).id
    assert by_name["Bea"]["remembered"] is False


# ---- the people endpoint ----


def test_people_endpoint_never_shows_email(world, api_a, sw):
    call(api_a, "import", lisbon({ALICE: "me", BEA: {"profile": world.b.pk}}))
    body = people(api_a)
    assert "@" not in json.dumps(body)
    assert {a["via_group"] for a in body["accounts"]} <= {"Home", "Rome", "Lisbon"}


def test_people_endpoint_group_not_mine_is_404(world, api_c, api_a):
    assert api_c.get(f"/api/splitwise/people/?group={world.home.id}").status_code == 404
    assert api_a.get(f"/api/splitwise/people/?group={world.home.id}").status_code == 200


def test_people_endpoint_guest_is_401(world, api_a):
    assert world.guest_client().get("/api/splitwise/people/").status_code == 401
    assert api_a.get("/api/splitwise/people/").status_code == 200


# ---- groups.add_profile_member ----


def test_add_profile_member_applies_the_join_link_rule(world):
    trip = groups.create_group(world.a, "Trip", "EUR")
    me = world.member(world.a, trip)
    bea = groups.add_profile_member(trip, world.b, me)
    assert bea.profile_id == world.b.pk
    assert GroupLink.objects.get(profile=world.b, sub_group=trip).active
    # Cyd has no main group: a member, no link — exactly what a join gives Cyd.
    groups.join_group_by_token(world.rome.share_token, "Cyd", world.c)
    cyd = groups.add_profile_member(trip, world.c, me)
    assert cyd.profile_id == world.c.pk
    assert not GroupLink.objects.filter(profile=world.c).exists()


def test_add_profile_member_refuses_a_profile_not_shared(world):
    trip = groups.create_group(world.a, "Trip", "EUR")
    with pytest.raises(LedgerError) as err:
        groups.add_profile_member(trip, world.c, world.member(world.a, trip))
    assert err.value.code == "profile_not_shared"
    assert not Member.objects.filter(group=trip, profile=world.c).exists()
