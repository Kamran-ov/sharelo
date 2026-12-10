"""Ticket 057: sort by every column, the split-type filter and the amount range's bounds on the
expense lists (group and Home), plus the inline Paid by / Split bodies the desktop table sends."""

import datetime
import json
from decimal import Decimal
from pathlib import Path

import pytest

from ledger.models import Category, ExchangeRate, Expense, ExpensePayer, ExpenseSplit
from ledger.services import expenses, groups
from ledger.services.expenses import create_expense_from_preset
from ledger.services.search import SORTS

pytestmark = pytest.mark.django_db

D = datetime.date
FIXTURE = Path(__file__).parent / "fixtures" / "057_inline_payer_body.json"


def add(world, cents, *, day=1, description="Row", preset="equal", payer=None, category=None):
    return create_expense_from_preset(
        world.home,
        preset=preset,
        payer_id=world.member(payer or world.a, world.home).id,
        description=description,
        currency="EUR",
        date=D(2026, 10, day),
        category=category or world.groceries,
        amount_cents=cents,
    )


def listing(client, url, **params):
    response = client.get(url, params)
    assert response.status_code == 200, response.json()
    return response.json()


def group_url(world):
    return f"/api/groups/{world.home.id}/expenses/"


def ids(body):
    return [r["id"] for r in body["results"]]


def foreign(world, group, *, original, amount, rate, description="Foreign"):
    """A group-currency row whose original is in another currency (FACTS: one currency per
    group; the original lives beside it)."""
    a, b = world.member(world.a, group), world.member(world.b, group)
    return expenses.create_expense(
        group,
        description=description,
        amount_cents=amount,
        currency=group.currency,
        original_amount_cents=original,
        original_currency="USD",
        rate_used=Decimal(rate),
        date=D(2026, 10, 5),
        category=world.groceries,
        payers={a.id: amount},
        splits={a.id: amount // 2, b.id: amount - amount // 2},
        split_type="equal",
    )


# --- sort ---------------------------------------------------------------------------------


def _sort_world(world):
    dining = Category.objects.get(name="Dining out")
    food = dining.parent
    rows = [
        add(world, 300, day=3, description="Zoe's gift", payer=world.b),
        add(world, 100, day=1, description="Émile dinner", category=dining),
        add(world, 200, day=2, description="apples", preset="personal", category=food),
        add(world, 200, day=2, description="Bread", payer=world.b),
    ]
    return rows


def _expected_key(world, column, me_id):
    def payer_name(e):
        payers = list(ExpensePayer.objects.filter(expense=e).order_by("-paid_cents", "member_id"))
        return (len(payers) > 1, payers[0].member.display_name.casefold())

    def label(e):
        c = e.category
        return (c.parent.name if c.parent else c.name, c.name if c.parent else "")

    def share(e):
        s = ExpenseSplit.objects.filter(expense=e, member_id=me_id).first()
        return s.owed_cents if s else 0

    fold = {"É": "e"}
    return {
        "date": lambda e: e.date,
        "amount": lambda e: e.amount_cents,
        "description": lambda e: "".join(fold.get(ch, ch) for ch in e.description).lower(),
        "category": lambda e: tuple(x.lower() for x in label(e)),
        "payer": payer_name,
        "share": share,
        "split": lambda e: e.split_type,
        "source": lambda e: e.source,
    }[column]


@pytest.mark.parametrize("sort", SORTS)
def test_every_sort_orders_rows_and_ties_by_id(world, api_a, sort):
    _sort_world(world)
    me = world.member(world.a, world.home).id
    column, desc = sort.lstrip("-"), sort.startswith("-")
    key = _expected_key(world, column, me)
    rows = Expense.objects.filter(group=world.home)
    expected = sorted(rows, key=lambda e: (key(e), e.id), reverse=desc)
    assert ids(listing(api_a, group_url(world), sort=sort)) == [e.id for e in expected]


def test_text_sort_folds_accents_so_emile_comes_before_zoe(world, api_a):
    rows = _sort_world(world)
    body = listing(api_a, group_url(world), sort="description")
    names = [r["description"] for r in body["results"]]
    assert names == ["apples", "Bread", "Émile dinner", "Zoe's gift"]
    assert rows  # the world is the one above


def test_sort_by_payer_puts_several_payers_after_single_payers(world, api_a):
    ann, bea = world.member(world.a, world.home), world.member(world.b, world.home)
    both = expenses.create_expense(
        world.home,
        description="Shared paid",
        amount_cents=1000,
        currency="EUR",
        date=D(2026, 10, 4),
        category=world.groceries,
        payers={ann.id: 500, bea.id: 500},
        splits={ann.id: 500, bea.id: 500},
        split_type="equal",
    )
    by_ann, by_bea = add(world, 100), add(world, 100, payer=world.b)
    assert ids(listing(api_a, group_url(world), sort="payer")) == [by_ann.id, by_bea.id, both.id]
    assert ids(listing(api_a, group_url(world), sort="-payer")) == [both.id, by_bea.id, by_ann.id]


def test_sort_by_share_uses_the_viewers_owed_cents(world, api_a, api_b):
    mine = add(world, 1000, preset="personal")  # Ann owes 1000, Bea 0
    half = add(world, 600)  # 300 each
    theirs = add(world, 400, preset="personal", payer=world.b)  # Ann 0
    assert ids(listing(api_a, group_url(world), sort="-share")) == [mine.id, half.id, theirs.id]
    # Bea's view of the same rows: her own shares.
    assert ids(listing(api_b, group_url(world), sort="-share")) == [theirs.id, half.id, mine.id]


def test_sort_by_category_follows_the_parent_child_label(world, api_a):
    dining = Category.objects.get(name="Dining out")
    groceries = world.groceries  # Food and drink › Groceries
    food = dining.parent
    g, d, f = (
        add(world, 100, category=groceries),
        add(world, 100, category=dining),
        add(world, 100, category=food),
    )
    # "Food and drink" < "Food and drink › Dining out" < "Food and drink › Groceries"
    assert ids(listing(api_a, group_url(world), sort="category")) == [f.id, d.id, g.id]


def test_home_sort_refuses_payer_and_share(world, api_a):
    add(world, 100)
    for sort in ("payer", "-payer", "share", "-share"):
        response = api_a.get("/api/home/expenses/", {"sort": sort})
        assert response.status_code == 400, sort
        assert response.json()["code"] == "invalid_parameter"


def test_home_sort_by_description_and_category_succeeds(world, api_a):
    rows = _sort_world(world)
    body = listing(api_a, "/api/home/expenses/", sort="description", **{"from": "2026-10-01"})
    assert [r["description"] for r in body["results"]] == [
        "apples",
        "Bread",
        "Émile dinner",
        "Zoe's gift",
    ]
    assert len(listing(api_a, "/api/home/expenses/", sort="-category")["results"]) == len(rows)


def test_pages_never_overlap_under_a_non_date_sort(world, api_a):
    for i in range(51):
        add(world, 100 + i % 4, day=1 + i % 28, description=("b", "a", "c")[i % 3])
    first = listing(api_a, group_url(world), sort="description", page=1)
    second = listing(api_a, group_url(world), sort="description", page=2)
    one, two = ids(first), ids(second)
    assert len(one) == 50 and len(two) == 1
    assert not set(one) & set(two)
    assert set(one) | set(two) == set(
        Expense.objects.filter(group=world.home).values_list("id", flat=True)
    )


def test_list_query_count_is_constant_under_every_sort(world, api_a, django_assert_max_num_queries):
    def counted(n):
        Expense.objects.filter(group=world.home).delete()
        for i in range(n):
            add(world, 100 + i, day=1 + i % 28, payer=(world.a, world.b)[i % 2])
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        out = {}
        for sort in SORTS:
            with CaptureQueriesContext(connection) as ctx:
                listing(api_a, group_url(world), sort=sort)
            out[sort] = len(ctx.captured_queries)
        return out

    assert counted(5) == counted(40)


# --- split-type filter ----------------------------------------------------------------------


def test_split_type_filter_combines_with_category_and_date(world, api_a):
    dining = Category.objects.get(name="Dining out")
    keep = add(world, 100, day=5, preset="personal", category=dining)
    add(world, 100, day=5, preset="equal", category=dining)  # wrong split
    add(world, 100, day=5, preset="personal")  # wrong category
    add(world, 100, day=20, preset="personal", category=dining)  # wrong date
    params = {
        "split_type": "personal,full_for_other",
        "category": dining.id,
        "from": "2026-10-01",
        "to": "2026-10-10",
    }
    assert ids(listing(api_a, group_url(world), **params)) == [keep.id]
    assert ids(listing(api_a, "/api/home/expenses/", **params)) == [keep.id]


def test_unknown_split_type_is_refused(world, api_a):
    for url in (group_url(world), "/api/home/expenses/"):
        response = api_a.get(url, {"split_type": "equal,half"})
        assert response.status_code == 400
        body = response.json()
        assert body["code"] == "invalid_parameter" and "split_type" in body["detail"]


def test_empty_split_type_means_no_filter(world, api_a):
    rows = [add(world, 100), add(world, 100, preset="personal")]
    assert len(listing(api_a, group_url(world), split_type="")["results"]) == len(rows)
    assert len(listing(api_a, group_url(world), split_type="equal,")["results"]) == 1


# --- amount bounds ---------------------------------------------------------------------------


def test_amount_bounds_and_range_use_the_list_amount_not_the_original(world, api_a):
    """KEY. The range and its bounds read the amount the list shows (group currency; Home's
    converted amount), never the original currency's digits."""
    usd = foreign(world, world.home, original=200000, amount=90000, rate="0.45")
    big = add(world, 120000)
    small = add(world, 5000)

    body = listing(api_a, group_url(world), min_amount=100000)
    assert ids(body) == [big.id]
    s = listing(api_a, group_url(world))["summary"]
    assert (s["amount_min_cents"], s["amount_max_cents"]) == (5000, 120000)

    # Home: a USD trip of 2,000.00 USD is 800.00 EUR at 2.5 USD per EUR.
    nyc = groups.create_group(world.a, "NYC", "USD")
    ExchangeRate.objects.create(date=D(2026, 10, 7), currency="USD", rate_to_eur=Decimal("2.5"))
    trip = create_expense_from_preset(
        nyc,
        preset="personal",
        payer_id=world.member(world.a, nyc).id,
        description="Hotel",
        currency="USD",
        date=D(2026, 10, 7),
        category=world.groceries,
        amount_cents=200000,
    )
    home = listing(api_a, "/api/home/expenses/", min_amount=100000, **{"from": "2026-10-01"})
    assert ids(home) == [big.id]
    home_all = listing(api_a, "/api/home/expenses/", **{"from": "2026-10-01"})
    assert {r["id"] for r in home_all["results"]} == {usd.id, big.id, small.id, trip.id}
    hs = home_all["summary"]
    assert (hs["amount_min_cents"], hs["amount_max_cents"]) == (5000, 120000)
    only_trip = listing(api_a, "/api/home/expenses/", q="Hotel")["summary"]
    assert (only_trip["amount_min_cents"], only_trip["amount_max_cents"]) == (80000, 80000)


def test_bounds_ignore_only_the_amount_range(world, api_a):
    dining = Category.objects.get(name="Dining out")
    add(world, 100)
    add(world, 9000)
    add(world, 400, category=dining)
    add(world, 700, category=dining)
    s = listing(api_a, group_url(world), category=dining.id, min_amount=500)["summary"]
    assert (s["amount_min_cents"], s["amount_max_cents"]) == (400, 700)  # category narrows
    assert s["count"] == 1  # the range still filters the rows


def test_bounds_are_null_when_no_row_matches(world, api_a):
    add(world, 100)
    for url in (group_url(world), "/api/home/expenses/"):
        s = listing(api_a, url, q="nothing-like-this")["summary"]
        assert (s["amount_min_cents"], s["amount_max_cents"]) == (None, None)
        assert s["count"] == 0


def test_totals_follow_the_amount_range_and_split_filter(world, api_a):
    add(world, 1000)  # half: Ann 500
    add(world, 3000, preset="personal")  # Ann 3000
    add(world, 5000, preset="personal")  # above the range
    s = listing(api_a, group_url(world), max_amount=4000, split_type="personal")["summary"]
    assert (s["count"], s["total_cents"]) == (1, 3000)
    assert s["our_share_cents"] == 3000


# --- inline Paid by / Split bodies (desktop cells) --------------------------------------------


def _splits(expense):
    return (
        {p.member_id: p.paid_cents for p in expense.payers.all()},
        {s.member_id: s.owed_cents for s in expense.splits.all()},
    )


def test_inline_payer_change_body_recomputes_payers_and_splits_like_the_form(world, api_a):
    """The body is the one the desktop Paid by cell sends (pinned by the vitest against this same
    committed file); the server recomputes exactly what the form's preset gives a new payer."""
    template = json.loads(FIXTURE.read_text())
    ann, bea = world.member(world.a, world.home), world.member(world.b, world.home)
    row = add(world, 1001)  # 50/50 paid by Ann
    names = {"$new_payer": bea.id, "$category": world.groceries.id}
    body = {k: names.get(v, v) if isinstance(v, str) else v for k, v in template["body"].items()}
    assert body["payer_member"] == bea.id and ann.id not in body.values()
    response = api_a.patch(f"/api/groups/{world.home.id}/expenses/{row.id}/", body, format="json")
    assert response.status_code == 200, response.json()
    reference = create_expense_from_preset(
        world.home,
        preset={"half": "equal"}.get(body["preset"], body["preset"]),  # API preset → service
        payer_id=bea.id,
        description="reference",
        currency="EUR",
        date=row.date,
        category=world.groceries,
        amount_cents=1001,
    )
    row.refresh_from_db()
    assert _splits(row) == _splits(reference)
    assert _splits(row)[0] == {bea.id: 1001}


def test_inline_split_change_to_personal_recomputes_splits(world, api_a):
    ann = world.member(world.a, world.home)
    row = add(world, 1000)
    url = f"/api/groups/{world.home.id}/expenses/{row.id}/"
    response = api_a.patch(url, {"preset": "personal"}, format="json")
    assert response.status_code == 200, response.json()
    row.refresh_from_db()
    assert row.split_type == "personal"
    assert _splits(row) == ({ann.id: 1000}, {ann.id: 1000})
