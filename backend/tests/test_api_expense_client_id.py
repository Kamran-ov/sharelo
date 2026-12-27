"""An expense carries an id made on the device, and the server accepts an id once (073, ADR 030)."""

import datetime
import threading
import uuid

import pytest
from django.utils import timezone

from importers.banks import review
from ledger.errors import LedgerError
from ledger.models import Category, Expense, MerchantMemory
from ledger.services import expenses, groups
from tests.push_stub import device
from tests.test_api_races import race

pytestmark = pytest.mark.django_db

ID = "0b8f8a52-3f0e-4a57-9d0e-6f3a2f6f1c11"


def url(group, suffix=""):
    return f"/api/groups/{group.id}/expenses/{suffix}"


def post(client, world, group=None, payer=None, **over):
    group = group or world.home
    body = world.expense_body(group, payer or world.a, **{"client_id": ID, **over})
    return client.post(url(group), body, format="json")


def cancel(client, group, client_id=ID):
    return client.delete(url(group, f"by-client-id/{client_id}/"))


# ---- KEY 3 ----


def test_the_same_client_id_makes_one_expense(
    world, api_a, push, django_capture_on_commit_callbacks
):
    device(world.b)
    with django_capture_on_commit_callbacks(execute=True):
        first = post(api_a, world)
        again = post(api_a, world)
    assert (first.status_code, again.status_code) == (201, 200), again.content
    assert again.json() == first.json()
    assert Expense.all_objects.filter(group=world.home).count() == 1
    assert len(push.calls) == 1


def test_two_client_ids_with_the_same_body_make_two_expenses(world, api_a):
    ids = [post(api_a, world, client_id=str(uuid.uuid4())).json()["id"] for _ in range(2)]
    assert len(set(ids)) == 2
    assert Expense.objects.filter(group=world.home).count() == 2


@pytest.mark.serial
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_the_same_client_id_twice_at_once_makes_one_expense(world, push, monkeypatch):
    """Both requests have looked the id up and found nothing before either one writes."""
    device(world.b)
    clients = [world.login(world.a) for _ in range(2)]
    both_looked = threading.Barrier(2)
    find = expenses.find_by_client_id
    waited = threading.local()

    def find_then_wait(group, client_id):
        found = find(group, client_id)
        if found is None and not getattr(waited, "done", False):
            waited.done = True
            both_looked.wait(timeout=10)
        return found

    monkeypatch.setattr(expenses, "find_by_client_id", find_then_wait)
    answers = race([lambda c=c: post(c, world) for c in clients])
    assert sorted(a.status_code for a in answers) == [200, 201]
    assert len({a.json()["id"] for a in answers}) == 1
    assert Expense.all_objects.filter(group=world.home).count() == 1
    assert len(push.calls) == 1


def test_create_once_reads_the_winner_only_for_its_own_id(world):
    """Another insert's `duplicate_external_id` is not ours to swallow."""

    def refuse(_external_id):
        raise LedgerError("duplicate_external_id", "splitwise/7")

    with pytest.raises(LedgerError) as exc:
        expenses.create_once(world.home, uuid.UUID(ID), refuse)
    assert exc.value.code == "duplicate_external_id"


# ---- a repeat, whatever changed since ----


def take_category_away(w, _row):
    """As after changing the main group: the category now belongs to another household."""
    Category.objects.filter(pk=w.groceries.pk).update(is_default=False, owner=w.rome)


def add_member(w, _row):
    groups.add_placeholder_member(w.home, "Cid", w.member(w.a, w.home))


def leave_one_person(w, _row):
    """The group turned solo, where a body with a payer is refused."""
    w.home.members.exclude(profile=w.a).delete()


@pytest.mark.parametrize("change", [take_category_away, add_member])
def test_a_repeat_is_answered_although_a_new_expense_would_be_refused(world, api_a, change):
    first = post(api_a, world)
    change(world, first)
    refused = post(api_a, world, client_id=str(uuid.uuid4()))
    assert refused.status_code == 400
    again = post(api_a, world)
    assert (again.status_code, again.json()["id"]) == (200, first.json()["id"])


def test_a_repeat_is_answered_in_a_group_that_turned_solo(world, api_a):
    first = post(api_a, world, preset="personal")
    Expense.objects.get().splits.exclude(member__profile=world.a).delete()
    leave_one_person(world, first)
    assert post(api_a, world, client_id=str(uuid.uuid4())).status_code == 400
    assert post(api_a, world).status_code == 200


def test_a_repeat_does_not_undo_an_edit(world, api_a, api_b):
    first = post(api_a, world).json()
    api_b.patch(url(world.home, f"{first['id']}/"), {"description": "Pizza"}, format="json")
    assert post(api_a, world).json()["description"] == "Pizza"


def test_a_repeat_does_not_bring_back_a_deleted_expense(world, api_a, api_b):
    first = post(api_a, world).json()
    assert api_b.delete(url(world.home, f"{first['id']}/")).status_code == 204
    assert post(api_a, world).status_code == 200
    assert not Expense.objects.exists()
    assert Expense.all_objects.count() == 1


# ---- the id itself ----


def test_an_id_of_another_group_is_refused_and_says_nothing_about_it(world, api_a):
    assert post(api_a, world, world.rome, description="Secret", preset="equal").status_code == 201
    r = post(api_a, world)
    assert (r.status_code, r.json()["code"]) == (409, "client_id_used")
    assert b"Secret" not in r.content and b"Rome" not in r.content
    assert not Expense.objects.filter(group=world.home).exists()
    assert post(api_a, world, client_id=str(uuid.uuid4())).status_code == 201


def test_only_a_uuid_is_an_id(world, api_a):
    for bad in ("", "7", "not-a-uuid", None, [ID], {"a": 1}):
        r = post(api_a, world, client_id=bad)
        assert r.status_code == 400, bad
    assert not Expense.objects.exists()
    assert post(api_a, world).status_code == 201


def test_upper_and_lower_case_are_the_same_id(world, api_a):
    first = post(api_a, world, client_id=ID.upper())
    again = post(api_a, world, client_id=ID)
    assert (first.status_code, again.status_code) == (201, 200)


def test_a_refused_body_does_not_use_up_the_id(world, api_a):
    assert post(api_a, world, amount_cents=0).status_code == 400
    assert post(api_a, world).status_code == 201


def test_without_an_id_nothing_changes(world, api_a):
    body = world.expense_body(world.home, world.a)
    made = [api_a.post(url(world.home), body, format="json").status_code for _ in range(2)]
    assert made == [201, 201]
    assert set(Expense.objects.values_list("external_id", flat=True)) == {None}


def test_patch_ignores_the_id(world, api_a):
    eid = post(api_a, world).json()["id"]
    body = {"client_id": str(uuid.uuid4()), "description": "x"}
    assert api_a.patch(url(world.home, f"{eid}/"), body, format="json").status_code == 200
    assert Expense.objects.get().external_id == f"app:{ID}"


def test_a_solo_group_accepts_an_id_once(world, api_c):
    solo = groups.create_group(world.c, "Mine", "EUR")
    body = {
        "client_id": ID,
        "description": "Book",
        "amount_cents": 1250,
        "date": "2026-10-01",
        "category": world.groceries.id,
    }
    answers = [api_c.post(url(solo), body, format="json").status_code for _ in range(2)]
    assert answers == [201, 200]


# ---- taking back an expense whose answer got lost ----


def test_delete_by_client_id_removes_it_and_says_the_same_when_there_is_none(world, api_a):
    assert cancel(api_a, world.home).status_code == 204
    post(api_a, world)
    assert cancel(api_a, world.home).status_code == 204
    row = Expense.all_objects.get()
    assert row.deleted_at is not None
    assert cancel(api_a, world.home).status_code == 204
    assert Expense.all_objects.get().deleted_at == row.deleted_at


def test_delete_by_client_id_stays_inside_its_group(world, api_a, api_c):
    post(api_a, world, world.rome, preset="equal")
    assert cancel(api_a, world.home).status_code == 204
    assert cancel(api_c, world.rome).status_code == 404
    assert Expense.objects.count() == 1
    assert cancel(api_a, world.rome).status_code == 204
    assert Expense.objects.count() == 0


def test_delete_by_client_id_reaches_only_typed_expenses(world, api_a):
    post(api_a, world)
    Expense.objects.update(source="bank")
    assert cancel(api_a, world.home).status_code == 204
    assert Expense.objects.count() == 1


# ---- an expense with an id is an ordinary typed one ----


def test_an_expense_with_an_id_behaves_like_a_typed_one(world, api_a):
    from importers.models import PendingBankRow
    from ledger.models import ImportBatch

    ann = world.member(world.a, world.home)
    MerchantMemory.objects.create(
        group=world.home,
        merchant_key="dinner",
        description="Old",
        category=world.groceries,
        last_used_at=timezone.now(),
    )
    eid = post(api_a, world).json()["id"]
    listed = api_a.get(url(world.home), {"source": "manual"}).json()["results"]
    assert [r["id"] for r in listed] == [eid]
    assert MerchantMemory.objects.get().description == "Dinner"
    batch = ImportBatch.objects.create(group=world.home, source="bank", label="x")
    row = PendingBankRow.objects.create(
        group=world.home,
        import_batch=batch,
        raw={},
        uploaded_by=ann,
        source="bank",
        external_id="bk:1:a",
        date=datetime.date(2026, 10, 2),
        description="Dinner",
        amount_cents=5000,
        currency="EUR",
    )
    found = review.recorded_candidates(world.home, [row])
    assert [e.id for e in found[row.id]] == [eid]


# ---- what the app may try again ----


def test_the_only_403_of_the_two_routes_is_an_old_csrf_token(world):
    """The app tries `csrf_failed` again and shows every other 403 as a refusal, so nobody who
    lost access may hear 403 here: they get 404."""
    from rest_framework.test import APIClient

    expense = {**world.expense_body(world.rome, world.a, preset="equal"), "client_id": ID}
    paths = [("post", url(world.rome)), ("delete", url(world.rome, f"by-client-id/{ID}/"))]
    bea = world.login(world.b)
    guest = world.guest_client()
    ann = world.member(world.a, world.rome)
    groups.end_access(world.rome, ann, world.member(world.b, world.rome).id)
    groups.end_access(world.rome, ann, world.gus.id)
    for who, client in {
        "ended access": bea,
        "guest whose access ended": guest,
        "never in the group": world.login(world.c),
        "signed out": APIClient(),
    }.items():
        for method, path in paths:
            r = getattr(client, method)(path, expense, format="json")
            assert (r.status_code, r.json()["code"]) == (404, "not_found"), (who, method)

    checked = APIClient(enforce_csrf_checks=True)
    checked.force_login(world.a.user)
    for method, path in paths:
        r = getattr(checked, method)(path, expense, format="json")
        assert (r.status_code, r.json()["code"]) == (403, "csrf_failed"), method
    assert not Expense.objects.exists()
    ann_client = world.login(world.a)
    assert ann_client.post(paths[0][1], expense, format="json").status_code == 201
