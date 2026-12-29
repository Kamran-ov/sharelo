"""056: the groups list rows (span, years, settled, personal, hidden, section) and Hide."""

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from ledger.models import Category, GroupPreference
from ledger.services import balances, expenses, group_list, groups, trip_summary, trips

pytestmark = pytest.mark.django_db

D = datetime.date
TODAY = D(2026, 12, 10)


def _spend(group, payer, splits, day, split_type="exact"):
    cents = sum(splits.values())
    return expenses.create_expense(
        group,
        description="Row",
        amount_cents=cents,
        currency=group.currency,
        date=day,
        category=Category.objects.get(name="Groceries"),
        payers={payer.id: cents},
        splits=splits,
        split_type=split_type,
    )


def _rows(client):
    return {g["id"]: g for g in client.get("/api/groups/").json()}


def _service_rows(profile, today=TODAY, guests=()):
    return {r.group.pk: r for r in group_list.list_rows(profile, list(guests), today)}


def _old(group):
    """Created long ago, so only activity can make it Active."""
    type(group).objects.filter(pk=group.pk).update(
        created_at=timezone.make_aware(datetime.datetime(2024, 1, 1))
    )


@pytest.fixture
def settled_trip(world):
    """A and B, settled: A paid 40, B owes 20, B paid A back 20. Long ago."""
    trip = groups.create_group(world.a, "Lisbon", "EUR")
    groups.join_group_by_token(trip.share_token, "Bea", world.b)
    a, b = world.member(world.a, trip), world.member(world.b, trip)
    _spend(trip, a, {a.id: 2000, b.id: 2000}, D(2025, 5, 1))
    _spend(trip, b, {b.id: 700}, D(2025, 5, 3), "personal")
    balances.record_settlement(trip, b, a, 2000, D(2025, 5, 4))
    _old(trip)
    return trip


# ---- fields ----


def test_list_rows_carry_span_years_and_personal(world, settled_trip, api_a, api_b):
    a_rows, b_rows = _rows(api_a), _rows(api_b)
    row = a_rows[settled_trip.id]
    assert row["first_date"] == "2025-05-01" and row["last_date"] == "2025-05-03"
    assert row["years"] == [2025]
    # B's personal row: B has it, A does not
    assert row["has_my_personal"] is False
    assert b_rows[settled_trip.id]["has_my_personal"] is True
    empty = a_rows[world.rome.id]
    assert empty["first_date"] is None and empty["last_date"] is None and empty["years"] == []


def test_years_skip_deleted_rows_and_are_ascending(world, settled_trip, api_a):
    a, b = world.member(world.a, settled_trip), world.member(world.b, settled_trip)
    _spend(settled_trip, a, {a.id: 100}, D(2023, 1, 1), "personal")
    gone = _spend(settled_trip, a, {a.id: 100}, D(2019, 1, 1), "personal")
    expenses.delete_expense(gone)
    assert _rows(api_a)[settled_trip.id]["years"] == [2023, 2025]
    assert b  # B's member exists; personal rows above are A's
    assert _rows(api_a)[settled_trip.id]["has_my_personal"] is True


def test_deleted_personal_row_does_not_count(world, settled_trip, api_b):
    row = expenses.Expense.objects.get(group=settled_trip, split_type="personal")
    expenses.delete_expense(row)
    assert _rows(api_b)[settled_trip.id]["has_my_personal"] is False


def test_settled_is_true_only_when_every_member_nets_zero(world, api_a):
    """A is at 0 in Rome while B owes Gus: the group is not settled for anyone."""
    a, b, gus = world.member(world.a, world.rome), world.member(world.b, world.rome), world.gus
    _spend(world.rome, gus, {b.id: 1500}, D(2026, 12, 1))
    assert balances.net_balances(world.rome)[a.id] == 0
    row = _rows(api_a)[world.rome.id]
    assert row["my_net_cents"] == 0
    assert row["settled"] is False
    assert group_list.is_settled(world.rome) is False


def test_settled_group_gets_an_expense_and_moves_to_active(world, settled_trip):
    assert _service_rows(world.a)[settled_trip.pk].section == "settled"
    a, b = world.member(world.a, settled_trip), world.member(world.b, settled_trip)
    # dated long ago on purpose: the open balance alone brings it back
    _spend(settled_trip, a, {b.id: 900}, D(2025, 5, 5))
    row = _service_rows(world.a)[settled_trip.pk]
    assert row.settled is False and row.section == "active"


def test_section_rules(world, settled_trip):
    rows = _service_rows(world.a)
    assert rows[world.home.pk].section == "main"
    # created today, nothing in it: Active by its creation date
    assert rows[world.rome.pk].section == "active"
    # settled, last activity 2025-05-04
    assert rows[settled_trip.pk].section == "settled"
    last = D(2025, 5, 4)
    at_60 = last + datetime.timedelta(days=group_list.ACTIVE_DAYS)
    assert _service_rows(world.a, today=at_60)[settled_trip.pk].section == "active"
    at_61 = at_60 + datetime.timedelta(days=1)
    assert _service_rows(world.a, today=at_61)[settled_trip.pk].section == "settled"


def test_main_group_is_main_even_with_an_open_balance_and_for_the_partner(world):
    a, b = world.member(world.a, world.home), world.member(world.b, world.home)
    _spend(world.home, a, {b.id: 500}, D(2026, 12, 1))
    assert _service_rows(world.a)[world.home.pk].section == "main"
    assert _service_rows(world.b)[world.home.pk].section == "main"


def test_section_for_future_activity_counts_as_recent():
    assert (
        group_list.section_for(
            is_main=False,
            hidden_for_me=False,
            settled=True,
            last_activity=D(2027, 6, 1),
            created=D(2020, 1, 1),
            today=TODAY,
        )
        == "active"
    )


def test_guest_session_rows_are_never_hidden_and_never_main(world):
    rows = _rows(world.guest_client())
    assert set(rows) == {world.rome.id}
    assert rows[world.rome.id]["hidden_for_me"] is False
    assert rows[world.rome.id]["section"] == "active"


def test_group_list_query_count_is_constant(world, api_a):
    def count() -> int:
        with CaptureQueriesContext(connection) as ctx:
            assert api_a.get("/api/groups/").status_code == 200
        return len(ctx.captured_queries)

    for i in range(2):
        groups.create_group(world.a, f"G{i}", "EUR")
    small = count()
    for i in range(28):
        g = groups.create_group(world.a, f"H{i}", "EUR")
        groups.set_hidden(world.a, g, True)
    assert count() == small


# ---- a finished trip (082) ----


@pytest.fixture
def ending_trip(world):
    """A trip of A and B until 10 December, created today; B owes A 20.00."""
    trip = groups.create_group(world.a, "Porto", "EUR")
    groups.join_group_by_token(trip.share_token, "Bea", world.b)
    groups.set_kind(trip, "trip")
    trips.set_dates(trip, {"start_date": D(2026, 12, 7), "end_date": TODAY})
    a, b = world.member(world.a, trip), world.member(world.b, trip)
    _spend(trip, a, {a.id: 2000, b.id: 2000}, D(2026, 12, 8))
    return trip, a, b


def _section(world, trip, today) -> str:
    return _service_rows(world.a, today=today)[trip.pk].section


TOMORROW = TODAY + datetime.timedelta(days=1)


def test_a_finished_settled_trip_is_in_settled_the_next_day(world, ending_trip):
    trip, a, b = ending_trip
    balances.record_settlement(trip, b, a, 2000, TODAY)
    assert _section(world, trip, TODAY) == "active"  # still its last day
    assert _section(world, trip, TOMORROW) == "settled"


def test_a_finished_trip_with_an_open_balance_stays_active(world, ending_trip):
    assert _section(world, ending_trip[0], TOMORROW) == "active"


def test_a_late_expense_brings_it_back_and_is_in_the_summary(world, ending_trip):
    trip, a, b = ending_trip
    balances.record_settlement(trip, b, a, 2000, TODAY)
    before = trip_summary.report(trip, a)["total_cents"]
    _spend(trip, a, {b.id: 900}, TOMORROW)
    assert _section(world, trip, TOMORROW) == "active"
    assert trip_summary.report(trip, a)["total_cents"] == before + 900


def test_a_trip_without_a_last_day_is_finished_after_14_days(world, ending_trip):
    trip, a, b = ending_trip
    trips.set_dates(trip, {"end_date": None})
    balances.record_settlement(trip, b, a, 2000, TODAY)
    assert _section(world, trip, D(2026, 12, 21)) == "active"
    assert _section(world, trip, D(2026, 12, 22)) == "settled"


def test_other_groups_keep_the_60_days(world, ending_trip):
    trip, a, b = ending_trip
    balances.record_settlement(trip, b, a, 2000, TODAY)
    groups.set_kind(trip, "other")
    assert _section(world, trip, TOMORROW) == "active"
    assert _section(world, world.rome, TOMORROW) == "active"


def test_a_hidden_finished_trip_stays_hidden_and_the_main_group_stays_main(world, ending_trip):
    trip, a, b = ending_trip
    balances.record_settlement(trip, b, a, 2000, TODAY)
    groups.set_hidden(world.a, trip, True)
    assert _section(world, trip, TOMORROW) == "hidden"
    groups.set_kind(world.home, "trip")
    trips.set_dates(world.home, {"start_date": TODAY, "end_date": TODAY})
    assert _section(world, world.home, TOMORROW) == "main"


# ---- hide ----


def _hide(client, group, hidden=True):
    return client.post(f"/api/groups/{group.id}/hide", {"hidden": hidden}, format="json")


def test_hide_and_unhide_a_settled_group(world, settled_trip, api_a):
    res = _hide(api_a, settled_trip)
    assert res.status_code == 200, res.content
    assert res.json() == {"hidden": True}
    row = _rows(api_a)[settled_trip.id]
    assert row["hidden_for_me"] is True and row["section"] == "hidden"
    res = _hide(api_a, settled_trip, False)
    assert res.status_code == 200 and res.json() == {"hidden": False}
    row = _rows(api_a)[settled_trip.id]
    assert row["hidden_for_me"] is False and row["section"] == "settled"
    # unhide is an update: the row stays, with no time
    assert GroupPreference.objects.get(profile=world.a, group=settled_trip).hidden_at is None


def test_hide_refuses_unsettled_and_main_group(world, api_a):
    a, b = world.member(world.a, world.rome), world.member(world.b, world.rome)
    _spend(world.rome, a, {b.id: 500}, D(2026, 12, 1))
    res = _hide(api_a, world.rome)
    assert res.status_code == 400 and res.json()["code"] == "group_not_settled"
    res = _hide(api_a, world.home)
    assert res.status_code == 400 and res.json()["code"] == "main_group_hidden"
    assert not GroupPreference.objects.exists()


def test_unhide_is_allowed_on_an_unsettled_group(world, settled_trip, api_a):
    _hide(api_a, settled_trip)
    a, b = world.member(world.a, settled_trip), world.member(world.b, settled_trip)
    _spend(settled_trip, a, {b.id: 500}, D(2025, 5, 6))
    res = _hide(api_a, settled_trip, False)
    assert res.status_code == 200 and res.json() == {"hidden": False}


def test_guest_and_non_member_cannot_hide(world, api_c):
    assert _hide(world.guest_client(), world.rome).status_code == 401
    assert _hide(api_c, world.rome).status_code == 404
    assert not GroupPreference.objects.exists()


def test_hide_refuses_a_bad_body(world, api_a):
    res = api_a.post(f"/api/groups/{world.rome.id}/hide", {"hidden": "maybe"}, format="json")
    assert res.status_code == 400
    assert not GroupPreference.objects.exists()


def test_hide_is_per_person(world, settled_trip, api_a, api_b):
    """Bea hiding the trip does not hide it for Ann."""
    assert _hide(api_b, settled_trip).status_code == 200
    assert _rows(api_b)[settled_trip.id]["section"] == "hidden"
    ann = _rows(api_a)[settled_trip.id]
    assert ann["hidden_for_me"] is False and ann["section"] == "settled"


def test_hidden_group_returns_after_a_new_expense(world, settled_trip, api_a):
    _hide(api_a, settled_trip)
    pref = GroupPreference.objects.get(profile=world.a, group=settled_trip)
    a = world.member(world.a, settled_trip)
    # a personal row keeps the group settled; it is new activity all the same, dated long ago
    _spend(settled_trip, a, {a.id: 300}, D(2025, 5, 2), "personal")
    row = _rows(api_a)[settled_trip.id]
    assert row["settled"] is True
    assert row["hidden_for_me"] is False and row["section"] == "settled"
    # computed: nothing was written to the preference
    assert GroupPreference.objects.get(pk=pref.pk).hidden_at == pref.hidden_at


def test_hidden_group_returns_after_a_deletion_reopens_a_balance(world, settled_trip, api_a):
    _hide(api_a, settled_trip)
    payback = balances.Settlement.objects.get(group=settled_trip)
    balances.delete_settlement(settled_trip, payback.id)
    row = _rows(api_a)[settled_trip.id]
    assert row["settled"] is False
    assert row["hidden_for_me"] is False and row["section"] == "active"


def test_hiding_again_after_it_came_back_hides_it(world, settled_trip, api_a):
    _hide(api_a, settled_trip)
    a = world.member(world.a, settled_trip)
    _spend(settled_trip, a, {a.id: 300}, D(2025, 5, 2), "personal")
    assert _rows(api_a)[settled_trip.id]["hidden_for_me"] is False
    _hide(api_a, settled_trip)
    assert _rows(api_a)[settled_trip.id]["hidden_for_me"] is True
