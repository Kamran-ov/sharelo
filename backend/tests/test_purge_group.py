import datetime
import uuid

import pytest
from django.apps import apps
from django.db import models

from accounts.services.auth import register
from ledger.errors import LedgerError
from ledger.models import Category, Group, Member, Settlement
from ledger.services import groups
from tests.bank_formats_kit import stage_upload
from tests.test_account_delete import DeleteWorld

pytestmark = pytest.mark.django_db


def _cascades_from(model, purged) -> bool:
    return any(
        isinstance(f, models.ForeignKey)
        and f.remote_field.on_delete is models.CASCADE
        and f.related_model in purged
        for f in model._meta.get_fields()
    )


def test_purge_order_covers_every_model_pointing_at_a_group_or_member():
    """A new model with a group/member FK that the purge does not handle fails here, not as a
    ProtectedError (or a silently orphaned row) at someone's account deletion."""
    purged = set(groups.purge_order())
    missing = []
    for model in apps.get_models():
        if model is Group or model in purged:
            continue
        for f in model._meta.get_fields():
            if not isinstance(f, models.ForeignKey) or f.related_model not in (Group, Member):
                continue
            handled = f.remote_field.on_delete is models.SET_NULL or _cascades_from(
                model, purged | {Group}
            )
            if not handled:
                missing.append(f"{model._meta.label}.{f.name}")
    assert missing == []


def _referencing_rows(group_id: int, member_ids: list[int]) -> dict[str, int]:
    found = {}
    for model in apps.get_models():
        for f in model._meta.get_fields():
            if not isinstance(f, models.ForeignKey):
                continue
            if f.related_model is Group:
                ids = [group_id]
            elif f.related_model is Member:
                ids = member_ids
            else:
                continue
            n = model._base_manager.filter(**{f"{f.name}_id__in": ids}).count()
            if n:
                found[f"{model._meta.label}.{f.name}"] = n
    return found


def test_purge_group_leaves_no_row_pointing_at_the_group():
    w = DeleteWorld()
    # Fill the solo Diary with one row of every kind the purge handles.
    from django.core.files.uploadedfile import SimpleUploadedFile

    from importers.banks import shop_rules
    from ledger.services import budgets, merchants, recurring, trips
    from pantry.services.changes import carry_out
    from pantry.services.state import Arrival, Change
    from tests.test_account_delete import FIXTURES

    diary, me = w.diary, DeleteWorld.m(w.diary, w.a)
    stage_upload(
        diary, me, SimpleUploadedFile("r.csv", (FIXTURES / "revolut_review.csv").read_bytes())
    )
    shop_rules.save_rule(diary, me, match_text="Coop", category=w.groceries, preset="personal")
    merchants.learn(
        diary, text="Coop 1", description="Coop", category=w.groceries, preset="personal", params={}
    )
    recurring.create_rule(
        diary,
        description="Gym",
        amount_cents=3000,
        payer=me,
        split_type="personal",
        split_params={},
        category=w.groceries,
        frequency="monthly",
        day_of_month=1,
        start_date=datetime.date(2026, 10, 1),
    )
    other = register("solo@example.com", "correct-horse-battery-staple", "Sol")
    own_main = groups.create_group(other, "Mine", "EUR", as_main=True)
    budgets.create_budget(own_main, w.groceries, 10000, other)
    groups.set_kind(diary, "trip")
    trips.create_budget(diary, 10000, w.a, personal=True)
    change = Change(uuid.uuid4(), "add", item=uuid.uuid4(), name="Milk")
    section = Change(uuid.uuid4(), "section", name="Milk", section="frozen")
    tick = Change(uuid.uuid4(), "tick", items=[change.item])
    put = [Arrival(uuid.uuid4(), [change.item], "Milk")]
    finish = Change(uuid.uuid4(), "finish", items=[change.item], put=put)
    carry_out(diary, [change, section, tick, finish], w.a)
    member_ids = list(Member.objects.filter(group=diary).values_list("id", flat=True))
    assert len(_referencing_rows(diary.id, member_ids)) >= 12

    groups.purge_group(diary)
    groups.purge_group(own_main)

    assert _referencing_rows(diary.id, member_ids) == {}
    assert not Group.objects.filter(pk__in=[diary.id, own_main.id]).exists()
    # Nothing else moved.
    assert set(Group.objects.values_list("name", flat=True)) == {"Home", "Rome", "Flat"}


def test_purge_group_refuses_a_settlement_twinned_outside():
    w = DeleteWorld()
    home_row = Settlement.objects.filter(group=w.home, twin__isnull=False).get()
    with pytest.raises(LedgerError) as e:
        groups.purge_group(w.home)
    assert e.value.code == "purge_twin_outside"
    assert Settlement.objects.filter(pk=home_row.pk).exists()
    assert Category.objects.exists()


def test_purge_orphans_household_categories_still_used_elsewhere():
    """058: purging a household's main group leaves its categories (owner SET_NULL): a row in a
    surviving group may still be filed under one. An orphan is visible to nobody."""
    from ledger.models import Expense
    from ledger.services import categories, expenses

    other = register("solo@example.com", "correct-horse-battery-staple", "Sol")
    own_main = groups.create_group(other, "Mine", "EUR", as_main=True)
    trip = groups.create_group(other, "Trip", "EUR")
    groups.join_group_by_token(trip.share_token, "Friend", None)
    pets = categories.create_category(own_main.id, "Pets")
    vet = categories.create_category(own_main.id, "Vet", pets.id)
    me = Member.objects.get(group=trip, profile=other)
    kept = expenses.create_expense(
        trip,
        description="Vet",
        amount_cents=1000,
        currency="EUR",
        date=datetime.date(2026, 10, 1),
        category=vet,
        payers={me.id: 1000},
        splits={me.id: 1000},
        split_type="personal",
    )
    groups.purge_group(own_main)
    vet.refresh_from_db()
    assert (vet.owner_id, vet.is_default) == (None, False)
    assert Expense.objects.get(pk=kept.pk).category_id == vet.id  # the label survives
    assert not Category.objects.filter(categories.visible_q(None), pk=vet.pk).exists()
    assert not Category.objects.filter(categories.visible_q(trip.id), pk=vet.pk).exists()
