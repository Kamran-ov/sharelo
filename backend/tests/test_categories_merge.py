"""Merge (058 §6): move everything of one category into another inside the household's own Home
groups, then archive (own) or hide (default) the source.

World: A and B share Home; Rome holds A, B and the guest Gus (household only); Oslo holds A and
C, another household; Work is A's but unlinked from Home.
"""

import threading

import pytest
from django.apps import apps
from django.db import connection, models
from django.test.utils import isolate_apps
from django.utils import timezone

from importers.banks import shop_rules
from importers.models import ShopRule
from ledger.models import (
    Budget,
    Category,
    CategoryDefault,
    CategoryPreference,
    Expense,
    MerchantMemory,
    RecurringRule,
)
from ledger.services import balances, budgets, categories, expenses, groups, recurring

pytestmark = pytest.mark.django_db

# Today (Rome): a budget dropped by a merge stops showing from the month it was deleted in (029).
DAY = timezone.localdate()
MONTH = DAY.replace(day=1)


class Scene:
    def __init__(self, world):
        self.w = world
        self.household = world.home.id
        self.c_home = groups.create_group(world.c, "C home", "EUR", as_main=True)
        self.oslo = groups.create_group(world.a, "Oslo", "EUR")
        groups.join_group_by_token(self.oslo.share_token, "Cyd", world.c)
        self.work = groups.create_group(world.a, "Work", "EUR")
        groups.set_link_active(world.a, self.work, False)
        self.pets = categories.create_category(self.household, "Pets")
        self.vet = categories.create_category(self.household, "Vet", self.pets.id)
        self.target = world.groceries

    def spend(self, group, category, cents=1000, deleted=False):
        ids = sorted(group.members.values_list("id", flat=True))
        payer = ids[0]
        share, rest = divmod(cents, len(ids))
        splits = {m: share + (1 if i < rest else 0) for i, m in enumerate(ids)}
        e = expenses.create_expense(
            group,
            description="x",
            amount_cents=cents,
            currency="EUR",
            date=DAY,
            category=category,
            payers={payer: cents},
            splits=splits,
            split_type="equal",
        )
        if deleted:
            expenses.delete_expense(e)
        return e


@pytest.fixture
def s(world):
    return Scene(world)


def _on(category) -> set[int]:
    return set(Expense.objects.filter(category=category).values_list("id", flat=True))


def test_merge_moves_every_live_expense_in_home_scope_and_nothing_else(s):
    moved = {s.spend(s.w.home, s.vet).id, s.spend(s.w.home, s.vet).id, s.spend(s.w.rome, s.vet).id}
    gone = s.spend(s.w.home, s.vet, deleted=True)
    work = s.spend(s.work, s.vet)
    nets = {g.id: balances.net_balances(g) for g in (s.w.home, s.w.rome, s.work)}
    preview = categories.merge_preview(s.household, s.vet, s.target)
    assert preview["expenses"] == 3
    result = categories.merge(s.household, s.vet, s.target, 3)
    assert result["moved_expenses"] == 3
    assert moved <= _on(s.target)
    assert _on(s.vet) == {work.id}  # the unlinked group keeps it
    assert Expense.all_objects.get(pk=gone.pk).category_id == s.vet.id  # deleted rows stay
    assert {g.id: balances.net_balances(g) for g in (s.w.home, s.w.rome, s.work)} == nets
    assert Category.objects.get(pk=s.vet.pk).archived_at is not None


def test_merge_leaves_groups_shared_with_another_household_untouched(s):
    mine = s.spend(s.w.home, s.vet)
    oslo = s.spend(s.oslo, s.vet)
    rule = recurring.create_rule(
        s.oslo,
        description="Food",
        amount_cents=500,
        payer=s.oslo.members.first(),
        split_type="equal",
        split_params={},
        category=s.vet,
        frequency="monthly",
        day_of_month=3,
        start_date=DAY,
    )
    CategoryDefault.objects.create(group=s.oslo, category=s.vet, split_type="equal")
    preview = categories.merge_preview(s.household, s.vet, s.target)
    assert preview["expenses"] == 1
    assert preview["left_out"] == [
        {"group_id": s.oslo.id, "name": "Oslo", "expenses": 1, "shared_with": ["Cyd"]}
    ]
    categories.merge(s.household, s.vet, s.target, 1)
    assert Expense.objects.get(pk=mine.pk).category_id == s.target.id
    assert Expense.objects.get(pk=oslo.pk).category_id == s.vet.id
    assert RecurringRule.objects.get(pk=rule.pk).category_id == s.vet.id
    assert CategoryDefault.objects.get(group=s.oslo).category_id == s.vet.id


def test_merge_includes_a_trip_shared_only_within_the_household(s):
    """Rome holds A, B (one household) and the guest Gus: guests have no Home, so it is in."""
    rome = s.spend(s.w.rome, s.vet)
    preview = categories.merge_preview(s.household, s.vet, s.target)
    assert (preview["expenses"], preview["left_out"]) == (1, [])
    categories.merge(s.household, s.vet, s.target, 1)
    assert Expense.objects.get(pk=rome.pk).category_id == s.target.id


def test_merge_moves_budget_when_target_has_none(s):
    s.spend(s.w.home, s.vet, 3000)
    s.spend(s.w.home, s.target, 2000)
    budget = budgets.create_budget(s.w.home, s.vet, 10000, s.w.a, DAY)
    assert categories.merge_preview(s.household, s.vet, s.target)["budget"] == "move"
    categories.merge(s.household, s.vet, s.target, 1)
    status = {b.category_id: b for b in budgets.budget_status(s.w.home, MONTH, DAY, viewer=s.w.a)}
    assert set(status) == {s.target.id}
    assert status[s.target.id].budget_id == budget.id
    assert (status[s.target.id].limit_cents, status[s.target.id].spent_cents) == (10000, 5000)
    assert not Budget.objects.filter(category=s.vet).exists()


def test_merge_drops_source_budget_when_target_has_one(s):
    s.spend(s.w.home, s.vet, 3000)
    s.spend(s.w.home, s.target, 2000)
    source = budgets.create_budget(s.w.home, s.vet, 10000, s.w.a, DAY)
    kept = budgets.create_budget(s.w.home, s.target, 7000, s.w.a, DAY)
    assert categories.merge_preview(s.household, s.vet, s.target)["budget"] == "drop"
    result = categories.merge(s.household, s.vet, s.target, 1)
    assert result["budget"] == "drop"
    status = {b.category_id: b for b in budgets.budget_status(s.w.home, MONTH, DAY, viewer=s.w.a)}
    assert set(status) == {s.target.id}
    assert (status[s.target.id].budget_id, status[s.target.id].limit_cents) == (kept.id, 7000)
    assert status[s.target.id].spent_cents == 5000  # old A + old B
    assert Budget.all_objects.get(pk=source.pk).deleted_at is not None


def test_merge_moves_rules_shop_rules_memories_and_defaults(s):
    member = s.w.member(s.w.a, s.w.home)
    rule = recurring.create_rule(
        s.w.home,
        description="Vet plan",
        amount_cents=500,
        payer=member,
        split_type="equal",
        split_params={},
        category=s.vet,
        frequency="monthly",
        day_of_month=3,
        start_date=DAY,
    )
    shop = shop_rules.save_rule(
        s.w.home, member, match_text="Zooplus", category=s.vet, preset="equal"
    )
    memory = MerchantMemory.objects.create(
        group=s.w.rome,
        merchant_key="zooplus",
        description="Zooplus",
        category=s.vet,
        preset="equal",
        last_used_at=timezone.now(),
    )
    CategoryDefault.objects.create(group=s.w.home, category=s.vet, split_type="personal")
    CategoryDefault.objects.create(group=s.w.rome, category=s.vet, split_type="personal")
    CategoryDefault.objects.create(group=s.w.rome, category=s.target, split_type="equal")
    preview = categories.merge_preview(s.household, s.vet, s.target)
    assert (preview["rules"], preview["shop_rules"], preview["memories"], preview["defaults"]) == (
        1,
        1,
        1,
        2,
    )
    categories.merge(s.household, s.vet, s.target, 0)
    assert RecurringRule.objects.get(pk=rule.pk).category_id == s.target.id
    assert ShopRule.objects.get(pk=shop.pk).category_id == s.target.id
    assert MerchantMemory.objects.get(pk=memory.pk).category_id == s.target.id
    # Home had no default for the target: moved. Rome had one: the target's own choice wins.
    assert CategoryDefault.objects.get(group=s.w.home).category_id == s.target.id
    assert CategoryDefault.objects.get(group=s.w.home).split_type == "personal"
    assert list(
        CategoryDefault.objects.filter(group=s.w.rome).values_list("category_id", "split_type")
    ) == [(s.target.id, "equal")]


def test_merge_with_stale_count_writes_nothing(s):
    s.spend(s.w.home, s.vet)
    s.spend(s.w.home, s.vet)
    with pytest.raises(categories.LedgerError) as exc:
        categories.merge(s.household, s.vet, s.target, 1)
    assert exc.value.code == "merge_preview_stale"
    assert exc.value.data == {"expenses": 2}
    assert len(_on(s.vet)) == 2 and _on(s.target) == set()  # zero rows moved
    assert Category.objects.get(pk=s.vet.pk).archived_at is None


def test_merge_with_the_counted_number_succeeds(s):
    s.spend(s.w.home, s.vet)
    s.spend(s.w.home, s.vet)
    assert categories.merge(s.household, s.vet, s.target, 2)["moved_expenses"] == 2


def test_merge_api_stale_is_409_and_fresh_is_200(s, api_a):
    s.spend(s.w.home, s.vet)
    url = f"/api/categories/{s.vet.id}/merge/"
    stale = api_a.post(url, {"into": s.target.id, "expected_expenses": 0}, format="json")
    assert stale.status_code == 409 and stale.json()["code"] == "merge_preview_stale"
    assert stale.json()["data"] == {"expenses": 1}
    preview = api_a.get(url, {"into": s.target.id}).json()
    assert (preview["expenses"], preview["source_after"]) == (1, "archived")
    done = api_a.post(url, {"into": s.target.id, "expected_expenses": 1}, format="json")
    assert done.status_code == 200 and done.json()["moved_expenses"] == 1


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_merge_moves_only_the_counted_rows(world, monkeypatch):
    """A row committed by another connection AFTER the lock and BEFORE the UPDATE is not in the
    counted list and stays on the source (READ COMMITTED does not block inserts)."""
    s = Scene(world)
    counted = s.spend(s.w.rome, s.vet)
    events: list[str] = []
    late: dict = {}
    real = categories.Expense

    def insert_from_another_connection():
        def run():
            try:
                late["id"] = s.spend(s.w.rome, s.vet).id  # autocommit: committed on return
            finally:
                connection.close()

        t = threading.Thread(target=run)
        t.start()
        t.join(timeout=30)
        assert not t.is_alive(), "the insert blocked on the merge's locks"
        events.append("insert committed")

    class Spy:
        class objects:
            @staticmethod
            def select_for_update():
                events.append("lock")
                return real.objects.select_for_update()

            @staticmethod
            def filter(*args, **kwargs):
                if "id__in" in kwargs:
                    insert_from_another_connection()
                    events.append("update")
                return real.objects.filter(*args, **kwargs)

    monkeypatch.setattr(categories, "Expense", Spy)
    result = categories.merge(s.household, s.vet, s.target, 1)
    monkeypatch.undo()
    print("recorded order:", events)  # shown with -s in the REPORT's proof
    assert events == ["lock", "insert committed", "update"]
    assert result["moved_expenses"] == 1
    assert Expense.objects.get(pk=counted.pk).category_id == s.target.id
    assert Expense.objects.get(pk=late["id"]).category_id == s.vet.id


def test_merge_into_archived_or_level_one_is_refused(s):
    s.spend(s.w.home, s.vet)
    food = Category.objects.get(is_default=True, name="Food and drink")
    archived = categories.create_category(s.household, "Old", s.pets.id)
    categories.update_category(s.household, archived, {"archived": True})
    archived.refresh_from_db()
    garden = categories.create_category(s.household, "Garden")
    for bad in (food, archived, s.vet, s.pets):
        with pytest.raises(categories.LedgerError) as exc:
            categories.merge_preview(s.household, s.vet, bad)
        assert exc.value.code == "category_merge_invalid", bad.name
    with pytest.raises(categories.LedgerError) as exc:  # a source with children
        categories.merge_preview(s.household, s.pets, s.target)
    assert exc.value.code == "category_merge_invalid"
    assert categories.merge_preview(s.household, garden, s.target)["expenses"] == 0
    assert len(_on(s.vet)) == 1


def test_merge_of_default_hides_it_for_household_only(s):
    life_pets = Category.objects.get(is_default=True, parent__name="Home", name="Pets")
    mine = s.spend(s.w.home, life_pets)
    theirs = s.spend(s.c_home, life_pets)
    categories.merge(s.household, life_pets, s.vet, 1)
    assert Expense.objects.get(pk=mine.pk).category_id == s.vet.id
    assert Expense.objects.get(pk=theirs.pk).category_id == life_pets.id
    assert CategoryPreference.objects.get(group=s.w.home, category=life_pets).hidden_at
    assert not CategoryPreference.objects.filter(group=s.c_home, category=life_pets).exists()
    assert Category.objects.get(pk=life_pets.pk).archived_at is None  # defaults are never archived


# ---- the FK policy guard ----


def fk_policy_gaps(model_list) -> list[str]:
    out = []
    for model in model_list:
        for f in model._meta.get_fields():
            if not isinstance(f, models.ForeignKey | models.OneToOneField):
                continue
            if f.related_model is not Category:
                continue
            key = f"{model._meta.label}.{f.name}"
            if key not in categories.MERGE_POLICY:
                out.append(key)
    return out


def test_every_fk_to_category_has_a_merge_decision():
    assert fk_policy_gaps(apps.get_models()) == []
    stale = [
        k
        for k in categories.MERGE_POLICY
        if not any(
            f"{m._meta.label}.{f.name}" == k
            for m in apps.get_models()
            for f in m._meta.get_fields()
            if isinstance(f, models.ForeignKey)
        )
    ]
    assert stale == [], "MERGE_POLICY rows with no FK"


@isolate_apps("ledger")
def test_fk_guard_catches_a_planted_model():
    class Sticker(models.Model):
        category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="+")

        class Meta:
            app_label = "ledger"

    assert fk_policy_gaps([Sticker]) == ["ledger.Sticker.category"]
