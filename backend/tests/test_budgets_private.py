"""Ticket 071, KEY 2: a private personal budget reaches nobody but its owner."""

import datetime

import pytest
import time_machine
from rest_framework.test import APIClient

from accounts.services import account
from ledger.api import views
from ledger.models import Budget, BudgetLimit, Member
from ledger.services import budgets, categories, groups, notifications
from ledger.services.budgets import budget_status, create_budget
from tests.conftest import ROME
from tests.export_kit import export_text
from tests.people_world import PeopleWorld, add, nov
from tests.push_stub import device

pytestmark = pytest.mark.django_db

D = datetime.date
TODAY = nov(28)
NOW = datetime.datetime(2026, 11, 28, 12, tzinfo=ROME)
SECRET = 1237  # a limit found nowhere else; Bea's Groceries of November are 81 % of it


@pytest.fixture
def w(monkeypatch):
    monkeypatch.setattr(views, "today", lambda: TODAY)
    with time_machine.travel(NOW, tick=False):
        world = PeopleWorld()
        create_budget(world.life, world.food, 5000, world.a, nov(1))
        yield world


def client(profile) -> APIClient:
    c = APIClient()
    c.force_login(profile.user)
    return c


def url(w, tail=""):
    return f"/api/groups/{w.life.id}/budgets/{tail}"


def private_pair(w) -> list[Budget]:
    """Both past 80 %, so anything that mentions budgets has a reason to."""
    return [
        create_budget(w.life, w.groceries, SECRET, w.b, TODAY, personal=True, period=period)
        for period in ("monthly", "yearly")
    ]


def everything_ann_can_ask(w) -> dict[str, bytes | str]:
    ann = client(w.a)
    merge = f"/api/categories/{w.groceries.id}/merge/"
    asked = {
        "list": (url(w), {}),
        "status": (url(w, "status/"), {}),
        "month": (url(w, "status/"), {"month": "2026-12"}),
        "year": (url(w, "status/"), {"year": 2026}),
        "suggestion": (url(w, "suggestion/"), {"category": w.groceries.id}),
        "look ahead": ("/api/home/analytics/look-ahead/", {}),
        "look ahead, Bea": ("/api/home/analytics/look-ahead/", {"person": w.b.id}),
        "categories": ("/api/categories/", {"group": w.life.id}),
        "merge preview": (merge, {"into": w.dining.id}),
        "group": (f"/api/groups/{w.life.id}/", {}),
    }
    out: dict[str, bytes | str] = {}
    for name, (path, params) in asked.items():
        response = ann.get(path, params)
        assert response.status_code == 200, (name, response.content)
        out[name] = response.content
    out["export"] = export_text(ann.get("/api/account/export"))
    out["weekly push"] = notifications.weekly_message(w.life, nov(16), w.a).body
    return out


def test_a_private_budget_never_reaches_another_member(w, push):
    """KEY 2: with Bea's private budgets in place Ann gets the same bytes from everything."""
    before = everything_ann_can_ask(w)
    hidden = private_pair(w)
    assert everything_ann_can_ask(w) == before

    # Their ids answer as an id that does not exist, and nothing is written.
    ann = client(w.a)
    for budget in hidden:
        for method, body in (("patch", {"amount_cents": 1}), ("delete", None)):
            real, none = (
                getattr(ann, method)(url(w, f"{bid}/"), body, format="json")
                for bid in (budget.id, 999999)
            )
            assert (real.status_code, real.content) == (404, none.content)
    assert list(BudgetLimit.objects.filter(budget__in=hidden).values_list("amount_cents")) == [
        (SECRET,),
        (SECRET,),
    ]
    assert Budget.objects.filter(pk__in=[b.id for b in hidden]).count() == 2

    # The same category is free for her: a refusal would say somebody has one.
    for person in ("me", "group"):
        body = {"category": w.groceries.id, "amount_cents": 900000, "person": person}
        assert ann.post(url(w), body, format="json").status_code == 201

    # The daily warnings: Bea hears about her two, Ann only about the group's.
    device(w.a, "ann")
    device(w.b, "bea")
    notifications.send_budget_alerts(TODAY)
    by_device = {n: push.bodies(f"https://fcm.googleapis.com/fcm/send/{n}") for n in ("ann", "bea")}
    assert by_device["ann"] == ["Food and drink: 98% of 50.00 used"]
    assert sorted(by_device["bea"]) == [
        "Food and drink: 98% of 50.00 used",
        "Your budget, Food and drink › Groceries: 81% of 12.37 for 2026 used",
        "Your budget, Food and drink › Groceries: 81% of 12.37 used",
    ]


def test_the_owner_sees_them_and_decides_who_else_does(w, push):
    """Companion of KEY 2: hidden from Ann, not from everybody; shared only while Bea wants."""
    monthly, yearly = private_pair(w)
    ann, bea = client(w.a), client(w.b)
    mine = {r["id"]: r for r in bea.get(url(w)).json() if r["mine"]}
    assert set(mine) == {monthly.id, yearly.id}
    assert {r["person_name"] for r in mine.values()} == {"Bea"}
    ends = {r["budget_id"]: r for r in bea.get(url(w, "status/")).json()["rows"]}
    assert ends[monthly.id]["projected_cents"] == 1006  # 080: at least what is spent
    assert ends[yearly.id]["projected_cents"] is None

    shared = bea.patch(url(w, f"{monthly.id}/"), {"visible_to_others": True}, format="json")
    assert (shared.status_code, shared.json()["visible_to_others"]) == (200, True)
    (row,) = [r for r in ann.get(url(w)).json() if r["person_id"] is not None]
    assert (row["id"], row["person_name"], row["mine"]) == (monthly.id, "Bea", False)
    status = {r["budget_id"]: r for r in ann.get(url(w, "status/")).json()["rows"]}
    assert set(status) >= {monthly.id} and yearly.id not in status
    # Seen, never changed.
    for method, body in (("patch", {"amount_cents": 1}), ("delete", None)):
        refused = getattr(ann, method)(url(w, f"{monthly.id}/"), body, format="json")
        assert (refused.status_code, refused.json()["code"]) == (403, "not_your_budget")
    device(w.a, "ann")
    notifications.send_budget_alerts(TODAY)
    assert push.bodies() == ["Food and drink: 98% of 50.00 used"]
    assert "budgets: 0 ok, 1 almost used, 0 over" in weekly(w, w.a)

    bea.patch(url(w, f"{monthly.id}/"), {"visible_to_others": False}, format="json")
    assert all(r["person_id"] is None for r in ann.get(url(w)).json())


def weekly(w, viewer) -> str:
    return notifications.weekly_message(w.life, D(2026, 11, 30), viewer).body


def test_a_merge_is_neither_blocked_by_nor_names_a_private_budget(w):
    """KEY 2, the merge: Ann previews, Bea adds, changes and deletes private budgets on that
    category, and the count Ann saw still fits. What is hers is not in Ann's answer."""
    ann = client(w.a)
    path = f"/api/categories/{w.groceries.id}/merge/"
    preview = ann.get(path, {"into": w.dining.id}).json()
    monthly, yearly = private_pair(w)
    budgets.update_budget(monthly, 4321, TODAY)
    on_target = create_budget(w.life, w.dining, 777, w.b, TODAY, personal=True)
    budgets.delete_budget(create_budget(w.life, w.taxi, 5, w.b, TODAY, personal=True))
    body = {"into": w.dining.id, "expected_expenses": preview["expenses"]}
    merged = ann.post(path, body, format="json")
    assert (merged.status_code, merged.json()["budget"]) == (200, None)
    # Per person and period: Dining already had Bea's monthly one, so only the yearly one moves.
    left = {b.id: b.category_id for b in Budget.objects.filter(owner=w.b)}
    assert left == {on_target.id: w.dining.id, yearly.id: w.dining.id}


def test_a_merge_says_what_happens_to_the_budgets_the_caller_sees(w):
    def outcome(viewer):
        merge = categories.merge_preview(w.life.id, w.groceries, w.dining, viewer=viewer)
        return merge["budget"]

    assert outcome(w.b) is None
    create_budget(w.life, w.groceries, 100, w.b, TODAY, personal=True)
    assert (outcome(w.b), outcome(w.a)) == ("move", None)
    create_budget(w.life, w.dining, 100, w.b, TODAY, personal=True)
    assert outcome(w.b) == "drop"
    create_budget(w.life, w.groceries, 100, w.a, TODAY)  # the whole group's moves
    assert (outcome(w.b), outcome(w.a)) == ("mixed", "move")


def test_a_visible_budget_does_not_reveal_a_trip_the_viewer_is_not_in(w):
    """Bea's own figure has her secret trip, Ann's view of the same budget has not (ADR 021)."""
    shared = create_budget(
        w.life, w.groceries, 900000, w.b, TODAY, personal=True, visible_to_others=True
    )

    def spent(viewer):
        rows = budget_status(w.life, nov(1), TODAY, viewer=viewer)
        return next(r.spent_cents for r in rows if r.budget_id == shared.id)

    before = spent(w.a)
    assert (before, spent(w.b)) == (333 + 667 + 6, 333 + 667 + 6)
    w.secret_trip()
    assert (spent(w.a), spent(w.b)) == (before, before + 12345)


def test_a_suggestion_does_not_reveal_a_trip_the_viewer_is_not_in(w):
    """The route is in `test_home_privacy` too, but there no month is full yet."""
    december = D(2026, 12, 5)
    add(w.life, {w.ann: 200}, {w.ann: 100, w.bea: 100}, w.taxi, D(2026, 10, 1), "equal")

    def suggested(viewer):
        return budgets.suggest(
            w.life, w.groceries, viewer, december, personal=False
        ).suggested_cents

    before = suggested(w.a)
    assert before == suggested(w.b) > 0
    w.secret_trip()
    assert (suggested(w.a), suggested(w.b)) == (before, before + 12345)


def person_rows(w, viewer) -> set[int]:
    rows = budget_status(w.life, nov(1), TODAY, viewer=viewer)
    return {r.person_id for r in rows if r.person_id is not None}


@pytest.mark.parametrize("how", ["other main group", "access ended"])
def test_an_owner_without_this_home_shows_and_hears_nothing(w, push, how):
    create_budget(w.life, w.groceries, SECRET, w.b, TODAY, personal=True, visible_to_others=True)
    assert person_rows(w, w.a) == {w.b.id}
    if how == "access ended":
        # The world is made in one frozen moment; Ann took her place first (ADR 025).
        Member.objects.filter(pk=w.ann.pk).update(guest_claimed_at=NOW - datetime.timedelta(1))
        groups.end_access(w.life, w.ann, w.bea.id)
    else:
        elsewhere = groups.create_group(w.b, "Elsewhere", "EUR")
        groups.set_main_group(w.b, elsewhere)
    w.b.refresh_from_db()
    device(w.b, "bea")
    assert person_rows(w, w.a) == set()
    assert notifications.send_budget_alerts(TODAY) == 0
    if how == "other main group":
        groups.set_main_group(w.b, w.life)  # and back: ADR 016, budgets stay with the group
    else:
        w.life.refresh_from_db()  # the link was replaced; Bea is invited again, as her Home
        groups.join_group_by_token(w.life.share_token, "Bea again", profile=w.b, as_main=True)
    assert person_rows(w, w.a) == {w.b.id}


def test_a_deleted_account_takes_its_personal_budgets_along(w):
    private_pair(w)
    create_budget(w.life, w.taxi, 100, w.b, TODAY)  # the group's, made by Bea
    account.delete_account(w.b, [])
    assert set(Budget.all_objects.values_list("owner_id", "category_id")) == {
        (None, w.food.id),
        (None, w.taxi.id),
    }


def test_the_export_holds_my_personal_budgets_and_no_shared_one(w):
    create_budget(w.life, w.groceries, 7654321, w.a, TODAY, personal=True, carry_over=True)
    create_budget(w.life, w.dining, 1234567, w.b, TODAY, personal=True, visible_to_others=True)
    text = export_text(client(w.a).get("/api/account/export"))
    assert b"7654321" in text and b"1234567" not in text


# Every file that may name the Budget table, and why it cannot show a private one. A new reader
# has to be added here, with its reason.
READERS = {
    "ledger/models.py": "the model",
    "ledger/services/budgets.py": "`visible` is defined here",
    "ledger/services/categories.py": "labels: group budgets only; merge: says nothing of others'",
    "ledger/services/groups.py": "purge of a solo group",
    "ledger/services/notifications.py": "group ids only; rows come from `budgets.alerts`",
    "ledger/api/views.py": "type names; rows come from `budgets.visible` and `budgets.find`",
    "accounts/services/export.py": "the whole group's and my own",
}


def test_every_reader_of_the_budget_table_is_known():
    import ast

    from tests.source_scan import backend_sources

    found = {
        s.path
        for s in backend_sources()
        if not s.is_migration
        and any(isinstance(n, ast.Name) and n.id == "Budget" for n in ast.walk(s.tree))
        or s.path == "ledger/models.py"
    }
    assert found == set(READERS)
