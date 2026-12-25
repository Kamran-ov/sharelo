"""Ticket 032: expense search and filters with a total of the results."""

import datetime
from decimal import Decimal

import pytest
from django.db import connection, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext

from accounts.services.access import GUEST_KEY
from ledger.models import Category, ExchangeRate, Expense, Group, Member
from ledger.services import analytics_report
from ledger.services.expenses import create_expense_from_preset
from ledger.services.groups import create_group, join_group_by_token
from tests.insights_world import NOV, InsightsWorld, make_profile
from tests.search_world import SearchWorld

pytestmark = pytest.mark.django_db
D = datetime.date
YEAR_2025 = {"from": "2025-01-01", "to": "2025-12-31"}


@pytest.fixture
def sw(monkeypatch):
    return SearchWorld(monkeypatch)


def client_for(profile) -> Client:
    c = Client()
    c.force_login(profile.user)
    return c


def listing(world, **params):
    return client_for(world.a).get(f"/api/groups/{world.home.id}/expenses/", params)


def ids(res) -> set[int]:
    return {r["id"] for r in res.json()["results"]}


def total(*rows: Expense) -> int:
    return sum(r.amount_cents for r in rows)


# ---- KEY ----


def test_search_finds_every_spelling_in_the_year_by_group_date(sw):
    res = listing(sw, q="esselunga", **YEAR_2025)
    assert res.status_code == 200
    body = res.json()
    year = [sw.bank_2025, sw.wise, sw.manual, sw.splitwise]
    assert ids(res) == {e.id for e in year}
    assert body["summary"]["count"] == body["count"] == 4
    assert body["summary"]["total_cents"] == total(*year) == 14800
    # the Splitwise row is 2024-12-31 23:30 UTC = 2025-01-01 00:30 Rome: it is a 2025 row
    assert sw.splitwise.date == D(2025, 1, 1)
    # the Revolut row completed 2024-12-31 23:30 Rome (local) is a 2024 row
    assert sw.bank_2024.date == D(2024, 12, 31) and sw.bank_2024.id not in ids(res)

    every_year = listing(sw, q="esselunga")
    assert ids(every_year) == {e.id for e in [*year, sw.bank_2024]}
    assert every_year.json()["summary"]["total_cents"] == 14800 + 2500


# ---- q ----


def test_search_is_accent_and_case_insensitive(sw):
    bar = sw.spend("cafe bar", 500, D(2025, 2, 3))
    assert ids(listing(sw, q="cafe")) == {sw.cafe.id, bar.id}
    assert ids(listing(sw, q="CAFÉ")) == {sw.cafe.id, bar.id}
    assert ids(listing(sw, q="café rossi")) == {sw.cafe.id}
    assert ids(listing(sw, q="cafx")) == set()


def test_row_without_notes_is_found_by_description(sw):
    assert sw.pharma.notes == ""
    assert ids(listing(sw, q="farmacia")) == {sw.pharma.id}
    with connection.cursor() as cur:
        cur.execute("SELECT public.sharelo_search_text('Esselunga', NULL, NULL)")
        assert cur.fetchone()[0] == "esselunga  "


def test_search_matches_notes_and_merchant_key(sw):
    noted = sw.spend("groceries", 900, D(2025, 7, 1), notes="from the Esselunga by the station")
    assert noted.id in ids(listing(sw, q="esselunga"))
    leclerc = sw.spend("E.LECLERC 0042", 700, D(2025, 7, 2))
    assert leclerc.merchant_key == "eleclerc"
    # "eleclerc" is not in the description ("e.leclerc 0042"); only the key has it
    assert ids(listing(sw, q="eleclerc")) == {leclerc.id}


def test_every_search_token_must_match(sw):
    assert ids(listing(sw, q="esselunga milano")) == {sw.wise.id}
    assert ids(listing(sw, q="  milano   esselunga ")) == {sw.wise.id}


def test_search_escapes_like_wildcards(sw):
    pct = sw.spend("100% juice", 300, D(2025, 8, 1))
    under = sw.spend("snack_bar", 300, D(2025, 8, 2))
    assert ids(listing(sw, q="%")) == {pct.id}
    assert ids(listing(sw, q="_")) == {under.id}


def test_blank_query_is_refused(sw):
    res = listing(sw, q="   ")
    assert res.status_code == 400 and res.json()["code"] == "invalid_request"
    assert listing(sw, q="a").status_code == 200


# ---- the other filters ----


def test_filters_and_together(sw):
    gus_paid = sw.spend(
        "Esselunga 7",
        1000,
        D(2025, 9, 9),
        [sw.ann, sw.gus],
        payer=sw.gus,
        source="wise",
        external_id="w2",
    )
    sw.spend("Esselunga 8", 1000, D(2025, 9, 10), sw.pair, source="wise", external_id="w3")
    sw.spend("Gus's lunch", 1000, D(2025, 9, 11), [sw.ann, sw.gus], payer=sw.gus)
    params = {
        "q": "esselunga",
        "category": sw.groceries.parent_id,
        "payer": sw.gus.id,
        "min_amount": 1000,
        "max_amount": 1000,
        "source": "bank",
        **YEAR_2025,
    }
    assert ids(listing(sw, **params)) == {gus_paid.id}
    for name in params:
        alone = {name: params[name]} if name not in ("from", "to") else YEAR_2025
        assert len(ids(listing(sw, **alone))) > 1, name


def test_level_one_category_includes_children(sw):
    food = sw.groceries.parent_id
    found = ids(listing(sw, category=food))
    assert sw.cafe.id in found and sw.manual.id in found  # Dining out and Groceries
    assert sw.pharma.id not in found
    assert ids(listing(sw, category=sw.dining.id)) == {sw.cafe.id}


def test_amount_range_is_inclusive_cents(sw):
    ten = sw.spend("ten", 1000, D(2025, 3, 3))
    sw.spend("ten and a cent", 1001, D(2025, 3, 3))
    sw.spend("a cent less", 999, D(2025, 3, 3))
    assert ids(listing(sw, min_amount=1000, max_amount=1000)) == {ten.id}


def test_min_above_max_is_refused(sw):
    res = listing(sw, min_amount=1001, max_amount=1000)
    assert res.status_code == 400 and res.json()["code"] == "invalid_range"
    assert listing(sw, min_amount=1000, max_amount=1000).status_code == 200


def test_from_after_to_is_refused(sw):
    res = listing(sw, **{"from": "2025-02-02", "to": "2025-02-01"})
    assert res.status_code == 400 and res.json()["code"] == "invalid_range"
    same = listing(sw, **{"from": "2025-02-02", "to": "2025-02-02"})
    assert same.status_code == 200 and ids(same) == {sw.cafe.id}


def test_source_bank_means_revolut_and_wise(sw):
    assert ids(listing(sw, source="bank")) == {sw.bank_2025.id, sw.bank_2024.id, sw.wise.id}
    assert ids(listing(sw, source="splitwise")) == {sw.splitwise.id}
    assert sw.manual.id in ids(listing(sw, source="manual"))


def test_unknown_source_is_refused(sw):
    res = listing(sw, source="revolut")
    assert res.status_code == 400 and res.json()["code"] == "invalid_source"
    assert listing(sw, source="recurring").status_code == 200


def test_payer_filter_counts_only_payers(sw):
    # Bea owes in almost every row but paid none of them
    assert ids(listing(sw, payer=sw.bea.id)) == set()
    assert ids(listing(sw, member=sw.bea.id)) != set()
    bea_paid = sw.spend("Bea's", 800, D(2025, 4, 4), sw.pair, payer=sw.bea)
    assert ids(listing(sw, payer=sw.bea.id)) == {bea_paid.id}


def test_payer_from_another_group_is_refused(sw):
    other = create_group(make_profile("Zed"), "Other", "EUR")
    stranger = other.members.get()
    res = listing(sw, payer=stranger.id)
    assert res.status_code == 400 and res.json()["code"] == "invalid_member"
    assert listing(sw, payer=sw.ann.id).status_code == 200


# ---- summary ----


def test_summary_covers_all_pages(sw):
    for i in range(53):
        sw.spend(f"Esselunga {i}", 100, D(2025, 10, 1) + datetime.timedelta(days=i % 20))
    body = listing(sw, q="esselunga", **YEAR_2025).json()
    assert len(body["results"]) == 50
    assert body["summary"]["count"] == 57
    assert body["summary"]["total_cents"] == 14800 + 5300


def test_our_share_is_the_households_owed_share(sw):
    # Home: profiles' shares; Gus's third of the pharmacy is a guest share
    pharma = listing(sw, q="farmacia").json()["summary"]
    assert pharma["total_cents"] == 1200 and pharma["our_share_cents"] == 800
    # a trip of Ann, Bea and a friend: our share is Ann's and Bea's
    trip = create_group(sw.a, "Rome", "EUR")
    join_group_by_token(trip.share_token, "Bea", profile=sw.b)
    tim = join_group_by_token(trip.share_token, "Tim")
    ann_t, bea_t = trip.members.get(profile=sw.a), trip.members.get(profile=sw.b)
    create_expense_from_preset(
        trip,
        preset="equal",
        payer_id=ann_t.id,
        member_ids=[ann_t.id, bea_t.id, tim.id],
        description="Dinner",
        amount_cents=9000,
        currency="EUR",
        date=D(2025, 7, 1),
        category=sw.dining,
    )
    res = client_for(sw.a).get(f"/api/groups/{trip.id}/expenses/").json()["summary"]
    assert (res["total_cents"], res["our_share_cents"]) == (9000, 6000)
    # Tim as a guest session counts only himself
    guest = Client()
    session = guest.session
    session[GUEST_KEY] = [tim.id]
    session.save()
    res = guest.get(f"/api/groups/{trip.id}/expenses/").json()["summary"]
    assert res["our_share_cents"] == 3000


def test_main_group_our_share_equals_insights_category_figure(sw):
    food = sw.groceries.parent_id
    body = listing(sw, category=food, **YEAR_2025).json()
    report = analytics_report.home_report(
        sw.home,
        D(2025, 1, 1),
        D(2025, 12, 31),
        "category",
        "lines",
        1,
        today=D(2026, 1, 1),
        viewer=sw.a,
    )
    figure = {r["key"]: r["cents"] for r in report["rows"]}[str(food)]
    assert body["summary"]["our_share_cents"] == figure


# ---- query count and the index ----


def _request_queries(world, **params) -> int:
    c = client_for(world.a)
    c.get(f"/api/groups/{world.home.id}/expenses/", params)  # warm the session
    with CaptureQueriesContext(connection) as ctx:
        assert c.get(f"/api/groups/{world.home.id}/expenses/", params).status_code == 200
    return len(ctx.captured_queries)


def test_query_count_does_not_grow_with_rows(sw):
    params = {"q": "farmacia", **YEAR_2025}
    # session, user, group, profile, member (access, 5) + count/total, our share, page rows,
    # payers, splits, receipts (070), month totals (7)
    assert len(ids(listing(sw, **params))) == 1
    assert _request_queries(sw, **params) == 12
    for i in range(39):
        sw.spend(f"Farmacia {i}", 100, D(2025, 6, 1) + datetime.timedelta(days=i))
    assert len(ids(listing(sw, **params))) == 40
    assert _request_queries(sw, **params) == 12


def _plan(qs) -> str:
    with transaction.atomic(), connection.cursor() as cur:
        cur.execute("SET LOCAL enable_seqscan = off")
        sql, args = qs.query.sql_with_params()
        cur.execute("EXPLAIN " + sql, args)
        return "\n".join(r[0] for r in cur.fetchall())


def _bulk_unrelated_expenses(category, n: int = 2000) -> None:
    """Realistic volume in another group: on the 4-row fixture a pkey scan + filter is cheaper
    than any index once the table has statistics (034; repro in docs/REVIEW-LOG.md, 033)."""
    other = Group.objects.create(name="Bulk", currency="EUR")
    Expense.objects.bulk_create(
        Expense(
            group=other,
            description=f"Shop {i}",
            amount_cents=100,
            currency="EUR",
            original_amount_cents=100,
            original_currency="EUR",
            date=datetime.date(2025, 1, 1),
            category=category,
            split_type="equal",
            merchant_key=f"shop{i}",
        )
        for i in range(n)
    )


def test_search_uses_the_trigram_index(sw):
    from ledger.services import search

    # The plan must hold WITH statistics; autovacuum's auto-analyze may run at any moment.
    _bulk_unrelated_expenses(sw.groceries)
    with connection.cursor() as cur:
        cur.execute("ANALYZE")

    qs = search.filter_expenses(Expense.objects.all(), search.ExpenseFilters(q=("esselunga",)))
    assert "expense_search_trgm" in _plan(qs.values("id"))
    qs = search.filter_expenses(
        Expense.objects.filter(group=sw.home), search.ExpenseFilters(merchant="esselunga")
    )
    assert "expense_group_merchant" in _plan(qs.values("id"))


def test_migration_installs_extensions_and_index(db):
    with connection.cursor() as cur:
        cur.execute("SELECT extname FROM pg_extension")
        assert {"unaccent", "pg_trgm"} <= {r[0] for r in cur.fetchall()}
        cur.execute("SELECT indexname FROM pg_indexes WHERE tablename = 'ledger_expense'")
        assert {"expense_search_trgm", "expense_group_merchant"} <= {r[0] for r in cur.fetchall()}


def test_search_expression_works_with_an_empty_search_path(sw):
    with transaction.atomic(), connection.cursor() as cur:
        cur.execute("SET LOCAL search_path = ''")
        cur.execute("SELECT public.sharelo_search_text('Café', 'x', 'y')")
        assert cur.fetchone()[0] == "cafe x y"
        cur.execute("REINDEX INDEX public.expense_search_trgm")


# ---- Home-wide search ----


@pytest.fixture
def iw(db):
    return InsightsWorld()


def home_listing(profile, **params):
    return client_for(profile).get("/api/home/expenses/", params)


def test_home_search_spans_main_group_and_linked_trips(iw):
    body = home_listing(iw.a, **{"from": "2026-11-01", "to": "2026-11-30"}).json()
    groups = {r["group_name"] for r in body["results"]}
    assert groups == {"Home", "Tokyo"}
    assert body["currency"] == "EUR"
    tokyo = [r for r in body["results"] if r["group_name"] == "Tokyo"]
    assert len(tokyo) == 2
    # 1040 JPY-cents at 160 JPY/EUR = 6.5 → 6 (half-even), each row converted on its own
    assert {r["home_amount_cents"] for r in tokyo} == {6}
    assert {r["amount_cents"] for r in tokyo} == {1040}
    # the unlinked "Lone" group never appears
    assert "Lone" not in {r["group_name"] for r in home_listing(iw.a).json()["results"]}


def test_home_search_our_share_equals_insights_spread_total(iw):
    for date_from, date_to in (NOV, (D(2025, 1, 1), D(2026, 12, 31))):
        body = home_listing(iw.a, **{"from": date_from, "to": date_to}).json()
        report = analytics_report.home_report(
            iw.home, date_from, date_to, "category", "spread", 1, today=D(2026, 11, 28), viewer=iw.a
        )
        assert body["summary"]["our_share_cents"] == sum(r["cents"] for r in report["rows"])


def test_home_amount_filter_compares_converted_amounts(iw):
    # a Tokyo row is 1040 in JPY-cents but 6 in EUR-cents: the filter reads the 6
    six = home_listing(iw.a, min_amount=6, max_amount=6).json()
    assert {r["group_name"] for r in six["results"]} == {"Tokyo"}
    # 057 added the range's bounds (over every filter but min/max), on the same converted amount
    assert six["summary"] == {
        "count": 2,
        "total_cents": 12,
        "our_share_cents": 13,
        "amount_min_cents": 6,
        "amount_max_cents": 100000,
        # 063: the person figures, null without their filter
        "share_of_cents": None,
        "payer_cents": None,
        "our_paid_cents": None,
    }
    assert home_listing(iw.a, min_amount=1040, max_amount=1040).json()["count"] == 0


def test_home_payer_is_a_profile(iw):
    """`payer` on the Home list is a profile id: it finds that person's payments in every
    group (member ids differ per group)."""
    profile_of = dict(Member.objects.values_list("id", "profile_id"))

    def payers(res):
        return {profile_of[p["member"]] for r in res.json()["results"] for p in r["payers"]}

    everything = home_listing(iw.a)
    assert payers(everything) >= {iw.a.id, iw.b.id}  # both paid something somewhere
    ann_paid = home_listing(iw.a, payer=iw.a.id)
    assert ann_paid.json()["count"] > 0 and payers(ann_paid) == {iw.a.id}
    assert {r["group_name"] for r in ann_paid.json()["results"]} >= {"Home", "Tokyo"}


def test_home_payer_outside_the_household_is_refused(iw):
    stranger = make_profile("Zed")
    refused = home_listing(iw.a, payer=stranger.id)
    assert refused.status_code == 400 and refused.json()["code"] == "invalid_member"
    assert home_listing(iw.a, payer=iw.b.id).status_code == 200


def test_home_search_refuses_guests_and_profiles_without_home(iw):
    assert Client().get("/api/home/expenses/").status_code == 401
    homeless = make_profile("Nomad")
    assert home_listing(homeless).status_code == 404
    assert home_listing(iw.a).status_code == 200


def _home_queries(profile) -> int:
    c = client_for(profile)
    c.get("/api/home/expenses/")
    with CaptureQueriesContext(connection) as ctx:
        assert c.get("/api/home/expenses/").status_code == 200
    return len(ctx.captured_queries)


def test_home_search_query_count_steps_per_foreign_currency(db):
    groceries = Category.objects.get(name="Groceries")
    for cur, rate in (("USD", "1.25"), ("GBP", "0.80")):
        ExchangeRate.objects.create(date=D(2026, 5, 1), currency=cur, rate_to_eur=Decimal(rate))
    ann = make_profile("Ann")
    home = create_group(ann, "Home", "EUR", as_main=True)
    me = home.members.get()
    create_expense_from_preset(
        home,
        preset="personal",
        payer_id=me.id,
        description="Bread",
        amount_cents=300,
        currency="EUR",
        date=D(2026, 5, 1),
        category=groceries,
    )

    def trip(name, currency):
        g = create_group(ann, name, currency)
        m = g.members.get()
        create_expense_from_preset(
            g,
            preset="personal",
            payer_id=m.id,
            description="Lunch",
            amount_cents=1000,
            currency=currency,
            date=D(2026, 5, 1),
            category=groceries,
        )

    trip("New York", "USD")
    # 14 = session, user, profile, main group, links (5)
    #    + foreign rows (1) + one rates read per foreign currency (1 here: USD)
    #    + local count/total (1) + our-share cells (1) + page rows (1) + payers (1)
    #    + splits (1) + receipts (1, 070) + month totals (1)
    base = _home_queries(ann)
    assert base == 14
    trip("Boston", "USD")
    assert _home_queries(ann) == base  # a second USD trip: no new rates read
    trip("London", "GBP")
    assert _home_queries(ann) == base + 1


def test_source_bank_includes_mapped_bank_rows(sw):
    """042: `source=bank` also means a user-mapped bank (source value `bank`)."""
    mapped = sw.spend(
        "Intesa row", 1000, D(2025, 9, 12), sw.pair, source="bank", external_id="bk:1:x"
    )
    assert mapped.id in ids(listing(sw, source="bank"))
    assert mapped.id not in ids(listing(sw, source="manual"))
