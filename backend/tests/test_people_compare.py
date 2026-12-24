"""Ticket 063: Spent and Paid per person, Compare people, and lists that equal the number."""

import inspect

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from accounts.services.access import GUEST_KEY
from ledger.api import views
from ledger.models import Category, GroupLink
from ledger.services import home, people
from ledger.services.analytics import Lens
from ledger.services.balances import record_settlement
from ledger.services.groups import (
    add_placeholder_member,
    create_group,
    join_group_by_token,
    move_debt_to_home,
    set_link_active,
)
from tests.insights_world import make_profile
from tests.people_world import NOV, PAID, SPENT, TOTAL, D, PeopleWorld, add, live_total

pytestmark = pytest.mark.django_db
MONTH = {"from": "2026-11-01", "to": "2026-11-30"}
GROUP_BY = ("member", "category", "month", "member_category", "fixed_flexible", "year", "day")
HOME_BY = ("member", "category", "month", "fixed_flexible", "year")


@pytest.fixture
def w(monkeypatch):
    monkeypatch.setattr(views, "today", lambda: D(2026, 11, 28))
    return PeopleWorld()


def client(profile) -> APIClient:
    c = APIClient()
    c.force_login(profile.user)
    return c


def get(who, path, status=200, **params):
    res = client(who).get(f"/api/{path}", {**MONTH, **params})
    assert res.status_code == status, res.content
    return res.json()


def by_person(rows, field) -> dict[int, int]:
    return {r["person"]: r[field] for r in rows}


# ---- KEY 1 ----


def test_spent_over_all_members_equals_the_group_total_to_the_cent(w):
    """KEY: every cent of every split type lands on exactly one person."""
    body = get(w.a, f"groups/{w.life.id}/analytics/people/")
    spent = by_person(body["people"], "spent_cents")
    assert spent == {w.ann.id: SPENT["ann"], w.bea.id: SPENT["bea"], w.gus.id: SPENT["gus"]}
    assert sum(spent.values()) == TOTAL == live_total(w.life, *NOV) == body["total_cents"]
    # and through the person filter of the Overview, one call per person
    path = f"groups/{w.life.id}/analytics/"
    assert sum(get(w.a, path, person=m)["total_cents"] for m in spent) == TOTAL


def test_spent_and_paid_differ_per_person_with_equal_totals(w):
    body = get(w.a, f"groups/{w.life.id}/analytics/people/")
    paid = by_person(body["people"], "paid_cents")
    assert paid == {w.ann.id: PAID["ann"], w.bea.id: PAID["bea"], w.gus.id: PAID["gus"]}
    assert paid != by_person(body["people"], "spent_cents")
    assert sum(paid.values()) == body["total_cents"] == TOTAL


def test_shared_plus_personal_equals_spent(w):
    for path in (f"groups/{w.life.id}/analytics/people/", "home/analytics/people/"):
        for row in get(w.a, path)["people"]:
            assert row["shared_cents"] + row["personal_cents"] == row["spent_cents"]


def test_shared_plus_personal_equals_spent_in_a_foreign_trip(w):
    """Ann has both kinds on one date and category: 6 + 6, never 13 against 12."""
    day = {"from": "2026-11-10", "to": "2026-11-10"}
    ann = get(w.a, "home/analytics/people/", **day)["people"][0]
    assert (ann["personal_cents"], ann["shared_cents"], ann["spent_cents"]) == (6, 6, 12)
    # the Overview says the same figures
    totals = {
        kind: get(w.a, "home/analytics/", person=w.a.id, kind=kind, **day)["total_cents"]
        for kind in ("all", "personal", "shared")
    }
    assert totals == {"all": 12, "personal": 6, "shared": 6}


def test_full_for_other_is_personal_for_the_one_who_owes_it(w):
    rows = get(w.a, f"groups/{w.life.id}/analytics/people/")["people"]
    personal = by_person(rows, "personal_cents")
    assert personal == {w.ann.id: 900, w.bea.id: 700, w.gus.id: 0}  # 700 paid by Ann for Bea


def test_a_guest_share_makes_an_expense_shared(w):
    """Ann with the guest only: shared in Home too, although nobody else of Home is in it."""
    add(w.life, {w.ann: 200}, {w.ann: 100, w.gus: 100}, w.taxi, D(2026, 11, 20), "equal")
    ann = get(w.a, "home/analytics/people/", category=w.taxi.parent_id)["people"][0]
    assert (ann["personal_cents"], ann["shared_cents"]) == (900, 100)


def test_a_zero_share_does_not_make_an_expense_shared(w):
    add(w.life, {w.ann: 50}, {w.ann: 50, w.bea: 0}, w.taxi, D(2026, 11, 20))
    rows = get(w.a, f"groups/{w.life.id}/analytics/people/")["people"]
    assert rows[0]["personal_cents"] == 950


# ---- settlements ----


def _every_number(w) -> list:
    out = []
    for measure in ("spent", "paid"):
        for by in (*GROUP_BY, "top_expenses", "top_merchants", "subscriptions"):
            path = f"groups/{w.life.id}/analytics/"
            out.append(get(w.a, path, by=by, measure=measure, person=w.ann.id))
        for by in (*HOME_BY, "trip", "top_expenses", "top_merchants", "subscriptions"):
            out.append(get(w.a, "home/analytics/", by=by, measure=measure, person=w.a.id))
    out.append(get(w.a, f"groups/{w.life.id}/analytics/people/"))
    out.append(get(w.a, "home/analytics/people/"))
    return out


def test_a_settlement_changes_no_insights_number(w):
    oslo = create_group(w.a, "Oslo", "EUR")
    join_group_by_token(oslo.share_token, "Bea", profile=w.b)
    in_oslo = {w.member(oslo, w.a): 1000}, {w.member(oslo, w.b): 1000}
    add(oslo, *in_oslo, w.taxi, D(2026, 11, 13))
    before = _every_number(w)
    record_settlement(w.life, w.bea, w.ann, 5000, D(2026, 11, 21))
    move_debt_to_home(oslo, w.b, w.a, 1000, D(2026, 11, 13))
    assert _every_number(w) == before
    add(w.life, {w.ann: 1}, {w.ann: 1}, w.taxi, D(2026, 11, 21), "personal")
    assert _every_number(w) != before  # the comparison can fail


# ---- Home: people are profiles ----


def test_one_profile_with_two_names_is_one_person_in_home(w):
    body = get(w.a, "home/analytics/people/")
    assert [(p["person"], p["label"]) for p in body["people"]] == [(w.a.id, "Ann"), (w.b.id, "Bea")]
    # Life 27819 + Kyoto 6 + 6 + 10 (Annie)
    assert body["people"][0]["spent_cents"] == SPENT["ann"] + 22
    assert "Annie" not in str(body)


def test_trip_members_outside_the_main_group_are_not_in_home(w):
    body = get(w.a, "home/analytics/people/")
    assert w.t.id not in {p["person"] for p in body["people"]}
    assert "Tim" not in str(body) and "Gus" not in str(body)
    assert body["total_cents"] == sum(p["spent_cents"] for p in body["people"])
    refused = get(w.a, "home/analytics/", 400, person=w.t.id)
    assert refused["code"] == "invalid_member"


def test_viewer_without_an_active_link_loses_the_whole_trip(w):
    set_link_active(w.a, w.kyoto, False)
    ann_view = by_person(get(w.a, "home/analytics/people/")["people"], "spent_cents")
    assert ann_view == {w.a.id: SPENT["ann"], w.b.id: SPENT["bea"]}
    bea_view = by_person(get(w.b, "home/analytics/people/")["people"], "spent_cents")
    # Bea keeps her own part (6 + 10); Ann's own unlink removed Ann's part only
    assert bea_view == {w.a.id: SPENT["ann"], w.b.id: SPENT["bea"] + 16}


def test_partner_unlinking_removes_only_their_share(w):
    set_link_active(w.b, w.kyoto, False)
    view = by_person(get(w.a, "home/analytics/people/")["people"], "spent_cents")
    assert view == {w.a.id: SPENT["ann"] + 22, w.b.id: SPENT["bea"]}


# ---- every report follows the person ----


@pytest.mark.parametrize("measure", ["spent", "paid"])
@pytest.mark.parametrize("by", GROUP_BY)
def test_every_group_report_with_a_person_sums_to_that_persons_total(w, by, measure):
    expected = SPENT if measure == "spent" else PAID
    for name in ("ann", "bea", "gus"):
        params = {"by": by, "measure": measure, "person": getattr(w, name).id}
        body = get(w.a, f"groups/{w.life.id}/analytics/", **params)
        assert sum(r["cents"] for r in body["rows"]) == expected[name] == body["total_cents"]


@pytest.mark.parametrize("trips", ["lines", "spread"])
@pytest.mark.parametrize("by", HOME_BY)
def test_every_home_report_with_a_person_sums_to_that_persons_total(w, by, trips):
    for profile, spent in ((w.a, SPENT["ann"] + 22), (w.b, SPENT["bea"] + 16)):
        body = get(w.a, "home/analytics/", by=by, trips=trips, person=profile.id)
        assert sum(r["cents"] for r in body["rows"]) == spent == body["total_cents"]


def test_a_persons_trip_and_its_drill_down_agree(w):
    line = get(w.a, "home/analytics/", by="trip", person=w.b.id)["rows"][0]
    # the trip's own dates, not the days Bea has a share on
    assert (line["cents"], line["first"], line["days"]) == (16, "2026-11-10", 2)
    for by in ("category", "member_category"):
        trip = get(w.a, f"home/analytics/trip/{w.kyoto.id}/", by=by, person=w.b.id)
        assert trip["total_cents"] == 16
    paid = get(w.a, "home/analytics/", by="trip", person=w.a.id, measure="paid")["rows"][0]
    assert (paid["cents"], paid["days"]) == (6 + 13, 2)  # 1040 and 2080 JPY-cents


def test_compare_with_a_person_uses_the_person_in_both_periods(w):
    add(w.life, {w.ann: 400}, {w.ann: 100, w.bea: 300}, w.groceries, D(2026, 10, 5))
    path = f"groups/{w.life.id}/analytics/"
    body = get(w.a, path, compare="prev", person=w.ann.id)
    assert body["compare"]["total_cents"] == 100
    assert body["total_cents"] == SPENT["ann"]


def test_subscriptions_of_a_person_are_their_yearly_share_or_the_whole_payment(w):
    def total(**p):
        return get(w.a, "home/analytics/", by="subscriptions", **p)["total_cents"]

    each = 50001 * 12 // 3  # equal over the three members of Life
    assert total(person=w.a.id) == total(person=w.b.id) == each
    assert total(person=w.b.id, measure="paid") == 50001 * 12
    assert total(person=w.a.id, measure="paid") == 0


def test_a_payment_for_a_guest_is_no_shop_visit_of_ours(w):
    add(w.life, {w.ann: 500}, {w.gus: 500}, w.taxi, D(2026, 11, 22), description="Gustaxi")
    rows = get(w.a, "home/analytics/", by="top_merchants", measure="paid")["rows"]
    assert "Gustaxi" not in {r["label"] for r in rows} and rows


# ---- refusals ----


@pytest.mark.parametrize("path", ["groups/{life}/analytics/", "home/analytics/"])
def test_person_outside_the_scope_is_invalid_member_and_inside_is_200(w, path):
    in_home = path.startswith("home")
    path = path.format(life=w.life.id)
    outside = (w.t.id, 2_000_000) if in_home else (w.k_tim.id, 2_000_000)
    answers = [get(w.a, path, 400, person=p) for p in outside]
    assert answers[0] == answers[1] and answers[0]["code"] == "invalid_member"
    get(w.a, path, person=w.b.id if in_home else w.bea.id)


def test_the_pair_is_refused_outside_the_scope_and_when_it_is_one_person(w):
    path = f"groups/{w.life.id}/analytics/people/"
    for pair in ({"a": w.k_tim.id}, {"b": w.k_tim.id}, {"a": w.ann.id, "b": w.ann.id}):
        assert get(w.a, path, 400, **pair)["code"] == "invalid_member"
    body = get(w.a, path, a=w.gus.id, b=w.ann.id)
    assert body["pair"] == {"a": w.gus.id, "b": w.ann.id}


def test_list_filters_refuse_strangers_and_accept_members(w):
    group = f"groups/{w.life.id}/expenses/"
    assert get(w.a, group, 400, share_of=w.k_tim.id)["code"] == "invalid_member"
    assert get(w.a, "home/expenses/", 400, share_of=w.t.id)["code"] == "invalid_member"
    lone = create_group(w.t, "Lone", "EUR")
    for other in (lone.id, 2_000_000):
        assert get(w.a, "home/expenses/", 400, group=other)["code"] == "invalid_group"
    assert get(w.a, group, share_of=w.bea.id)["count"] == 5
    assert get(w.a, "home/expenses/", share_of=w.b.id, group=w.kyoto.id)["count"] == 2


# ---- the list behind a number ----


def test_group_list_figure_equals_the_insights_number(w):
    path, listing = f"groups/{w.life.id}/analytics/", f"groups/{w.life.id}/expenses/"
    checked = 0
    for member in (w.ann, w.bea, w.gus):
        for measure, who, field in (
            ("spent", "share_of", "share_of_cents"),
            ("paid", "payer", "payer_cents"),
        ):
            for kind in ("all", "personal", "shared"):
                lens = {"person": member.id, "measure": measure, "kind": kind}
                for row in get(w.a, path, **lens)["rows"]:
                    params = {who: member.id, "kind": kind, "category": row["key"]}
                    summary = get(w.a, listing, **params)["summary"]
                    assert summary[field] == row["cents"], (lens, row)
                    checked += 1
    assert checked > 15


@pytest.mark.parametrize("trips", ["lines", "spread"])
def test_home_list_figure_equals_the_insights_number(w, trips):
    """Spread: the Home list. One line: the main group's rows, or the trip's own rows."""
    checked = 0
    for profile in (w.a, w.b):
        for measure, who, field in (
            ("spent", "share_of", "share_of_cents"),
            ("paid", "payer", "payer_cents"),
        ):
            for kind in ("all", "personal", "shared"):
                lens = {"person": profile.id, "measure": measure, "kind": kind, "trips": trips}
                for row in get(w.a, "home/analytics/", **lens)["rows"]:
                    params = {who: profile.id, "kind": kind}
                    if row["key"].startswith("trip:"):
                        params["group"] = row["key"][5:]
                    else:
                        params["category"] = row["key"]
                        if trips == "lines":
                            params["group"] = w.life.id
                    summary = get(w.a, "home/expenses/", **params)["summary"]
                    assert summary[field] == row["cents"], (lens, row)
                    checked += 1
    assert checked > 15


# Kyoto in EUR cents, per date/category/kind cell at 160 JPY: Ann 6 personal and 6 + 10 shared,
# paid 6 personal and 13 shared; Bea 6 + 10 shared, paid nothing. 2080 at once would be 13.
@pytest.mark.parametrize("trips", ["lines", "spread"])
@pytest.mark.parametrize(
    ("who", "measure", "kind", "cents"),
    [
        ("ann", "spent", "all", 22),
        ("ann", "spent", "personal", 6),
        ("ann", "spent", "shared", 16),
        ("ann", "paid", "all", 19),
        ("ann", "paid", "personal", 6),
        ("ann", "paid", "shared", 13),
        ("bea", "spent", "shared", 16),
        ("bea", "spent", "personal", 0),
        ("bea", "paid", "all", 0),
    ],
)
def test_foreign_trip_list_figure_equals_the_insights_number(w, who, measure, kind, cents, trips):
    """The trip's days only (10-11 November), so every figure is a foreign one."""
    profile = {"ann": w.a, "bea": w.b}[who]
    days = {"from": "2026-11-10", "to": "2026-11-11", "kind": kind}
    lens = {"person": profile.id, "measure": measure, "trips": trips}
    figure = get(w.a, "home/analytics/", **days, **lens)["total_cents"]
    drill = get(w.a, f"home/analytics/trip/{w.kyoto.id}/", by="category", **days, **lens)
    who_param, field = {
        "spent": ("share_of", "share_of_cents"),
        "paid": ("payer", "payer_cents"),
    }[measure]
    only = {"group": w.kyoto.id} if trips == "lines" else {}
    body = get(w.a, "home/expenses/", **days, **only, **{who_param: profile.id})
    assert body["summary"][field] == figure == drill["total_cents"] == cents
    assert {r["group_name"] for r in body["results"]} == ({"Kyoto"} if cents else set())


def test_fixed_and_shop_lists_equal_a_persons_numbers(w):
    fixed = get(w.a, "home/analytics/", by="fixed_flexible", person=w.b.id)["rows"][0]
    listed = get(w.a, "home/expenses/", source="recurring", share_of=w.b.id)["summary"]
    assert listed["share_of_cents"] == fixed["cents"] == 25000
    shops = get(w.a, "home/analytics/", by="top_merchants", person=w.b.id)["rows"]
    market = next(r for r in shops if r["label"] == "Market")
    params = {"merchant": market["merchant"], "share_of": w.b.id, "group": w.life.id}
    summary = get(w.a, "home/expenses/", **params)["summary"]
    assert (summary["share_of_cents"], summary["count"]) == (market["cents"], market["count"])


def test_household_paid_list_equals_the_home_paid_total(w):
    paid = get(w.a, "home/analytics/", measure="paid")["total_cents"]
    summary = get(w.a, "home/expenses/", our_paid=1)["summary"]
    assert summary["our_paid_cents"] == paid == PAID["ann"] + PAID["bea"] + 6 + 13
    assert get(w.a, "home/expenses/")["summary"]["our_paid_cents"] is None


def test_home_person_list_leaves_out_a_trip_the_partner_unlinked(w):
    """The rows follow the same rule as the figure: no listed row that counts 0."""
    set_link_active(w.b, w.kyoto, False)
    body = get(w.a, "home/expenses/", share_of=w.b.id)
    assert {r["group_name"] for r in body["results"]} == {"Life"}
    assert body["summary"]["share_of_cents"] == SPENT["bea"]


# ---- the Compare report ----


def test_categories_differences_and_pair_share_one_sign_rule(w):
    body = get(w.a, f"groups/{w.life.id}/analytics/people/")
    assert body["pair"] == {"a": w.ann.id, "b": w.bea.id}  # more than two: the viewer first
    rows = {r["label"]: r for r in body["categories"]}
    food = by_person(rows["Food and drink"]["people"], "cents")
    assert food == {w.ann.id: 1918, w.bea.id: 2950, w.gus.id: 333}
    assert rows["Food and drink"]["diff_cents"] == 1918 - 2950
    for diff in body["differences"]:
        assert diff["diff_cents"] == diff["a_cents"] - diff["b_cents"] != 0
        assert diff["diff_cents"] == rows[diff["label"]]["diff_cents"]
    turned = get(w.a, f"groups/{w.life.id}/analytics/people/", a=w.bea.id, b=w.ann.id)
    assert {d["key"]: -d["diff_cents"] for d in turned["differences"]} == {
        d["key"]: d["diff_cents"] for d in body["differences"]
    }


def test_differences_are_the_top_five_by_absolute_difference(w):
    tops = list(Category.objects.filter(parent__isnull=True).order_by("id")[:7])
    assert len(tops) == 7
    for i, top in enumerate(tops):
        add(w.life, {w.ann: 10_000 * (i + 1)}, {w.ann: 10_000 * (i + 1)}, top, D(2026, 11, 25))
    body = get(w.a, f"groups/{w.life.id}/analytics/people/")
    sizes = [abs(d["diff_cents"]) for d in body["differences"]]
    everything = sorted((abs(c["diff_cents"]) for c in body["categories"]), reverse=True)
    assert len(sizes) == 5 and sizes == everything[:5]


def test_level_two_of_a_category_sums_to_its_level_one_bar(w):
    path = f"groups/{w.life.id}/analytics/people/"
    parent = next(c for c in get(w.a, path)["categories"] if c["label"] == "Food and drink")
    child = get(w.a, path, category=w.food.id)
    assert {c["label"] for c in child["categories"]} == {"Groceries", "Dining out"}
    assert sum(c["cents"] for c in child["categories"]) == parent["cents"]


def test_kind_narrows_the_report_but_keeps_both_parts_visible(w):
    body = get(w.a, f"groups/{w.life.id}/analytics/people/", kind="personal")
    assert by_person(body["people"], "spent_cents")[w.ann.id] == 900
    assert body["total_cents"] == 1600 == sum(c["cents"] for c in body["categories"])
    assert body["people"][0]["shared_cents"] == SPENT["ann"] - 900


def test_over_time_is_by_day_at_60_days_and_by_month_at_61(w):
    trip = create_group(w.a, "Long trip", "EUR")
    me = w.member(trip, w.a)
    add(trip, {me: 100}, {me: 100}, w.taxi, D(2026, 9, 1), "personal")
    last = add(trip, {me: 200}, {me: 200}, w.taxi, D(2026, 10, 30), "personal")  # day 60
    path = f"groups/{trip.id}/analytics/people/"
    over = get(w.a, path)["over_time"]
    assert over["unit"] == "day" and len(over["rows"]) == 60
    assert sum(p["cents"] for r in over["rows"] for p in r["people"]) == 300
    type(last).objects.filter(pk=last.pk).update(date=D(2026, 10, 31))  # day 61
    over = get(w.a, path, **{"from": "2026-09-01", "to": "2026-10-31"})["over_time"]
    assert over["unit"] == "month"
    assert [r["key"] for r in over["rows"]] == ["2026-09", "2026-10"]


def test_home_over_time_is_by_month_and_sums_to_the_total(w):
    body = get(w.a, "home/analytics/people/")
    assert body["over_time"]["unit"] == "month"
    cells = [p["cents"] for r in body["over_time"]["rows"] for p in r["people"]]
    assert sum(cells) == body["total_cents"]


def test_an_empty_period_lists_everyone_with_zero(w):
    body = get(w.a, "home/analytics/people/", **{"from": "2025-01-01", "to": "2025-01-31"})
    assert [p["spent_cents"] for p in body["people"]] == [0, 0]
    assert body["categories"] == body["differences"] == body["over_time"]["rows"] == []


def test_a_guest_session_compares_its_group_but_has_no_home(w):
    c = APIClient()
    session = c.session
    session[GUEST_KEY] = [w.gus.id]
    session.save()
    assert c.get(f"/api/groups/{w.life.id}/analytics/people/", MONTH).status_code == 200
    assert c.get("/api/home/analytics/people/", MONTH).status_code == 401


# ---- query count ----


def _queries(fn) -> int:
    with CaptureQueriesContext(connection) as ctx:
        fn()
    return len(ctx.captured_queries)


def test_people_query_count_is_constant_in_members_and_expenses(w):
    def reads():
        for path in (f"groups/{w.life.id}/analytics/people/", "home/analytics/people/"):
            get(w.a, path)
        for path in (f"groups/{w.life.id}/analytics/", f"groups/{w.life.id}/expenses/"):
            who = {"share_of": w.ann.id} if "expenses" in path else {"person": w.ann.id}
            get(w.a, path, **who)
        get(w.a, f"groups/{w.life.id}/")

    reads()
    before = _queries(reads)
    more = [add_placeholder_member(w.life, f"P{i}", w.ann) for i in range(10)]
    for i in range(190):
        who = more[i % 10]
        add(w.life, {w.ann: 20}, {who: 10, w.bea: 10}, w.taxi, D(2026, 11, 1 + i % 28), "equal")
    assert _queries(reads) == before


# ---- colours ----


def test_color_slot_follows_the_profile_across_groups(w):
    def slots(viewer, group):
        body = client(viewer).get(f"/api/groups/{group.id}/").json()
        return {m["display_name"]: m["color_slot"] for m in body["members"]}

    # A trip where Bea joined first: her slot stays 2, Ann's 1.
    trip = create_group(w.b, "Oslo", "EUR")
    add_placeholder_member(trip, "Zoe", w.member(trip, w.b))
    join_group_by_token(trip.share_token, "A.", profile=w.a)
    assert slots(w.a, w.life) == {"Ann": 1, "Bea": 2, "Gus": 3}
    assert slots(w.a, trip) == {"Bea": 2, "Zoe": 3, "A.": 1}
    # Home and the group's own Compare read the same slots.
    for path in ("home/analytics/people/", f"groups/{w.life.id}/analytics/people/"):
        rows = {p["label"]: p["color_slot"] for p in get(w.a, path)["people"]}
        assert (rows["Ann"], rows["Bea"]) == (1, 2)


def test_color_slots_are_distinct_up_to_eight_people(w):
    trip = create_group(w.b, "Crowd", "EUR")
    me = w.member(trip, w.b)
    for i in range(7):
        add_placeholder_member(trip, f"P{i}", me)
    slots = people.color_slots(trip, w.b)
    assert sorted(slots.values()) == list(range(1, 9)) and slots[me.id] == 2
    add_placeholder_member(trip, "Ninth", me)
    assert set(people.color_slots(trip, w.b).values()) <= set(range(1, 9))


# ---- guards ----


def test_a_home_read_without_a_viewer_is_refused(w):
    """Every public Home function requires `viewer`; so does a Home scope (ADR 021)."""
    from ledger.services.insights import Scope

    with pytest.raises(ValueError):
        Scope(w.life, home=True)
    Scope(w.life, home=True, viewer=w.a)
    public = [
        fn
        for name, fn in inspect.getmembers(home, inspect.isfunction)
        if fn.__module__ == home.__name__ and name.startswith(("home_", "linked", "trip_"))
    ]
    assert len(public) >= 9
    for fn in public:
        viewer = inspect.signature(fn).parameters["viewer"]
        assert viewer.default is inspect.Parameter.empty, fn.__name__


def test_a_lens_names_one_kind_of_person():
    with pytest.raises(ValueError):
        Lens(member=1, profile=1)
    assert Lens(member=1).profile is None


def test_people_module_has_no_float_or_decimal():
    source = inspect.getsource(people)
    for trap in ("float(", "Decimal(", "round(", " / "):
        assert trap not in source


def test_link_fixture_is_what_the_tests_assume(w):
    links = GroupLink.objects.filter(sub_group=w.kyoto, active=True, main_group=w.life)
    assert set(links.values_list("profile_id", flat=True)) == {w.a.id, w.b.id}
    assert make_profile("Zed").main_group_id is None
