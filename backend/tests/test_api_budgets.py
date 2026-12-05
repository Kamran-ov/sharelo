"""Ticket 029: budgets API — CRUD on the main group, status by month, access."""

import pytest
from rest_framework.test import APIClient

from ledger.api import views
from ledger.models import Category
from ledger.services import groups
from tests.insights_world import D, InsightsWorld, make_profile

pytestmark = [pytest.mark.django_db, pytest.mark.calendar_matrix]  # 044 class 20

TODAY = D(2026, 11, 28)


@pytest.fixture
def today(monkeypatch):
    clock = {"day": TODAY}
    monkeypatch.setattr(views, "today", lambda: clock["day"])
    return clock


@pytest.fixture
def w(today):
    return InsightsWorld()


def login(profile) -> APIClient:
    client = APIClient()
    client.force_login(profile.user)
    return client


def url(w, tail=""):
    return f"/api/groups/{w.home.id}/budgets/{tail}"


def create(client, w, category, cents):
    return client.post(url(w), {"category": category.id, "amount_cents": cents}, format="json")


def test_budgets_crud_round_trip(w, today):
    ann = login(w.a)
    made = create(ann, w, w.groceries, 40000)
    assert made.status_code == 201, made.json()
    bid = made.json()["id"]
    assert made.json() == {
        "id": bid,
        "category": w.groceries.id,
        "category_label": "Food and drink › Groceries",
        "level": 2,
        "amount_cents": 40000,
    }
    assert create(ann, w, w.food, 50000).status_code == 201
    listed = ann.get(url(w)).json()
    assert [r["category_label"] for r in listed] == ["Food and drink", "Food and drink › Groceries"]

    today["day"] = D(2026, 12, 2)
    patched = ann.patch(url(w, f"{bid}/"), {"amount_cents": 30000}, format="json")
    assert (patched.status_code, patched.json()["amount_cents"]) == (200, 30000)
    nov = ann.get(url(w, "status/"), {"month": "2026-11"}).json()
    assert {r["category_id"]: r["limit_cents"] for r in nov["rows"]}[w.groceries.id] == 40000

    assert ann.delete(url(w, f"{bid}/")).status_code == 204
    assert [r["category"] for r in ann.get(url(w)).json()] == [w.food.id]


def test_status_reports_spent_state_and_projection(w):
    ann = login(w.a)
    create(ann, w, w.groceries, 40000)
    body = ann.get(url(w, "status/")).json()  # default: this month (Nov 2026)
    assert (body["currency"], body["month"]) == ("EUR", "2026-11")
    (row,) = body["rows"]
    assert row["spent_cents"] == 32013
    assert (row["percent_tenths"], row["state"], row["over_by_cents"]) == (800, "warning", 0)
    assert row["remaining_cents"] == 40000 - 32013
    # 32013 * 30 / 28 = 34299.64… → 34300
    assert (row["projected_cents"], row["projected_over"]) == (34300, False)


def test_unknown_category_is_invalid_category(w):
    ann = login(w.a)
    refused = ann.post(url(w), {"category": 999999, "amount_cents": 100}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (400, "invalid_category")
    level2 = Category.objects.get(name="Taxi")
    assert create(ann, w, level2, 100).status_code == 201


def test_refusals_carry_their_codes(w):
    ann = login(w.a)
    zero = create(ann, w, w.groceries, 0)
    assert (zero.status_code, zero.json()["code"]) == (400, "invalid_amount")
    text = ann.post(url(w), {"category": w.groceries.id, "amount_cents": "100"}, format="json")
    assert text.status_code == 400
    assert create(ann, w, w.groceries, 100).status_code == 201
    again = create(ann, w, w.groceries, 200)
    assert (again.status_code, again.json()["code"]) == (409, "budget_exists")  # 038


def test_patch_or_delete_of_deleted_budget_is_404(w):
    ann = login(w.a)
    bid = create(ann, w, w.groceries, 40000).json()["id"]
    assert ann.delete(url(w, f"{bid}/")).status_code == 204
    assert ann.delete(url(w, f"{bid}/")).status_code == 404
    assert ann.patch(url(w, f"{bid}/"), {"amount_cents": 1}, format="json").status_code == 404
    live = create(ann, w, w.groceries, 40000).json()["id"]
    assert ann.patch(url(w, f"{live}/"), {"amount_cents": 1}, format="json").status_code == 200


def test_guest_session_is_401(w):
    guest = APIClient()
    session = guest.session
    session["guest_member_ids"] = [w.gus.id]  # Gus is a guest member of Home
    session.save()
    response = guest.get(url(w))
    assert (response.status_code, response.json()["code"]) == (401, "not_authenticated")
    assert login(w.a).get(url(w)).status_code == 200


def test_other_group_budgets_404(w):
    ann = login(w.a)
    bid = create(ann, w, w.groceries, 40000).json()["id"]
    # a trip Ann is in is not her Home
    assert ann.get(f"/api/groups/{w.rome.id}/budgets/").status_code == 404
    assert ann.get(f"/api/groups/{w.rome.id}/budgets/status/").status_code == 404
    # another household's Home: not a member at all
    dee = login(w.d)
    assert dee.get(url(w)).status_code == 404
    assert dee.patch(url(w, f"{bid}/"), {"amount_cents": 1}, format="json").status_code == 404
    assert dee.delete(url(w, f"{bid}/")).status_code == 404
    # a budget id of another group under Dee's own Home
    assert dee.delete(f"/api/groups/{w.lone.id}/budgets/{bid}/").status_code == 404
    assert dee.get(f"/api/groups/{w.lone.id}/budgets/").status_code == 200
    assert ann.get(url(w, "status/")).status_code == 200


def test_member_whose_main_group_is_elsewhere_is_404(w):
    eve = make_profile("Eve")
    groups.create_group(eve, "Eve home", "EUR", as_main=True)
    groups.join_group_by_token(w.home.share_token, "Eve", profile=eve)
    assert login(eve).get(url(w)).status_code == 404


def test_partner_sharing_home_sees_and_edits_same_budgets(w):
    bid = create(login(w.a), w, w.groceries, 40000).json()["id"]
    bea = login(w.b)
    assert [r["id"] for r in bea.get(url(w)).json()] == [bid]
    assert bea.patch(url(w, f"{bid}/"), {"amount_cents": 45000}, format="json").status_code == 200
    assert login(w.a).get(url(w)).json()[0]["amount_cents"] == 45000


def test_status_month_param_invalid_is_400_invalid_month(w):
    ann = login(w.a)
    bad = ann.get(url(w, "status/"), {"month": "2026-13"})
    assert (bad.status_code, bad.json()["code"]) == (400, "invalid_month")
    good = ann.get(url(w, "status/"), {"month": "2026-10"})
    assert (good.status_code, good.json()["month"]) == (200, "2026-10")
