"""Ticket 066: the push about a tracked subscription's new price (08:00 pass)."""

import datetime
import zoneinfo

import pytest
from django.core.management import CommandError, call_command

from accounts.models import NotificationSent, Profile
from ledger.models import Expense, SubscriptionAnswer
from ledger.services import notifications, subscriptions, tracked
from ledger.services import recurring_finder as finder
from ledger.services.expenses import create_expense_from_preset
from tests.push_stub import device

pytestmark = pytest.mark.django_db

D = datetime.date
ROME = zoneinfo.ZoneInfo("Europe/Rome")
TODAY = D(2026, 11, 6)
OCT_10 = D(2026, 10, 10)
CHANGE = "Netflix: 11.99 → 13.99 since November, +24.00 a year"


def at(day: datetime.date, hour: int = 12) -> datetime.datetime:
    return datetime.datetime.combine(day, datetime.time(hour), tzinfo=ROME)


def pay(world, group, cents, day, *, entered=None, name="Netflix", **over):
    e = create_expense_from_preset(
        group,
        preset=over.pop("preset", "equal"),
        payer_id=world.member(over.pop("payer", world.a), group).id,
        description=name,
        amount_cents=cents,
        currency=group.currency,
        date=day,
        category=world.groceries,
        **over,
    )
    Expense.objects.filter(pk=e.pk).update(created_at=at(entered or day))
    return e


def track(group, day=OCT_10):
    """Track the only suggestion of the group, as answered on `day`."""
    rules = subscriptions.active_rules([group.id], day)
    found = tracked.overview(group, rules, day).suggestions
    made = tracked.answer(group, found[0].expense_id, "track", rules, day)
    SubscriptionAnswer.objects.filter(pk=made.pk).update(created_at=at(day))
    return made


def tracked_netflix(world, group, **over):
    for n in range(4):
        pay(world, group, 1199, finder.step(D(2026, 7, 5), "monthly", n), **over)
    return track(group)


def test_a_new_price_is_pushed_once_to_each_person(world, push):
    device(world.a, "ann")
    device(world.b, "bea")
    item = tracked_netflix(world, world.home)
    assert notifications.send_price_changes(D(2026, 10, 10)) == 0
    pay(world, world.home, 1399, D(2026, 11, 5))
    assert notifications.send_price_changes(TODAY) == 2
    assert notifications.send_price_changes(TODAY + datetime.timedelta(days=1)) == 0
    assert push.payloads("https://fcm.googleapis.com/fcm/send/ann") == [
        {
            "title": "Home",
            "body": CHANGE,
            "url": f"/g/{world.home.id}/recurring#sub-{item.id}",
            "tag": f"price-{item.id}",
        }
    ]
    assert push.bodies("https://fcm.googleapis.com/fcm/send/bea") == [CHANGE]


def test_the_switch_turns_it_off_for_one_person_only(world, push):
    device(world.a, "ann")
    device(world.b, "bea")
    Profile.objects.filter(pk=world.a.pk).update(notify_prices=False)
    tracked_netflix(world, world.home)
    pay(world, world.home, 1399, D(2026, 11, 5))
    assert notifications.send_price_changes(TODAY) == 1
    assert [c["endpoint"].rsplit("/", 1)[1] for c in push.calls] == ["bea"]


def test_the_switch_is_on_by_default_and_saved_by_the_api(world, api_a):
    assert api_a.get("/api/notifications").json()["prices"] is True
    assert api_a.patch("/api/notifications", {"prices": False}, format="json").status_code == 200
    assert Profile.objects.get(pk=world.a.pk).notify_prices is False
    assert Profile.objects.get(pk=world.b.pk).notify_prices is True


def test_nothing_goes_to_someone_without_a_part_in_the_payment(world, push):
    device(world.a, "ann")
    device(world.b, "bea")
    tracked_netflix(world, world.home, preset="personal")
    pay(world, world.home, 1399, D(2026, 11, 5), preset="personal")
    assert notifications.send_price_changes(TODAY) == 1
    assert [c["endpoint"].rsplit("/", 1)[1] for c in push.calls] == ["ann"]


def test_a_payer_without_a_share_is_told(world, push):
    device(world.a, "ann")
    tracked_netflix(world, world.home, preset="full_for_other")
    pay(world, world.home, 1399, D(2026, 11, 5), preset="full_for_other")
    assert notifications.send_price_changes(TODAY) == 1


def test_a_change_from_before_tracking_is_old_news(world, push):
    device(world.a, "ann")
    for n in range(4):
        pay(world, world.home, 1199, finder.step(D(2026, 7, 5), "monthly", n))
    pay(world, world.home, 1399, D(2026, 11, 5))
    track(world.home, D(2026, 11, 6))
    assert notifications.send_price_changes(D(2026, 11, 6)) == 0


@pytest.mark.parametrize(("day", "sent"), [(D(2026, 11, 12), 1), (D(2026, 11, 13), 0)])
def test_news_lasts_seven_days_from_the_entry(world, push, day, sent):
    """Subscribing a phone later must not announce last month's change."""
    tracked_netflix(world, world.home)
    pay(world, world.home, 1399, D(2026, 11, 5))
    device(world.a, "ann")
    assert notifications.send_price_changes(day) == sent


def test_an_old_payment_entered_today_is_news(world, push):
    """A monthly bank upload brings payments that are weeks old."""
    device(world.a, "ann")
    tracked_netflix(world, world.home)
    pay(world, world.home, 1399, D(2026, 11, 5), entered=D(2026, 11, 30))
    assert notifications.send_price_changes(D(2026, 12, 1)) == 1
    assert push.bodies() == [CHANGE]


def test_a_lower_price_and_another_year_are_worded(world, push):
    device(world.a, "ann")
    tracked_netflix(world, world.home)
    pay(world, world.home, 999, D(2026, 11, 5), entered=D(2027, 1, 1))
    pay(world, world.home, 999, D(2026, 12, 5), entered=D(2027, 1, 1))
    assert notifications.send_price_changes(D(2027, 1, 2)) == 1
    assert push.bodies() == ["Netflix: 11.99 → 9.99 since November 2026, −24.00 a year"]


def test_a_failing_group_does_not_stop_the_next(world, push, monkeypatch):
    device(world.a, "ann")
    tracked_netflix(world, world.home)
    tracked_netflix(world, world.rome)
    pay(world, world.home, 1399, D(2026, 11, 5))
    pay(world, world.rome, 1399, D(2026, 11, 5))
    real = tracked.price_changes

    def broken(group, today):
        if group.id == world.home.id:
            raise RuntimeError("boom")
        return real(group, today)

    monkeypatch.setattr(tracked, "price_changes", broken)
    with pytest.raises(CommandError, match=f"prices group {world.home.id}"):
        call_command("send_notifications", "--today", "2026-11-06")
    assert [p["title"] for p in push.payloads()] == ["Rome"]


def test_a_push_no_device_took_is_retried(world, push):
    device(world.a, "ann")
    tracked_netflix(world, world.home)
    pay(world, world.home, 1399, D(2026, 11, 5))
    push.status = 500
    assert notifications.send_price_changes(TODAY) == 0
    assert not NotificationSent.objects.exists()
    push.status = 201
    assert notifications.send_price_changes(TODAY) == 1
