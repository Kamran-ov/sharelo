"""What is left after ending a person's access (076, ADR 032): new splits, rules, undo, leaving."""

import datetime
import re
import threading
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.services.account import delete_account
from accounts.services.auth import register
from importers.banks import review, shop_rules
from ledger.models import Expense, Member, RecurringRule
from ledger.services import balances, groups, merchants, recurring, subscriptions
from ledger.services.analytics import Lens
from ledger.services.insights import Scope
from tests.bank_formats_kit import stage
from tests.flat_world import DAY, Flat
from tests.push_stub import device
from tests.source_scan import backend_sources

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
    # As the form sends it, then as a client that names no split.
    r = flat.client("Ann").patch(url, {"amount_cents": 1200, "preset": "equal"}, format="json")
    assert r.status_code == 200, r.content
    assert flat.shares(old) == {"Ann": 400, "Bea": 400, "Eve": 400}
    r = flat.client("Ann").patch(url, {"amount_cents": 1500}, format="json")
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
    cents = {"cents": {str(ann): 2712, str(eve): 1808}}  # the row's 45.20
    stale = {"row": shop, "decision": "shared", "preset": "exact", "params": cents}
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


# ---- naming somebody on purpose ----


def test_a_late_bill_may_still_name_the_ended_person(flat):
    flat.end("Eve")
    ann, eve = flat.id("Ann"), flat.id("Eve")
    exact = {"preset": "exact", "params": {"cents": {str(ann): 700, str(eve): 300}}}
    assert flat.shares(typed(flat, **exact)) == {"Ann": 700, "Eve": 300}
    # She paid it; who shares is still the others.
    assert flat.shares(typed(flat, payer="Eve", preset="equal")) == {"Ann": 500, "Bea": 500}


RULE = {
    "description": "Rent",
    "amount_cents": 1000,
    "frequency": "monthly",
    "day_of_month": 1,
    "start_date": "2026-10-01",
}


@pytest.mark.parametrize("name", ["Bea", "Eve"])
def test_a_standing_split_cannot_name_an_ended_person(flat, name):
    """The same requests with Bea, who still has access, work."""
    flat.end("Eve")
    ann, other = flat.id("Ann"), flat.id(name)
    client, ok = flat.client("Ann"), name == "Bea"
    points = {"basis_points": {str(ann): 6000, str(other): 4000}}
    base = {**RULE, "category": flat.groceries.id}
    for payer, split_type, params in (
        (other, "equal", {}),
        (ann, "percentage", points),
        (ann, "full_for_other", {"other_id": other}),
    ):
        body = {**base, "payer": payer, "split_type": split_type, "split_params": params}
        r = client.post(f"{flat.base}/recurring/", body, format="json")
        if ok:
            assert r.status_code == 201, r.content
        else:
            assert (r.status_code, r.json()["code"]) == (409, "rule_needs_ended_member")
            assert "Eve no longer has access" in r.json()["detail"]
    r = client.post(
        f"{flat.base}/shop-rules/",
        {
            "match_text": "Coop",
            "category": flat.groceries.id,
            "preset": "percentage",
            "params": points,
        },
        format="json",
    )
    assert r.status_code == (201 if ok else 400), r.content
    assert RecurringRule.objects.filter(group=flat.group).count() == (3 if ok else 0)


def test_a_resting_shop_rule_can_be_edited_and_still_gives_no_share(flat):
    points = {"basis_points": {str(flat.id("Ann")): 6000, str(flat.id("Eve")): 4000}}
    rule = shop_rules.save_rule(
        flat.group,
        flat.member("Ann"),
        match_text="Esselunga",
        category=flat.groceries,
        preset="percentage",
        params=points,
    )
    flat.end("Eve")
    url, client = f"{flat.base}/shop-rules/{rule.id}/", flat.client("Ann")
    same = {"preset": "percentage", "params": points}
    r = client.patch(url, {"category": flat.dining.id, **same}, format="json")
    assert (r.status_code, r.json()["params"]) == (200, points), r.content
    swapped = {"basis_points": {str(flat.id("Ann")): 5000, str(flat.id("Eve")): 5000}}
    r = client.patch(url, {"preset": "percentage", "params": swapped}, format="json")
    assert (r.status_code, r.json()["code"]) == (400, "member_not_in_group")
    hint = review.suggest(bank_rows(flat)["Esselunga"])
    assert (hint.category, hint.preset, hint.basis) == (flat.dining, "equal", "hint")


def test_undo_brings_a_rule_back_but_not_a_learned_shop_that_was_used_meanwhile(flat):
    """A learned shop holds the newest decision (030), a rule what somebody saved (ADR 032)."""
    points = {"basis_points": {str(flat.id("Ann")): 6000, str(flat.id("Eve")): 4000}}
    hers = {"category": flat.groceries, "preset": "percentage", "params": points}
    ann = flat.member("Ann")
    rule = shop_rules.save_rule(flat.group, ann, match_text="Esselunga", **hers)
    used, unused = (
        merchants.learn(flat.group, text=t, description=t, **hers)
        for t in ("Farmacia Centrale", "Coop")
    )
    flat.end("Eve")
    rows = bank_rows(flat)
    for name in ("Esselunga", "Farmacia Centrale"):
        made = review.resolve_row(rows[name], ann, "shared")
        assert set(flat.shares(made.expense.id)) == {"Ann", "Bea"}
    flat.restore("Eve")
    for kept in (rule, used, unused):
        kept.refresh_from_db()
    assert (rule.preset, rule.params) == ("percentage", points)
    assert (unused.preset, unused.params) == ("percentage", points)
    assert (used.preset, used.params) == ("equal", {})


def test_a_category_default_naming_an_ended_person_rests_until_undo(flat):
    client, url = flat.client("Ann"), f"{flat.base}/category-defaults/"
    points = {"basis_points": {str(flat.id("Ann")): 6000, str(flat.id("Eve")): 4000}}
    hers = {"preset": "percentage", "params": points}
    key = str(flat.groceries.id)
    assert client.put(url, {key: hers}, format="json").status_code == 200
    flat.end("Eve")
    assert flat.shares(typed(flat)) == {"Ann": 500, "Bea": 500}
    # The page sends every stored default back when one of them changes.
    other = {str(flat.dining.id): {"preset": "personal"}}
    r = client.put(url, {**client.get(url).json(), **other}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()[key] == hers
    flat.restore("Eve")
    assert flat.shares(typed(flat)) == {"Ann": 600, "Eve": 400}


def test_with_one_person_left_new_expenses_are_theirs_and_the_old_debt_is_settled(db):
    flat = Flat(("Ann", "Eve"))
    typed(flat, preset="equal")
    flat.end("Eve")
    client = flat.client("Ann")
    assert flat.shares(typed(flat, preset="equal")) == {"Ann": 1000}
    row = bank_rows(flat)["Farmacia Centrale"]
    r = client.post(
        f"{flat.base}/bank-rows/{row.id}/resolve", {"decision": "shared"}, format="json"
    )
    assert flat.shares(r.json()["expense"]) == {"Ann": 1200}
    assert client.get(f"{flat.base}/").json()["is_solo"] is False
    [debt] = client.get(f"{flat.base}/balances/").json()["transfers"]
    assert (debt["from_member"], debt["amount_cents"]) == (flat.id("Eve"), 500)
    paid = {k: debt[k] for k in ("from_member", "to_member", "amount_cents")}
    r = client.post(f"{flat.base}/settlements/", {**paid, "date": "2026-10-02"}, format="json")
    assert r.status_code == 201, r.content
    assert client.get(f"{flat.base}/balances/").json()["transfers"] == []


# ---- from last time ----


def test_what_was_used_last_time_is_suggested_without_the_ended_person(flat):
    ann, eve = flat.id("Ann"), flat.id("Eve")
    typed(flat, description="Pizza", preset="equal")
    typed(flat, description="Taxi", payer="Eve", preset="personal")
    typed(
        flat,
        description="Museum",
        preset="shares",
        params={"shares": {str(ann): 1, str(eve): 1}},
    )

    def seen() -> dict:
        rows = flat.client("Ann").get(f"{flat.base}/descriptions/").json()
        return {r["description"]: (r["split"] and r["split"]["preset"], r["payer"]) for r in rows}

    assert seen() == {"Pizza": ("equal", ann), "Taxi": ("personal", eve), "Museum": ("shares", ann)}
    flat.end("Eve")
    assert seen() == {"Pizza": ("equal", ann), "Taxi": (None, None), "Museum": (None, ann)}


# ---- rules ----


def test_exactly_the_rules_that_need_the_person_are_paused(flat):
    ann, bea, eve = flat.id("Ann"), flat.id("Bea"), flat.id("Eve")
    needs = {
        "payer": flat.rule("Eve"),
        "percentage": flat.rule(
            "Ann", "percentage", {"basis_points": {str(ann): 6000, str(eve): 4000}}
        ),
        "exact": flat.rule("Ann", "exact", {"cents": {str(ann): 600, str(eve): 400}}),
        "shares": flat.rule("Ann", "shares", {"shares": {str(bea): 1, str(eve): 2}}),
        "all for": flat.rule("Ann", "full_for_other", {"other_id": eve}),
    }
    goes_on = {
        "equal": flat.rule("Ann"),
        "personal": flat.rule("Bea", "personal"),
        "percentage of two": flat.rule(
            "Ann", "percentage", {"basis_points": {str(ann): 6000, str(bea): 4000}}
        ),
        "all for Bea": flat.rule("Ann", "full_for_other", {"other_id": bea}),
    }
    by_hand = flat.rule("Eve")
    recurring.pause_rule(by_hand)
    flat.end("Eve")
    for name, rule in needs.items():
        rule.refresh_from_db()
        assert (name, rule.paused, rule.paused_for_id) == (name, True, eve)
    for name, rule in goes_on.items():
        rule.refresh_from_db()
        assert (name, rule.paused, rule.paused_for_id) == (name, False, None)
    by_hand.refresh_from_db()
    assert (by_hand.paused, by_hand.paused_for_id) == (True, None)
    result = recurring.generate_due(DAY)
    assert (len(result.created), result.failed, result.paused) == (len(goes_on), [], [])


def test_the_daily_job_pauses_a_rule_from_before_this_release_once(
    flat, push, django_capture_on_commit_callbacks
):
    device(flat.profiles["Ann"], "ann-phone")
    device(flat.profiles["Bea"], "bea-phone")
    first, second = flat.rule("Eve"), flat.rule("Eve", description="Internet")
    # As 067 left it: the access ended and no rule was touched.
    Member.objects.filter(pk=flat.id("Eve")).update(profile=None, access_ended_at=timezone.now())

    def run() -> str:
        out = StringIO()
        with django_capture_on_commit_callbacks(execute=True):
            call_command("run_daily", "--today=2026-10-01", stdout=out)
        return out.getvalue()

    printed = run()
    assert "rules paused: 2" in printed and "rules failed: 0" in printed
    assert not Expense.objects.filter(group=flat.group).exists()
    body = "Rent and 1 more are paused: Eve no longer has access"
    told = [(c["endpoint"].rsplit("/", 1)[1], c["payload"]["body"]) for c in push.calls]
    assert told == [("ann-phone", body), ("bea-phone", body)]
    push.calls.clear()
    assert "rules paused: 0" in run()
    assert push.calls == []
    for rule in (first, second):
        rule.refresh_from_db()
        assert (rule.paused, rule.next_date) == (True, DAY)


@pytest.mark.reads_docs
def test_the_query_in_the_runbook_counts_what_the_daily_job_pauses(flat):
    text = (Path(__file__).resolve().parents[2] / "docs" / "ops.md").read_text()
    [query] = re.findall(r"^WITH ended AS.*?;$", text, re.M | re.S)
    ann, eve = flat.id("Ann"), flat.id("Eve")
    flat.rule("Eve")
    flat.rule("Ann", "percentage", {"basis_points": {str(ann): 6000, str(eve): 4000}})
    flat.rule("Ann", "exact", {"cents": {str(ann): 600, str(eve): 400}})
    flat.rule("Ann", "shares", {"shares": {str(ann): 1, str(eve): 1}})
    flat.rule("Ann", "full_for_other", {"other_id": eve})
    # Not counted: needs nobody, paused by hand, deleted, ended, due later.
    flat.rule("Ann")
    flat.rule("Ann", "full_for_other", {"other_id": flat.id("Bea")})
    recurring.pause_rule(flat.rule("Eve"))
    recurring.delete_rule(flat.rule("Eve"))
    RecurringRule.objects.filter(pk=flat.rule("Eve").pk).update(
        end_date=DAY, next_date=DAY + datetime.timedelta(days=31)
    )
    flat.rule("Eve", start_date=timezone.localdate() + datetime.timedelta(days=40))
    Member.objects.filter(pk=eve).update(profile=None, access_ended_at=timezone.now())
    with connection.cursor() as cursor:
        cursor.execute(query)
        [counted] = cursor.fetchone()
    result = recurring.generate_due(timezone.localdate())
    assert (counted, len(result.paused), result.failed) == (5, 5, [])


@pytest.fixture(autouse=True)
def _no_ecb(monkeypatch):
    monkeypatch.setattr("ledger.management.commands.run_daily.fetch_ecb_rates", lambda: 0)


def test_a_paused_rule_resumes_only_with_another_payer(flat):
    rule, client = flat.rule("Eve"), flat.client("Ann")
    flat.end("Eve")
    url = f"{flat.base}/recurring/{rule.id}"

    def card():
        return client.get(f"{flat.base}/").json()["paused_rules"]

    row = {"id": rule.id, "description": "Rent", "member": flat.id("Eve")}
    assert card() == [{**row, "needs_change": True}]
    r = client.post(f"{url}/resume")
    assert (r.status_code, r.json()["code"]) == (409, "rule_needs_ended_member")
    rule.refresh_from_db()
    assert (rule.paused, rule.paused_for_id) == (True, flat.id("Eve"))

    # While it is paused any field can be edited, one at a time.
    assert client.patch(f"{url}/", {"amount_cents": 1100}, format="json").status_code == 200
    r = client.patch(f"{url}/", {"payer": flat.id("Bea")}, format="json")
    assert r.status_code == 200, r.content
    assert card() == [{**row, "needs_change": False}]
    r = client.post(f"{url}/resume")
    assert (r.status_code, r.json()["paused"], r.json()["paused_for"]) == (200, False, None)
    assert card() == []
    r = client.patch(f"{url}/", {"payer": flat.id("Eve")}, format="json")
    assert (r.status_code, r.json()["code"]) == (409, "rule_needs_ended_member")


@pytest.mark.parametrize("how", ["keep paused", "delete"])
def test_the_card_goes_when_somebody_decides(flat, how):
    rule, client = flat.rule("Eve"), flat.client("Bea")
    flat.end("Eve")
    url = f"{flat.base}/recurring/{rule.id}/"
    r = client.post(f"{url}pause") if how == "keep paused" else client.delete(url)
    assert r.status_code in (200, 204)
    assert client.get(f"{flat.base}/").json()["paused_rules"] == []
    assert recurring.generate_due(DAY).created == []


def test_all_for_the_other_never_moves_to_somebody_else(db):
    flat = Flat(("Ann", "Eve"))
    rule = flat.rule("Ann", "full_for_other")
    assert rule.split_params == {"other_id": flat.id("Eve")}
    # Saved before 076, without the name.
    RecurringRule.objects.filter(pk=rule.pk).update(split_params={})
    flat.end("Eve")
    groups.join_group_by_token(flat.group.share_token, "Cid", None)
    rule.refresh_from_db()
    assert rule.paused
    result = recurring.generate_due(DAY)
    assert (result.created, result.failed) == ([], [])
    # A shop rule saved the same way waits for a look instead of charging Cid.
    shop = shop_rules.save_rule(
        flat.group,
        flat.member("Ann"),
        match_text="Esselunga",
        category=flat.groceries,
        preset="full_for_other",
    )
    assert shop.params == {"other_id": flat.id("Cid")}
    type(shop).objects.filter(pk=shop.pk).update(params={})
    row = bank_rows(flat)["Esselunga"]
    hint = review.suggest(row)
    assert (hint.preset, hint.basis) == ("equal", "hint")


def test_yearly_cost_of_an_equal_rule_is_shared_by_those_who_share(flat):
    flat.rule("Ann")
    flat.end("Eve")

    def cost(name: str) -> int:
        lens = Lens(member=flat.id(name))
        lines = subscriptions.subscriptions(Scope(flat.group, home=False, lens=lens), DAY)
        return sum(line.cents for line in lines)

    assert {n: cost(n) for n in ("Ann", "Bea", "Eve")} == {"Ann": 6000, "Bea": 6000, "Eve": 0}


# ---- undo ----


def test_who_may_give_access_back(flat):
    guest = APIClient()
    guest.post(f"/api/join/{flat.group.share_token}/", {"display_name": "Gil"}, format="json")
    cid = register("cid@flat.example", "correct-horse-battery-9", "Cid")
    outsider = APIClient()
    outsider.force_login(cid.user)
    flat.end("Eve")
    url = f"{flat.base}/members/{flat.id('Eve')}/restore-access"

    def call(client, to=url):
        r = client.post(to)
        return r.status_code, r.json().get("code")

    assert call(guest) == (401, "not_authenticated")
    assert call(outsider) == (404, "not_found")
    assert call(flat.client("Eve")) == (404, "not_found")
    bea = f"{flat.base}/members/{flat.id('Bea')}/restore-access"
    assert call(flat.client("Ann"), bea) == (409, "access_not_ended")
    offered = {
        m["display_name"]
        for m in flat.client("Bea").get(f"{flat.base}/").json()["members"]
        if m["can_restore_access"]
    }
    assert offered == {"Eve"}
    assert not any(m["can_restore_access"] for m in guest.get(f"{flat.base}/").json()["members"])
    # A newcomer: joined after Eve, may do it all the same.
    groups.join_group_by_token(flat.group.share_token, "Cid", cid)
    assert call(outsider) == (200, None)
    eve = flat.member("Eve")
    assert (eve.claim_state, eve.guest_claimed_at, eve.access_ended_at) == ("unclaimed", None, None)
    assert call(outsider) == (409, "access_not_ended")


def test_a_deleted_accounts_name_is_free_only_after_end_and_undo(flat):
    typed(flat, preset="equal")
    nets = balances.net_balances(flat.group)
    delete_account(flat.profiles["Eve"], [])
    newcomer = APIClient()

    def offered() -> list[str]:
        page = newcomer.get(f"/api/join/{flat.group.share_token}/").json()
        return [m["display_name"] for m in page["unclaimed_members"]]

    assert offered() == []
    flat.end("Eve")
    assert offered() == []
    flat.restore("Eve")
    assert offered() == ["Eve"]
    flat.claim("Eve", newcomer)
    assert balances.net_balances(flat.group) == nets
    seen = newcomer.get(f"{flat.base}/balances/").json()["nets"]
    assert seen[str(flat.id("Eve"))] == -333


# ---- leaving ----


def leave(client, flat, **body):
    r = client.post(f"{flat.base}/leave", body, format="json")
    return r.status_code, r.json().get("code")


def test_leaving_with_an_open_balance_needs_a_yes(flat):
    typed(flat, preset="equal")
    client, token = flat.client("Eve"), flat.group.share_token
    before = list(Member.objects.order_by("id").values())
    r = client.post(f"{flat.base}/leave", {}, format="json")
    assert (r.status_code, r.json()["code"]) == (409, "open_balance")
    assert r.json()["data"] == {"net_cents": -333}
    assert list(Member.objects.order_by("id").values()) == before
    assert leave(client, flat, accept_open_balance=True) == (200, None)
    assert client.get(f"{flat.base}/").status_code == 404
    assert client.get("/api/groups/").json() == []
    assert flat.member("Eve").claim_state == "ended"
    # By choice, so the link others may have been sent stays.
    flat.group.refresh_from_db()
    assert flat.group.share_token == token


def test_a_settled_person_and_a_guest_leave_without_a_question(flat):
    guest = APIClient()
    guest.post(f"/api/join/{flat.group.share_token}/", {"display_name": "Gil"}, format="json")
    assert leave(guest, flat) == (200, None)
    assert guest.get(f"{flat.base}/").status_code == 404
    assert guest.post("/api/auth/logout").status_code == 200
    assert flat.member("Gil").claim_state == "ended"  # signing out afterwards frees nothing
    assert leave(flat.client("Bea"), flat) == (200, None)


def test_the_last_person_with_an_account_stays(flat):
    guest = APIClient()
    guest.post(f"/api/join/{flat.group.share_token}/", {"display_name": "Gil"}, format="json")
    assert leave(flat.client("Ann"), flat) == (200, None)
    assert leave(flat.client("Bea"), flat) == (200, None)
    assert leave(flat.client("Eve"), flat, accept_open_balance=True) == (409, "last_account")
    assert flat.client("Eve").get(f"{flat.base}/").status_code == 200
    assert leave(guest, flat) == (200, None)


def test_leaving_the_main_group_clears_it_and_tells_about_rules(
    flat, push, django_capture_on_commit_callbacks
):
    device(flat.profiles["Bea"], "bea-phone")
    device(flat.profiles["Eve"], "eve-phone")
    groups.set_main_group(flat.profiles["Eve"], flat.group)
    flat.rule("Eve")
    with django_capture_on_commit_callbacks(execute=True):
        assert leave(flat.client("Eve"), flat) == (200, None)
    flat.profiles["Eve"].refresh_from_db()
    assert flat.profiles["Eve"].main_group_id is None
    told = [(c["endpoint"].rsplit("/", 1)[1], c["payload"]["body"]) for c in push.calls]
    assert told == [("bea-phone", "Rent is paused: Eve no longer has access")]


@pytest.mark.serial
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_two_people_leaving_at_once_leave_one_account_behind():
    flat = Flat(("Ann", "Eve"))
    gate, codes = threading.Barrier(2), []

    def go(name: str) -> None:
        try:
            client = flat.client(name)
            gate.wait(timeout=10)
            codes.append(leave(client, flat))
        finally:
            connection.close()

    threads = [threading.Thread(target=go, args=(n,)) for n in ("Ann", "Eve")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    assert sorted(codes) == [(200, None), (409, "last_account")]
    assert Member.objects.filter(group=flat.group, profile__isnull=False).count() == 1


# ---- the one place ----

SPLITTERS = re.compile(r"split_for_preset|to_service_preset|create_expense_from_preset")
READS_MEMBERS = re.compile(r"""members\.(?:order_by\([^)]*\)\.)?values_list\(\s*["']id["']""")
READS_IDS = re.compile(
    r"""Member\.objects\.filter\(group[^)]*\)\s*\.values_list\(\s*["']id["'],\s*flat"""
)
# Reads every id on purpose, never for a split.
ALLOWED = {
    "ledger/services/sharing.py": "the one place",
    "importers/api/views.py": "a Splitwise person may be matched to any name, past or present",
    "ledger/services/expenses.py": "_validate: payers and shares belong to the group",
}


def reads_every_member(text: str) -> bool:
    return bool(SPLITTERS.search(text) and (READS_MEMBERS.search(text) or READS_IDS.search(text)))


def test_only_sharing_reads_the_members_for_a_split():
    found = {
        s.path for s in backend_sources() if reads_every_member(s.text) and s.path not in ALLOWED
    }
    assert found == set()


def test_the_guard_sees_a_planted_read():
    use = "split_for_preset('equal', 1, ids, 1)"
    assert reads_every_member(f'ids = sorted(group.members.values_list("id", flat=True))\n{use}')
    assert not reads_every_member(f"ids = sharing_ids(group)\n{use}")
