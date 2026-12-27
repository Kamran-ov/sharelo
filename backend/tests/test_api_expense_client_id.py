"""An expense carries an id made on the device, and the server accepts an id once (073, ADR 030)."""

import datetime
import threading
import uuid

import pytest
from django.db import connection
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


def test_the_same_client_id_makes_one_expense(world, api_a, push, django_capture_on_commit_callbacks):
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
