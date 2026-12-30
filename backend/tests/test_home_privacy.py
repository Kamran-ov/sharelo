"""Ticket 063, ADR 021: a group only the other person is in never reaches the viewer's Home."""

import datetime

import pytest
from rest_framework.test import APIClient

from ledger.api import views
from ledger.services import budgets, home, notifications, tracked
from ledger.services.groups import join_group_by_token, set_link_active
from tests.people_world import PeopleWorld, add, nov

pytestmark = pytest.mark.django_db

MONTH = {"from": "2026-11-01", "to": "2026-11-30"}

# Every query a Home route answers, so each path of each figure is compared. {profile} is the
# partner, {trip} a trip both are in, {life} the main group.
REPORTS = (
    "member",
    "category",
    "month",
    "fixed_flexible",
    "year",
    "trip",
    "top_expenses",
    "subscriptions",
    "top_merchants",
)
WHO = ({}, {"person": "{profile}"}, {"measure": "paid"}, {"kind": "personal"})
QUERIES: dict[str, list[dict]] = {
    "/api/home/analytics/": [
        {"by": by, "trips": trips, **who}
        for by in REPORTS
        for trips in ("lines", "spread")
        for who in WHO
    ]
    + [{"compare": "prev", "trips": "spread"}, {"level": 2, "trips": "spread"}],
    "/api/home/analytics/people/": [{}, {"kind": "personal"}],
    # 080: Bea's secret trip has a rule due this month.
    "/api/home/analytics/look-ahead/": list(WHO),
    # 065: the running year, a past one and the default; everyone and each partner.
    "/api/home/analytics/year/": [{}]
    + [
        {"year": year, **who}
        for year in (2025, 2026)
        for who in ({}, {"person": "{viewer}"}, {"person": "{profile}"})
    ],
    "/api/home/analytics/trip/{group_id}/": [{"by": "category"}, {"person": "{profile}"}],
    "/api/home/expenses/": [
        {},
        {"payer": "{profile}"},
        {"share_of": "{profile}"},
        {"our_paid": 1},
        {"kind": "personal"},
        {"kind": "shared", "share_of": "{profile}"},
        {"group": "{trip}"},
        {"group": "{life}", "payer": "{profile}", "kind": "personal"},
        {"q": "secret"},
        {"sort": "-amount"},
    ],
    "/api/groups/{group_id}/budgets/status/": [{"month": "2026-11"}, {"year": 2026}],
    "/api/groups/{group_id}/budgets/suggestion/": [
        {"category": "{food}", "person": person} for person in ("group", "me")
    ],
}


# 072: every query of a Home page, as its file. CSV: an XLSX carries the time it was made.
for _path in [p for p in QUERIES if p.endswith(("expenses/", "people/", "year/"))]:
    QUERIES[f"{_path}export/"] = [{**q, "file": "csv"} for q in QUERIES[_path]]
QUERIES["/api/home/expenses/export/"].append({"file": "csv", "payments": 1})


@pytest.fixture
def w(monkeypatch):
    monkeypatch.setattr(views, "today", lambda: nov(28))
    world = PeopleWorld()
    budgets.create_budget(world.life, world.food, 5000, world.a, nov(1))
    return world


def client(profile) -> APIClient:
    c = APIClient()
    c.force_login(profile.user)
    return c


def home_routes() -> set[str]:
    """Every GET route of the schema that answers with Home figures: all of `home/`, and the
    budget status, whose "spent" is a Home read. Derived, so a new Home route must be added."""
    from drf_spectacular.generators import SchemaGenerator

    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]
    return {
        path
        for path, methods in paths.items()
        if "get" in methods
        and (path.startswith("/api/home/") or path.endswith(("/status/", "/suggestion/")))
    } - {"/api/groups/{group_id}/recurring/status/"}  # the daily job's status, no figures


def everything_seen(w, viewer) -> dict[str, bytes]:
    c = client(viewer)
    out = {}
    for path, queries in QUERIES.items():
        group = w.life if "budgets" in path else w.kyoto
        url = path.replace("{group_id}", str(group.id))
        for query in queries:
            names = {
                "{viewer}": w.a.id,
                "{profile}": w.b.id,
                "{trip}": w.kyoto.id,
                "{life}": w.life.id,
                "{food}": w.food.id,
            }
            params = {k: names.get(v, v) for k, v in query.items()}
            res = c.get(url, {**({} if "budgets" in path else MONTH), **params})
            assert res.status_code == 200, (url, params, res.content)
            out[f"{url} {sorted(params.items())}"] = res.content
    return out


def test_the_query_table_covers_every_home_route():
    assert set(QUERIES) == home_routes()


def test_the_expense_list_is_asked_with_every_person_filter():
    """The list's 063 parameters are in the table, so the KEY below compares them too."""
    asked = {name for query in QUERIES["/api/home/expenses/"] for name in query}
    assert {"share_of", "payer", "kind", "group", "our_paid"} <= asked


def test_a_group_only_the_partner_is_in_changes_nothing_and_is_never_named(w):
    """KEY: Bea links a trip Ann is not in; Ann gets the same bytes from every Home route."""
    before = everything_seen(w, w.a)
    secret = w.secret_trip()
    after = everything_seen(w, w.a)
    assert after == before
    assert not [key for key, body in after.items() if b"Secret" in body]
    # Its drill-down and its filter answer as for a group that does not exist.
    for path, params in (
        (f"/api/home/analytics/trip/{secret.id}/", MONTH),
        ("/api/home/expenses/", {"group": secret.id}),
        ("/api/home/expenses/export/", {"group": secret.id}),
    ):
        hidden = client(w.a).get(path, params)
        missing = client(w.a).get(
            path.replace(str(secret.id), "2000000"),
            {**params, **({"group": 2_000_000} if "group" in params else {})},
        )
        assert hidden.status_code == missing.status_code in (400, 404)
        assert hidden.json()["code"] == missing.json()["code"]


def _secret_trip_of_two_years(w):
    """Bea's private group as the year in review would show it: a trip by `kind`, with a shop, the
    year's biggest expense and a category of its own, in a past year and in the running one."""
    secret = w.secret_trip()
    type(secret).objects.filter(pk=secret.pk).update(kind="trip")
    me = w.member(secret, w.b)
    for year, cents in ((2025, 7654321), (2026, 7654322)):
        add(
            secret,
            {me: cents},
            {me: cents},
            w.rent,
            datetime.date(year, 11, 13),
            "personal",
            "Secret shop",
        )
    return secret


YEAR_QUERIES = QUERIES["/api/home/analytics/year/"]


def _year_answers(w, viewer) -> list[bytes]:
    names = {"{viewer}": w.a.id, "{profile}": w.b.id}
    params = [{k: names.get(v, v) for k, v in q.items()} for q in YEAR_QUERIES]
    return [client(viewer).get("/api/home/analytics/year/", p).content for p in params]


def test_the_year_in_review_never_holds_the_partners_private_trip(w):
    before = _year_answers(w, w.a)
    secret = _secret_trip_of_two_years(w)
    after = _year_answers(w, w.a)
    assert after == before  # every section, `years` and the comparison included
    for body in after:
        assert b"ecret" not in body and f"trip:{secret.id}".encode() not in body
        assert not any(c in body for c in (b"7654321", b"7654322", b"12345"))


def test_the_partners_own_year_in_review_holds_it_in_every_section(w):
    """The companion: the same trip would be seen in each of these places."""
    secret = _secret_trip_of_two_years(w)
    for year, cents in ((2025, 7654321), (2026, 7654322)):
        got = client(w.b).get("/api/home/analytics/year/", {"year": year}).json()
        assert f"trip:{secret.id}" in [t["key"] for t in got["trips"]] and got["top_trip"]
        assert got["top_expenses"][0]["cents"] == cents
        assert got["total_cents"] >= cents and 2025 in got["years"]


def test_the_partner_herself_sees_her_trip(w):
    before = everything_seen(w, w.b)
    w.secret_trip()
    after = everything_seen(w, w.b)
    assert after != before
    assert any(b"Secret trip" in body for body in after.values())


def test_the_same_group_counts_once_the_viewer_joins_and_links_it(w):
    def total() -> int:
        params = {**MONTH, "trips": "spread"}
        return client(w.a).get("/api/home/analytics/", params).json()["total_cents"]

    before = total()
    secret = w.secret_trip()
    assert total() == before
    join_group_by_token(secret.share_token, "Ann", profile=w.a)  # joining links it
    assert total() == before + 12345
    set_link_active(w.a, secret, False)
    assert total() == before


def test_a_link_without_a_membership_shows_nothing(w):
    """Belt and braces: a stray link row alone is not enough to see a group."""
    from ledger.models import GroupLink

    secret = w.secret_trip()
    GroupLink.objects.create(profile=w.a, sub_group=secret, main_group=w.life, active=True)
    names = {t.name for t in home.linked_trips(w.life, viewer=w.a)}
    assert names == {"Kyoto"}


def test_weekly_and_budget_push_use_each_persons_own_home(w):
    """Each partner's message carries their own Insights figure (029: budget = bar)."""
    w.secret_trip()
    monday = nov(16)  # summarises 9..15 November: Kyoto for both, Secret trip for Bea
    ann, bea = (notifications.weekly_message(w.life, monday, p).body for p in (w.a, w.b))
    assert ann.startswith("Last week 0.38 ") and bea.startswith("Last week 123.83 ")
    spent = {
        p.id: budgets.budget_status(w.life, nov(1), nov(28), viewer=p)[0].spent_cents
        for p in (w.a, w.b)
    }
    assert spent == {w.a.id: 4868 + 38, w.b.id: 4868 + 38 + 12345}


def test_each_partner_gets_the_budget_alert_their_own_home_reached(w, push):
    from tests.test_notifications import device

    w.secret_trip()
    device(w.a, "ann")
    device(w.b, "bea")
    notifications.send_budget_alerts(nov(28))
    # Ann: 49.06 of 50.00 is a warning; Bea: over by 122.51.
    assert sorted(push.bodies()) == [
        "Food and drink is over budget by 122.51",
        "Food and drink: 98% of 50.00 used",
    ]


def _before_and_after_bea_tracks_a_payment(w, viewer) -> tuple[dict, dict]:
    """066: a tracked payment is a Home line only for a viewer who is in its group."""
    secret = w.secret_trip()
    me = w.member(secret, w.b)
    for month in (9, 10, 11):
        day = datetime.date(2026, month, 5)
        add(secret, {me: 7654321}, {me: 7654321}, w.rent, day, "personal", "Secret plan")
    before = everything_seen(w, viewer)
    found = tracked.overview(secret, [], nov(28)).suggestions
    tracked.answer(secret, found[0].expense_id, "track", [], nov(28))
    return before, everything_seen(w, viewer)


# One test per viewer (089): each asks every Home route twice.
def test_a_payment_the_partner_tracks_in_her_own_group_stays_hers(w):
    before, after = _before_and_after_bea_tracks_a_payment(w, w.a)
    assert after == before
    assert not any(b"Secret plan" in body for body in after.values())


def test_the_partner_sees_the_payment_she_tracks_in_her_own_group(w):
    before, after = _before_and_after_bea_tracks_a_payment(w, w.b)
    assert after != before
    assert any(b"tracked:" in body for body in after.values())
