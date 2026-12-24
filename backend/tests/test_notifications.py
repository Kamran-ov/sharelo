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

pytestmark = [pytest.mark.django_db, pytest.mark.calendar_matrix]  # 044 class 20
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
    ("cents", "text"),
    [
        (4210, "42.10"),
        (5, "0.05"),
        (0, "0.00"),
        (99999, "999.99"),
        (100000, "1,000.00"),
        (1234567, "12,345.67"),
        (123456789, "1,234,567.89"),
    ],
)
def test_format_cents_is_integer_exact_and_grouped_like_the_app(cents, text):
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

    def __init__(self, a="Ann", b="Bea", name="Home"):
        self.a, self.b = make_profile(a), make_profile(b)
        self.home = create_group(self.a, name, "EUR", as_main=True)
        join_group_by_token(self.home.share_token, b, profile=self.b, as_main=True)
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


def test_weekly_summary_not_sent_wednesday_to_sunday(hh, push):
    # 044 re-aim: Tuesday is now the one retry (test_weekly_summary_retried_on_tuesday_...);
    # the property kept is "no weekly push on any other day".
    device(hh.a, "ann")
    weekly_on(hh.a)
    for day in range(18, 23):  # Wednesday .. Sunday
        assert notifications.send_weekly_summaries(D(2026, 11, day)) == 0
    assert push.calls == []


def test_weekly_numbers_equal_insights_for_the_week(push):
    w = InsightsWorld()
    device(w.a, "ann")
    weekly_on(w.a)
    monday, sunday = notifications.week_before(MONDAY)
    report = analytics_report.home_report(
        w.home, monday, sunday, "category", "spread", 1, viewer=w.a
    )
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


# ---- 044: one group's failure, claim order, retries ----


def two_households():
    first = Household()
    second = Household("Cat", "Dan", "Flat")
    for h, names in ((first, ("ann", "bea")), (second, ("cat", "dan"))):
        device(h.a, names[0])
        device(h.b, names[1])
        weekly_on(h.a, h.b)
        h.spend(32000, D(2026, 11, 10))
    assert first.home.id < second.home.id
    return first, second


def fail_for(monkeypatch, target, group_id, error):
    real = getattr(target[0], target[1])

    def wrapped(main, *args, **kwargs):
        if main.id == group_id:
            raise error
        return real(main, *args, **kwargs)

    monkeypatch.setattr(target[0], target[1], wrapped)


def test_one_failing_group_does_not_stop_other_groups(push, monkeypatch, db):
    """KEY (044 class 10): group A's Home read raises no_rate; B (later id) still gets its budget
    alert and its Monday summary, the job run is recorded, and the command fails naming A."""
    from django.core.management.base import CommandError

    from ledger.errors import LedgerError
    from ledger.services import budgets

    first, second = two_households()
    fail_for(monkeypatch, (budgets, "budget_status"), first.home.id, LedgerError("no_rate"))
    with pytest.raises(CommandError) as raised:
        call_command("send_notifications", "--today", "2026-11-16")
    assert f"budgets group {first.home.id} (no_rate)" in str(raised.value)
    assert f"weekly group {first.home.id} (no_rate)" in str(raised.value)
    to_second = {
        "https://fcm.googleapis.com/fcm/send/cat",
        "https://fcm.googleapis.com/fcm/send/dan",
    }
    titles = sorted((c["endpoint"], c["payload"]["title"]) for c in push.calls)
    assert titles == sorted(
        [(e, title) for e in to_second for title in ("Budget almost used", "Your week in Flat")]
    )
    assert not NotificationSent.objects.filter(profile__in=[first.a, first.b]).exists()
    assert JobRun.objects.filter(name="send_notifications").exists()


def test_no_failing_group_sends_to_every_group_and_exits_cleanly(push, db):
    two_households()
    call_command("send_notifications", "--today", "2026-11-16")
    assert len(push.calls) == 8  # 4 people × (budget alert + weekly)
    assert JobRun.objects.filter(name="send_notifications").exists()


def test_failure_after_the_claim_leaves_no_claim_and_sends_nothing(hh, push, monkeypatch):
    device(hh.a, "ann")
    device(hh.b, "bea")
    hh.spend(32000)

    def broken(profile_ids, message, delivered=None):
        raise RuntimeError("database went away while pushing")

    monkeypatch.setattr(notifications, "_push_to", broken)
    failures = notifications.Failures()
    assert notifications.send_budget_alerts(D(2026, 11, 20), failures) == 0
    assert [(job, code) for job, _, code in failures.items] == [("budgets", "RuntimeError")]
    assert push.calls == []
    assert not NotificationSent.objects.exists()


def test_raise_after_a_partial_push_releases_only_who_got_nothing(hh, push, monkeypatch):
    ann_device, bea_device = device(hh.a, "ann"), device(hh.b, "bea")
    hh.spend(32000)
    from accounts.push import webpush

    real = webpush.send

    def send_then_die(sub, payload):
        if sub.pk == bea_device.pk:
            raise RuntimeError("worker killed mid-loop")
        return real(sub, payload)

    monkeypatch.setattr(webpush, "send", send_then_die)
    assert ann_device.pk < bea_device.pk
    notifications.send_budget_alerts(D(2026, 11, 20))
    assert set(NotificationSent.objects.values_list("profile_id", flat=True)) == {hh.a.id}


def test_failure_while_building_a_message_claims_nothing(push, monkeypatch, db):
    first, second = two_households()
    fail_for(monkeypatch, (notifications, "weekly_message"), first.home.id, RuntimeError("boom"))
    failures = notifications.Failures()
    assert notifications.send_weekly_summaries(MONDAY, failures) == 2
    assert [(job, g) for job, g, _ in failures.items] == [("weekly", first.home.id)]
    assert set(NotificationSent.objects.values_list("profile_id", flat=True)) == {
        second.a.id,
        second.b.id,
    }


def test_rerun_after_a_success_sends_nothing_twice(push, db):
    two_households()
    call_command("send_notifications", "--today", "2026-11-16")
    claims = NotificationSent.objects.count()
    push.calls.clear()
    call_command("send_notifications", "--today", "2026-11-16")
    assert push.calls == []
    assert NotificationSent.objects.count() == claims


def test_budget_alert_retried_next_day_after_every_device_failed(hh, push):
    device(hh.a, "ann")
    hh.spend(32000)
    push.status = 500
    assert notifications.send_budget_alerts(D(2026, 11, 20)) == 0
    assert not NotificationSent.objects.exists()
    push.status = 201
    assert notifications.send_budget_alerts(D(2026, 11, 21)) == 1
    assert NotificationSent.objects.count() == 1
    assert push.bodies()[-1] == "Food and drink › Groceries: 80% of 400.00 used"


def test_budget_alert_kept_when_one_of_two_devices_took_it(hh, push):
    device(hh.a, "ann-phone")
    device(hh.a, "ann-laptop")
    hh.spend(32000)
    push.failing = {"https://fcm.googleapis.com/fcm/send/ann-laptop"}
    assert notifications.send_budget_alerts(D(2026, 11, 20)) == 1
    assert NotificationSent.objects.count() == 1
    push.failing = set()
    assert notifications.send_budget_alerts(D(2026, 11, 21)) == 0


def test_weekly_summary_retried_on_tuesday_not_wednesday(hh, push):
    device(hh.a, "ann")
    weekly_on(hh.a)
    hh.spend(5000, D(2026, 11, 10))
    push.status = 500
    assert notifications.send_weekly_summaries(MONDAY) == 0
    assert not NotificationSent.objects.exists()
    push.status = 201
    assert notifications.send_weekly_summaries(D(2026, 11, 17)) == 1
    assert list(NotificationSent.objects.values_list("key", flat=True)) == ["weekly:2026-W46"]
    assert push.bodies()[-1] == (
        "Last week 50.00 · most on Food and drink 50.00 · budgets: 1 ok, 0 almost used, 0 over"
    )
    sent = len(push.calls)
    NotificationSent.objects.all().delete()  # even with no claim, Wednesday is not a weekly day
    assert notifications.send_weekly_summaries(D(2026, 11, 18)) == 0
    assert len(push.calls) == sent


def test_weekly_summary_delivered_monday_is_not_resent_tuesday(hh, push):
    device(hh.a, "ann")
    weekly_on(hh.a)
    assert notifications.send_weekly_summaries(MONDAY) == 1
    assert notifications.send_weekly_summaries(D(2026, 11, 17)) == 0


def test_budget_push_shows_grouped_amounts(push, db):
    h = Household()
    device(h.a, "ann")
    from ledger.services.budgets import update_budget

    update_budget(h.budget, 1234567, D(2026, 11, 1))
    h.spend(1000000)
    notifications.send_budget_alerts(D(2026, 11, 20))
    assert push.bodies() == ["Food and drink › Groceries: 81% of 12,345.67 used"]
