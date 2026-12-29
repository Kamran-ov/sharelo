"""084: what one account may add, whom a write counts for, and who has no limits (ADR 039)."""

import datetime
import json
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import time_machine
from django.conf import settings
from rest_framework.test import APIClient

from accounts.models import Profile
from accounts.services import limits
from accounts.services.account import delete_account
from accounts.services.auth import register
from ledger.models import Category, Expense, Group, ImportBatch, Member, Receipt
from ledger.services import expenses, groups, recurring
from tests import limits_kit as kit
from tests.bank_formats_kit import make_format, upload
from tests.conftest import ROME
from tests.export_kit import export_text
from tests.limits_kit import LIMITS, newcomer
from tests.source_scan import BACKEND, backend_sources, calls
from tests.test_api_splitwise_csv import home_csv, people_of
from tests.test_api_splitwise_csv import post as post_csv
from tests.test_api_splitwise_import import (  # noqa: F401  (fixtures)
    call,
    casa_new,
    counts,
    sw,
    usd_rate,
)

pytestmark = pytest.mark.django_db
OLD = {"no_limits": "before_084"}


@pytest.fixture(autouse=True)
def _restore_limits(settings):
    """`Limit.lower` writes to the settings; this takes it back."""
    for limit in LIMITS.values():
        setattr(settings, limit.setting, getattr(settings, limit.setting, 10**6))


def client_of(profile: Profile) -> APIClient:
    client = APIClient()
    client.force_login(profile.user)
    return client


def guest_of(group: Group, name: str = "Gus") -> tuple[APIClient, Member]:
    client = APIClient()
    joined = client.post(f"/api/join/{group.share_token}/", {"display_name": name}, format="json")
    assert joined.status_code == 200, joined.content
    return client, Member.objects.get(pk=joined.json()["member_id"])


# ---- KEY 1 ----

UNLIMITED = {
    "from before 084": OLD,
    "marked by the operator": {"no_limits": "operator"},
}


GUEST = "guest in its group"
# A guest has no bank formats and makes no groups.
WITHOUT_LIMITS = [(name, who) for name in LIMITS for who in UNLIMITED] + [
    (name, GUEST) for name in LIMITS if name not in ("groups", "rows")
]


@pytest.mark.parametrize(("name", "who"), WITHOUT_LIMITS)
def test_an_account_from_before_goes_over_every_limit(name, who):
    """KEY 1. Two steps fit; an account without limits takes three more, and no answer says a word
    about a limit."""
    limit = LIMITS[name]
    s = newcomer(**UNLIMITED.get(who, OLD))
    client = client_of(s.profile)
    if who == GUEST:
        client, _ = guest_of(s.group)
    limit.lower()
    start = limit.count(s)
    for _ in range(5):
        answer = limit.step(client, s)
        assert answer.status_code == 201, answer.content
        assert b"limit" not in answer.content
    grown = limit.count(s) - start
    assert grown == (10 if name == "receipts" else 5)  # a row and a file each


# ---- the limits ----


@pytest.mark.parametrize("name", LIMITS)
def test_each_limit_one_below_works_and_at_the_limit_says_so(name):
    limit = LIMITS[name]
    s = newcomer()
    client = client_of(s.profile)
    limit.lower()
    for _ in range(2):  # the second one is "one below"
        answer = limit.step(client, s)
        assert answer.status_code == 201, answer.content
    held = limit.count(s)
    refused = limit.step(client, s)
    assert (refused.status_code, refused.json()["code"]) == (limit.status, limit.code)
    detail = refused.json()["detail"].split(": ", 1)[1]
    assert re.search(rf"\b{limit.value}\b", detail), detail
    assert limit.count(s) == held, "a refusal writes nothing"


def test_a_superuser_has_no_limits():
    s = newcomer()
    s.profile.user.is_superuser = True
    s.profile.user.save()
    LIMITS["groups"].lower()
    for _ in range(4):
        assert kit.add_group(client_of(s.profile), s).status_code == 201


def test_a_repeat_with_the_same_client_id_is_answered_at_the_limit():
    s = newcomer()
    client = client_of(s.profile)
    LIMITS["expenses"].lower()
    body = kit.expense_body(s.group, s.member, client_id=str(uuid.uuid4()))
    url = f"/api/groups/{s.group.id}/expenses/"
    first = client.post(url, body, format="json")
    assert kit.add_expense(client, s).status_code == 201
    assert kit.add_expense(client, s).status_code == 429
    again = client.post(url, body, format="json")
    assert (again.status_code, again.json()["id"]) == (200, first.json()["id"])


def test_deleting_does_not_make_room():
    """Expenses and receipts stay after a delete, so add and delete in turn must not fill a disk."""
    s = newcomer()
    client = client_of(s.profile)
    for name in ("expenses", "receipts"):
        LIMITS[name].lower()
        for _ in range(2):
            assert LIMITS[name].step(client, s).status_code == 201
    for expense in Expense.objects.all():
        expenses.delete_expense(expense)
    for name in ("expenses", "receipts"):
        assert LIMITS[name].step(client, s).json()["code"] == LIMITS[name].code


# ---- a day ----


def test_the_day_begins_at_midnight_in_rome(settings):
    settings.TIME_ZONE = "Europe/Rome"
    s = newcomer()
    LIMITS["expenses"].lower()
    LIMITS["rows"].lower()
    late = datetime.datetime(2026, 12, 1, 23, 59, tzinfo=ROME)
    with time_machine.travel(late, tick=False):
        client = client_of(s.profile)
        for step in (kit.add_expense, kit.add_rows):
            assert [step(client, s).status_code for _ in range(2)] == [201, 201]
            assert step(client, s).status_code in (409, 429)
    with time_machine.travel(late + datetime.timedelta(minutes=1), tick=False):
        client = client_of(s.profile)
        for step in (kit.add_expense, kit.add_rows):
            assert step(client, s).status_code == 201


# ---- import rows ----


def test_duplicates_in_a_file_do_not_count():
    s = newcomer()
    client = client_of(s.profile)
    make_format(s.profile, "wise_old")
    first = kit.add_rows(client, s, upload("wise_2026_09.csv"))
    held = first.json()["created"]
    assert held > 2
    settings.LIMIT_IMPORT_ROWS = held + 1
    # The same file with one new line: everything known, one row new, and exactly that fits.
    extra = kit.one_row_file().read().splitlines()[1] + b"\n"
    again = kit.add_rows(client, s, upload("wise_2026_09.csv", extra=extra))
    assert (again.status_code, again.json()["created"]) == (201, 1)
    assert kit.add_rows(client, s).json()["code"] == "limit_import_rows"


def test_a_refused_import_writes_nothing():
    s = newcomer()
    client = client_of(s.profile)
    make_format(s.profile, "wise_old")
    settings.LIMIT_IMPORT_ROWS = 2
    refused = kit.add_rows(client, s, upload("wise_2026_09.csv"))
    assert refused.json()["code"] == "limit_import_rows"
    assert ImportBatch.objects.count() == 0 and LIMITS["rows"].count(s) == 0


def test_splitwise_csv_preview_says_the_limit(world, api_a):
    people = people_of(world)
    settings.LIMIT_IMPORT_ROWS = 2
    preview = post_csv(api_a, world.home, "preview", home_csv(), people).json()
    assert (preview["can_import"], preview["refusal_code"]) == (False, "limit_import_rows")
    assert post_csv(api_a, world.home, "import", home_csv(), people).status_code == 409
    assert not Expense.objects.filter(group=world.home).exists()
    settings.LIMIT_IMPORT_ROWS = 5  # exactly what the file adds
    assert post_csv(api_a, world.home, "preview", home_csv(), people).json()["can_import"]
    done = post_csv(api_a, world.home, "import", home_csv(), people)
    assert done.status_code == 201, done.content
    assert ImportBatch.objects.get().counts_for == world.a


@pytest.mark.parametrize(
    ("setting", "value", "code"),
    [
        ("LIMIT_IMPORT_ROWS", 2, "limit_import_rows"),
        ("LIMIT_GROUPS", 2, "limit_groups"),  # A has Home and Rome
        ("LIMIT_GROUP_MEMBERS", 2, "limit_members"),  # Casa would have three people
    ],
)
def test_splitwise_api_preview_says_the_limit(world, api_a, sw, usd_rate, setting, value, code):  # noqa: F811
    before = counts()
    assert call(api_a, "preview", casa_new()).json()["can_import"] is True
    setattr(settings, setting, value)
    preview = call(api_a, "preview", casa_new()).json()
    assert (preview["can_import"], preview["refusal_code"]) == (False, code)
    refused = call(api_a, "import", casa_new())
    assert (refused.status_code, refused.json()["code"]) == (409, code)
    assert counts() == before


# ---- what never counts ----


def test_only_typed_expenses_count_for_the_day(world, api_a, sw, usd_rate):  # noqa: F811
    """Plan review 1: bank rows, rules and Splitwise make expenses, and none of them uses up the
    day of the person who imports. They were counted as rows, or come from a job."""
    s = newcomer()
    client = client_of(s.profile)
    settings.LIMIT_EXPENSES_PER_DAY = 1
    url = f"/api/groups/{s.group.id}"

    for _ in range(3):
        row = kit.add_rows(client, s).json()["rows"][0]["id"]
        body = {"decision": "personal", "category": Category.objects.get(name="Groceries").id}
        done = client.post(f"{url}/bank-rows/{row}/resolve", body, format="json")
        assert done.status_code == 200, done.content
    recurring.create_rule(
        s.group,
        description="Rent",
        amount_cents=1000,
        payer=s.member,
        split_type="personal",
        split_params={},
        category=Category.objects.get(name="Groceries"),
        frequency="monthly",
        day_of_month=1,
        start_date=datetime.date(2026, 10, 1),
    )
    assert len(recurring.generate_due(datetime.date(2026, 12, 2)).created) == 3
    imported = call(client, "import", casa_new())
    assert imported.status_code == 201, imported.content

    made = Expense.objects.values_list("source", flat=True)
    assert {"bank", "recurring", "splitwise"} <= set(made)
    assert not Expense.objects.filter(counts_for__isnull=False).exists()
    assert kit.add_expense(client, s).status_code == 201, "the one typed expense of the day"
    assert kit.add_expense(client, s).status_code == 429


# ---- whom a write counts for ----


def test_whom_a_write_counts_for():
    s = newcomer()
    kit.add_expense(client_of(s.profile), s)
    guest, _ = guest_of(s.group)
    kit.add_expense(guest, s)
    assert set(Expense.objects.values_list("counts_for", flat=True)) == {s.profile.id}

    # The creator is gone: the account that has been here longest.
    first = register("first@example.com", kit.PASSWORD, "First")
    second = register("second@example.com", kit.PASSWORD, "Second")
    for p in (first, second):
        groups.join_group_by_token(s.group.share_token, p.display_name, p)
    delete_account(s.profile, [])
    s.group.refresh_from_db()
    assert limits.whom(s.group, None).profile == first
    # Nobody with an account: the group itself, by its rows without an account.
    delete_account(first, [])
    delete_account(second, [])
    who = limits.whom(s.group, None)
    assert (who.profile, who.free) == (None, False)
    # The two from before belong to a deleted account now, and count for the group like the rest.
    settings.LIMIT_EXPENSES_PER_DAY = 3
    assert kit.add_expense(guest, s).status_code == 201
    assert kit.add_expense(guest, s).status_code == 429


def test_an_old_account_in_an_old_group_frees_its_guests():
    """The household of before 084 (no creator stored), joined by a new account that was a guest
    there for longer than anybody: the guests of that group still have no limits."""
    s = newcomer(**OLD)
    Group.objects.update(created_by=None)
    young = register("young@example.com", kit.PASSWORD, "Young")
    member = groups.join_group_by_token(s.group.share_token, "Young", young)
    Member.objects.filter(pk=member.pk).update(
        guest_claimed_at=s.member.guest_claimed_at - datetime.timedelta(days=9)
    )
    assert limits.whom(s.group, None).free
    assert not limits.whom(s.group, young).free  # what they do themselves counts


def test_leaving_a_group_does_not_lower_the_count():
    s = newcomer()
    other = register("other@example.com", kit.PASSWORD, "Other")
    groups.join_group_by_token(s.group.share_token, "Other", other)
    client = client_of(s.profile)
    LIMITS["expenses"].lower()
    for _ in range(2):
        assert kit.add_expense(client, s).status_code == 201
    groups.leave_group(s.group, s.member, accept_open_balance=True)
    group = groups.create_group(s.profile, "Next", "EUR")
    nxt = kit.Setup(s.profile, group, Member.objects.get(group=group, profile=s.profile))
    assert kit.add_expense(client, nxt).status_code == 429


def test_a_guest_cannot_go_around_the_limit():
    s = newcomer()
    LIMITS["members"].lower()
    guest_of(s.group, "One")
    guest_of(s.group, "Two")
    url = f"/api/join/{s.group.share_token}/"
    refused = APIClient().post(url, {"display_name": "Three"}, format="json")
    assert refused.json()["code"] == "limit_members"
    old = newcomer("old@example.com", **OLD).profile
    joined = client_of(old).post(url, {"display_name": "Old"}, format="json")
    assert joined.status_code == 200, "an account without limits can always join"


# ---- guards ----

# Every place that makes one of the rows a limit counts → how the limit is asked there.
MAKERS = {
    ("ledger/services/groups.py", "Group.objects.create"): "check_groups in create_group",
    ("ledger/services/groups.py", "Member.objects.create"): "the first member, or _new_member",
    ("ledger/services/expenses.py", "Expense.objects.create"): "create_once asks for typed ones",
    ("ledger/services/receipts.py", "Receipt.objects.create"): "check_receipts in add_receipt",
    ("importers/banks/staging.py", "ImportBatch.objects.create"): "check_import_rows after it",
    ("importers/splitwise/importer.py", "ImportBatch.objects.create"): "evaluate, api_import.py",
    ("importers/splitwise/csv_import.py", "ImportBatch.objects.create"): "prepare",
}
MODELS = ("Group", "Member", "Expense", "Receipt", "ImportBatch")


def makers() -> set[tuple[str, str]]:
    import ast

    found = set()
    for source in backend_sources():
        if source.is_migration or "/management/" in source.path:
            continue
        for node in calls(source.tree):
            name = ast.unparse(node.func)
            if re.fullmatch(
                rf"({'|'.join(MODELS)})\.\w+\.(create|bulk_create|\w+_or_create)", name
            ):
                found.add((source.path, name))
    return found


def test_every_way_to_create_these_rows_is_counted():
    assert makers() == set(MAKERS)


def test_every_typed_expense_goes_through_create_once():
    """`create_once` asks for the limit; a route that calls `create_expense` itself would not."""
    views = (BACKEND / "ledger/api/views.py").read_text()
    assert views.count("expenses.create_once(") == 1
    assert views.count("_create_expense(") == 2  # its definition, and inside create_once


def test_counts_for_is_in_no_answer():
    schema = (BACKEND.parent / "frontend/src/api/schema.json").read_text()
    assert (
        "counts_for" not in schema
        and "created_by"
        not in json.loads(schema)["components"]["schemas"]["GroupDetail"]["properties"]
    )
    s = newcomer()
    client = client_of(s.profile)
    kit.add_expense(client, s)
    exported = export_text(client.get("/api/account/export"))
    assert b"counts_for" not in exported and b"no_limits" not in exported


# ---- the values ----


def _settings_with(value: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "LIMIT_GROUPS": value, "DJANGO_SETTINGS_MODULE": "sharelo.settings"}
    code = "from django.conf import settings; print(settings.LIMIT_GROUPS)"
    return subprocess.run(
        [sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True
    )


@pytest.mark.parametrize(("value", "used"), [("", 100), ("7", 7)])
def test_a_limit_comes_from_the_environment(value, used):
    assert _settings_with(value).stdout.strip() == str(used)


@pytest.mark.parametrize("value", ["0", "-1", "ten", "1.5", "٣"])
def test_a_limit_that_is_no_number_refuses_to_boot(value):
    done = _settings_with(value)
    assert done.returncode != 0
    assert "LIMIT_GROUPS" in done.stderr


def test_the_containers_get_every_value():
    compose = (Path(BACKEND).parent / "compose.prod.yml").read_text()
    for limit in LIMITS.values():
        assert f"{limit.setting}: ${{{limit.setting}:-}}" in compose


def test_receipts_count_for_the_account_that_adds_them():
    s = newcomer()
    assert kit.add_receipt(client_of(s.profile), s).status_code == 201
    assert Receipt.objects.get().counts_for == s.profile
