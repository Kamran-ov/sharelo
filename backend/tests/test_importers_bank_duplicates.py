"""Ticket 040: "already added by hand?" flag, Link, filter chips and bulk accept on bank rows."""

import datetime
import itertools
from decimal import Decimal

import pytest

from importers.banks import review, shop_rules
from importers.models import BankRowStatus, PendingBankRow
from ledger.errors import LedgerError
from ledger.models import Category, ExchangeRate, Expense, ImportBatch, MerchantMemory
from ledger.services import merchants
from ledger.services.balances import net_balances
from ledger.services.expenses import create_expense_from_preset, delete_expense

pytestmark = pytest.mark.django_db

_ids = itertools.count(1)


def nov(day: int) -> datetime.date:
    return datetime.date(2026, 11, day)


def bank_row(world, cents, day, text="ESSELUNGA 4417", currency="EUR", profile=None):
    member = world.member(profile or world.a, world.home)
    batch = ImportBatch.objects.create(group=world.home, source="revolut")
    return PendingBankRow.objects.create(
        group=world.home,
        uploaded_by=member,
        source="revolut",
        import_batch=batch,
        date=day,
        amount_cents=cents,
        currency=currency,
        description=text,
        merchant=text,
        external_id=f"t:{next(_ids)}",
        raw={},
    )


def typed(world, cents, day, description="Esselunga", profile=None, preset="equal", **rest):
    """An expense someone typed by hand on the phone."""
    payer = world.member(profile or world.a, world.home)
    amount = {} if "original_amount_cents" in rest else {"amount_cents": cents}
    return create_expense_from_preset(
        world.home,
        preset=preset,
        payer_id=payer.id,
        description=description,
        currency="EUR",
        date=day,
        category=world.groceries,
        **amount,
        **rest,
    )


def esselunga_rule(world, category=None, preset="equal"):
    return shop_rules.save_rule(
        world.home,
        world.member(world.a, world.home),
        match_text="Esselunga",
        category=category or world.groceries,
        preset=preset,
    )


def flag_of(row):
    row.refresh_from_db()
    return review.suggest(row).possibly_recorded


def ann(world):
    return world.member(world.a, world.home)


def live_count(world):
    return Expense.objects.filter(group=world.home).count()


# ---- the flag ----


def test_manual_expense_two_days_away_flags_the_row(world):
    expense = typed(world, 4210, nov(12))
    row = bank_row(world, 4210, nov(14))
    assert flag_of(row) == expense


def test_manual_expense_three_days_away_flags(world):
    expense = typed(world, 4210, nov(12))
    assert flag_of(bank_row(world, 4210, nov(15))) == expense
    assert flag_of(bank_row(world, 4210, nov(9))) == expense


def test_manual_expense_four_days_away_does_not(world):
    typed(world, 4210, nov(12))
    assert flag_of(bank_row(world, 4210, nov(16))) is None
    assert flag_of(bank_row(world, 4210, nov(8))) is None


def test_different_amount_does_not_flag(world):
    typed(world, 4210, nov(12))
    assert flag_of(bank_row(world, 4211, nov(13))) is None
    assert flag_of(bank_row(world, 4210, nov(13))) is not None


def test_other_payer_does_not_flag(world):
    typed(world, 4210, nov(12), profile=world.b)
    assert flag_of(bank_row(world, 4210, nov(13))) is None
    # Passing companion: Bea's own upload is flagged by Bea's own expense.
    assert flag_of(bank_row(world, 4210, nov(13), profile=world.b)) is not None


def test_split_payers_do_not_flag(world):
    a, b = ann(world), world.member(world.b, world.home)
    from ledger.services.expenses import create_expense

    create_expense(
        world.home,
        description="Esselunga",
        amount_cents=4210,
        currency="EUR",
        date=nov(12),
        category=world.groceries,
        split_type="exact",
        payers={a.id: 2105, b.id: 2105},
        splits={a.id: 2105, b.id: 2105},
    )
    assert flag_of(bank_row(world, 4210, nov(13))) is None


def test_deleted_manual_expense_does_not_flag(world):
    expense = typed(world, 4210, nov(12))
    row = bank_row(world, 4210, nov(13))
    assert flag_of(row) == expense
    delete_expense(expense)
    assert flag_of(row) is None


def test_bank_created_expense_does_not_flag(world):
    first = bank_row(world, 4210, nov(12))
    review.resolve_row(first, ann(world), "shared")
    assert Expense.objects.get(external_id=first.external_id).source == "revolut"
    assert flag_of(bank_row(world, 4210, nov(13))) is None


def test_expense_already_linked_does_not_flag_another_row(world):
    expense = typed(world, 4210, nov(12))
    one, two = bank_row(world, 4210, nov(12)), bank_row(world, 4210, nov(13))
    assert flag_of(two) == expense
    review.link_row(one, ann(world), expense.id)
    assert flag_of(two) is None


def _usd(day):
    ExchangeRate.objects.create(date=day, currency="USD", rate_to_eur=Decimal("1.10"))


def test_foreign_row_flags_expense_typed_in_that_currency(world):
    _usd(nov(12))
    expense = typed(world, None, nov(12), original_amount_cents=1100, original_currency="USD")
    assert expense.amount_cents == 1000
    assert flag_of(bank_row(world, 1100, nov(12), currency="USD")) == expense


def test_foreign_row_in_group_currency_does_not(world):
    # 11.00 USD typed as its 10.00 EUR: the row's 11.00 USD and a 10.00 EUR row both miss it
    # when typed in EUR; only the amount as typed counts.
    typed(world, 1000, nov(12))
    assert flag_of(bank_row(world, 1100, nov(12), currency="USD")) is None
    assert flag_of(bank_row(world, 1000, nov(12), currency="USD")) is None
    assert flag_of(bank_row(world, 1000, nov(12))) is not None


def test_best_match_is_closest_date_then_same_merchant(world):
    far = typed(world, 4210, nov(10), description="Esselunga")
    near_other = typed(world, 4210, nov(12), description="Coop")
    near_same = typed(world, 4210, nov(14), description="Esselunga")
    row = bank_row(world, 4210, nov(13))
    candidates = review.recorded_candidates(world.home, [row])[row.id]
    # 12 and 14 are both one day away: the same shop wins; 10 Nov is three days away.
    assert candidates == [near_same, near_other, far]
    assert flag_of(row) == near_same


def test_flags_need_one_query_for_many_rows(world, django_assert_num_queries):
    typed(world, 4210, nov(12))
    rows = [bank_row(world, 4210 + i, nov(10 + i)) for i in range(5)]
    with django_assert_num_queries(1):
        found = review.recorded_candidates(world.home, rows)
    assert list(found) == [rows[0].id]


# ---- Link ----


def test_link_creates_no_expense_and_balances_are_unchanged(world):
    expense = typed(world, 4210, nov(12))
    row = bank_row(world, 4210, nov(13))
    before, count = net_balances(world.home), Expense.all_objects.count()
    done = review.link_row(row, ann(world), expense.id)
    assert done.expense == expense
    assert Expense.all_objects.count() == count
    assert net_balances(world.home) == before
    row.refresh_from_db()
    assert row.status == BankRowStatus.LINKED and row.expense_id == expense.id


def test_link_sets_status_linked_and_refreshes_a_known_shop(world):
    dining = Category.objects.get(name="Dining out")
    bp = {str(ann(world).id): 7000, str(world.member(world.b, world.home).id): 3000}
    memory = merchants.learn(
        world.home,
        text="ESSELUNGA 4417",
        description="Old name",
        category=dining,
        preset="percentage",
        params={"basis_points": bp},
    )
    expense = typed(world, 4210, nov(12), description="Esselunga spesa")
    row = bank_row(world, 4210, nov(13))
    review.link_row(row, ann(world), expense.id)
    memory.refresh_from_db()
    assert memory.description == "Esselunga spesa"
    assert memory.category_id == world.groceries.id
    assert memory.preset == "percentage"
    assert memory.params == {"basis_points": bp}
    row.refresh_from_db()
    assert row.status == "linked" and row.merchant_memory_id == memory.id
    # The next row from that shop is bulk-added with the new category and the kept split.
    nxt = bank_row(world, 999, nov(25))
    result = review.resolve_many(world.home, ann(world), [nxt.id])
    added = result.created[0].expense
    assert added.category_id == world.groceries.id
    assert added.split_type == "percentage"
    assert {s.member_id: s.owed_cents for s in added.splits.all()} == {
        ann(world).id: 700,  # 699.3 floored + the leftover cent (lowest member id)
        world.member(world.b, world.home).id: 299,
    }


def test_link_does_not_make_the_shop_bulk_eligible_with_a_guessed_split(world):
    expense = typed(world, 4210, nov(12))
    review.link_row(bank_row(world, 4210, nov(13)), ann(world), expense.id)
    assert not MerchantMemory.objects.filter(group=world.home).exists()
    hint = review.suggest(bank_row(world, 999, nov(25)))
    assert hint.basis == "none" and not hint.bulk_eligible


def test_shared_tap_makes_the_shop_bulk_eligible(world):
    review.resolve_row(bank_row(world, 4210, nov(13)), ann(world), "shared")
    hint = review.suggest(bank_row(world, 999, nov(25)))
    assert hint.basis == "history" and hint.bulk_eligible


def test_undo_link_keeps_the_manual_expense(world):
    expense = typed(world, 4210, nov(12))
    row = bank_row(world, 4210, nov(13))
    review.link_row(row, ann(world), expense.id)
    review.undo_row(row, ann(world))
    row.refresh_from_db()
    expense.refresh_from_db()
    assert expense.deleted_at is None
    assert row.status == "pending" and row.expense_id is None
    assert flag_of(row) == expense


def test_undo_of_the_last_shared_row_forgets_memory_even_with_a_link(world):
    shared = bank_row(world, 1500, nov(2))
    review.resolve_row(shared, ann(world), "shared")
    memory = MerchantMemory.objects.get(group=world.home)
    expense = typed(world, 4210, nov(12))
    review.link_row(bank_row(world, 4210, nov(13)), ann(world), expense.id)
    review.undo_row(shared, ann(world))
    assert MerchantMemory.all_objects.get(pk=memory.pk).deleted_at is not None


def test_undo_of_a_link_keeps_the_shared_split(world):
    dining = Category.objects.get(name="Dining out")
    shared = bank_row(world, 1500, nov(2))
    review.resolve_row(shared, ann(world), "shared", category=dining, description="Esselunga bar")
    expense = typed(world, 4210, nov(12), description="Esselunga spesa")
    linked = bank_row(world, 4210, nov(13))
    review.link_row(linked, ann(world), expense.id)
    review.undo_row(linked, ann(world))
    memory = MerchantMemory.objects.get(group=world.home)
    assert (memory.description, memory.category_id) == ("Esselunga bar", dining.id)
    assert (memory.preset, memory.params, memory.times_used) == ("equal", {}, 1)


def test_link_refuses_non_matching_expense(world):
    other = typed(world, 9999, nov(12))
    flagged = typed(world, 4210, nov(12))
    row = bank_row(world, 4210, nov(13))
    with pytest.raises(LedgerError) as exc:
        review.link_row(row, ann(world), other.id)
    assert exc.value.code == "link_mismatch"
    assert review.link_row(row, ann(world), flagged.id).expense == flagged


def test_link_refuses_expense_of_another_group(world):
    rome = world.member(world.a, world.rome)
    foreign = create_expense_from_preset(
        world.rome,
        preset="equal",
        payer_id=rome.id,
        description="Esselunga",
        amount_cents=4210,
        currency="EUR",
        date=nov(12),
        category=world.groceries,
    )
    with pytest.raises(LedgerError) as exc:
        review.link_row(bank_row(world, 4210, nov(13)), ann(world), foreign.id)
    assert exc.value.code == "not_found"


def test_link_refuses_an_expense_already_linked(world):
    expense = typed(world, 4210, nov(12))
    one, two = bank_row(world, 4210, nov(12)), bank_row(world, 4210, nov(13))
    review.link_row(one, ann(world), expense.id)
    with pytest.raises(LedgerError) as exc:
        review.link_row(two, ann(world), expense.id)
    assert exc.value.code == "expense_already_linked"
    review.undo_row(one, ann(world))
    assert review.link_row(two, ann(world), expense.id).expense == expense


def test_link_refuses_a_decided_row(world):
    expense = typed(world, 4210, nov(12))
    row = bank_row(world, 4210, nov(13))
    review.resolve_row(row, ann(world), "skip")
    with pytest.raises(LedgerError) as exc:
        review.link_row(row, ann(world), expense.id)
    assert exc.value.code == "row_already_resolved"


def test_add_anyway_on_flagged_row_creates_one_expense(world):
    typed(world, 4210, nov(12))
    row = bank_row(world, 4210, nov(13))
    count = live_count(world)
    assert review.resolve_row(row, ann(world), "shared").expense.source == "revolut"
    assert live_count(world) == count + 1


def test_undo_link_then_shared_revives_the_earlier_bank_expense(world):
    row = bank_row(world, 4210, nov(13))
    first = review.resolve_row(row, ann(world), "shared").expense
    review.undo_row(row, ann(world))
    expense = typed(world, 4210, nov(12))
    review.link_row(row, ann(world), expense.id)
    review.undo_row(row, ann(world))
    again = review.resolve_row(row, ann(world), "personal").expense
    assert again.pk == first.pk and again.deleted_at is None
    assert Expense.all_objects.filter(external_id=row.external_id).count() == 1


# ---- bulk ----


def test_bulk_never_adds_a_row_already_typed_by_hand(world):
    """KEY: a rule row that one of us already typed by hand is never bulk-added a second time."""
    esselunga_rule(world)
    row = bank_row(world, 4210, nov(13))
    ids = [row.id]  # collected while the row was still unflagged, as a loaded page holds them
    typed(world, 4210, nov(12))
    before, count = net_balances(world.home), live_count(world)
    result = review.resolve_many(world.home, ann(world), ids)
    assert result.created == []
    assert [(r.row_id, r.code) for r in result.refused] == [(row.id, "possibly_recorded")]
    row.refresh_from_db()
    assert row.status == "pending"
    assert live_count(world) == count
    assert net_balances(world.home) == before


def test_bulk_adds_an_unflagged_rule_row(world):
    esselunga_rule(world)
    row = bank_row(world, 4210, nov(13))
    count = live_count(world)
    result = review.resolve_many(world.home, ann(world), [row.id])
    assert [d.row.id for d in result.created] == [row.id]
    assert live_count(world) == count + 1


def test_bulk_five_qualifying_one_flagged_one_taken(world):
    esselunga_rule(world)
    good = [bank_row(world, 1000 + i, nov(1 + i)) for i in range(5)]
    typed(world, 4210, nov(20))
    flagged = bank_row(world, 4210, nov(21))
    taken = bank_row(world, 777, nov(22))
    review.resolve_row(taken, ann(world), "personal")  # "someone else's tab"
    ids = [r.id for r in good] + [flagged.id, taken.id]
    result = review.resolve_many(world.home, ann(world), ids)
    assert sorted(d.row.id for d in result.created) == sorted(r.id for r in good)
    assert {r.row_id: r.code for r in result.refused} == {
        flagged.id: "possibly_recorded",
        taken.id: "not_pending",
    }
    flagged.refresh_from_db()
    assert flagged.status == "pending" and flagged.expense_id is None
    assert sum(d.expense.amount_cents for d in result.created) == sum(range(1000, 1005))


def test_bulk_skips_rows_without_rule_or_history(world):
    row = bank_row(world, 4210, nov(13), text="UNKNOWN SHOP")
    result = review.resolve_many(world.home, ann(world), None)
    assert [(r.row_id, r.code) for r in result.refused] == [(row.id, "no_confident_suggestion")]
    row.refresh_from_db()
    assert row.status == "pending"


def test_bulk_refuses_other_members_rows(world):
    esselunga_rule(world)
    beas = bank_row(world, 4210, nov(13), profile=world.b)
    mine = bank_row(world, 4211, nov(13))
    result = review.resolve_many(world.home, ann(world), [beas.id, mine.id])
    assert [(r.row_id, r.code) for r in result.refused] == [(beas.id, "not_found")]
    assert [d.row.id for d in result.created] == [mine.id]


def test_bulk_one_failing_row_keeps_the_others(world):
    esselunga_rule(world)
    usd = bank_row(world, 1100, nov(3), currency="USD")  # no USD rate stored
    eur = bank_row(world, 4210, nov(4))
    result = review.resolve_many(world.home, ann(world), [usd.id, eur.id])
    assert [(r.row_id, r.code) for r in result.refused] == [(usd.id, "no_rate")]
    assert [d.row.id for d in result.created] == [eur.id]


def test_bulk_uses_the_suggested_split_and_category(world):
    dining = Category.objects.get(name="Dining out")
    esselunga_rule(world, category=dining, preset="full_for_other")
    row = bank_row(world, 4210, nov(13))
    expense = review.resolve_many(world.home, ann(world), None).created[0].expense
    assert expense.category_id == dining.id and expense.split_type == "full_for_other"
    assert {s.member_id: s.owed_cents for s in expense.splits.all()} == {
        world.member(world.b, world.home).id: 4210
    }
    row.refresh_from_db()
    assert row.status == "shared"


# ---- API: chips, link, bulk ----


def url(world, tail):
    return f"/api/groups/{world.home.id}/{tail}"


def test_review_counts_match_each_state_list(world, api_a):
    esselunga_rule(world)
    bank_row(world, 1000, nov(1))
    bank_row(world, 1001, nov(2), text="UNKNOWN")
    typed(world, 4210, nov(12))
    bank_row(world, 4210, nov(13))
    review.resolve_row(bank_row(world, 1002, nov(3)), ann(world), "personal")
    review.resolve_row(bank_row(world, 1003, nov(4)), ann(world), "skip")
    bank_row(world, 5000, nov(5), profile=world.b)  # not mine: in no count
    body = api_a.get(url(world, "bank-rows/")).json()
    assert body["counts"] == {
        "to_review": 3,
        "suggested": 1,
        "possibly_added": 1,
        "done": 1,
        "skipped": 1,
    }
    for state, n in body["counts"].items():
        res = api_a.get(url(world, f"bank-rows/?state={state}"))
        assert res.status_code == 200
        assert len(res.json()["rows"]) == n, state


def test_done_rows_carry_their_result_and_no_suggestion(world, api_a):
    expense = typed(world, 4210, nov(12), description="Esselunga spesa")
    linked = bank_row(world, 4210, nov(13))
    review.link_row(linked, ann(world), expense.id)
    shared = bank_row(world, 1500, nov(14), text="COOP")
    review.resolve_row(shared, ann(world), "shared")
    delete_expense(expense)
    rows = {r["id"]: r for r in api_a.get(url(world, "bank-rows/?state=done")).json()["rows"]}
    assert rows[linked.id]["suggestion"] is None
    assert rows[linked.id]["status"] == "linked"
    assert rows[linked.id]["result"] == {
        "expense": expense.id,
        "description": "Esselunga spesa",
        "category_name": "Groceries",
        "deleted": True,
    }
    assert rows[shared.id]["result"]["deleted"] is False
    pending = api_a.get(url(world, "bank-rows/")).json()["rows"]
    assert pending == [] or all(r["result"] is None for r in pending)


def test_invalid_state_is_400(world, api_a):
    bank_row(world, 1000, nov(1))
    res = api_a.get(url(world, "bank-rows/?state=all"))
    assert res.status_code == 400 and res.json()["code"] == "invalid_parameter"
    # Passing companion: no state = to_review.
    assert len(api_a.get(url(world, "bank-rows/")).json()["rows"]) == 1


def test_bulk_summary_equals_the_suggested_rows(world, api_a):
    esselunga_rule(world)
    bank_row(world, 1000, nov(1))
    bank_row(world, 2550, nov(2))
    _usd(nov(3))
    bank_row(world, 1100, nov(3), currency="USD")
    bank_row(world, 9999, nov(4), text="UNKNOWN")
    body = api_a.get(url(world, "bank-rows/")).json()
    assert body["bulk"] == {
        "count": 3,
        "totals": [{"currency": "EUR", "cents": 3550}, {"currency": "USD", "cents": 1100}],
    }
    eligible = [r for r in body["rows"] if r["bulk_eligible"]]
    assert len(eligible) == body["bulk"]["count"] == body["counts"]["suggested"]


def test_bulk_summary_never_counts_a_flagged_row(world, api_a):
    esselunga_rule(world)
    row = bank_row(world, 4210, nov(13))
    body = api_a.get(url(world, "bank-rows/")).json()
    assert body["bulk"] == {"count": 1, "totals": [{"currency": "EUR", "cents": 4210}]}
    typed(world, 4210, nov(12))
    body = api_a.get(url(world, "bank-rows/")).json()
    assert body["bulk"] == {"count": 0, "totals": []}
    assert body["counts"]["possibly_added"] == 1
    [shown] = body["rows"]
    assert shown["id"] == row.id and shown["bulk_eligible"] is False
    assert shown["possibly_recorded"]["amount_cents"] == 4210


def test_link_api_returns_the_row_and_creates_nothing(world, api_a):
    expense = typed(world, 4210, nov(12))
    row = bank_row(world, 4210, nov(13))
    count = Expense.all_objects.count()
    res = api_a.post(url(world, f"bank-rows/{row.id}/link"), {"expense": expense.id}, format="json")
    assert res.status_code == 200, res.content
    assert res.json()["row"]["status"] == "linked"
    assert res.json()["expense"] == expense.id
    assert Expense.all_objects.count() == count
    again = api_a.post(
        url(world, f"bank-rows/{row.id}/link"), {"expense": expense.id}, format="json"
    )
    assert again.status_code == 409 and again.json()["code"] == "row_already_resolved"


def test_link_api_mismatch_is_400_and_taken_expense_is_409(world, api_a):
    expense = typed(world, 4210, nov(12))
    one, two = bank_row(world, 4210, nov(12)), bank_row(world, 4210, nov(13))
    other = bank_row(world, 1234, nov(13))
    res = api_a.post(
        url(world, f"bank-rows/{other.id}/link"), {"expense": expense.id}, format="json"
    )
    assert res.status_code == 400 and res.json()["code"] == "link_mismatch"
    assert (
        api_a.post(url(world, f"bank-rows/{one.id}/link"), {"expense": expense.id}, format="json")
    ).status_code == 200
    res = api_a.post(url(world, f"bank-rows/{two.id}/link"), {"expense": expense.id}, format="json")
    assert res.status_code == 409 and res.json()["code"] == "expense_already_linked"


def test_resolve_suggested_needs_row_ids_or_all(world, api_a):
    esselunga_rule(world)
    row = bank_row(world, 4210, nov(13))
    path = url(world, "bank-rows/resolve-suggested")
    for body in ({}, {"all": False}, {"all": True, "row_ids": [row.id]}, {"row_ids": []}):
        assert api_a.post(path, body, format="json").status_code == 400, body
    too_many = {"row_ids": list(range(1, 502))}
    assert api_a.post(path, too_many, format="json").status_code == 400
    res = api_a.post(path, {"row_ids": [row.id]}, format="json")
    assert res.status_code == 200, res.content
    assert res.json() == {
        "created": [
            {"row": row.id, "expense": Expense.objects.get(external_id=row.external_id).id}
        ],
        "refused": [],
        "totals": [{"currency": "EUR", "cents": 4210}],
    }


def test_resolve_suggested_all_reports_each_refusal(world, api_a):
    row = bank_row(world, 4210, nov(13), text="UNKNOWN")
    res = api_a.post(url(world, "bank-rows/resolve-suggested"), {"all": True}, format="json")
    assert res.status_code == 200
    assert res.json()["created"] == []
    assert res.json()["refused"][0]["row"] == row.id
    assert res.json()["refused"][0]["code"] == "no_confident_suggestion"


def test_status_constraint_accepts_linked(world):
    from django.db import IntegrityError, transaction

    row = bank_row(world, 4210, nov(13))
    PendingBankRow.objects.filter(pk=row.pk).update(status="linked")
    with pytest.raises(IntegrityError), transaction.atomic():
        PendingBankRow.objects.filter(pk=row.pk).update(status="merged")
