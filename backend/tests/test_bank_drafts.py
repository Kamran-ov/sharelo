"""Ticket 064 §1: review choices kept on the server until the row is imported."""

import pytest

from accounts.services.account import delete_account, delete_preview
from importers.api import serializers as sz
from importers.banks import drafts, review, shop_rules
from importers.models import BankRowDraft
from ledger.models import Category, Expense
from ledger.services import categories
from tests.test_bank_resolve_chosen import bank_row, nov, typed
from tests.test_importers_bank_split_payments import (  # noqa: F401
    VND_REF,
    fmt,
    held_rates,
    lead_of,
    me,
)
from tests.test_importers_bank_split_payments import stage as stage_split

pytestmark = pytest.mark.django_db


def base(world) -> str:
    return f"/api/groups/{world.home.id}/bank-rows/"


def save(client, world, *items):
    res = client.post(base(world) + "drafts", {"items": list(items)}, format="json")
    assert res.status_code == 200, res.content
    return res.json()


def shown(client, world, row) -> dict:
    return next(r for r in client.get(base(world)).json()["rows"] if r["id"] == row.id)


def dining() -> Category:
    return Category.objects.get(name="Dining out")


def test_the_uploader_reads_the_draft_back(world, api_a):
    row = bank_row(world)
    change = {"category": dining().id, "description": "Pizza", "decision": "personal"}
    assert save(api_a, world, {"row": row.id, **change}) == {"saved": [row.id], "refused": []}
    other_browser = world.login(world.a)
    assert shown(other_browser, world, row)["draft"] == {
        "include": None,
        "category": dining().id,
        "description": "Pizza",
        "decision": "personal",
        "remember": None,
    }


def test_a_draft_is_private_to_the_uploader(world, api_a, api_b):
    row = bank_row(world)
    save(api_a, world, {"row": row.id, "description": "A present for Bea"})
    assert b"present" not in api_b.get(base(world)).content
    body = save(api_b, world, {"row": row.id, "description": "changed"})
    assert body["saved"] == [] and [r["code"] for r in body["refused"]] == ["not_found"]
    assert BankRowDraft.objects.get().description == "A present for Bea"


def test_import_writes_exactly_what_is_shown_and_drops_the_drafts(world, api_a):
    sent, kept = bank_row(world, cents=1250), bank_row(world, cents=700)
    save(
        api_a,
        world,
        {"row": sent.id, "category": dining().id, "description": "Pizza", "decision": "personal"},
        {"row": kept.id, "description": "Later", "include": False},
    )
    draft = shown(api_a, world, sent)["draft"]
    item = {"row": sent.id, **{k: draft[k] for k in ("category", "description", "decision")}}
    done = api_a.post(base(world) + "resolve-chosen", {"items": [item]}, format="json").json()
    expense = Expense.objects.get(pk=done["created"][0]["expense"])
    assert (expense.description, expense.category.name) == ("Pizza", "Dining out")
    assert (expense.amount_cents, expense.split_type) == (1250, "personal")
    assert [d.row_id for d in BankRowDraft.objects.all()] == [kept.id]


def _resolve(world, row):
    review.resolve_row(row, row.uploaded_by, "shared")


def _skip(world, row):
    review.resolve_row(row, row.uploaded_by, "skip")


def _chosen(world, row):
    review.resolve_chosen(world.home, row.uploaded_by, [review.Chosen(row.id, "personal")])


def _bulk(world, row):
    shop_rules.save_rule(
        world.home,
        row.uploaded_by,
        match_text=row.merchant,
        category=world.groceries,
        preset="equal",
    )
    assert review.resolve_many(world.home, row.uploaded_by, [row.id]).created


def _link(world, row):
    expense = typed(world, row.amount_cents, row.date)
    review.link_row(row, row.uploaded_by, expense.id)


def _account(world, row):
    delete_account(world.a, [g.id for g in delete_preview(world.a).solo_groups])


@pytest.mark.parametrize("decide", [_resolve, _skip, _chosen, _bulk, _link, _account])
def test_every_decision_path_deletes_the_draft(world, decide):
    row, other = bank_row(world), bank_row(world, profile=world.b)
    # Include alone: the one draft bulk accept takes.
    for r in (row, other):
        drafts.save_drafts(world.home, r.uploaded_by, [{"row": r.id, "include": False}])
    decide(world, row)
    row.refresh_from_db()
    assert row.status != "pending"
    assert [d.row_id for d in BankRowDraft.objects.all()] == [other.id]


def test_a_merged_payment_drops_the_drafts_of_every_part(world, me, fmt, held_rates):  # noqa: F811
    batch = stage_split(world, me, fmt).batch
    parts = batch.bank_rows.filter(payment_key__endswith=VND_REF)
    drafts.save_drafts(world.home, me, [{"row": p.id, "description": "Pho"} for p in parts])
    assert BankRowDraft.objects.count() == 2
    review.resolve_row(lead_of(world, me, VND_REF), me, "personal")
    assert not BankRowDraft.objects.exists()


def test_other_rows_of_the_request_are_saved(world, api_a):
    done, waiting = bank_row(world), bank_row(world)
    _skip(world, done)
    body = save(
        api_a,
        world,
        {"row": done.id, "description": "late"},
        {"row": waiting.id, "description": "fine"},
    )
    assert body["saved"] == [waiting.id]
    assert [(r["row"], r["code"]) for r in body["refused"]] == [(done.id, "not_pending")]
    assert [d.row_id for d in BankRowDraft.objects.all()] == [waiting.id]


FULL = {"include": False, "description": "Old", "decision": "personal", "remember": True}
CHANGES = {
    "include": True,
    "category": "dining",
    "description": "New",
    "decision": "skip",
    "remember": False,
}


def test_the_change_table_covers_every_field_of_the_request():
    fields = set(sz.DraftItemSerializer().fields) - {"row", "seen_flag"}
    assert fields == set(CHANGES) == set(drafts.FIELDS)


@pytest.mark.parametrize("name", sorted(CHANGES))
def test_a_field_alone_changes_only_itself(world, api_a, name):
    row = bank_row(world)
    before = {**FULL, "category": world.groceries.id}
    save(api_a, world, {"row": row.id, **before})
    value = dining().id if name == "category" else CHANGES[name]
    save(api_a, world, {"row": row.id, name: value})
    assert shown(api_a, world, row)["draft"] == {**before, name: value}


def test_null_returns_to_the_suggestion(world, api_a):
    row = bank_row(world)
    save(api_a, world, {"row": row.id, "description": "Pizza", "decision": "skip"})
    save(api_a, world, {"row": row.id, "description": None})
    assert shown(api_a, world, row)["draft"]["description"] is None
    save(api_a, world, {"row": row.id, "decision": None})
    assert shown(api_a, world, row)["draft"] is None
    assert not BankRowDraft.objects.exists()


def test_an_emptied_description_is_kept_as_empty(world, api_a):
    row = bank_row(world)
    save(api_a, world, {"row": row.id, "description": ""})
    assert shown(api_a, world, row)["draft"]["description"] == ""


def test_an_untouched_field_follows_a_new_rule(world, api_a):
    row = bank_row(world, text="Coop")
    save(api_a, world, {"row": row.id, "description": "Food"})
    shop_rules.save_rule(
        world.home, row.uploaded_by, match_text="Coop", category=dining(), preset="equal"
    )
    got = shown(api_a, world, row)
    assert got["draft"]["category"] is None
    assert got["suggestion"]["category"] == dining().id


def test_include_saved_before_a_flag_does_not_include_the_flagged_row(world, api_a):
    row = bank_row(world, cents=4210, day=nov(13))
    save(api_a, world, {"row": row.id, "include": True, "seen_flag": ""})
    typed(world, 4210, nov(12))
    got = shown(api_a, world, row)
    assert got["possibly_recorded"] and got["draft"]["include"] is None


def test_include_saved_with_the_flag_seen_does(world, api_a):
    typed(world, 4210, nov(12))
    row = bank_row(world, cents=4210, day=nov(13))
    key = shown(api_a, world, row)["flag_key"]
    assert key.startswith("expense:")
    save(api_a, world, {"row": row.id, "include": True, "seen_flag": key})
    assert shown(api_a, world, row)["draft"]["include"] is True


def test_include_on_one_flag_does_not_cover_another(world, api_a):
    first = typed(world, 4210, nov(12))
    row = bank_row(world, cents=4210, day=nov(13))
    key = shown(api_a, world, row)["flag_key"]
    save(api_a, world, {"row": row.id, "include": True, "seen_flag": key})
    typed(world, 4210, nov(13))  # closer to the bank date: the better match now
    got = shown(api_a, world, row)
    assert got["possibly_recorded"]["expense"] != first.id
    assert got["draft"]["include"] is None


@pytest.mark.parametrize(
    "change", [{"description": "Mine"}, {"decision": "personal"}, {"remember": True}]
)
def test_bulk_accept_leaves_an_edited_row(world, api_a, change):
    row = bank_row(world, text="Coop")
    shop_rules.save_rule(
        world.home, row.uploaded_by, match_text="Coop", category=world.groceries, preset="equal"
    )
    assert shown(api_a, world, row)["bulk_eligible"] is True
    save(api_a, world, {"row": row.id, **change})
    assert shown(api_a, world, row)["bulk_eligible"] is False
    result = review.resolve_many(world.home, row.uploaded_by, [row.id])
    assert [r.code for r in result.refused] == ["row_edited"]


def test_bulk_accept_takes_a_row_with_only_include_changed(world, api_a):
    row = bank_row(world, text="Coop")
    shop_rules.save_rule(
        world.home, row.uploaded_by, match_text="Coop", category=world.groceries, preset="equal"
    )
    save(api_a, world, {"row": row.id, "include": False})
    result = review.resolve_many(world.home, row.uploaded_by, [row.id])
    assert [d.row.id for d in result.created] == [row.id]


def test_draft_refuses_a_main_type_and_takes_an_own_category(world, api_a):
    row = bank_row(world)
    parent = Category.objects.filter(children__isnull=False).first()
    items = [{"row": row.id, "category": parent.id}]
    res = api_a.post(base(world) + "drafts", {"items": items}, format="json")
    assert (res.status_code, res.json()["code"]) == (400, "invalid_category")
    pets = categories.create_category(world.home.id, "Pets")
    toys = categories.create_category(world.home.id, "Toys", parent_id=pets.id)
    save(api_a, world, {"row": row.id, "category": toys.id})
    assert shown(api_a, world, row)["draft"]["category"] == toys.id


def test_an_archived_category_falls_back_to_the_suggestion(world, api_a):
    pets = categories.create_category(world.home.id, "Pets")
    toys = categories.create_category(world.home.id, "Toys", parent_id=pets.id)
    row = bank_row(world)
    save(api_a, world, {"row": row.id, "category": toys.id, "description": "Ball"})
    categories.update_category(world.home.id, toys, {"archived": True})
    draft = shown(api_a, world, row)["draft"]
    assert (draft["category"], draft["description"]) == (None, "Ball")


def test_merging_a_category_moves_drafts(world, api_a):
    row = bank_row(world)
    save(api_a, world, {"row": row.id, "category": world.groceries.id})
    count = categories.merge_preview(world.home.id, world.groceries, dining())["expenses"]
    categories.merge(world.home.id, world.groceries, dining(), count)
    assert shown(api_a, world, row)["draft"]["category"] == dining().id


def test_money_in_takes_only_skip(world, api_a):
    row = bank_row(world)
    type(row).objects.filter(pk=row.pk).update(direction="in")
    body = save(api_a, world, {"row": row.id, "decision": "shared"})
    assert [r["code"] for r in body["refused"]] == ["money_in_row"]
    assert save(api_a, world, {"row": row.id, "decision": "skip"})["saved"] == [row.id]


def test_a_row_named_twice_is_refused(world, api_a):
    row = bank_row(world)
    items = [{"row": row.id, "include": True}] * 2
    assert api_a.post(base(world) + "drafts", {"items": items}, format="json").status_code == 400


def test_drafts_cost_no_query_per_row(world, api_a, django_assert_max_num_queries):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    counts = []
    for _ in range(2):
        rows = [bank_row(world) for _ in range(5)]
        save(api_a, world, *({"row": r.id, "description": "x"} for r in rows))
        with CaptureQueriesContext(
            connection,
        ) as seen:
            api_a.get(base(world))
        counts.append(len(seen))
    assert counts[0] == counts[1]
