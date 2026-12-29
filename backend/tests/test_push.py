"""Ticket 033: the push sender, the endpoint allowlist, the VAPID boot rule and the push API."""

import io
import os
import subprocess
import sys
from base64 import urlsafe_b64decode
from pathlib import Path

import pytest
import requests
from django.core.management import call_command

from accounts.models import PushSubscription
from accounts.push import keys, webpush
from accounts.push.endpoints import endpoint_allowed
from accounts.services import push as push_service
from tests.push_stub import device

pytestmark = pytest.mark.django_db
BACKEND = Path(__file__).resolve().parent.parent
MESSAGE = {"title": "Home", "body": "Ann added Pizza 42.10", "url": "/g/1/expenses", "tag": "t"}


# ---- send outcomes ----


@pytest.mark.parametrize("status", [404, 410])
def test_gone_status_deletes_subscription(world, push, status):
    sub = device(world.b)
    push.status = status
    assert webpush.send(sub, MESSAGE) is webpush.Outcome.GONE
    assert not PushSubscription.objects.filter(pk=sub.pk).exists()


def test_500_keeps_subscription_and_does_not_raise(world, push):
    sub = device(world.b)
    push.status = 500
    assert webpush.send(sub, MESSAGE) is webpush.Outcome.FAILED
    assert PushSubscription.objects.get(pk=sub.pk).last_success_at is None


@pytest.mark.parametrize("error", [requests.ConnectionError("down"), requests.Timeout("slow")])
def test_network_error_keeps_subscription_and_does_not_raise(world, push, error):
    sub = device(world.b)
    push.raises = error
    assert webpush.send(sub, MESSAGE) is webpush.Outcome.FAILED
    assert PushSubscription.objects.filter(pk=sub.pk).exists()


def test_unexpected_error_does_not_raise(world, push):
    sub = device(world.b)
    push.raises = ValueError("bad p256dh")
    assert webpush.send(sub, MESSAGE) is webpush.Outcome.FAILED


def test_push_is_sent_with_timeout(world, push):
    webpush.send(device(world.b), MESSAGE)
    assert push.calls[0]["timeout"] == webpush.PUSH_TIMEOUT_SECONDS == 5


def test_success_sets_last_success_at(world, push):
    sub = device(world.b)
    assert webpush.send(sub, MESSAGE) is webpush.Outcome.SENT
    assert PushSubscription.objects.get(pk=sub.pk).last_success_at is not None
    assert push.payloads() == [MESSAGE]


def test_send_skips_row_with_disallowed_host(world, push):
    """A row stored before a list change (or written around the API) is never posted to."""
    sub = PushSubscription.objects.create(
        profile=world.b, endpoint="https://db/x", p256dh="k", auth="a"
    )
    assert webpush.send(sub, MESSAGE) is webpush.Outcome.FAILED
    assert push.calls == []


def test_seam_passes_timeout_and_vapid_to_pywebpush(monkeypatch, settings):
    """The real seam: what reaches pywebpush (stubbed below the seam, no network)."""
    import pywebpush

    seen = {}

    class Response:
        status_code = 201

    def fake(info, **kwargs):
        seen.update(kwargs, info=info)
        return Response()

    settings.E2E = False
    settings.VAPID_PRIVATE_KEY = "private"
    settings.VAPID_SUBJECT = "mailto:ops@example.com"
    monkeypatch.setattr(pywebpush, "webpush", fake)
    assert webpush._webpush({"endpoint": "https://fcm.googleapis.com/x"}, "{}", 5) == 201
    assert seen["timeout"] == 5
    assert seen["vapid_claims"] == {"sub": "mailto:ops@example.com"}
    assert seen["vapid_private_key"] == "private"


def test_seam_reports_push_service_status(monkeypatch, settings):
    import pywebpush

    class Response:
        status_code = 410

    def fake(info, **kwargs):
        raise pywebpush.WebPushException("gone", response=Response())

    settings.E2E = False
    monkeypatch.setattr(pywebpush, "webpush", fake)
    assert webpush._webpush({"endpoint": "https://fcm.googleapis.com/x"}, "{}", 5) == 410


# ---- endpoint allowlist ----


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://127.0.0.1/x",
        "https://db/x",
        "https://localhost/x",
        "https://10.0.0.5/x",
        "http://fcm.googleapis.com/fcm/send/abc",
        "https://fcm.googleapis.com:8443/fcm/send/abc",
        "https://evil.push.apple.com.attacker.net/x",
        "https://push.apple.com.evil/x",
        "https://user@fcm.googleapis.com/x",
        "https://notify.windows.com/x",
        "ftp://fcm.googleapis.com/x",
        "",
    ],
)
def test_endpoint_refused(endpoint):
    assert endpoint_allowed(endpoint) is False


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://fcm.googleapis.com/fcm/send/abc",
        "https://updates.push.services.mozilla.com/wpush/v2/abc",
        "https://web.push.apple.com/QGx",
        "https://wns2-par02p.notify.windows.com/w/?token=abc",
        "https://FCM.googleapis.com:443/fcm/send/abc",
    ],
)
def test_endpoint_accepted(endpoint):
    assert endpoint_allowed(endpoint) is True


# ---- API ----

SUB_URL = "/api/push/subscriptions"


def subscribe_body(endpoint="https://fcm.googleapis.com/fcm/send/abc"):
    return {"endpoint": endpoint, "keys": {"p256dh": "BPk" + "x" * 84, "auth": "secret"}}


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://127.0.0.1/x",
        "https://db/x",
        "http://fcm.googleapis.com/x",
        "https://fcm.googleapis.com:8443/x",
        "https://evil.push.apple.com.attacker.net/x",
    ],
)
def test_subscribe_refuses_non_push_hosts(api_a, push, endpoint):
    response = api_a.post(SUB_URL, subscribe_body(endpoint), format="json")
    assert (response.status_code, response.json()["code"]) == (400, "invalid_request")
    assert not PushSubscription.objects.exists()


@pytest.mark.parametrize(
    "endpoint", ["https://fcm.googleapis.com/fcm/send/abc", "https://web.push.apple.com/abc"]
)
def test_subscribe_accepts_push_service_endpoint(world, api_a, push, endpoint):
    response = api_a.post(SUB_URL, subscribe_body(endpoint), format="json", HTTP_USER_AGENT="Phone")
    assert response.status_code == 201
    row = PushSubscription.objects.get()
    assert (row.profile_id, row.endpoint, row.user_agent) == (world.a.id, endpoint, "Phone")


def test_subscribe_same_endpoint_twice_is_one_row(world, api_a, api_b, push):
    assert api_a.post(SUB_URL, subscribe_body(), format="json").status_code == 201
    assert api_a.post(SUB_URL, subscribe_body(), format="json").status_code == 201
    assert PushSubscription.objects.count() == 1
    # The same browser registered by Bea moves to Bea.
    assert api_b.post(SUB_URL, subscribe_body(), format="json").status_code == 201
    assert PushSubscription.objects.get().profile_id == world.b.id


def test_unsubscribe_deletes_only_own_row(world, api_a, push):
    mine = device(world.a, "ann")
    theirs = device(world.b, "bea")
    assert api_a.delete(SUB_URL, {"endpoint": theirs.endpoint}, format="json").status_code == 204
    assert PushSubscription.objects.filter(pk=theirs.pk).exists()
    assert api_a.delete(SUB_URL, {"endpoint": mine.endpoint}, format="json").status_code == 204
    assert not PushSubscription.objects.filter(pk=mine.pk).exists()
    assert api_a.delete(SUB_URL, {"endpoint": mine.endpoint}, format="json").status_code == 204


def test_push_api_refuses_guest(world, push):
    guest = world.guest_client()
    assert guest.post(SUB_URL, subscribe_body(), format="json").status_code == 401
    assert guest.get("/api/notifications").status_code == 401


def test_subscribe_without_vapid_is_push_disabled(api_a, settings):
    settings.PUSH_ENABLED = False
    response = api_a.post(SUB_URL, subscribe_body(), format="json")
    assert (response.status_code, response.json()["code"]) == (404, "push_disabled")


def test_subscribe_with_vapid_is_created(api_a, push):
    assert api_a.post(SUB_URL, subscribe_body(), format="json").status_code == 201


def test_preferences_default_and_patch_persists(world, api_a):
    assert api_a.get("/api/notifications").json() == {
        "expenses": True,
        "payments": True,
        "weekly": False,
        "budgets": True,
        "prices": True,
        "reminders": True,
    }
    patched = api_a.patch("/api/notifications", {"weekly": True, "expenses": False}, format="json")
    assert patched.status_code == 200
    assert api_a.get("/api/notifications").json() == {
        "expenses": False,
        "payments": True,
        "weekly": True,
        "budgets": True,
        "prices": True,
        "reminders": True,
    }
    assert push_service.preferences(type(world.a).objects.get(pk=world.a.pk))["weekly"] is True


@pytest.mark.parametrize("value", ["yes", 1, None, "true"])
def test_preferences_refuse_non_boolean(api_a, value):
    response = api_a.patch("/api/notifications", {"weekly": value}, format="json")
    assert (response.status_code, response.json()["code"]) == (400, "invalid_request")
    assert api_a.get("/api/notifications").json()["weekly"] is False


def test_me_exposes_public_key_only_when_enabled(api_a, push, settings):
    assert api_a.get("/api/me").json()["push_public_key"] == "BPublicKeyForTests"
    settings.PUSH_ENABLED = False
    assert api_a.get("/api/me").json()["push_public_key"] is None


# ---- boot ----


def boot(env: dict[str, str]) -> subprocess.CompletedProcess:
    clean = {k: v for k, v in os.environ.items() if not k.startswith("VAPID_") and k != "E2E"}
    code = (
        "import django;django.setup();from django.conf import settings;print(settings.PUSH_ENABLED)"
    )
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND,
        env={**clean, "DJANGO_SETTINGS_MODULE": "sharelo.settings", "SECRET_KEY": "t", **env},
        capture_output=True,
        text=True,
        timeout=120,
    )


@pytest.mark.parametrize(
    "env",
    [
        {"VAPID_PUBLIC_KEY": "pub"},
        {"VAPID_PUBLIC_KEY": "pub", "VAPID_PRIVATE_KEY": "priv"},
        {"VAPID_PRIVATE_KEY": "priv", "VAPID_SUBJECT": "mailto:a@b.c"},
        {"VAPID_PUBLIC_KEY": "pub", "VAPID_PRIVATE_KEY": "priv", "VAPID_SUBJECT": "ops@b.c"},
    ],
)
def test_partial_or_malformed_vapid_refuses_boot(env):
    result = boot(env)
    assert result.returncode != 0
    assert "VAPID" in result.stderr


def test_no_vapid_boots_with_push_off():
    result = boot({})
    assert (result.returncode, result.stdout.strip()) == (0, "False"), result.stderr


def test_full_vapid_boots_with_push_on():
    public, private = keys.generate()
    result = boot(
        {"VAPID_PUBLIC_KEY": public, "VAPID_PRIVATE_KEY": private, "VAPID_SUBJECT": "mailto:a@b.c"}
    )
    assert (result.returncode, result.stdout.strip()) == (0, "True"), result.stderr


def test_mismatched_vapid_pair_refuses_boot():
    public, _ = keys.generate()
    _, other_private = keys.generate()
    result = boot(
        {
            "VAPID_PUBLIC_KEY": public,
            "VAPID_PRIVATE_KEY": other_private,
            "VAPID_SUBJECT": "mailto:a@b.c",
        }
    )
    assert result.returncode != 0
    assert "does not belong" in result.stderr


def test_generate_vapid_keys_prints_a_matching_pair():
    out = io.StringIO()
    call_command("generate_vapid_keys", stdout=out)
    lines = dict(line.split("=", 1) for line in out.getvalue().split())
    assert keys.public_from_private(lines["VAPID_PRIVATE_KEY"]) == lines["VAPID_PUBLIC_KEY"]
    assert len(urlsafe_b64decode(lines["VAPID_PUBLIC_KEY"] + "==")) == 65
