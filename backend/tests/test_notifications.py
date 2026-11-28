"""Ticket 033: who gets which push — expense and payment events, weekly summary, budget alerts."""

import datetime
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.db import transaction

from accounts.models import NotificationSent, Profile
from ledger.models import Category, ExchangeRate, JobRun
from ledger.services import analytics_report, notifications, recurring
from ledger.services.budgets import create_budget
from ledger.services.expenses import create_expense_from_preset
from ledger.services.groups import create_group, join_group_by_token
from tests.insights_world import InsightsWorld, cat, make_profile
from tests.push_stub import device

pytestmark = pytest.mark.django_db
D = datetime.date
NOV_5 = D(2026, 11, 5)


# ---- expense added (KEY pair) ----


def post_expense(world, client, profile, group, **over):
    body = {k: v for k, v in world.expense_body(group, profile, **over).items() if v is not None}
    response = client.post(f"/api/groups/{group.id}/expenses/", body, format="json")
    assert response.status_code == 201, response.json()
    return response.json()


def test_other_member_gets_one_push_for_new_expense(
    world, api_a, push, django_capture_on_commit_callbacks
):
    device(world.b, "bea")
    with django_capture_on_commit_callbacks(execute=True):
        made = post_expense(
            world, api_a, world.a, world.home, description="Pizza", amount_cents=4210
        )
    assert push.payloads() == [
        {
            "title": "Home",
            "body": "Ann added Pizza 42.10",
            "url": f"/g/{world.home.id}/expenses#expense-{made['id']}",
            "tag": f"expense-{made['id']}",
        }
    ]


def test_actor_gets_no_push_for_own_expense(world, api_a, push, django_capture_on_commit_callbacks):
    device(world.a, "ann")
    with django_capture_on_commit_callbacks(execute=True):
        post_expense(world, api_a, world.a, world.home, description="Pizza", amount_cents=4210)
    assert push.calls == []


def test_actor_is_who_used_the_app_not_the_payer(
    world, api_a, push, django_capture_on_commit_callbacks
):
    device(world.b, "bea")
    with django_capture_on_commit_callbacks(execute=True):
        post_expense(world, api_a, world.b, world.home, description="Taxi", amount_cents=900)
    assert push.bodies() == ["Ann added Taxi 9.00"]


def test_every_device_of_a_recipient_gets_it(
    world, api_a, push, django_capture_on_commit_callbacks
):
    device(world.b, "bea-phone")
    device(world.b, "bea-laptop")
    with django_capture_on_commit_callbacks(execute=True):
        post_expense(world, api_a, world.a, world.home)
    assert len(push.calls) == 2


def test_guest_member_gets_no_push(world, api_a, push, django_capture_on_commit_callbacks):
    """Gus is a guest in Rome: no profile, so no device can be his; only Bea hears it."""
    device(world.b, "bea")
    with django_capture_on_commit_callbacks(execute=True):
        post_expense(world, api_a, world.a, world.rome, preset="equal")
    assert [c["endpoint"].rsplit("/", 1)[1] for c in push.calls] == ["bea"]


def test_guest_session_adding_notifies_the_profiles(
    world, push, django_capture_on_commit_callbacks
):
    device(world.a, "ann")
    gus = world.guest_client()
    with django_capture_on_commit_callbacks(execute=True):
        body = world.expense_body(
            world.rome, world.a, description="Gelato", amount_cents=450, preset="equal"
        )
        body["payer_member"] = world.gus.id
        assert (
            gus.post(f"/api/groups/{world.rome.id}/expenses/", body, format="json").status_code
            == 201
        )
    assert push.bodies() == ["Gus added Gelato 4.50"]


def test_rolled_back_expense_sends_nothing(world, push, django_capture_on_commit_callbacks):
    device(world.b, "bea")
    ann = world.member(world.a, world.home)
    with django_capture_on_commit_callbacks(execute=True):
        try:
            with transaction.atomic():
                expense = create_expense_from_preset(
                    world.home,
                    preset="equal",
                    payer_id=ann.id,
                    member_ids=None,
                    description="Lost",
                    amount_cents=1000,
                    currency="EUR",
                    date=D(2026, 10, 1),
                    category=world.groceries,
                )
                notifications.notify_expense_added(expense, ann)
                raise RuntimeError("boom")
        except RuntimeError:
            pass
    assert push.calls == []


def test_import_and_recurring_expenses_send_nothing(
    world, push, django_capture_on_commit_callbacks
):
    """Only the expense API notifies; the service layer used by imports and rules does not."""
    device(world.a, "ann")
    device(world.b, "bea")
    ann = world.member(world.a, world.home)
    with django_capture_on_commit_callbacks(execute=True):
        create_expense_from_preset(
            world.home,
            preset="equal",
            payer_id=ann.id,
            member_ids=None,
            description="Imported",
            amount_cents=1000,
            currency="EUR",
            date=D(2026, 10, 1),
            category=world.groceries,
            source="splitwise",
            external_id="sw-1",
        )
        recurring.create_rule(
            world.home,
            description="Rent",
            amount_cents=100000,
            payer=ann,
            split_type="equal",
            category=world.groceries,
            frequency="monthly",
            day_of_month=1,
            start_date=D(2026, 10, 1),
        )
        assert recurring.generate_due(D(2026, 10, 1)).created
    assert push.calls == []


def test_toggle_off_stops_expense_push(world, api_a, push, django_capture_on_commit_callbacks):
    device(world.b, "bea")
    Profile.objects.filter(pk=world.b.pk).update(notify_expenses=False)
    with django_capture_on_commit_callbacks(execute=True):
        post_expense(world, api_a, world.a, world.home)
    assert push.calls == []


def test_toggle_on_sends(world, api_a, push, django_capture_on_commit_callbacks):
    device(world.b, "bea")
    Profile.objects.filter(pk=world.b.pk).update(notify_expenses=True, notify_payments=False)
    with django_capture_on_commit_callbacks(execute=True):
        post_expense(world, api_a, world.a, world.home)
    assert len(push.calls) == 1


def test_foreign_expense_push_shows_group_currency_amount(
    world, api_a, push, django_capture_on_commit_callbacks
):
    """USD 20.00 at 1.087 USD/EUR is 18.40 EUR: the group-currency amount, no currency code."""
    ExchangeRate.objects.create(date=D(2026, 10, 1), currency="USD", rate_to_eur=Decimal("1.087"))
    device(world.b, "bea")
    with django_capture_on_commit_callbacks(execute=True):
        made = post_expense(
            world,
            api_a,
            world.a,
            world.home,
            description="Taxi",
            amount_cents=None,
            original_amount_cents=2000,
            original_currency="USD",
        )
    assert made["amount_cents"] == 1840
    assert push.bodies() == ["Ann added Taxi 18.40"]


# ---- payments ----


def settle(world, client, group, payer, receiver, cents=2000):
    body = {
        "from_member": world.member(payer, group).id,
        "to_member": world.member(receiver, group).id,
        "amount_cents": cents,
        "date": "2026-10-02",
    }
    response = client.post(f"/api/groups/{group.id}/settlements/", body, format="json")
    assert response.status_code == 201, response.json()
    return response.json()


def test_payment_notifies_other_party_not_actor(
    world, api_a, push, django_capture_on_commit_callbacks
):
    device(world.a, "ann")
    device(world.b, "bea")
    with django_capture_on_commit_callbacks(execute=True):
        settle(world, api_a, world.home, world.a, world.b)
    assert push.payloads() == [
        {
            "title": "Home",
            "body": "Ann paid Bea 20.00",
            "url": f"/g/{world.home.id}/balances",
            "tag": push.payloads()[0]["tag"],
        }
    ]
    assert push.calls[0]["endpoint"].endswith("/bea")


def test_payment_recorded_by_a_third_member_names_the_recorder(
    world, push, django_capture_on_commit_callbacks
):
    join_group_by_token(world.home.share_token, "Cyd", world.c)
    device(world.a, "ann")
    device(world.b, "bea")
    device(world.c, "cyd")
    with django_capture_on_commit_callbacks(execute=True):
        settle(world, world.login(world.c), world.home, world.a, world.b)
    assert sorted(c["endpoint"].rsplit("/", 1)[1] for c in push.calls) == ["ann", "bea"]
    assert set(push.bodies()) == {"Cyd recorded: Ann paid Bea 20.00"}


def test_payment_toggle_off_stops_push(world, api_a, push, django_capture_on_commit_callbacks):
    device(world.b, "bea")
    Profile.objects.filter(pk=world.b.pk).update(notify_payments=False)
    with django_capture_on_commit_callbacks(execute=True):
        settle(world, api_a, world.home, world.a, world.b)
    assert push.calls == []


# ---- format_cents ----


@pytest.mark.parametrize(
    ("cents", "text"), [(4210, "42.10"), (5, "0.05"), (0, "0.00"), (100000, "1000.00")]
)
def test_format_cents_is_integer_exact(cents, text):
    assert notifications.format_cents(cents) == text


def test_format_cents_refuses_negative():
    with pytest.raises(ValueError):
        notifications.format_cents(-1)


# ---- claims ----


def test_claim_returns_only_rows_this_statement_inserted(world):
    NotificationSent.objects.create(
        profile=world.a, key="weekly:2026-W47", created_at="2026-11-23T08:00Z"
    )
    won = notifications.claim([(world.a.id, "weekly:2026-W47"), (world.b.id, "weekly:2026-W47")])
    assert won == {(world.b.id, "weekly:2026-W47")}
    assert notifications.claim([(world.b.id, "weekly:2026-W47")]) == set()


# ---- budget alerts ----


class Household:
    """Ann and Bea share Home (main); Gus is a guest. Groceries budget 400.00 for November."""

    def __init__(self):
        self.a, self.b = make_profile("Ann"), make_profile("Bea")
        self.home = create_group(self.a, "Home", "EUR", as_main=True)
        join_group_by_token(self.home.share_token, "Bea", profile=self.b, as_main=True)
        self.ann = self.home.members.get(profile=self.a)
        self.groceries = cat("Food and drink", "Groceries")
        self.budget = create_budget(self.home, self.groceries, 40000, self.a, D(2026, 11, 1))

    def spend(self, cents, day=NOV_5):
        # Personal: all of it is Ann's owed share, so spent is exactly what we add.
        return InsightsWorld.spend(self.home, self.ann, cents, self.groceries, day)


@pytest.fixture
def hh(db):
    return Household()


def test_budget_warning_sent_once_when_job_runs_twice(hh, push):
    device(hh.a, "ann")
    device(hh.b, "bea")
    hh.spend(32000)
    assert notifications.send_budget_alerts(D(2026, 11, 20)) == 2
    assert notifications.send_budget_alerts(D(2026, 11, 20)) == 0
    assert notifications.send_budget_alerts(D(2026, 11, 21)) == 0
    assert push.bodies() == ["Food and drink › Groceries: 80% of 400.00 used"] * 2


def test_going_over_sends_one_more(hh, push):
    device(hh.a, "ann")
    hh.spend(32000)
    notifications.send_budget_alerts(D(2026, 11, 20))
    hh.spend(9230)
    notifications.send_budget_alerts(D(2026, 11, 22))
    notifications.send_budget_alerts(D(2026, 11, 23))
    assert push.bodies() == [
        "Food and drink › Groceries: 80% of 400.00 used",
        "Food and drink › Groceries is over budget by 12.30",
    ]
    assert {p["url"] for p in push.payloads()} == {f"/g/{hh.home.id}/insights"}


def test_straight_to_over_sends_one_alert(hh, push):
    device(hh.a, "ann")
    hh.spend(45000)
    notifications.send_budget_alerts(D(2026, 11, 20))
    notifications.send_budget_alerts(D(2026, 11, 21))
    assert push.bodies() == ["Food and drink › Groceries is over budget by 50.00"]


def test_below_80_sends_nothing(hh, push):
    device(hh.a, "ann")
    hh.spend(31999)
    assert notifications.send_budget_alerts(D(2026, 11, 20)) == 0
    assert push.calls == []


def test_new_month_alerts_again(hh, push):
    device(hh.a, "ann")
    hh.spend(32000)
    notifications.send_budget_alerts(D(2026, 11, 20))
    hh.spend(32000, D(2026, 12, 3))
    notifications.send_budget_alerts(D(2026, 12, 4))
    assert len(push.calls) == 2


def test_budget_toggle_off_stops_alert(hh, push):
    device(hh.a, "ann")
    Profile.objects.filter(pk=hh.a.pk).update(notify_budgets=False)
    hh.spend(32000)
    assert notifications.send_budget_alerts(D(2026, 11, 20)) == 0


def test_profile_without_device_claims_no_budget_key(hh, push):
    """Bea subscribes after the first alert run: she still gets this month's warning."""
    device(hh.a, "ann")
    hh.spend(32000)
    notifications.send_budget_alerts(D(2026, 11, 20))
    assert not NotificationSent.objects.filter(profile=hh.b).exists()
    device(hh.b, "bea")
    notifications.send_budget_alerts(D(2026, 11, 21))
    assert [c["endpoint"].rsplit("/", 1)[1] for c in push.calls] == ["ann", "bea"]


def test_existing_claim_means_no_send(hh, push):
    """A claim another run already made (inserted beforehand) wins: this run sends nothing."""
    device(hh.a, "ann")
    hh.spend(32000)
    NotificationSent.objects.create(
        profile=hh.a, key=f"budget:{hh.budget.id}:2026-11:warning", created_at="2026-11-20T08:00Z"
    )
    assert notifications.send_budget_alerts(D(2026, 11, 20)) == 0
    assert push.calls == []


def test_missing_claim_means_one_send(hh, push):
    device(hh.a, "ann")
    hh.spend(32000)
    assert notifications.send_budget_alerts(D(2026, 11, 20)) == 1
    assert (
        NotificationSent.objects.filter(
            profile=hh.a, key=f"budget:{hh.budget.id}:2026-11:warning"
        ).count()
        == 1
    )


# ---- weekly summary ----


MONDAY = D(2026, 11, 16)  # summarises Mon 9 .. Sun 15 November 2026


def weekly_on(*profiles):
    Profile.objects.filter(pk__in=[p.pk for p in profiles]).update(notify_weekly=True)


def test_weekly_off_by_default(hh, push):
    device(hh.a, "ann")
    assert Profile.objects.get(pk=hh.a.pk).notify_weekly is False
    assert notifications.send_weekly_summaries(MONDAY) == 0


def test_weekly_summary_once_per_week_per_person(hh, push):
    device(hh.a, "ann")
    device(hh.b, "bea")
    weekly_on(hh.a, hh.b)
    hh.spend(5000, D(2026, 11, 10))
    assert notifications.send_weekly_summaries(MONDAY) == 2
    assert notifications.send_weekly_summaries(MONDAY) == 0
    assert notifications.send_weekly_summaries(D(2026, 11, 23)) == 2
    assert set(NotificationSent.objects.values_list("key", flat=True)) == {
        "weekly:2026-W46",
        "weekly:2026-W47",
    }


def test_weekly_summary_not_sent_on_other_days(hh, push):
    device(hh.a, "ann")
    weekly_on(hh.a)
    for day in range(17, 23):  # Tuesday .. Sunday
        assert notifications.send_weekly_summaries(D(2026, 11, day)) == 0
    assert push.calls == []


def test_weekly_numbers_equal_insights_for_the_week(push):
    w = InsightsWorld()
    device(w.a, "ann")
    weekly_on(w.a)
    monday, sunday = notifications.week_before(MONDAY)
    report = analytics_report.home_report(w.home, monday, sunday, "category", "spread", 1)
    top = max(report["rows"], key=lambda r: r["cents"])
    assert notifications.send_weekly_summaries(MONDAY) == 1
    assert push.bodies() == [
        f"Last week {notifications.format_cents(report['total_cents'])} · "
        f"most on {top['label']} {notifications.format_cents(top['cents'])}"
    ]
    # By hand (insights_world): 9 Nov Groceries 2000 (Gus's 1000 is a guest share) + Tokyo 13.
    assert push.bodies() == ["Last week 20.13 · most on Food and drink 20.13"]
    assert push.payloads()[0]["url"] == f"/g/{w.home.id}/insights"
    assert push.payloads()[0]["title"] == "Your week in Home"


def test_weekly_budget_clause_uses_month_of_summarised_week(hh, push):
    """Monday 1 February 2027 summarises 25..31 January: the clause is January's budgets
    (over), not February's nearly empty month (which would read "1 ok")."""
    device(hh.a, "ann")
    weekly_on(hh.a)
    hh.spend(45000, D(2027, 1, 27))
    notifications.send_weekly_summaries(D(2027, 2, 1))
    assert push.bodies() == [
        "Last week 450.00 · most on Food and drink 450.00 · budgets: 0 ok, 0 almost used, 1 over"
    ]


def test_weekly_summary_without_budgets_or_spending(push):
    p = make_profile("Solo")
    create_group(p, "Flat", "EUR", as_main=True)
    device(p, "solo")
    weekly_on(p)
    notifications.send_weekly_summaries(MONDAY)
    assert push.bodies() == ["Last week 0.00"]


def test_send_notifications_command_records_job_run_and_defaults_to_rome_today(
    hh, push, monkeypatch
):
    from django.utils import timezone

    device(hh.a, "ann")
    hh.spend(32000)
    monkeypatch.setattr(timezone, "localdate", lambda: D(2026, 11, 20))
    call_command("send_notifications")
    call_command("send_notifications", "--today", "2026-11-20")
    assert len(push.calls) == 1
    assert JobRun.objects.filter(name="send_notifications").exists()


def test_category_seed_has_the_labels_used_here():
    assert Category.objects.filter(name="Groceries", parent__name="Food and drink").exists()
