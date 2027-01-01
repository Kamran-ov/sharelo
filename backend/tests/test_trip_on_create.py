"""Ticket 091: a group's type, and a trip's dates and budgets, in the request that creates it."""

import datetime

import pytest
import time_machine
from rest_framework.test import APIClient

from accounts.models import Profile
from ledger.models import Group, GroupKind, GroupLink, Member, TripBudget
from ledger.services import groups
from tests.export_kit import export_text
from tests.insights_world import InsightsWorld, cat, make_profile

pytestmark = pytest.mark.django_db
D = datetime.date
START, END = "2026-12-10", "2026-12-19"
DATES = {"start_date": START, "end_date": END}
EVERYONE = {"amount_cents": 100000, "person": "group"}
MINE = {"amount_cents": 43210, "person": "me", "visible_to_others": False}


def noon(day: D) -> datetime.datetime:
    return datetime.datetime.combine(day, datetime.time(12), tzinfo=datetime.UTC)


def client(profile: Profile) -> APIClient:
    c = APIClient()
    c.force_login(profile.user)
    return c


def body(**over) -> dict:
    return {"name": "Bali", "currency": "EUR", "kind": "trip", **over}


def create(profile: Profile, **over):
    return client(profile).post("/api/groups/", body(**over), format="json")


def rows() -> tuple:
    """Everything creating a group writes."""
    return (
        Group.objects.count(),
        Member.objects.count(),
        GroupLink.objects.count(),
        TripBudget.all_objects.count(),
        tuple(Profile.objects.order_by("id").values_list("main_group_id", flat=True)),
    )


def stored(group: Group) -> tuple:
    group.refresh_from_db()
    budgets = TripBudget.objects.filter(group=group).order_by("owner_id", "id")
    return (
        group.kind,
        group.trip_start,
        group.trip_end,
        [(b.owner_id, b.amount_cents, b.visible_to_others, b.created_by_id) for b in budgets],
    )


@pytest.fixture
def ann():
    profile = make_profile("Ann")
    groups.create_group(profile, "Home", "EUR", as_main=True)
    return profile


@pytest.fixture
def bea():
    return make_profile("Bea")


def made(response) -> Group:
    assert response.status_code == 201, response.content
    return Group.objects.get(pk=response.json()["id"])


# ---- KEY 1: a refusal writes nothing ----

REFUSALS = {
    "end before start": ({"start_date": START, "end_date": "2026-12-09"}, "invalid_range", None),
    "end without start": ({"end_date": END}, "trip_needs_start", None),
    "only budget is zero": (
        {"budgets": [{**EVERYONE, "amount_cents": 0}]},
        "invalid_amount",
        "group",
    ),
    "second budget is wrong": (
        {**DATES, "budgets": [EVERYONE, {**MINE, "amount_cents": 0}]},
        "invalid_amount",
        "me",
    ),
    "everyone's budget cannot be private": (
        {"budgets": [MINE, {**EVERYONE, "visible_to_others": False}]},
        "not_personal",
        "group",
    ),
    "the same budget twice": ({**DATES, "budgets": [MINE, MINE]}, "budget_exists", "me"),
}


@pytest.mark.parametrize("main", [False, True], ids=["second group", "first group"])
@pytest.mark.parametrize("case", REFUSALS)
def test_a_wrong_value_creates_nothing(ann, bea, case, main):
    """KEY 1, with the companion: the corrected request makes one group."""
    trip, code, person = REFUSALS[case]
    who = bea if main else ann
    before = rows()
    refused = create(who, trip=trip)
    assert rows() == before
    assert refused.status_code == (409 if code == "budget_exists" else 400)
    assert refused.json()["code"] == code
    # Which of the two budgets: the page puts the message under that field.
    assert refused.json().get("data") == (person and {"person": person})

    group = made(create(who, trip={**DATES, "budgets": [EVERYONE, MINE]}))
    assert rows()[0] == before[0] + 1
    assert stored(group) == (
        "trip",
        D(2026, 12, 10),
        D(2026, 12, 19),
        [(who.id, 43210, False, who.id), (None, 100000, False, who.id)],
    )


# ---- KEY 2: trip values belong to a trip ----


@pytest.mark.parametrize("trip", [DATES, {"budgets": [MINE]}], ids=["dates", "budget"])
@pytest.mark.parametrize("kind", ["home", "other", None])
def test_trip_values_with_another_type_are_refused(ann, kind, trip):
    """KEY 2, with the companion: the same values with type Trip."""
    before = rows()
    sent = body(trip=trip, kind=kind)
    if kind is None:
        del sent["kind"]
    refused = client(ann).post("/api/groups/", sent, format="json")
    assert rows() == before
    assert not Group.objects.filter(trip_start__isnull=False).exists()
    assert (refused.status_code, refused.json()["code"]) == (400, "not_a_trip")
    assert made(create(ann, trip=trip)).kind == GroupKind.TRIP


def test_an_unknown_type_is_refused(ann):
    before = rows()
    refused = create(ann, kind="holiday")
    assert (refused.status_code, refused.json()["code"]) == (400, "invalid_kind")
    assert rows() == before


@pytest.mark.parametrize(
    "trip",
    [
        {"start_date": "1899-12-31"},
        {"start_date": "3000-01-01"},
        {"start_date": "tomorrow"},
        {"budgets": [{**MINE, "amount_cents": 2**31}]},
        {"budgets": [{**MINE, "amount_cents": 1.5}]},
        {"budgets": [{**MINE, "person": "Bea"}]},
        {"budgets": [{"person": "me"}]},
        {"budgets": "lots"},
        "Bali",
    ],
)
def test_a_malformed_trip_is_refused(ann, trip):
    """Companion: every other test here that gets a 201."""
    before = rows()
    refused = create(ann, trip=trip)
    assert (refused.status_code, refused.json()["code"]) == (400, "invalid_request")
    assert rows() == before


def test_without_an_account_nothing_is_created(ann):
    before = rows()
    refused = APIClient().post("/api/groups/", body(trip=DATES), format="json")
    assert refused.status_code == 401
    assert rows() == before


# ---- KEY 3: a private budget ----


def everything(profile: Profile, group: Group) -> dict:
    """Every answer a budget of this group could show in."""
    c, url = client(profile), f"/api/groups/{group.id}/"
    asked = {
        path: c.get(path)
        for path in (
            "/api/groups/",
            url,
            f"{url}trip/",
            f"{url}trip/summary/",
            f"{url}expenses/",
            f"{url}balances/",
            f"{url}analytics/",
            f"{url}analytics/look-ahead/",
            "/api/trips/compare/",
        )
    }
    assert {r.status_code for r in asked.values()} == {200}
    found = {path: r.content for path, r in asked.items()}
    found["export"] = export_text(c.get("/api/account/export"))
    return found


def budget_shown(profile: Profile, group: Group) -> list[int]:
    views = client(profile).get(f"/api/groups/{group.id}/trip/").json()["views"]
    return sorted(v["budget"]["amount_cents"] for v in views if v["budget"])


def test_a_private_budget_set_on_create_reaches_nobody_else(ann, bea):
    """KEY 3: whoever joins gets the same bytes as if it had never been set."""
    with time_machine.travel(noon(D(2026, 12, 12)), tick=False):
        group = made(create(ann, trip={**DATES, "budgets": [MINE]}))
        groups.join_group_by_token(group.share_token, "Bea", profile=bea)
        secret = TripBudget.objects.get(group=group)
        assert budget_shown(ann, group) == [43210]  # companion: its owner sees it

        with_it = everything(bea, group)
        assert not [path for path, answer in with_it.items() if b"43210" in answer]
        TripBudget.objects.filter(pk=secret.pk).delete()
        assert everything(bea, group) == with_it


@pytest.mark.parametrize(
    "budget", [EVERYONE, {**MINE, "visible_to_others": True}], ids=["everyone", "shared"]
)
def test_a_budget_meant_for_others_reaches_them(ann, bea, budget):
    """Companion of KEY 3."""
    with time_machine.travel(noon(D(2026, 12, 12)), tick=False):
        group = made(create(ann, trip={**DATES, "budgets": [budget]}))
        groups.join_group_by_token(group.share_token, "Bea", profile=bea)
        assert budget_shown(bea, group) == [budget["amount_cents"]]


# ---- what is created ----


@pytest.mark.parametrize(
    ("trip", "expected"),
    [
        (None, (None, None, [])),
        ({}, (None, None, [])),
        ({"start_date": None, "end_date": None, "budgets": []}, (None, None, [])),
        ({"start_date": START}, (D(2026, 12, 10), None, [])),
        ({"start_date": START, "end_date": START}, (D(2026, 12, 10), D(2026, 12, 10), [])),
        ({"budgets": [EVERYONE]}, (None, None, [(None, 100000)])),
    ],
)
def test_trip_with_and_without_details_is_created(ann, trip, expected):
    group = made(create(ann) if trip is None else create(ann, trip=trip))
    kind, start, end, budgets = stored(group)
    assert (kind, start, end, [b[:2] for b in budgets]) == ("trip", *expected)


@pytest.mark.parametrize("alone", [False, True], ids=["two people", "alone"])
def test_created_and_set_later_are_the_same(ann, bea, alone):
    """The same stored data and the same Today card, for both people."""
    budgets = [MINE] if alone else [EVERYONE, MINE]
    with time_machine.travel(noon(D(2026, 12, 1)), tick=False):
        here = made(create(ann, trip={**DATES, "budgets": budgets}))
        later = made(create(ann, kind="other"))
        people = [ann]
        if not alone:
            people.append(bea)
            for group in (here, later):
                groups.join_group_by_token(group.share_token, "Bea", profile=bea)
        c, url = client(ann), f"/api/groups/{later.id}/"
        assert c.patch(url, {"kind": "trip"}, format="json").status_code == 200
        assert c.patch(f"{url}trip/", DATES, format="json").status_code == 200
        for budget in budgets:
            assert c.post(f"{url}trip/budgets/", budget, format="json").status_code == 201
        for group in (here, later):
            members = list(Member.objects.filter(group=group).order_by("id"))
            for day, category in ((D(2026, 11, 20), "Plane"), (D(2026, 12, 11), "Taxi")):
                where = cat("Transportation", category)
                InsightsWorld.spend(group, members[0], 9000, where, day, members, category)
    assert stored(here) == stored(later)

    def card(profile: Profile, group: Group) -> dict:
        found = client(profile).get(f"/api/groups/{group.id}/trip/").json()
        names = {m.id: m.display_name for m in Member.objects.filter(group=group)}
        for view in found["views"]:
            view["person_id"] = names.get(view["person_id"])
            (view["budget"] or {}).pop("id", None)
            for row in view["advance"]["rows"]:
                del row["expense_id"]
        return found

    for day in (D(2026, 12, 5), D(2026, 12, 12), D(2026, 12, 25)):
        with time_machine.travel(noon(day), tick=False):
            for person in people:
                shown = card(person, here)
                assert shown["views"] and shown == card(person, later)


def test_a_budget_for_everyone_shows_before_anybody_joined(ann, bea):
    with time_machine.travel(noon(D(2026, 12, 12)), tick=False):
        group = made(create(ann, trip={**DATES, "budgets": [EVERYONE]}))
        me = Member.objects.get(group=group)
        url = f"/api/groups/{group.id}/trip/"
        views = client(ann).get(url).json()["views"]
        assert [(v["person_id"], bool(v["budget"])) for v in views] == [
            (None, True),
            (me.id, False),
        ]
        today = next(d for d in views[0]["days"] if d["date"] == "2026-12-12")
        assert today["can_spend_cents"] == 100000 // 8
        summary = client(ann).get(f"{url}summary/").json()
        assert [(b["person_id"], b["amount_cents"]) for b in summary["budgets"]] == [(None, 100000)]
        # It can be changed and removed while alone; then there is only "me" again, as before 091.
        budget = TripBudget.objects.get(group=group)
        mine = f"{url}budgets/{budget.id}/"
        assert client(ann).patch(mine, {"amount_cents": 5}, format="json").status_code == 200
        assert client(ann).delete(mine).status_code == 204
        again = client(ann).post(f"{url}budgets/", EVERYONE, format="json")
        assert (again.status_code, again.json()["code"]) == (400, "solo_group")
        assert [v["person_id"] for v in client(ann).get(url).json()["views"]] in ([], [me.id])


# ---- unchanged ----


def test_ordinary_group_is_unchanged(ann, bea):
    plain = {"name": "Flat", "currency": "CHF"}
    first = made(client(bea).post("/api/groups/", plain, format="json"))
    bea.refresh_from_db()
    assert (first.kind, bea.main_group_id, first.currency) == ("home", first.id, "CHF")
    second = made(client(ann).post("/api/groups/", plain, format="json"))
    assert stored(second) == ("other", None, None, [])
    link = GroupLink.objects.get(profile=ann, sub_group=second)
    assert (link.active, link.main_group_id) == (True, ann.main_group_id)


def test_chosen_type_wins_over_the_main_groups(bea):
    group = made(create(bea, as_main=True, trip=DATES))
    bea.refresh_from_db()
    assert (group.kind, bea.main_group_id) == ("trip", group.id)
    assert group.trip_start == D(2026, 12, 10)
