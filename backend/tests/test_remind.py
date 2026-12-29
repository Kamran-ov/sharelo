"""A friendly reminder as a push (ticket 083): only to somebody who owes me, one per person and
group in 72 hours, and only what reached a device counts."""

import datetime

import pytest
import time_machine
from django.test import override_settings

from accounts.models import NotificationSent, Profile
from ledger.services import groups
from tests.conftest import ROME
from tests.former_members import guest_session
from tests.pay_kit import account, member, owes
from tests.push_stub import device

pytestmark = pytest.mark.django_db

START = datetime.datetime(2026, 12, 27, 14, 5, tzinfo=ROME)
HOURS_72 = datetime.timedelta(hours=72)


def remind(client, group, who):
    return client.post(f"/api/groups/{group.id}/members/{who.id}/remind")


@pytest.fixture
def debt(world):
    """Bea owes Ann 34.20 in Rome and has a phone."""
    bea, ann = member(world.b, world.rome), member(world.a, world.rome)
    owes(world.rome, bea, ann, 3420)
    device(world.b)
    return bea


@pytest.fixture(autouse=True)
def rome_time():
    with override_settings(TIME_ZONE="Europe/Rome"):
        yield


def test_a_reminder_says_who_how_much_and_where(world, api_a, debt, push):
    assert remind(api_a, world.rome, debt).json() == {"sent": True}
    assert push.payloads() == [
        {
            "title": "Rome",
            "body": "Ann reminds you: 34.20 EUR is open",
            "url": f"/g/{world.rome.id}/balances",
            "tag": f"remind-{world.rome.id}",
        }
    ]


def test_a_second_reminder_within_three_days_is_refused(world, api_a, debt, push):
    with time_machine.travel(START, tick=False) as clock:
        assert remind(api_a, world.rome, debt).status_code == 200
        clock.move_to(START + HOURS_72 - datetime.timedelta(minutes=1))
        again = remind(api_a, world.rome, debt)
        assert (again.status_code, again.json().get("code")) == (409, "reminded_recently")
        assert (
            "Bea was already reminded on 27 Dec. You can send the next one from 30 Dec, 14:05."
            in again.json()["detail"]
        )
        assert len(push.calls) == 1
        clock.move_to(START + HOURS_72)
        assert remind(api_a, world.rome, debt).json() == {"sent": True}
        assert len(push.calls) == 2


def test_the_limit_is_per_person_and_group(world, api_a, debt, push):
    cyd = account("cy2@example.com", "Cy", world.rome)
    rome_ann = member(world.a, world.rome)
    owes(world.rome, member(cyd, world.rome), rome_ann, 100)
    device(cyd)
    owes(world.home, member(world.b, world.home), member(world.a, world.home), 900)
    assert remind(api_a, world.rome, debt).json() == {"sent": True}
    assert remind(api_a, world.rome, member(cyd, world.rome)).json() == {"sent": True}
    assert remind(api_a, world.home, member(world.b, world.home)).json() == {"sent": True}
    assert remind(api_a, world.home, member(world.b, world.home)).status_code == 409


def test_a_second_creditor_shares_the_limit(world, api_a, debt, push):
    client, rob = guest_session(world, "Rob")
    owes(world.rome, debt, rob, 500)
    assert remind(client, world.rome, debt).json() == {"sent": True}
    refused = remind(api_a, world.rome, debt)
    assert refused.status_code == 409
    assert "Rob" not in refused.json()["detail"]


@pytest.mark.parametrize("old_reminder", [False, True], ids=["first", "after an old one"])
@pytest.mark.parametrize("why", ["off", "no device", "device failed"])
def test_a_reminder_that_reached_nobody_is_not_counted(world, api_a, debt, push, why, old_reminder):
    with time_machine.travel(START, tick=False) as clock:
        if old_reminder:
            assert remind(api_a, world.rome, debt).json() == {"sent": True}
            clock.move_to(START + HOURS_72)
        if why == "off":
            Profile.objects.filter(pk=world.b.pk).update(notify_reminders=False)
        elif why == "no device":
            world.b.push_subscriptions.all().delete()
        else:
            push.status = 500
        assert remind(api_a, world.rome, debt).json() == {"sent": False}
        recent = NotificationSent.objects.filter(profile=world.b, created_at__gt=START)
        assert not recent.exists()

        Profile.objects.filter(pk=world.b.pk).update(notify_reminders=True)
        push.status = 201
        if why == "no device":
            device(world.b)
        assert remind(api_a, world.rome, debt).json() == {"sent": True}
        assert remind(api_a, world.rome, debt).status_code == 409


def test_only_somebody_who_owes_me_can_be_reminded(world, api_a, api_b, debt, push):
    for client, who in (
        (api_b, member(world.a, world.rome)),  # the other way round
        (api_a, world.gus),  # owes nobody
        (world.guest_client(), debt),  # owes Ann, not Gus
    ):
        refused = remind(client, world.rome, who)
        assert (refused.status_code, refused.json().get("code")) == (400, "no_debt")
    assert push.calls == []
    assert remind(api_a, world.rome, debt).json() == {"sent": True}


def test_a_guest_and_a_person_who_left_get_no_push(world, api_a, push):
    ann = member(world.a, world.rome)
    owes(world.rome, world.gus, ann, 100)
    assert remind(api_a, world.rome, world.gus).json() == {"sent": False}
    bea = member(world.b, world.rome)
    device(world.b)
    owes(world.rome, bea, ann, 100)
    groups.end_access(world.rome, ann, bea.id)
    assert remind(api_a, world.rome, bea).json() == {"sent": False}
    assert push.calls == []
