"""067: no measured page asks the database more often when there are more rows."""

import datetime
import uuid

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from importers.models import PendingBankRow, ShopRule
from ledger.api import views
from ledger.models import (
    Expense,
    ExpensePayer,
    ExpenseSplit,
    ImportBatch,
    Receipt,
    SubscriptionAnswer,
)
from ledger.services import budgets, groups, merchants, recurring, trips

pytestmark = pytest.mark.django_db

DAY = datetime.date(2026, 3, 1)
PEOPLE = "from=2026-01-01&to=2026-12-31"


def add_expenses(world, group, count: int, start: int) -> None:
    """Rows as the services write them, in bulk: other shops, days and amounts each time."""
    payer = world.member(world.a, group)
    members = list(group.members.order_by("id"))
    made = Expense.objects.bulk_create(
        [
            Expense(
                group=group,
                description=f"Shop {chr(65 + i % 26)}{chr(65 + i // 26)}",
                merchant_key=f"shop {chr(97 + i % 26)}{chr(97 + i // 26)}",
                amount_cents=(1000 + i) * len(members),
                currency=group.currency,
                original_amount_cents=(1000 + i) * len(members),
                original_currency=group.currency,
                rate_used=1,
                date=DAY + datetime.timedelta(days=i),
                category=world.groceries,
                split_type="equal",
                source="manual",
            )
            for i in range(start, start + count)
        ]
    )
    ExpensePayer.objects.bulk_create(
        [ExpensePayer(expense=e, member=payer, paid_cents=e.amount_cents) for e in made]
    )
    ExpenseSplit.objects.bulk_create(
        [
            ExpenseSplit(expense=e, member=m, owed_cents=e.amount_cents // len(members))
            for e in made
            for m in members
        ]
    )
    Receipt.objects.bulk_create(
        [
            Receipt(expense=e, kind="pdf", file_name=f"{e.pk}.pdf", bytes=1, upload_id=uuid.uuid4())
            for e in made
        ]
    )


def add_bank_rows(world, count: int, start: int) -> list[int]:
    ann = world.member(world.a, world.home)
    batch = ImportBatch.objects.create(group=world.home, source="bank")
    made = PendingBankRow.objects.bulk_create(
        [
            PendingBankRow(
                group=world.home,
                uploaded_by=ann,
                source="bank",
                import_batch=batch,
                date=DAY + datetime.timedelta(days=200 + i),
                amount_cents=77 + i,
                currency="EUR",
                description="Known shop",
                external_id=f"bk:1:{i}",
                raw={},
            )
            for i in range(start, start + count)
        ]
    )
    return [r.id for r in made]


def queries(client, url: str) -> int:
    with CaptureQueriesContext(connection) as ctx:
        r = client.get(url)
        assert r.status_code == 200, r.content[:300]
    return len(ctx)


PAGES = [
    "groups/",
    "groups/{home}/expenses/",
    "groups/{home}/expenses/?sort=payer&q=shop",
    "groups/{home}/expenses/?has_receipt=1",
    "home/expenses/?sort=-amount",
    "groups/{home}/expenses/export/",
    "home/expenses/export/?file=csv&payments=1",
    f"home/analytics/people/export/?{PEOPLE}",
    "groups/{home}/balances/",
    "groups/{home}/summary/",
    *(
        f"{scope}/analytics/?by={by}&{PEOPLE}"
        for scope in ("groups/{home}", "home")
        for by in ("category", "month", "year", "fixed_flexible", "top_merchants", "top_expenses")
    ),
    f"home/analytics/?by=trip&{PEOPLE}",
    f"groups/{{home}}/analytics/people/?{PEOPLE}",
    f"home/analytics/people/?{PEOPLE}",
    "groups/{home}/analytics/year/?year=2026",
    "home/analytics/year/?year=2026",
    "groups/{home}/subscriptions/",
    "groups/{home}/bank-rows/",
    "groups/{home}/bank-rows/?state=possibly_added",
]


@pytest.mark.parametrize("page", PAGES)
def test_three_times_the_rows_need_the_same_number_of_queries(world, api_a, page):
    url = "/api/" + page.format(home=world.home.id)
    # From the start more than one page of 50, and more than 60 days (then charts go by month).
    for group in (world.home, world.rome):
        add_expenses(world, group, 70, 0)
    add_bank_rows(world, 60, 0)
    queries(api_a, url)  # anything cached once per process
    few = queries(api_a, url)
    for group in (world.home, world.rome):
        add_expenses(world, group, 140, 70)
    add_bank_rows(world, 120, 60)
    assert queries(api_a, url) == few


@pytest.mark.parametrize(
    "page",
    [
        "groups/{home}/analytics/look-ahead/",
        "home/analytics/look-ahead/",
        "home/analytics/look-ahead/?measure=paid",
        "groups/{home}/recurring/upcoming/",
        "groups/{home}/budgets/status/",
    ],
)
def test_looking_ahead_needs_the_same_number_of_queries_for_more_rows(
    world, api_a, monkeypatch, page
):
    """080, on 10 July: full months before it, a rule, a tracked payment and waiting rows."""
    today = datetime.date(2026, 7, 10)
    monkeypatch.setattr(views, "today", lambda: today)
    ann = world.member(world.a, world.home)
    recurring.create_rule(
        world.home,
        description="Rent",
        amount_cents=1000,
        payer=ann,
        split_type="equal",
        category=world.groceries,
        frequency="monthly",
        day_of_month=20,
        start_date=today,
    )
    budgets.create_budget(world.home, world.groceries, 100000, world.a, today)
    add_expenses(world, world.home, 120, 0)
    add_expenses(world, world.rome, 120, 0)
    first = Expense.objects.filter(group=world.home).order_by("-date").first()
    SubscriptionAnswer.objects.create(
        group=world.home,
        merchant_key=first.merchant_key,
        label="Followed",
        status="tracked",
        currency="EUR",
        frequency="monthly",
        first_date=first.date,
        first_cents=first.amount_cents,
    )
    add_bank_rows(world, 10, 0)
    url = "/api/" + page.format(home=world.home.id)
    queries(api_a, url)
    few = queries(api_a, url)
    add_expenses(world, world.home, 240, 120)
    add_expenses(world, world.rome, 240, 120)
    add_bank_rows(world, 100, 10)
    assert queries(api_a, url) == few


def test_the_trip_card_needs_the_same_number_of_queries_for_more_rows(world, api_a):
    groups.set_kind(world.rome, "trip")
    trips.set_dates(world.rome, {"start_date": DAY})
    trips.create_budget(world.rome, 100000, world.a, personal=False)
    trips.create_budget(world.rome, 100000, world.b, personal=True, visible_to_others=True)
    add_expenses(world, world.rome, 10, 0)
    url = f"/api/groups/{world.rome.id}/trip/"
    queries(api_a, url)
    few = queries(api_a, url)
    add_expenses(world, world.rome, 90, 10)
    assert queries(api_a, url) == few


def test_balances_need_the_same_number_of_queries_for_more_members(world, api_a):
    url = f"/api/groups/{world.rome.id}/balances/"
    add_expenses(world, world.rome, 5, 0)
    few = queries(api_a, url)
    for n in range(6):
        groups.join_group_by_token(world.rome.share_token, f"Guest {n}", None)
    add_expenses(world, world.rome, 5, 5)
    assert queries(api_a, url) == few
    assert len(api_a.get(url).json()["members"]) == 9


@pytest.mark.parametrize("route", ["resolve-suggested", "resolve-chosen"])
def test_bulk_decisions_take_at_most_20_queries_a_row(world, api_a, route):
    """Counted as Django logs them, transaction statements included; 30 before 067."""
    merchants.learn(
        world.home, text="Known shop", description="Known", category=world.groceries, preset="equal"
    )

    def decide(ids: list[int]) -> int:
        body = {"row_ids": ids}
        if route == "resolve-chosen":
            choice = {"decision": "shared", "category": world.groceries.id, "remember": False}
            body = {"items": [{"row": i, **choice} for i in ids]}
        with CaptureQueriesContext(connection) as ctx:
            r = api_a.post(f"/api/groups/{world.home.id}/bank-rows/{route}", body, format="json")
        assert (len(r.json()["created"]), r.json()["refused"]) == (len(ids), [])
        return len(ctx)

    decide(add_bank_rows(world, 1, 0))
    ten, forty = decide(add_bank_rows(world, 10, 10)), decide(add_bank_rows(world, 40, 100))
    per_row = (forty - ten) / 30
    assert per_row <= 20, f"{per_row} queries a row"


def test_a_rule_saved_during_a_bulk_import_counts_for_the_rows_after_it(world, api_a):
    """Rules are read once per request (067), and again as soon as the request saves one."""
    ids = add_bank_rows(world, 2, 0)
    items = [
        {"row": ids[0], "decision": "shared", "category": world.groceries.id, "remember": True},
        {"row": ids[1], "decision": "shared"},
    ]
    r = api_a.post(
        f"/api/groups/{world.home.id}/bank-rows/resolve-chosen", {"items": items}, format="json"
    )
    assert len(r.json()["created"]) == 2
    second = PendingBankRow.objects.get(pk=ids[1])
    assert second.expense.category_id == world.groceries.id
    rule = ShopRule.objects.get(group=world.home)
    assert rule.last_used_at is not None and rule.last_used_at >= second.decided_at


# One more query on this page is a decision: it is read on every tab of every group.
GROUP_DETAIL = 12


@pytest.mark.parametrize(("paused", "extra"), [(0, 0), (1, 1), (4, 1)])
def test_the_group_detail_needs_exactly_these_queries(world, api_a, paused, extra):
    """076: one query looks for rules the app paused, and only if there are some a second one
    looks for whose access ended, however many rules there are."""
    for n in range(paused):
        recurring.create_rule(
            world.rome,
            description=f"Rent {n}",
            amount_cents=1000,
            payer=world.gus,
            split_type="equal",
            split_params={},
            category=world.groceries,
            frequency="monthly",
            day_of_month=1,
            start_date=DAY,
        )
    groups.end_access(world.rome, world.member(world.a, world.rome), world.gus.id)
    with CaptureQueriesContext(connection) as seen:
        r = api_a.get(f"/api/groups/{world.rome.id}/")
    assert len(r.json()["paused_rules"]) == paused
    assert len(seen) == GROUP_DETAIL + extra
