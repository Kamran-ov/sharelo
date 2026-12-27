"""Outsiders and former members read nothing (067). The routes are the two tables of
test_api_access.py, whose completeness tests fail for a route without a row."""

import datetime
import io
import zipfile

import pytest
import time_machine
from django.core.management import call_command
from rest_framework.test import APIClient

from accounts.services.account import delete_account
from importers.banks import own_names, shop_rules
from importers.models import PendingBankRow
from ledger.models import (
    Budget,
    Expense,
    Group,
    Member,
    MerchantMemory,
    RecurringRule,
    Settlement,
    SubscriptionAnswer,
)
from ledger.services import balances, budgets, categories, expenses, groups, notifications
from sharelo.spreadsheet import XLSX_TYPE
from tests.bank_formats_kit import make_format
from tests.conftest import ROME
from tests.export_kit import export_text
from tests.former_members import KINDS, guest_session, leave, open_sessions
from tests.push_stub import device
from tests.test_api_access import NON_GROUP_ROUTES, ROUTES, call, rome_ids  # noqa: F401
from tests.test_price_push import pay, tracked_netflix

pytestmark = pytest.mark.django_db

MARK = "Zqxmark"


def content(response) -> bytes:
    if response.headers.get("Content-Type") == "application/zip":
        return export_text(response)
    if response.headers.get("Content-Type") == XLSX_TYPE:  # packed, so a marker would hide in it
        with zipfile.ZipFile(io.BytesIO(response.content)) as book:
            return b"".join(book.read(name) for name in book.namelist())
    return b"".join(response.streaming_content) if response.streaming else response.content


@pytest.fixture
def former(world, rome_ids):  # noqa: F811
    sessions = open_sessions(world)
    leave(world, sessions)
    return {kind: client for kind, (client, _) in sessions.items()}


@pytest.mark.parametrize(
    ("template", "method", "body", "guest_status", "member_status"),
    ROUTES,
    ids=[f"{m} {t}" for t, m, *_ in ROUTES],
)
def test_every_group_route_is_the_404_of_a_missing_group_for_every_former_member(
    world,
    former,
    rome_ids,  # noqa: F811
    template,
    method,
    body,
    guest_status,
    member_status,
):
    payload = body(world) if body else None
    gone = call(APIClient(), {**rome_ids, "g": 999999}, template, method, payload)
    for kind in KINDS:
        response = call(former[kind], rome_ids, template, method, payload)
        assert (kind, response.status_code) == (kind, 404)
        assert response.content == gone.content, kind


def test_a_released_guest_session_reads_nothing(world):
    """The name goes back to the join page; the old session must not follow whoever takes it."""
    client, member = guest_session(world, "Rae")
    url = f"/api/groups/{world.rome.id}/"
    assert client.get(url).status_code == 200
    groups.release_guest(member)
    assert client.get(url).status_code == 404
    groups.claim_member(world.rome.share_token, member.id, [], world.c)
    assert client.get(url).status_code == 404
    assert client.get("/api/groups/").json() == []
    assert client.get("/api/me").json()["guest_memberships"] == []
    assert world.login(world.c).get(url).status_code == 200


# ---- no data ----


@pytest.fixture
def marked(world, rome_ids):  # noqa: F811
    """Every text Rome and its people hold carries the marker word."""
    sessions = open_sessions(world)
    outsider = world.login(world.c)
    for model, *fields in (
        (Group, "name"),
        (Expense, "description", "notes"),
        (RecurringRule, "description"),
        (Settlement, "notes"),
        (MerchantMemory, "description"),
        (SubscriptionAnswer, "label"),
        (PendingBankRow, "description", "merchant"),
    ):
        model.objects.update(**dict.fromkeys(fields, MARK))
    for member in Member.objects.all():
        Member.objects.filter(pk=member.pk).update(display_name=f"{MARK} {member.pk}")
    pets = categories.create_category(world.home.id, f"{MARK} pets")
    Budget.objects.update(category=pets)
    shop_rules.save_rule(
        world.rome,
        world.member(world.a, world.rome),
        match_text=MARK,
        category=world.groceries,
        preset="equal",
    )
    own_names.add_name(world.a, MARK)
    type(world.a).objects.filter(pk__in=[world.a.pk, world.b.pk]).update(display_name=MARK)
    fmt = make_format(world.a, "wise")
    type(fmt).objects.update(name=MARK)
    ids = {
        **rome_ids,
        "c": pets.id,
        "f": fmt.id,
        "n": own_names.list_names(world.a)[0].id,
        "t": world.rome.share_token,
    }
    return sessions, outsider, ids


# The join page shows the group's name and members to whoever has its link: that is what the link
# is for. Everybody else has no token to ask with.
WITH_THE_LINK = {("join/{t}/", "GET")}


def all_routes(world):
    yield from ((t, m, b(world) if b else None) for t, m, b, *_ in ROUTES)
    yield from (
        (t, m, {})
        for t, m, *_ in NON_GROUP_ROUTES
        # Signing out or deleting would end the session under test.
        if t not in ("auth/logout", "account/delete")
    )


def readers(world, client, ids) -> list[str]:
    found = []
    for template, method, payload in all_routes(world):
        if (template, method) in WITH_THE_LINK:
            continue
        if MARK.encode() in content(call(client, ids, template, method, payload)):
            found.append(f"{method} {template}")
    return found


def test_no_answer_shows_a_marker_to_an_outsider(world, marked):
    _, outsider, ids = marked
    assert readers(world, outsider, ids) == []
    assert readers(world, APIClient(), ids) == []


@pytest.mark.parametrize("kind", KINDS)
def test_no_answer_shows_a_marker_to_a_former_member(world, marked, kind):
    sessions, _, ids = marked
    leave(world, sessions)
    client = sessions[kind][0]
    assert readers(world, client, ids) == []
    # The link they once had is dead too, when somebody ended their access.
    assert call(client, ids, "join/{t}/", "GET", None).status_code == 404


def test_the_markers_are_there_for_a_member(world, marked):
    """Without this the two tests above could pass on an empty world."""
    _, _, ids = marked
    seen = set()
    for template, method, _ in all_routes(world):
        if method == "GET" and MARK.encode() in content(
            call(world.login(world.a), ids, template, "GET", None)
        ):
            seen.add(template)
    assert seen >= {
        "me",
        "groups/",
        "groups/{g}/",
        "groups/{g}/expenses/",
        "groups/{g}/expenses/export/",
        "groups/{g}/analytics/people/export/",
        "home/expenses/export/",
        "home/analytics/people/export/",
        "groups/{g}/summary/",
        "groups/{g}/analytics/people/",
        "groups/{g}/recurring/",
        "groups/{g}/settlements/",
        "groups/{g}/subscriptions/",
        "groups/{g}/shop-rules/",
        "groups/{g}/merchants/",
        "groups/{g}/descriptions/",
        "home/expenses/",
        "home/analytics/people/",
        "categories/",
        "bank-formats/",
        "account/own-names/",
        "account/export",
        "join/{t}/",
    }


def test_replaced_link_is_dead_for_look_join_claim_and_sign_up(world, api_a, settings):
    settings.REGISTRATION_OPEN = False
    old = world.rome.share_token
    placeholder = groups.add_placeholder_member(
        world.rome, "Pia", world.member(world.a, world.rome)
    )
    visitor = APIClient()
    assert visitor.get(f"/api/join/{old}/").status_code == 200
    assert visitor.get("/api/me").json()["can_register"] is True

    r = api_a.post(f"/api/groups/{world.rome.id}/share-link")
    assert r.status_code == 200
    new = r.json()["share_token"]
    assert new != old and len(new) >= 20

    assert visitor.get(f"/api/join/{old}/").status_code == 404
    body = {"display_name": "Vic"}
    assert visitor.post(f"/api/join/{old}/", body, format="json").status_code == 404
    claim = {"member_id": placeholder.id}
    assert visitor.post(f"/api/join/{old}/claim", claim, format="json").status_code == 404
    assert visitor.get("/api/me").json()["can_register"] is False
    # Everybody inside stays, the guest too, and the new link works.
    assert world.guest_client().get(f"/api/groups/{world.rome.id}/").status_code == 200
    assert visitor.get(f"/api/join/{new}/").status_code == 200
    assert visitor.get("/api/me").json()["can_register"] is True
    assert visitor.post(f"/api/join/{new}/", body, format="json").status_code == 200


def test_share_link_of_another_group_is_untouched(world, api_a):
    home = world.home.share_token
    api_a.post(f"/api/groups/{world.rome.id}/share-link")
    world.home.refresh_from_db()
    assert world.home.share_token == home


# ---- end access (ADR 025) ----


def money(group) -> dict:
    """Everything end access must not write, compared as a whole."""
    ids = list(Expense.all_objects.filter(group=group).order_by("id").values_list("id", flat=True))
    return {
        "expenses": list(Expense.all_objects.filter(pk__in=ids).order_by("id").values()),
        "payers": list(
            Expense.payers.rel.related_model.objects.filter(expense__in=ids).order_by("id").values()
        ),
        "splits": list(
            Expense.splits.rel.related_model.objects.filter(expense__in=ids).order_by("id").values()
        ),
        "settlements": list(Settlement.all_objects.filter(group=group).order_by("id").values()),
        "rules": list(RecurringRule.objects.filter(group=group).order_by("id").values()),
    }


def spend(world, client, payer: Member, cents: int = 9000) -> None:
    body = {
        "description": "Dinner",
        "amount_cents": cents,
        "date": "2026-10-01",
        "category": world.groceries.id,
        "payer_member": payer.id,
        "preset": "equal",
    }
    r = client.post(f"/api/groups/{payer.group_id}/expenses/", body, format="json")
    assert r.status_code == 201, r.content


@pytest.mark.parametrize("kind", ["ended guest", "ended account"])
def test_ended_access_reads_nothing_and_changes_no_balance(world, api_a, kind):
    client, member = open_sessions(world)[kind]
    spend(world, client, member)
    base = f"/api/groups/{world.rome.id}"
    before, nets = money(world.rome), balances.member_summaries(world.rome)
    old = world.rome.share_token

    r = api_a.post(f"{base}/members/{member.id}/end-access")
    assert r.status_code == 200, r.content

    # At once, for the session that is open.
    assert client.get(f"{base}/").status_code == 404
    assert client.get(f"{base}/expenses/").status_code == 404
    assert client.get("/api/groups/").json() == []
    assert client.get("/api/me").json()["guest_memberships"] == []
    assert client.get(f"/api/join/{old}/").status_code == 404
    # Nothing about money moved.
    assert money(world.rome) == before
    assert balances.member_summaries(world.rome) == nets
    assert nets[member.id]["net"] > 0
    # The name stays, marked, and nobody can take it.
    row = next(m for m in r.json()["members"] if m["id"] == member.id)
    assert (row["display_name"], row["status"]) == (member.display_name, "ended")
    assert (row["profile_id"], row["can_end_access"]) == (None, False)
    token = r.json()["share_token"]
    offered = APIClient().get(f"/api/join/{token}/").json()["unclaimed_members"]
    assert offered == []
    taken = APIClient().post(f"/api/join/{token}/claim", {"member_id": member.id}, format="json")
    assert (taken.status_code, taken.json()["code"]) == (409, "member_already_claimed")


def test_signing_in_with_an_ended_guest_session_attaches_nothing(world):
    client, gil = open_sessions(world)["ended guest"]
    groups.end_access(world.rome, world.member(world.a, world.rome), gil.id)
    body = {"email": "c@example.com", "password": "correct-horse-battery-9"}
    r = client.post("/api/auth/login", body, format="json")
    assert (r.status_code, r.json()["guest_refused"]) == (200, [])
    gil.refresh_from_db()
    assert (gil.profile_id, gil.claim_state) == (None, "ended")
    assert client.get(f"/api/groups/{world.rome.id}/").status_code == 404


def test_signing_out_with_an_ended_guest_session_does_not_free_the_name(world):
    client, gil = open_sessions(world)["ended guest"]
    groups.end_access(world.rome, world.member(world.a, world.rome), gil.id)
    assert client.post("/api/auth/logout").status_code == 200
    gil.refresh_from_db()
    assert gil.claim_state == "ended"
    groups.release_guest(gil)
    gil.refresh_from_db()
    assert gil.claim_state == "ended"


@pytest.mark.parametrize("kind", ["ended guest", "ended account"])
def test_an_ended_person_comes_back_through_the_new_link_as_somebody_new(world, api_a, kind):
    client, old = open_sessions(world)[kind]
    spend(world, client, old)
    base = f"/api/groups/{world.rome.id}"
    token = api_a.post(f"{base}/members/{old.id}/end-access").json()["share_token"]
    nets = api_a.get(f"{base}/balances/").json()["nets"]
    url = f"/api/join/{token}/"

    same = client.post(url, {"display_name": old.display_name}, format="json")
    assert (same.status_code, same.json()["code"]) == (400, "name_taken")
    r = client.post(url, {"display_name": "Back again"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["member_id"] != old.id
    detail = client.get(f"{base}/")
    assert detail.status_code == 200
    assert detail.json()["my_member_id"] == r.json()["member_id"]
    status = {m["id"]: m["status"] for m in detail.json()["members"]}
    assert status[old.id] == "ended"
    after = api_a.get(f"{base}/balances/").json()["nets"]
    assert after == {**nets, str(r.json()["member_id"]): 0}


@pytest.mark.parametrize("kind", ["ended guest", "ended account"])
def test_an_ended_person_may_claim_another_name_through_the_new_link(world, api_a, kind):
    """Claim asks the same "already in the group" question as join (review round 3)."""
    client, old = open_sessions(world)[kind]
    base = f"/api/groups/{world.rome.id}"
    pia = api_a.post(f"{base}/members/", {"display_name": "Pia"}, format="json").json()
    token = api_a.post(f"{base}/members/{old.id}/end-access").json()["share_token"]
    r = client.post(f"/api/join/{token}/claim", {"member_id": pia["id"]}, format="json")
    assert (r.status_code, r.json().get("member_id")) == (200, pia["id"])
    assert client.get(f"{base}/").status_code == 200


def test_who_may_end_whose_access(world, api_a, api_b):
    sessions = open_sessions(world)
    eve_client, eve = sessions["ended account"]
    base = f"/api/groups/{world.rome.id}"
    ann, bea = world.member(world.a, world.rome), world.member(world.b, world.rome)
    pia = groups.add_placeholder_member(world.rome, "Pia", ann)
    ended = sessions["ended guest"][1]
    groups.end_access(world.rome, ann, ended.id)
    world.rome.refresh_from_db()
    token = world.rome.share_token
    before = list(Member.objects.order_by("id").values())

    def end(client, member_id):
        r = client.post(f"{base}/members/{member_id}/end-access")
        return r.status_code, r.json().get("code")

    assert end(eve_client, bea.id) == (403, "joined_earlier")
    assert end(eve_client, ann.id) == (403, "joined_earlier")
    assert end(api_a, ann.id) == (400, "own_access")
    assert end(world.guest_client(), eve.id) == (401, "not_authenticated")
    assert end(world.login(world.c), eve.id) == (404, "not_found")
    assert end(api_a, pia.id) == (409, "no_access_to_end")
    assert end(api_a, ended.id) == (409, "no_access_to_end")
    assert end(api_a, world.member(world.a, world.home).id) == (404, "not_found")
    assert list(Member.objects.order_by("id").values()) == before
    world.rome.refresh_from_db()
    assert world.rome.share_token == token

    # The page offers exactly what the service allows.
    offered = {
        m["display_name"] for m in api_b.get(f"{base}/").json()["members"] if m["can_end_access"]
    }
    assert offered == {"Gus", "Rae", "Del", "Eve"}
    assert not any(
        m["can_end_access"] for m in world.guest_client().get(f"{base}/").json()["members"]
    )
    assert end(api_b, eve.id) == (200, None)


def test_two_members_with_the_same_claim_time_cannot_end_each_other(world, api_a, api_b):
    """Migration 0009 gave every older member one time."""
    ann, bea = world.member(world.a, world.rome), world.member(world.b, world.rome)
    Member.objects.filter(pk=bea.pk).update(guest_claimed_at=ann.guest_claimed_at)
    base = f"/api/groups/{world.rome.id}/members"
    assert api_a.post(f"{base}/{bea.id}/end-access").status_code == 403
    assert api_b.post(f"{base}/{ann.id}/end-access").status_code == 403
    assert api_b.post(f"{base}/{world.gus.id}/end-access").status_code == 200


def test_a_stranger_who_ended_somebody_is_ended_by_the_creator(world, api_a):
    sessions = open_sessions(world)
    stranger, stranger_member = sessions["deleted account"]  # an account that joined second
    eve_client, eve = sessions["ended account"]
    base = f"/api/groups/{world.rome.id}"
    assert stranger.post(f"{base}/members/{eve.id}/end-access").status_code == 200
    assert eve_client.get(f"{base}/").status_code == 404
    r = api_a.post(f"{base}/members/{stranger_member.id}/end-access")
    assert r.status_code == 200
    assert stranger.get(f"{base}/").status_code == 404
    back = eve_client.post(
        f"/api/join/{r.json()['share_token']}/", {"display_name": "Eve 2"}, format="json"
    )
    assert back.status_code == 200
    assert eve_client.get(f"{base}/").status_code == 200


def test_ended_main_group_is_cleared_and_the_partners_home_stays(world, api_a, api_b):
    groups.set_kind(world.rome, "trip")
    home_b = world.member(world.b, world.home)
    partner = api_a.get("/api/home/analytics/people/").json()
    r = api_a.post(f"/api/groups/{world.home.id}/members/{home_b.id}/end-access")
    assert r.status_code == 200, r.content
    world.b.refresh_from_db()
    assert world.b.main_group_id is None
    links = (
        type(world.b)._meta.apps.get_model("ledger", "GroupLink").objects.filter(profile=world.b)
    )
    assert not links.exists()
    assert api_b.get("/api/home/analytics/").status_code == 404
    assert api_b.get(f"/api/groups/{world.home.id}/").status_code == 404
    assert api_b.get(f"/api/groups/{world.rome.id}/").status_code == 200
    assert api_a.get("/api/home/analytics/").status_code == 200
    after = api_a.get("/api/home/analytics/people/").json()
    assert after["total_cents"] == partner["total_cents"]


def test_ending_access_to_a_trip_takes_it_out_of_home_only(world, api_a, api_b):
    b_rome = world.member(world.b, world.rome)
    r = api_a.post(f"/api/groups/{world.rome.id}/members/{b_rome.id}/end-access")
    assert r.status_code == 200
    world.b.refresh_from_db()
    assert world.b.main_group_id == world.home.id
    assert [g["id"] for g in api_b.get("/api/groups/").json()] == [world.home.id]
    export = content(api_b.get("/api/account/export"))
    assert b'"name": "Home"' in export and b'"name": "Rome"' not in export


def test_ended_uploader_leaves_no_row_waiting(world, api_a):
    from tests.bank_formats_kit import stage

    b_rome = world.member(world.b, world.rome)
    batch = stage(world.rome, b_rome, "revolut_review.csv").batch
    assert batch.bank_rows.filter(status="pending").exists()
    api_a.post(f"/api/groups/{world.rome.id}/members/{b_rome.id}/end-access")
    assert not batch.bank_rows.filter(status="pending").exists()
    assert batch.bank_rows.count() > 0  # skipped, never deleted


def reached(stub) -> set[str]:
    names = {c["endpoint"].rsplit("/", 1)[1] for c in stub.calls}
    stub.calls.clear()
    return names


def test_no_push_about_the_group_reaches_an_ended_person(
    world, api_a, push, django_capture_on_commit_callbacks
):
    _, eve = open_sessions(world)["ended account"]
    device(world.b, "bea-phone")
    device(eve.profile, "eve-phone")
    base = f"/api/groups/{world.rome.id}"
    expense = world.expense_body(world.rome, world.a, preset="equal")
    ann, bea = world.member(world.a, world.rome), world.member(world.b, world.rome)
    payment = {"from_member": eve.id, "to_member": bea.id, "amount_cents": 5}
    payment |= {"date": "2026-10-01"}

    def both():
        with django_capture_on_commit_callbacks(execute=True):
            assert api_a.post(f"{base}/expenses/", expense, format="json").status_code == 201
            r = api_a.post(f"{base}/settlements/", payment, format="json")
            assert r.status_code == 201

    both()
    assert reached(push) == {"bea-phone", "eve-phone"}
    groups.end_access(world.rome, ann, eve.id)
    both()
    assert reached(push) == {"bea-phone"}


@pytest.mark.parametrize("ended", [False, True])
def test_scheduled_pushes_of_a_home_stop_with_the_access(world, push, ended):
    """Budget alert and weekly summary: both start from the people of the main group."""
    monday = datetime.date(2026, 10, 5)
    home_a, home_b = world.member(world.a, world.home), world.member(world.b, world.home)
    for profile, name in ((world.a, "ann-phone"), (world.b, "bea-phone")):
        device(profile, name)
        type(profile).objects.filter(pk=profile.pk).update(notify_weekly=True)
    expenses.create_expense_from_preset(
        world.home,
        preset="equal",
        payer_id=home_a.id,
        description="Dinner",
        currency="EUR",
        date=monday - datetime.timedelta(days=2),
        category=world.groceries,
        amount_cents=5000,
    )
    with time_machine.travel(datetime.datetime(2026, 10, 5, 8, 0, tzinfo=ROME), tick=False):
        budgets.create_budget(world.home, world.groceries, 100, world.a)
        if ended:
            groups.end_access(world.home, home_a, home_b.id)
        call_command("send_notifications")
    assert reached(push) == ({"ann-phone"} if ended else {"ann-phone", "bea-phone"})


@pytest.mark.parametrize("ended", [False, True])
def test_a_price_change_is_pushed_to_an_ended_person_no_more(world, push, ended):
    """Their name still has a share in the payment that changed the price (ADR 025), which is what
    the push looks for: only the missing account keeps it from them."""
    eve = open_sessions(world)["ended account"][1]
    for profile, name in ((world.b, "bea-phone"), (eve.profile, "eve-phone")):
        device(profile, name)
    tracked_netflix(world, world.rome)
    if ended:
        groups.end_access(world.rome, world.member(world.a, world.rome), eve.id)
    newest = pay(world, world.rome, 1399, datetime.date(2026, 11, 5))
    assert newest.splits.filter(member=eve, owed_cents__gt=0).exists()
    notifications.send_price_changes(datetime.date(2026, 11, 6))
    assert reached(push) == ({"bea-phone"} if ended else {"bea-phone", "eve-phone"})


def test_rules_with_an_ended_member_keep_running(world, api_a):
    from ledger.services import recurring

    ann = world.member(world.a, world.rome)
    _, eve = open_sessions(world)["ended account"]
    for payer, name in ((eve, "Paid by Eve"), (ann, "Split with Eve")):
        recurring.create_rule(
            world.rome,
            description=name,
            amount_cents=1000,
            payer=payer,
            split_type="equal",
            split_params={},
            category=world.groceries,
            frequency="monthly",
            day_of_month=1,
            start_date=datetime.date(2026, 10, 1),
        )
    groups.end_access(world.rome, ann, eve.id)
    result = recurring.generate_due(datetime.date(2026, 10, 1))
    assert (len(result.created), result.failed) == (2, [])
    nets = balances.net_balances(world.rome)
    assert sum(nets.values()) == 0 and nets[eve.id] != 0


def test_a_deleted_accounts_name_can_be_ended_and_the_link_is_replaced(world, api_a):
    """Old data cannot tell it from a guest (ADR 025), so it is accepted: the name is marked."""
    sessions = open_sessions(world)
    member = sessions["deleted account"][1]
    delete_account(member.profile, [])
    old = world.rome.share_token
    r = api_a.post(f"/api/groups/{world.rome.id}/members/{member.id}/end-access")
    assert (r.status_code, r.json()["share_token"] != old) == (200, True)
    member.refresh_from_db()
    assert member.claim_state == "ended"


def test_a_deleted_accounts_name_stays_guest(world):
    sessions = open_sessions(world)
    member = sessions["deleted account"][1]
    leave(world, sessions)
    member.refresh_from_db()
    assert member.claim_state == "guest"
