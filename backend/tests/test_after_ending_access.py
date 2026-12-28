"""What is left after ending a person's access (076, ADR 032): new splits, rules, undo, leaving."""

import pytest
from rest_framework.test import APIClient

from importers.banks import shop_rules
from ledger.models import Expense, Member, RecurringRule
from ledger.services import balances, merchants, recurring
from tests.bank_formats_kit import stage
from tests.flat_world import DAY, Flat
from tests.push_stub import device

pytestmark = pytest.mark.django_db


@pytest.fixture
def flat(db):
    return Flat()


def bank_rows(flat, name="Ann") -> dict:
    batch = stage(flat.group, flat.member(name), "revolut_review.csv").batch
    return {r.description: r for r in batch.bank_rows.all()}


# ---- KEY 1: a new equal split ----


def typed(flat, **over) -> int:
    r = flat.add(**over)
    assert r.status_code == 201, r.content
    return r.json()["id"]


def by_bank(flat) -> int:
    row = bank_rows(flat)["Esselunga"]
    r = flat.client("Ann").post(
        f"{flat.base}/bank-rows/{row.id}/resolve",
        {"decision": "shared", "preset": "equal", "category": flat.groceries.id},
        format="json",
    )
    assert r.status_code == 200, r.content
    return r.json()["expense"]


def by_bulk(flat) -> int:
    shop_rules.save_rule(
        flat.group,
        flat.member("Ann"),
        match_text="Esselunga",
        category=flat.groceries,
        preset="equal",
    )
    bank_rows(flat)
    r = flat.client("Ann").post(
        f"{flat.base}/bank-rows/resolve-suggested", {"all": True}, format="json"
    )
    assert len(r.json()["created"]) == 1, r.content
    return r.json()["created"][0]["expense"]


def by_rule(flat) -> int:
    flat.rule()
    result = recurring.generate_due(DAY)
    assert (len(result.created), result.failed) == (1, [])
    return result.created[0].id


WAYS = {
    "typed equal": lambda f: typed(f, preset="equal"),
    "typed without a preset": typed,
    "bank row": by_bank,
    "bank bulk": by_bulk,
    "daily job": by_rule,
}
# (between three, between Ann and Bea): 10.00, and the 45.20 of the bank file.
CENTS = {1000: ([334, 333, 333], [500, 500]), 4520: ([1507, 1507, 1506], [2260, 2260])}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("ended", [False, True])
def test_a_new_equal_split_after_ending_access_is_between_the_others_only(flat, way, ended):
    if ended:
        flat.end("Eve")
    expense = Expense.objects.get(pk=WAYS[way](flat))
    three, two = CENTS[expense.amount_cents]
    names = ("Ann", "Bea") if ended else ("Ann", "Bea", "Eve")
    assert flat.shares(expense.id) == dict(zip(names, two if ended else three, strict=True))


def test_half_works_again_when_two_people_are_left(flat):
    refused = flat.add(preset="half")
    assert (refused.status_code, refused.json()["code"]) == (400, "invalid_params")
    flat.end("Eve")
    assert flat.shares(typed(flat, preset="half")) == {"Ann": 500, "Bea": 500}


# ---- KEY 2: nothing of the past moves ----


def test_ending_and_leaving_change_no_past_expense_and_no_balance(flat):
    typed(flat, preset="equal", amount_cents=1200)
    typed(flat, payer="Eve", preset="equal")
    balances.record_settlement(flat.group, flat.member("Eve"), flat.member("Ann"), 50, DAY)
    money, nets = flat.money(), balances.member_summaries(flat.group)
    assert nets[flat.id("Eve")]["net"] != 0

    def unchanged(step: str) -> None:
        assert flat.money() == money, step
        assert balances.member_summaries(flat.group) == nets, step

    flat.end("Eve")
    unchanged("end")
    flat.restore("Eve")
    unchanged("undo")
    flat.claim("Eve")
    unchanged("claim")
    r = flat.client("Eve").post(f"{flat.base}/leave", {"accept_open_balance": True}, format="json")
    assert r.status_code == 200, r.content
    unchanged("leave")


def test_an_old_expense_keeps_its_people_when_it_is_edited(flat):
    old = typed(flat, preset="equal", amount_cents=900)
    flat.end("Eve")
    url = f"{flat.base}/expenses/{old}/"
    r = flat.client("Ann").patch(url, {"amount_cents": 1200}, format="json")
    assert r.status_code == 200, r.content
    assert flat.shares(old) == {"Ann": 400, "Bea": 400, "Eve": 400}
    r = flat.client("Ann").patch(url, {"amount_cents": 1500, "preset": "equal"}, format="json")
    assert r.status_code == 200, r.content
    assert flat.shares(old) == {"Ann": 500, "Bea": 500, "Eve": 500}


# ---- KEY 4: an old guest session ----


def test_a_guest_session_from_before_the_end_stays_closed_after_undo(flat):
    lost, new = APIClient(), APIClient()
    joined = lost.post(
        f"/api/join/{flat.group.share_token}/", {"display_name": "Gil"}, format="json"
    )
    assert joined.status_code == 200
    assert lost.get(f"{flat.base}/").status_code == 200
    flat.end("Gil")
    flat.restore("Gil")
    assert lost.get(f"{flat.base}/").status_code == 404
    flat.claim("Gil", new)
    assert new.get(f"{flat.base}/").status_code == 200
    assert lost.get(f"{flat.base}/").status_code == 404
    assert lost.get("/api/me").json()["guest_memberships"] == []


# ---- KEY 5: rules ----


def test_a_rule_paid_by_an_ended_person_is_paused_and_the_others_are_told(
    flat, push, django_capture_on_commit_callbacks
):
    for name, profile in flat.profiles.items():
        device(profile, f"{name.lower()}-phone")
    hers, ours = flat.rule("Eve"), flat.rule("Ann", description="Internet")
    with django_capture_on_commit_callbacks(execute=True):
        flat.end("Eve")
    result = recurring.generate_due(DAY)
    assert [e.description for e in result.created] == ["Internet"]
    assert result.failed == []
    assert flat.shares(result.created[0].id) == {"Ann": 500, "Bea": 500}
    assert sum(balances.net_balances(flat.group).values()) == 0
    hers.refresh_from_db()
    ours.refresh_from_db()
    assert (hers.paused, hers.paused_for_id) == (True, flat.id("Eve"))
    assert (ours.paused, ours.paused_for_id) == (False, None)
    told = [(c["endpoint"].rsplit("/", 1)[1], c["payload"]["body"]) for c in push.calls]
    assert told == [("bea-phone", "Rent is paused: Eve no longer has access")]


# ---- KEY 6: a stored shop rule ----


def test_a_stored_shop_rule_never_gives_an_ended_person_a_share(flat):
    ann, eve = flat.id("Ann"), flat.id("Eve")
    split = {"cents": {str(ann): 60, str(eve): 40}}
    shop_rules.save_rule(
        flat.group,
        flat.member("Ann"),
        match_text="Esselunga",
        category=flat.groceries,
        preset="exact",
        params=split,
    )
    points = {"basis_points": {str(ann): 6000, str(eve): 4000}}
    merchants.learn(
        flat.group,
        text="Farmacia Centrale",
        description="Pharmacy",
        category=flat.dining,
        preset="percentage",
        params=points,
    )
    shop_rules.save_rule(
        flat.group,
        flat.member("Ann"),
        match_text="Transfer to Bea",
        category=flat.dining,
        preset="equal",
    )
    flat.end("Eve")
    rows = bank_rows(flat)
    client = flat.client("Ann")
    shop, pharmacy = rows["Esselunga"].id, rows["Farmacia Centrale"].id

    r = client.post(f"{flat.base}/bank-rows/resolve-suggested", {"all": True}, format="json").json()
    assert {(x["row"], x["code"]) for x in r["refused"]} == {
        (shop, "no_confident_suggestion"),
        (pharmacy, "no_confident_suggestion"),
    }
    # The rule that names nobody goes through, without Eve.
    [made] = r["created"]
    assert flat.shares(made["expense"]) == {"Ann": 5000, "Bea": 5000}

    seen = {x["id"]: x["suggestion"] for x in client.get(f"{flat.base}/bank-rows/").json()["rows"]}
    assert (seen[shop]["category"], seen[shop]["preset"]) == (flat.groceries.id, "equal")
    # A page opened before the end still holds the old split.
    stale = {"row": shop, "decision": "shared", "preset": "exact", "params": split}
    r = client.post(f"{flat.base}/bank-rows/resolve-chosen", {"items": [stale]}, format="json")
    assert [x["code"] for x in r.json()["refused"]] == ["member_not_in_group"]
    r = client.post(
        f"{flat.base}/bank-rows/resolve-chosen",
        {"items": [{"row": pharmacy, "decision": "shared"}]},
        format="json",
    )
    assert flat.shares(r.json()["created"][0]["expense"]) == {"Ann": 600, "Bea": 600}

    flat.restore("Eve")
    [again] = [x for x in client.get(f"{flat.base}/bank-rows/").json()["rows"] if x["id"] == shop]
    assert again["suggestion"]["params"] == split
    assert (again["suggestion"]["preset"], again["suggestion"]["basis"]) == ("exact", "rule")


def test_the_flat_has_everybody_the_tests_need(flat):
    assert Member.objects.filter(group=flat.group, access_ended_at=None).count() == 3
    assert not RecurringRule.objects.filter(group=flat.group).exists()
