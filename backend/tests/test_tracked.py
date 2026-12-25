"""Ticket 066: suggestions, the three answers, the yearly total and the API around them.

World: Ann and Bea share Home (EUR, both profiles); Rome has the guest Gus. Today is 28 November
2026. Amounts are cents.
"""

import datetime
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext

from importers.models import PendingBankRow
from ledger.api import views
from ledger.models import (
    ExchangeRate,
    Expense,
    MerchantMemory,
    RecurringRule,
    SubscriptionAnswer,
)
from ledger.services import merchants, recurring, subscriptions
from ledger.services import recurring_finder as finder
from ledger.services.expenses import create_expense, create_expense_from_preset, delete_expense
from ledger.services.groups import create_group, join_group_by_token
from ledger.services.insights import Scope
from tests.bank_formats_kit import make_format

pytestmark = pytest.mark.django_db

D = datetime.date
TODAY = D(2026, 11, 28)
NOV_5 = D(2026, 11, 5)


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(views, "today", lambda: TODAY)


def spend(world, group, description, cents, day, *, preset="equal", params=None, **extra):
    payer = extra.pop("payer", None) or world.member(world.a, group)
    amount = {} if "original_amount_cents" in extra else {"amount_cents": cents}
    if "rate_used" in extra:
        extra["rate_used"] = Decimal(extra["rate_used"])
    return create_expense_from_preset(
        group,
        preset=preset,
        params=params,
        payer_id=payer.id,
        description=description,
        currency=group.currency,
        date=day,
        category=world.groceries,
        **amount,
        **extra,
    )


def monthly(world, group, description, amounts, last=NOV_5, **extra):
    """One expense a month for each amount, the newest on `last`."""
    n = len(amounts)
    return [
        spend(world, group, description, c, finder.step(last, "monthly", i - n + 1), **extra)
        for i, c in enumerate(amounts)
    ]


def base(group) -> str:
    return f"/api/groups/{group.id}/subscriptions/"


def report(client, group) -> dict:
    res = client.get(base(group))
    assert res.status_code == 200, res.content
    return res.json()


def names(rows) -> list[str]:
    return [r["label"] for r in rows]


def answer(client, group, action, label=None) -> int:
    rows = report(client, group)["suggestions"]
    row = next(r for r in rows if label in (None, r["label"]))
    res = client.post(base(group), {"expense": row["expense"], "action": action}, format="json")
    assert res.status_code == 201, res.content
    return res.json()["id"]


def make_rule(client, group, draft, **over):
    return client.post(f"/api/groups/{group.id}/recurring/", {**draft, **over}, format="json")


def total(client, group) -> int:
    url = f"/api/groups/{group.id}/analytics/"
    return client.get(url, {"by": "subscriptions"}).json()["total_cents"]


def state() -> tuple:
    """Everything a refusal must leave alone."""
    return (
        list(RecurringRule.all_objects.order_by("id").values()),
        list(SubscriptionAnswer.all_objects.order_by("id").values()),
        list(Expense.all_objects.order_by("id").values()),
    )


# ---- found ----


def test_only_regular_payments_are_suggested(world, api_a):
    """KEY: monthly, yearly and weekly payments among irregular, quarterly and one-off ones."""
    home = world.home
    monthly(world, home, "Netflix", [1199] * 6, last=D(2026, 11, 1))
    # Weekends move this one: due on the 1st, paid on the 3rd and the 2nd.
    for day in (D(2026, 8, 3), D(2026, 9, 1), D(2026, 10, 1), D(2026, 11, 2)):
        spend(world, home, "Gym", 4000, day)
    for day in (D(2025, 3, 10), D(2026, 3, 9)):
        spend(world, home, "Insurance", 24000, day)
    for n in range(5):
        spend(world, home, "Cleaner", 2500, D(2026, 11, 26) - datetime.timedelta(days=7 * n))
    for day in (D(2026, 7, 2), D(2026, 7, 29), D(2026, 9, 18), D(2026, 10, 3), D(2026, 11, 20)):
        spend(world, home, "Taxi", 1500, day)
    # Nearly monthly: 6 days off each time, where 4 are allowed. The case that needs the check.
    for day in (D(2026, 9, 1), D(2026, 10, 7), D(2026, 11, 1)):
        spend(world, home, "Haircut", 1800, day)
    monthly(world, home, "Electricity", [5000, 7100, 4400, 6300, 5800])
    for day in (D(2025, 11, 15), D(2026, 2, 15), D(2026, 5, 15), D(2026, 8, 15), D(2026, 11, 15)):
        spend(world, home, "Water", 3000, day)
    spend(world, home, "Sofa", 49900, D(2026, 11, 3))

    seen = [
        (
            r["label"],
            r["amount_cents"],
            r["frequency"],
            r["last_date"],
            r["next_date"],
            r["per_year_cents"],
        )
        for r in report(api_a, home)["suggestions"]
    ]
    assert seen == [
        ("Cleaner", 2500, "weekly", "2026-11-26", "2026-12-03", 130000),
        ("Gym", 4000, "monthly", "2026-11-02", "2026-12-01", 48000),
        ("Insurance", 24000, "yearly", "2026-03-09", "2027-03-09", 24000),
        ("Netflix", 1199, "monthly", "2026-11-01", "2026-12-01", 14388),
    ]


def test_rule_created_and_deleted_expenses_are_not_payments(world, api_a):
    home = world.home
    rule = recurring.create_rule(
        home,
        description="Rent",
        amount_cents=95000,
        payer=world.member(world.a, home),
        split_type="equal",
        split_params={},
        category=world.groceries,
        frequency="monthly",
        day_of_month=1,
        start_date=D(2026, 6, 1),
    )
    recurring.generate_due(TODAY)
    recurring.pause_rule(rule)  # a paused rule covers nothing, so only the source hides them
    assert Expense.objects.filter(recurring_rule=rule).count() == 6
    for e in monthly(world, home, "Netflix", [1199] * 3)[:1]:
        delete_expense(e)
    assert report(api_a, home)["suggestions"] == []


def test_a_shop_is_matched_by_its_key_and_currency(world, api_a):
    ExchangeRate.objects.create(date=D(2026, 9, 4), currency="USD", rate_to_eur="1.1")
    home = world.home
    spend(world, home, "NETFLIX.COM 4417", 1199, D(2026, 9, 5))
    spend(world, home, "Netflix.com 0921", 1199, D(2026, 10, 5))
    third = spend(world, home, "netflix.com", 1199, D(2026, 11, 5))
    assert names(report(api_a, home)["suggestions"]) == ["netflix.com"]
    delete_expense(third)
    extra = {"original_amount_cents": 1199, "original_currency": "USD", "rate_used": "1"}
    spend(world, home, "netflix.com", 1199, D(2026, 11, 5), **extra)
    assert report(api_a, home)["suggestions"] == []


# ---- Not recurring ----


def test_not_recurring_stays_away_after_new_expenses(world, api_a, api_b):
    monthly(world, world.home, "Netflix", [1199] * 3)
    answer(api_a, world.home, "dismiss")
    for day in (D(2026, 11, 20), D(2026, 11, 27)):
        spend(world, world.home, "Netflix", 1199, day)
    monthly(world, world.home, "Netflix", [1199] * 6, last=D(2026, 11, 25))
    got = report(api_b, world.home)  # an answer is the group's, not one person's
    assert got["suggestions"] == [] and names(got["dismissed"]) == ["Netflix"]


def test_not_recurring_stays_away_after_a_price_rise(world, api_a, monkeypatch):
    monthly(world, world.home, "Netflix", [1199] * 6)
    answer(api_a, world.home, "dismiss")
    monthly(world, world.home, "Netflix", [1399] * 6, last=D(2027, 5, 5))
    monkeypatch.setattr(views, "today", lambda: D(2027, 5, 20))
    assert report(api_a, world.home)["suggestions"] == []


def test_suggest_again_brings_it_back(world, api_a):
    monthly(world, world.home, "Netflix", [1199] * 3)
    pk = answer(api_a, world.home, "dismiss")
    assert api_a.delete(f"{base(world.home)}{pk}/").status_code == 204
    got = report(api_a, world.home)
    assert names(got["suggestions"]) == ["Netflix"] and got["dismissed"] == []


def test_only_a_dismissed_payment_can_be_suggested_again(world, api_a):
    monthly(world, world.home, "Netflix", [1199] * 3)
    pk = answer(api_a, world.home, "track")
    before = state()
    res = api_a.delete(f"{base(world.home)}{pk}/")
    assert (res.status_code, res.json()["code"]) == (409, "not_dismissed")
    assert state() == before


def test_not_recurring_is_for_the_whole_shop_but_leaves_a_tracked_one(world, api_a):
    home = world.home
    monthly(world, home, "Apple", [299] * 4)
    monthly(world, home, "Apple", [1099] * 4, last=D(2026, 11, 20))
    rows = report(api_a, home)["suggestions"]
    assert [r["amount_cents"] for r in rows] == [1099, 299]
    api_a.post(base(home), {"expense": rows[0]["expense"], "action": "track"}, format="json")
    answer(api_a, home, "dismiss")
    got = report(api_a, home)
    assert got["suggestions"] == []
    assert [r["amount_cents"] for r in got["tracked"]] == [1099]


def test_stop_tracking_is_not_recurring(world, api_a):
    monthly(world, world.home, "Netflix", [1199] * 3)
    pk = answer(api_a, world.home, "track")
    assert total(api_a, world.home) == 14388
    assert api_a.post(f"{base(world.home)}{pk}/dismiss").status_code == 200
    got = report(api_a, world.home)
    assert (got["suggestions"], got["tracked"]) == ([], [])
    assert names(got["dismissed"]) == ["Netflix"]
    assert total(api_a, world.home) == 0
    assert api_a.post(f"{base(world.home)}{pk}/dismiss").status_code == 404


def test_stopping_the_second_of_a_dismissed_shop_keeps_one_entry(world, api_a):
    home = world.home
    monthly(world, home, "Apple", [299] * 4)
    monthly(world, home, "Apple", [1099] * 4, last=D(2026, 11, 20))
    first, second = (answer(api_a, home, "track") for _ in range(2))
    for pk in (first, second):
        assert api_a.post(f"{base(home)}{pk}/dismiss").status_code == 200
    assert names(report(api_a, home)["dismissed"]) == ["Apple"]


def test_the_database_refuses_an_answer_without_its_anchor(world):
    for bad in (
        {"status": "tracked"},
        {"status": "rule", "currency": "EUR", "frequency": "monthly", "first_date": TODAY},
        {"status": "dismissed", "currency": "EUR"},
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            SubscriptionAnswer.objects.create(group=world.home, merchant_key="x", label="X", **bad)


# ---- Only track ----


def test_tracking_creates_no_expense_and_does_not_change_the_numbers(world, api_a):
    monthly(world, world.home, "Netflix", [1199] * 5 + [1399])
    before = Expense.all_objects.count()
    row = report(api_a, world.home)["suggestions"][0]
    answer(api_a, world.home, "track")
    got = report(api_a, world.home)
    assert got["suggestions"] == []
    tracked = got["tracked"][0]
    shared = set(row) - {"expense", "default_action", "reason"}
    assert {k: tracked[k] for k in shared} == {k: row[k] for k in shared}
    call_command("run_daily", "--today", "2027-01-31")
    assert Expense.all_objects.count() == before
    assert not RecurringRule.all_objects.exists()


def revolut(day: datetime.date, text: str, amount: str) -> bytes:
    return (
        "Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance\n"
        f"CARD_PAYMENT,Current,{day} 08:10:00,{day} 08:12:31,{text},-{amount},0.00,EUR,"
        "COMPLETED,976.60\n"
    ).encode()


def import_payment(world, client, fmt, day, text, amount):
    """Upload a bank file with one payment and add it, as the import page does."""
    home = world.home
    file = SimpleUploadedFile("november.csv", revolut(day, text, amount))
    res = client.post(f"/api/groups/{home.id}/bank-imports/", {"file": file, "format": fmt.id})
    assert res.status_code == 201, res.content
    row = PendingBankRow.objects.get(group=home, status="pending")
    res = client.post(
        f"/api/groups/{home.id}/bank-rows/{row.id}/resolve", {"decision": "shared"}, format="json"
    )
    assert res.status_code == 200, res.content


def test_tracked_payment_that_arrives_by_bank_is_one_expense(world, api_a, monkeypatch):
    """KEY: the due date passes, the daily job runs, the bank file arrives: one expense. With a
    rule instead of tracking the same steps give two, so this set-up really can double."""
    home, fmt = world.home, make_format(world.a, "revolut")
    monthly(world, home, "Netflix", [1199] * 4)
    monthly(world, home, "Spotify", [1099] * 4)
    pk = answer(api_a, home, "track", "Netflix")
    draft = report(api_a, home)["suggestions"][0]
    assert draft["label"] == "Spotify"
    res = make_rule(api_a, home, draft["rule_draft"], from_suggestion=draft["expense"])
    assert res.status_code == 201, res.content
    before = total(api_a, home)

    call_command("run_daily", "--today", "2026-12-08")
    monkeypatch.setattr(views, "today", lambda: D(2026, 12, 8))
    import_payment(world, api_a, fmt, D(2026, 12, 5), "Netflix", "11.99")
    import_payment(world, api_a, fmt, D(2026, 12, 5), "Spotify", "10.99")

    def december(name):
        return Expense.objects.filter(group=home, description=name, date=D(2026, 12, 5)).count()

    assert december("Netflix") == 1
    assert december("Spotify") == 2  # the control: a rule and a bank file record it twice
    row = next(t for t in report(api_a, home)["tracked"] if t["id"] == pk)
    assert (row["last_date"], row["count"], row["by_bank"]) == ("2026-12-05", 5, True)
    assert total(api_a, home) == before == 14388 + 13188


# ---- a rule from a payment ----


def test_the_draft_saved_as_it_is_gives_the_newest_payments_shares(world, api_a):
    home = world.home
    ann, bea = world.member(world.a, home), world.member(world.b, home)
    split = {
        "Equal": ("equal", None),
        "Mine": ("personal", None),
        "Hers": ("full_for_other", None),
        "Sixty": ("percentage", {"basis_points": {str(ann.id): 6000, str(bea.id): 4000}}),
        "Third": ("percentage", {"basis_points": {str(ann.id): 3333, str(bea.id): 6667}}),
        "Cents": ("exact", {"cents": {str(ann.id): 101, str(bea.id): 898}}),
    }
    for name, (preset, params) in split.items():
        monthly(world, home, name, [999] * 3, preset=preset, params=params, last=D(2026, 11, 1))
    kinds = {}
    for row in report(api_a, home)["suggestions"]:
        newest = Expense.objects.get(pk=row["expense"])
        kinds[row["label"]] = row["rule_draft"]["split_type"]
        res = make_rule(api_a, home, row["rule_draft"], from_suggestion=row["expense"])
        assert res.status_code == 201, res.content
        recurring.generate_due(D(2026, 12, 1))
        made = Expense.objects.get(recurring_rule=res.json()["id"])

        def rows(e, found):
            return {x.member_id: getattr(x, found[1]) for x in getattr(e, found[0]).all()}

        for found in (("payers", "paid_cents"), ("splits", "owed_cents")):
            assert {m: c for m, c in rows(made, found).items() if c} == {
                m: c for m, c in rows(newest, found).items() if c
            }, row["label"]
        assert (made.amount_cents, made.category_id) == (999, world.groceries.id)
    assert kinds == {
        "Equal": "equal",
        "Mine": "personal",
        "Hers": "full_for_other",
        "Sixty": "percentage",
        "Third": "exact",
        "Cents": "exact",
    }
    got = report(api_a, home)
    assert (got["suggestions"], got["tracked"]) == ([], [])


def test_a_remembered_split_is_the_drafts_split(world, api_a):
    home = world.home
    ann, bea = world.member(world.a, home), world.member(world.b, home)
    params = {"basis_points": {str(ann.id): 3333, str(bea.id): 6667}}
    monthly(world, home, "Netflix", [1199] * 3, preset="percentage", params=params)
    merchants.learn(
        home,
        text="Netflix",
        description="Netflix",
        category=world.groceries,
        preset="percentage",
        params=params,
    )
    assert MerchantMemory.objects.count() == 1
    draft = report(api_a, home)["suggestions"][0]["rule_draft"]
    assert (draft["split_type"], draft["split_params"]) == ("percentage", params)


@pytest.mark.parametrize(
    ("last", "start"),
    [
        (D(2026, 11, 5), "2026-12-05"),
        (D(2026, 10, 30), "2026-11-30"),  # due in two days
        (D(2026, 11, 28), "2026-12-28"),  # paid today
    ],
)
def test_a_rule_starts_after_today_and_after_a_paid_interval(world, api_a, last, start):
    monthly(world, world.home, "Netflix", [1199] * 4, last=last)
    draft = report(api_a, world.home)["suggestions"][0]["rule_draft"]
    assert draft["start_date"] == start


def test_a_payment_a_few_days_early_is_not_recorded_again(world, api_a):
    home = world.home
    monthly(world, home, "Netflix", [1199] * 4, last=D(2026, 11, 1))
    spend(world, home, "Netflix", 1199, D(2026, 11, 28))  # December's, paid early
    row = report(api_a, home)["suggestions"][0]
    assert (row["last_date"], row["rule_draft"]["day_of_month"]) == ("2026-11-28", 1)
    assert row["rule_draft"]["start_date"] == "2027-01-01"


def test_a_rule_from_a_tracked_payment_takes_its_place(world, api_a):
    home = world.home
    monthly(world, home, "Netflix", [1199] * 3)
    pk = answer(api_a, home, "track")
    draft = report(api_a, home)["tracked"][0]["rule_draft"]
    assert make_rule(api_a, home, draft, from_tracked=pk).status_code == 201
    got = report(api_a, home)
    assert (got["suggestions"], got["tracked"]) == ([], [])
    assert total(api_a, home) == 14388


def test_a_deleted_rules_payments_are_suggested_and_answered_again(world, api_a):
    home = world.home
    monthly(world, home, "Netflix", [1199] * 3)
    row = report(api_a, home)["suggestions"][0]
    made = make_rule(api_a, home, row["rule_draft"], from_suggestion=row["expense"]).json()
    rule = RecurringRule.objects.get(pk=made["id"])
    recurring.pause_rule(rule)
    assert report(api_a, home)["suggestions"] == []  # paused is still the person's answer
    recurring.delete_rule(rule)
    assert names(report(api_a, home)["suggestions"]) == ["Netflix"]
    first = SubscriptionAnswer.objects.get()
    second = answer(api_a, home, "track")
    assert second != first.id
    draft = report(api_a, home)["tracked"][0]["rule_draft"]
    assert make_rule(api_a, home, draft, from_tracked=second).status_code == 201
    assert total(api_a, home) == 14388


def test_the_default_answer_and_its_reason(world, api_a):
    ExchangeRate.objects.create(date=D(2026, 9, 1), currency="USD", rate_to_eur="1.25")
    home = world.home
    monthly(world, home, "Plain", [1000] * 3)
    rows = monthly(world, home, "Bank", [2000] * 4)
    Expense.objects.filter(pk=rows[-1].pk).update(source="bank", external_id="bk:1:x")
    old = monthly(world, home, "Was bank", [3000] * 4)
    Expense.objects.filter(pk=old[0].pk).update(source="bank", external_id="bk:1:y")
    for n in range(3):
        spend(world, home, "Weekly", 500, D(2026, 11, 26) - datetime.timedelta(days=7 * n))
    monthly(
        world,
        home,
        "Dollars",
        [0] * 3,
        original_amount_cents=1000,
        original_currency="USD",
        rate_used="0.8",
    )
    got = {
        r["label"]: (r["default_action"], r["reason"], r["rule_draft"] is None)
        for r in report(api_a, home)["suggestions"]
    }
    assert got == {
        "Plain": ("rule", "", False),
        "Bank": ("track", "bank", False),
        "Was bank": ("rule", "", False),  # none of the last three
        "Weekly": ("track", "weekly", True),
        "Dollars": ("track", "foreign", False),
    }


def test_a_hand_typed_payment_linked_to_a_bank_row_arrives_by_bank(world, api_a):
    home, fmt = world.home, make_format(world.a, "revolut")
    newest = monthly(world, home, "Netflix", [1199] * 3)[-1]
    file = SimpleUploadedFile("n.csv", revolut(D(2026, 11, 5), "Netflix", "11.99"))
    api_a.post(f"/api/groups/{home.id}/bank-imports/", {"file": file, "format": fmt.id})
    row = PendingBankRow.objects.get()
    assert report(api_a, home)["suggestions"][0]["reason"] == ""
    res = api_a.post(
        f"/api/groups/{home.id}/bank-rows/{row.id}/link", {"expense": newest.id}, format="json"
    )
    assert res.status_code == 200, res.content
    assert report(api_a, home)["suggestions"][0]["reason"] == "bank"


# ---- refusals ----


def refused(client, group, draft, **source):
    before = state()
    res = make_rule(client, group, draft, **source)
    assert state() == before
    return res.status_code, res.json()["code"]


def test_both_sources_are_refused_and_each_alone_works(world, api_a):
    home = world.home
    monthly(world, home, "Netflix", [1199] * 3)
    monthly(world, home, "Spotify", [1099] * 3)
    pk = answer(api_a, home, "track", "Netflix")
    got = report(api_a, home)
    draft, expense = got["suggestions"][0]["rule_draft"], got["suggestions"][0]["expense"]
    code = refused(api_a, home, draft, from_suggestion=expense, from_tracked=pk)
    assert code == (400, "invalid_request")
    assert make_rule(api_a, home, draft, from_suggestion=expense).status_code == 201
    tracked = got["tracked"][0]["rule_draft"]
    assert make_rule(api_a, home, tracked, from_tracked=pk).status_code == 201


def test_a_weekly_payment_cannot_become_a_rule_and_a_monthly_one_can(world, api_a):
    home = world.home
    for n in range(3):
        day = D(2026, 11, 26) - datetime.timedelta(days=7 * n)
        spend(world, home, "Cleaner", 2500, day)
    monthly(world, home, "Netflix", [1199] * 3)
    rows = {r["label"]: r for r in report(api_a, home)["suggestions"]}
    draft = rows["Netflix"]["rule_draft"]  # a monthly body for the weekly payment
    weekly = rows["Cleaner"]["expense"]
    unsupported = (400, "weekly_rule_not_supported")
    assert refused(api_a, home, draft, from_suggestion=weekly) == unsupported
    pk = answer(api_a, home, "track", "Cleaner")
    assert refused(api_a, home, draft, from_tracked=pk) == unsupported
    assert (
        make_rule(api_a, home, draft, from_suggestion=rows["Netflix"]["expense"]).status_code == 201
    )


def test_only_the_newest_payment_of_a_current_suggestion_names_it(world, api_a):
    home, rome = world.home, world.rome
    mine = monthly(world, home, "Netflix", [1199] * 4)
    theirs = monthly(world, rome, "Netflix", [1199] * 4)
    gone = spend(world, home, "Taxi", 900, D(2026, 11, 5))
    delete_expense(gone)
    draft = report(api_a, home)["suggestions"][0]["rule_draft"]
    for expense in (theirs[-1].id, gone.id, mine[0].id, 2_000_000):
        assert refused(api_a, home, draft, from_suggestion=expense) == (409, "suggestion_gone")
        body = {"expense": expense, "action": "track"}
        before = state()
        res = api_a.post(base(home), body, format="json")
        assert (res.status_code, res.json()["code"]) == (409, "suggestion_gone")
        assert state() == before
    assert make_rule(api_a, home, draft, from_suggestion=mine[-1].id).status_code == 201


def test_a_tracked_payment_of_another_group_or_a_dismissed_one_is_not_found(world, api_a):
    home, rome = world.home, world.rome
    monthly(world, home, "Netflix", [1199] * 3)
    monthly(world, home, "Gym", [4000] * 3)
    monthly(world, rome, "Hosting", [900] * 3)
    other = answer(api_a, rome, "track")
    dismissed = answer(api_a, home, "dismiss", "Gym")
    pk = answer(api_a, home, "track", "Netflix")
    draft = report(api_a, home)["tracked"][0]["rule_draft"]
    for wrong in (other, dismissed, 2_000_000):
        assert refused(api_a, home, draft, from_tracked=wrong) == (404, "not_found")
    for path in (f"{base(home)}{other}/dismiss", f"{base(home)}{other}/"):
        call = api_a.post if path.endswith("dismiss") else api_a.delete
        assert call(path).status_code == 404
    assert make_rule(api_a, home, draft, from_tracked=pk).status_code == 201


def test_a_payment_that_is_a_rule_already_is_refused_also_when_the_rule_is_gone(world, api_a):
    home = world.home
    monthly(world, home, "Netflix", [1199] * 3)
    pk = answer(api_a, home, "track")
    draft = report(api_a, home)["tracked"][0]["rule_draft"]
    made = make_rule(api_a, home, draft, from_tracked=pk).json()
    assert refused(api_a, home, draft, from_tracked=pk) == (409, "already_a_rule")
    recurring.delete_rule(RecurringRule.objects.get(pk=made["id"]))
    assert refused(api_a, home, draft, from_tracked=pk) == (409, "already_a_rule")


def test_a_rule_refused_for_its_own_fields_leaves_the_payment_tracked(world, api_a):
    home = world.home
    monthly(world, home, "Netflix", [1199] * 3)
    pk = answer(api_a, home, "track")
    draft = report(api_a, home)["tracked"][0]["rule_draft"]
    bad = {**draft, "day_of_month": 32}
    assert refused(api_a, home, bad, from_tracked=pk) == (400, "invalid_day")
    assert names(report(api_a, home)["tracked"]) == ["Netflix"]
    assert make_rule(api_a, home, draft, from_tracked=pk).status_code == 201


def test_a_refused_rule_leaves_the_suggestion(world, api_a):
    home = world.home
    monthly(world, home, "Netflix", [1199] * 3)
    row = report(api_a, home)["suggestions"][0]
    bad = {**row["rule_draft"], "day_of_month": 32}
    assert refused(api_a, home, bad, from_suggestion=row["expense"]) == (400, "invalid_day")
    assert names(report(api_a, home)["suggestions"]) == ["Netflix"]


def test_a_second_answer_is_refused(world, api_a, api_b):
    monthly(world, world.home, "Netflix", [1199] * 3)
    row = report(api_a, world.home)["suggestions"][0]
    answer(api_a, world.home, "track")
    body = {"expense": row["expense"], "action": "dismiss"}
    res = api_b.post(base(world.home), body, format="json")
    assert (res.status_code, res.json()["code"]) == (409, "suggestion_gone")


# ---- price, in the original currency ----


def dollars(world, amounts, rates):
    """USD payments converted at a moving rate; returns the EUR amounts."""
    out = []
    n = len(amounts)
    for i, (cents, rate) in enumerate(zip(amounts, rates, strict=True)):
        e = spend(
            world,
            world.home,
            "Hosting",
            0,
            finder.step(D(2026, 11, 5), "monthly", i - n + 1),
            original_amount_cents=cents,
            original_currency="USD",
            rate_used=rate,
        )
        out.append(e.amount_cents)
    return out


MOVING = ["0.80", "0.90", "0.85", "0.95", "0.82", "0.92"]


def test_same_usd_price_with_a_moving_rate_is_no_price_change(world, api_a):
    euros = dollars(world, [2000] * 6, MOVING)
    assert all(100 * max(a, b) > 103 * min(a, b) for a, b in zip(euros, euros[1:], strict=False))
    answer(api_a, world.home, "track")
    row = report(api_a, world.home)["tracked"][0]
    assert row["price_change"] is None
    assert (row["amount_cents"], row["currency"]) == (2000, "USD")
    # The yearly cost is in the group currency, from the newest payment.
    assert (row["group_amount_cents"], row["per_year_cents"]) == (1840, 22080)


def test_a_real_usd_price_change_is_reported_in_usd(world, api_a):
    dollars(world, [2000] * 4 + [2500] * 2, MOVING)
    answer(api_a, world.home, "track")
    assert report(api_a, world.home)["tracked"][0]["price_change"] == {
        "old_cents": 2000,
        "new_cents": 2500,
        "since": "2026-10-05",
        "per_year_cents": 6000,
    }


# ---- stopped, and no payment left ----


def test_a_stopped_payment_leaves_the_total_and_comes_back(world, api_a, monkeypatch):
    home = world.home
    monthly(world, home, "Netflix", [1199] * 4)
    answer(api_a, home, "track")

    def at(day):
        monkeypatch.setattr(views, "today", lambda: day)
        row = report(api_a, home)["tracked"][0]
        lines = subscriptions.subscriptions(Scope(home, home=False), day)
        return row["stopped"], sum(x.cents for x in lines)

    assert at(D(2026, 12, 20)) == (False, 14388)
    assert at(D(2026, 12, 21)) == (True, 0)
    spend(world, home, "Netflix", 1199, D(2027, 2, 5))
    assert at(D(2027, 2, 10)) == (False, 14388)


def test_a_tracked_payment_whose_expenses_are_all_deleted_keeps_its_name(world, api_a):
    rows = monthly(world, world.home, "Netflix", [1199] * 3)
    answer(api_a, world.home, "track")
    for e in rows:
        delete_expense(e)
    row = report(api_a, world.home)["tracked"][0]
    assert (row["label"], row["stopped"], row["last_date"]) == ("Netflix", True, None)
    assert total(api_a, world.home) == 0


# ---- one total ----


def typed_rule(world, group, description, cents, day=5, **over):
    fields = {
        "description": description,
        "amount_cents": cents,
        "payer": world.member(world.a, group),
        "split_type": "equal",
        "split_params": {},
        "category": world.groceries,
        "frequency": "monthly",
        "day_of_month": day,
        "start_date": D(2026, 12, 1),
        **over,
    }
    return recurring.create_rule(group, **fields)


def test_rules_and_tracked_items_count_once_each(world, api_a):
    home = world.home
    typed_rule(world, home, "Rent", 95000)
    monthly(world, home, "Netflix", [1199] * 3)
    monthly(world, home, "Spotify", [1099] * 3)
    answer(api_a, home, "track", "Netflix")
    pk = answer(api_a, home, "track", "Spotify")
    rent, netflix, spotify = 12 * 95000, 12 * 1199, 12 * 1099
    assert total(api_a, home) == rent + netflix + spotify

    rows = {t["id"]: t for t in report(api_a, home)["tracked"]}
    assert make_rule(api_a, home, rows[pk]["rule_draft"], from_tracked=pk).status_code == 201
    assert total(api_a, home) == rent + netflix + spotify  # turned into a rule

    typed = typed_rule(world, home, "Netflix", 1199)
    assert total(api_a, home) == rent + netflix + spotify  # typed by hand for a tracked one
    row = report(api_a, home)["tracked"][0]
    assert row["counted_by_rule"] == {
        "id": typed.id,
        "description": "Netflix",
        "amount_cents": 1199,
    }
    recurring.pause_rule(typed)  # a paused rule is not in the total, so it covers nothing
    assert total(api_a, home) == rent + netflix + spotify
    assert report(api_a, home)["tracked"][0]["counted_by_rule"] is None


def test_a_rule_at_the_old_price_on_the_same_day_covers_the_item(world, api_a):
    home = world.home
    monthly(world, home, "Netflix", [1199] * 5 + [1399])
    answer(api_a, home, "track")
    typed_rule(world, home, "Netflix", 1199, day=7)
    assert report(api_a, home)["tracked"][0]["counted_by_rule"] is not None
    assert total(api_a, home) == 12 * 1199


def test_a_second_subscription_in_the_shop_is_not_covered(world, api_a):
    home = world.home
    typed_rule(world, home, "Apple", 299, day=5)
    monthly(world, home, "Apple", [449] * 4, last=D(2026, 11, 20))
    assert names(report(api_a, home)["suggestions"]) == ["Apple"]
    answer(api_a, home, "track")
    assert report(api_a, home)["tracked"][0]["counted_by_rule"] is None
    assert total(api_a, home) == 12 * (299 + 449)


def test_one_rule_covers_only_the_closest_of_two(world, api_a):
    home = world.home
    monthly(world, home, "Apple", [449] * 4)
    monthly(world, home, "Apple", [310] * 4, last=D(2026, 11, 7))
    answer(api_a, home, "track")
    answer(api_a, home, "track")
    typed_rule(world, home, "Apple", 299, day=5)
    covered = {r["amount_cents"]: r["counted_by_rule"] for r in report(api_a, home)["tracked"]}
    assert covered[449] is None and covered[310] is not None
    assert total(api_a, home) == 12 * (299 + 449)


def test_a_suggestion_a_typed_rule_stands_for_is_not_shown(world, api_a):
    home = world.home
    monthly(world, home, "Netflix", [1199] * 4)
    typed_rule(world, home, "Netflix", 1199)
    assert report(api_a, home)["suggestions"] == []


def test_home_leaves_out_exactly_the_guests_shares(world, api_a):
    """Rome is the group with a guest; made Ann's Home it shows less than its Recurring page."""
    rome = world.rome
    monthly(world, rome, "Hosting", [900] * 3)  # 300 each: Ann, Bea, Gus
    answer(api_a, rome, "track")
    assert total(api_a, rome) == 12 * 900
    home = api_a.get("/api/home/analytics/", {"by": "subscriptions"}).json()
    assert home["total_cents"] == 12 * 600  # linked by both partners, counted once
    assert [(r["key"], r.get("rule_id"), r["frequency"]) for r in home["rows"]] == [
        (f"tracked:{SubscriptionAnswer.objects.get().id}", None, "monthly")
    ]


def test_in_a_group_of_two_profiles_home_and_the_page_agree(world, api_a):
    monthly(world, world.home, "Netflix", [1199] * 3)
    answer(api_a, world.home, "track")
    home = api_a.get("/api/home/analytics/", {"by": "subscriptions"}).json()["total_cents"]
    assert home == total(api_a, world.home) == 14388


def test_the_year_in_review_shows_the_same_total(world, api_a):
    monthly(world, world.home, "Netflix", [1199] * 6)
    answer(api_a, world.home, "track")
    got = api_a.get(f"/api/groups/{world.home.id}/analytics/year/", {"year": 2026}).json()
    assert got["subscriptions"] == {"per_year_cents": 14388, "count": 1}


def test_a_foreign_group_is_converted_once_at_todays_rate(world, api_a):
    ExchangeRate.objects.create(date=TODAY, currency="JPY", rate_to_eur=160)
    kyoto = create_group(world.a, "Kyoto", "JPY")
    join_group_by_token(kyoto.share_token, "Bea", profile=world.b)
    monthly(world, kyoto, "Wifi", [100100] * 3)
    answer(api_a, kyoto, "track")
    home = api_a.get("/api/home/analytics/", {"by": "subscriptions"}).json()
    assert home["total_cents"] == 7508  # 12 × 100100 / 160 = 7507.5, half-even


def test_person_paid_and_kind_read_the_newest_payment(world, api_a):
    home = world.home
    ann, bea = world.member(world.a, home), world.member(world.b, home)
    monthly(world, home, "Gym", [4000] * 3, preset="personal")
    for day in (D(2026, 9, 5), D(2026, 10, 5), D(2026, 11, 5)):
        create_expense(
            home,
            description="Netflix",
            amount_cents=1200,
            currency="EUR",
            date=day,
            category=world.groceries,
            payers={ann.id: 1000, bea.id: 200},
            splits={ann.id: 300, bea.id: 900},
            split_type="exact",
        )
    answer(api_a, home, "track")
    answer(api_a, home, "track")

    def get(**p):
        params = {"by": "subscriptions", **p}
        return api_a.get(f"/api/groups/{home.id}/analytics/", params).json()["total_cents"]

    assert get() == 12 * 5200
    assert get(person=ann.id) == 12 * 4300 and get(person=bea.id) == 12 * 900
    assert get(person=ann.id, measure="paid") == 12 * 5000
    assert get(kind="personal") == 12 * 4000 and get(kind="shared") == 12 * 1200


def _queries(call) -> int:
    with CaptureQueriesContext(
        connection,
    ) as ctx:
        call()
    return len(ctx)


def test_query_counts_do_not_grow(world, api_a):
    home = world.home

    def counts():
        return (
            _queries(lambda: report(api_a, home)),
            _queries(lambda: subscriptions.subscriptions(Scope(home, home=False), TODAY)),
        )

    monthly(world, home, "Netflix", [1199] * 3)
    monthly(world, home, "Zoo", [700] * 3)
    answer(api_a, home, "track", "Netflix")
    few = counts()
    names_ = ("Spotify", "Gym", "Hosting", "Phone")
    for name in names_:
        monthly(world, home, name, [1099] * 12)
        answer(api_a, home, "track", name)
    monthly(world, home, "Paper", [800] * 9)
    assert counts() == few


def test_nothing_tracked_costs_one_query(world):
    monthly(world, world.home, "Netflix", [1199] * 3)
    scope = Scope(world.home, home=False)
    assert _queries(lambda: subscriptions.subscriptions(scope, TODAY)) == 2  # rules, answers
