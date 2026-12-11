"""056: a group's type (`Group.kind`), its default rule and who sets it."""

import datetime

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from ledger.errors import LedgerError
from ledger.models import Category, Group, GroupKind
from ledger.services import expenses, groups

pytestmark = pytest.mark.django_db

D = datetime.date
DAY0 = D(2025, 3, 1)


def _spend(group, member, day, cents=1000):
    return expenses.create_expense(
        group,
        description="Row",
        amount_cents=cents,
        currency=group.currency,
        date=day,
        category=Category.objects.get(name="Groceries"),
        payers={member.id: cents},
        splits={member.id: cents},
        split_type="personal",
    )


def _group_spanning(world, days: int) -> Group:
    """A group whose live expenses run from DAY0 to DAY0 + days - 1 (inclusive span `days`)."""
    group = groups.create_group(world.a, f"Span {days}", "EUR")
    me = world.member(world.a, group)
    _spend(group, me, DAY0)
    _spend(group, me, DAY0 + datetime.timedelta(days=days - 1))
    return group


# ---- KEY ----


def test_default_kind_is_trip_up_to_a_60_day_span_and_other_beyond(world):
    """KEY (056): both edges of the inclusive 60-day rule. 60 days is a trip (goes red if the rule
    becomes `< 60`), 61 is not (goes red if it becomes `> 60` or anything wider)."""
    assert groups.default_kind(_group_spanning(world, 5)) == "trip"
    assert groups.default_kind(_group_spanning(world, 60)) == "trip"
    assert groups.default_kind(_group_spanning(world, 61)) == "other"
    assert groups.default_kind(_group_spanning(world, 730)) == "other"


def test_main_group_defaults_to_home_and_empty_group_to_other(world):
    assert groups.default_kind(world.home) == "home"
    empty = groups.create_group(world.a, "Empty", "EUR")
    assert groups.default_kind(empty) == "other"


def test_soft_deleted_expense_does_not_stretch_the_span(world):
    group = _group_spanning(world, 5)
    far = _spend(group, world.member(world.a, group), DAY0 + datetime.timedelta(days=400))
    assert groups.default_kind(group) == "other"
    expenses.delete_expense(far)
    assert groups.default_kind(group) == "trip"


# ---- who sets it ----


def test_create_group_as_main_is_home_otherwise_other(world):
    assert Group.objects.get(pk=world.home.pk).kind == "home"
    assert Group.objects.get(pk=world.rome.pk).kind == "other"
    profile = world.c
    main = groups.create_group(profile, "Casa C", "EUR", as_main=True)
    assert main.kind == "home"


def test_join_as_main_sets_home(world):
    group = groups.create_group(world.a, "Shared", "EUR")
    assert group.kind == "other"
    groups.join_group_by_token(group.share_token, "Cyd", world.c, as_main=True)
    assert Group.objects.get(pk=group.pk).kind == "home"


def test_make_main_sets_home_and_the_old_main_keeps_its_kind(world):
    groups.set_main_group(world.a, world.rome)
    assert Group.objects.get(pk=world.rome.pk).kind == "home"
    assert Group.objects.get(pk=world.home.pk).kind == "home"


def test_set_kind_changes_the_kind(world):
    groups.set_kind(world.rome, "trip")
    assert Group.objects.get(pk=world.rome.pk).kind == "trip"


def test_set_kind_refuses_an_unknown_value(world):
    with pytest.raises(LedgerError) as err:
        groups.set_kind(world.rome, "holiday")
    assert err.value.code == "invalid_kind"
    assert Group.objects.get(pk=world.rome.pk).kind == "other"


def test_kind_values_are_exactly_the_three():
    assert sorted(GroupKind.values) == ["home", "other", "trip"]


# ---- API ----


def test_patch_kind_changes_only_kind(world, api_a):
    before = Group.objects.filter(pk=world.rome.pk).values().get()
    res = api_a.patch(f"/api/groups/{world.rome.id}/", {"kind": "trip"}, format="json")
    assert res.status_code == 200, res.content
    assert res.json()["kind"] == "trip"
    after = Group.objects.filter(pk=world.rome.pk).values().get()
    assert {k for k in after if after[k] != before[k]} == {"kind"}
    assert api_a.get(f"/api/groups/{world.rome.id}/").json() == res.json()


def test_patch_kind_refuses_unknown_value(world, api_a):
    res = api_a.patch(f"/api/groups/{world.rome.id}/", {"kind": "holiday"}, format="json")
    assert res.status_code == 400
    assert res.json()["code"] == "invalid_kind"
    assert Group.objects.get(pk=world.rome.pk).kind == "other"


def test_guest_cannot_patch_kind(world):
    res = world.guest_client().patch(
        f"/api/groups/{world.rome.id}/", {"kind": "trip"}, format="json"
    )
    assert res.status_code == 401
    assert Group.objects.get(pk=world.rome.pk).kind == "other"


def test_non_member_cannot_patch_kind(world, api_c):
    res = api_c.patch(f"/api/groups/{world.rome.id}/", {"kind": "trip"}, format="json")
    assert res.status_code == 404
    assert Group.objects.get(pk=world.rome.pk).kind == "other"


def test_list_and_detail_carry_kind(world, api_a):
    rows = {g["id"]: g for g in api_a.get("/api/groups/").json()}
    assert rows[world.home.id]["kind"] == "home"
    assert rows[world.rome.id]["kind"] == "other"
    assert api_a.get(f"/api/groups/{world.home.id}/").json()["kind"] == "home"


# ---- migration ----


@pytest.mark.serial  # migrates the shared test database back and forth
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_migration_sets_kind_from_live_expense_span_and_main_groups_home():
    executor = MigrationExecutor(connection)
    before = [("ledger", "0016_exchangerate_source"), ("accounts", "0008_email_change")]
    executor.migrate(before)
    apps = executor.loader.project_state(before).apps
    OldGroup = apps.get_model("ledger", "Group")
    OldMember = apps.get_model("ledger", "Member")
    OldExpense = apps.get_model("ledger", "Expense")
    OldProfile = apps.get_model("accounts", "Profile")
    User = apps.get_model("auth", "User")
    OldCategory = apps.get_model("ledger", "Category")
    category = OldCategory.objects.get(name="Groceries")

    def make(name, *days, deleted=()):
        group = OldGroup.objects.create(name=name, currency="EUR", share_token=f"t-{name}")
        OldMember.objects.create(group=group, display_name="Ann")
        for day, gone in [(d, False) for d in days] + [(d, True) for d in deleted]:
            OldExpense.objects.create(
                group=group,
                description="x",
                amount_cents=100,
                currency="EUR",
                original_amount_cents=100,
                original_currency="EUR",
                rate_used=1,
                date=day,
                category=category,
                split_type="personal",
                deleted_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC) if gone else None,
            )
        return group

    main = make("Main", DAY0)
    user = User.objects.create(username="ann")
    OldProfile.objects.create(user=user, display_name="Ann", main_group=main)
    trip = make("Trip", DAY0, DAY0 + datetime.timedelta(days=59), deleted=[D(2020, 1, 1)])
    long = make("Long", DAY0, DAY0 + datetime.timedelta(days=60))
    empty = make("Empty")

    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())

    kinds = dict(Group.objects.values_list("name", "kind"))
    assert kinds["Main"] == "home"
    assert kinds["Trip"] == "trip"
    assert kinds["Long"] == "other"
    assert kinds["Empty"] == "other"
    assert {main.pk, trip.pk, long.pk, empty.pk} <= set(Group.objects.values_list("pk", flat=True))
