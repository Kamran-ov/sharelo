import datetime
import re

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from rest_framework.test import APIClient

from accounts.models import EmailRequest
from accounts.services.auth import register

pytestmark = pytest.mark.django_db

User = get_user_model()
PASSWORD = "correct-horse-battery-staple"
NEW_PASSWORD = "violet-anchor-meadow-42"
LINK = re.compile(r"(https?://[^\s\"<]+)/reset/([^/\s\"<]+)/([^/\s\"<]+)")


@pytest.fixture
def ann():
    return register("ann@example.com", PASSWORD, "Ann").user


def ask(client, email, **extra):
    return client.post("/api/auth/password-reset", {"email": email}, format="json", **extra)


def confirm(client, uid, token, password=NEW_PASSWORD):
    body = {"uid": uid, "token": token, "new_password": password}
    return client.post("/api/auth/password-reset/confirm", body, format="json")


def login(client, password, email="ann@example.com"):
    body = {"email": email, "password": password}
    return client.post("/api/auth/login", body, format="json")


def link_from(message):
    origin, uid, token = LINK.search(message.body).groups()
    return origin, uid, token


def test_reset_for_known_email_sends_exactly_one_working_link(ann):
    c = APIClient()
    r = ask(c, "Ann@Example.com")
    assert (r.status_code, r.json()) == (200, {})
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["ann@example.com"]
    assert mail.outbox[0].subject == "Reset your Sharelo password"
    _, uid, token = link_from(mail.outbox[0])
    r = confirm(c, uid, token)
    assert r.status_code == 200
    assert r.json()["authenticated"] is True
    assert login(APIClient(), NEW_PASSWORD).status_code == 200


def test_reset_for_unknown_email_returns_200_and_sends_nothing(ann):
    r = ask(APIClient(), "nobody@example.com")
    assert (r.status_code, r.json()) == (200, {})
    assert mail.outbox == []


def test_reset_response_identical_for_known_and_unknown_email(ann):
    known = ask(APIClient(), "ann@example.com")
    unknown = ask(APIClient(), "nobody@example.com")
    assert (known.status_code, known.content) == (unknown.status_code, unknown.content)


def test_reset_for_inactive_user_sends_nothing(ann):
    ann.is_active = False
    ann.save()
    assert ask(APIClient(), "ann@example.com").status_code == 200
    assert mail.outbox == []


def test_reset_for_google_only_user_sends_link():
    user = User(username="g@example.com", email="g@example.com")
    user.set_unusable_password()
    user.save()
    assert ask(APIClient(), "g@example.com").status_code == 200
    assert len(mail.outbox) == 1
    _, uid, token = link_from(mail.outbox[0])
    assert confirm(APIClient(), uid, token).status_code == 200
    assert login(APIClient(), NEW_PASSWORD, email="g@example.com").status_code == 200


@pytest.mark.parametrize("email", ["not-an-email", "", "   "])
def test_reset_for_malformed_email_returns_200_and_sends_nothing(ann, email):
    r = ask(APIClient(), email)
    assert (r.status_code, r.json()) == (200, {})
    assert mail.outbox == []


def test_reused_reset_token_is_400_reset_link_invalid(ann):
    ask(APIClient(), "ann@example.com")
    _, uid, token = link_from(mail.outbox[0])
    assert confirm(APIClient(), uid, token).status_code == 200
    r = confirm(APIClient(), uid, token, password="another-long-pass-77")
    assert (r.status_code, r.json()["code"]) == (400, "reset_link_invalid")
    assert login(APIClient(), NEW_PASSWORD).status_code == 200


def _later(monkeypatch, seconds):
    now = datetime.datetime.now() + datetime.timedelta(seconds=seconds)
    monkeypatch.setattr(default_token_generator, "_now", lambda: now)


def test_reset_token_older_than_one_hour_is_400_reset_link_invalid(ann, monkeypatch):
    ask(APIClient(), "ann@example.com")
    _, uid, token = link_from(mail.outbox[0])
    _later(monkeypatch, 3601)
    r = confirm(APIClient(), uid, token)
    assert (r.status_code, r.json()["code"]) == (400, "reset_link_invalid")
    assert login(APIClient(), PASSWORD).status_code == 200


def test_reset_token_at_59_minutes_still_works(ann, monkeypatch):
    ask(APIClient(), "ann@example.com")
    _, uid, token = link_from(mail.outbox[0])
    _later(monkeypatch, 3540)
    assert confirm(APIClient(), uid, token).status_code == 200


@pytest.mark.parametrize(
    "mangle",
    [
        lambda uid, token: (uid, token[:-1] + ("a" if token[-1] != "a" else "b")),
        lambda uid, token: ("bm90LWEtbnVtYmVy", token),  # base64 of "not-a-number"
        lambda uid, token: ("!!", token),
        lambda uid, token: ("OTk5OTk5", token),  # base64 of an unknown pk
        lambda uid, token: (uid, ""),
    ],
)
def test_tampered_token_and_bad_uid_are_400_reset_link_invalid(ann, mangle):
    ask(APIClient(), "ann@example.com")
    _, uid, token = link_from(mail.outbox[0])
    r = confirm(APIClient(), *mangle(uid, token))
    assert (r.status_code, r.json()["code"]) == (400, "reset_link_invalid")


def test_reset_weak_password_is_400_weak_password_and_old_password_still_works(ann):
    ask(APIClient(), "ann@example.com")
    _, uid, token = link_from(mail.outbox[0])
    r = confirm(APIClient(), uid, token, password="12345678")
    assert (r.status_code, r.json()["code"]) == (400, "weak_password")
    ann.refresh_from_db()
    # Not via /login: signing in updates last_login, which (by design) voids the link.
    assert ann.check_password(PASSWORD)
    # The link was not used up by the refusal.
    assert confirm(APIClient(), uid, token).status_code == 200


def test_reset_ends_other_sessions_and_signs_in_the_resetting_client(ann):
    b = APIClient()
    assert login(b, PASSWORD).status_code == 200
    assert b.get("/api/me").json()["authenticated"] is True
    a = APIClient()
    ask(a, "ann@example.com")
    _, uid, token = link_from(mail.outbox[0])
    assert confirm(a, uid, token).status_code == 200
    assert b.get("/api/me").json()["authenticated"] is False
    assert a.get("/api/me").json()["authenticated"] is True
    assert login(APIClient(), PASSWORD).status_code == 401
    assert login(APIClient(), NEW_PASSWORD).status_code == 200


def test_sixth_reset_request_in_an_hour_for_one_email_is_429(ann):
    for email in ("ann@example.com", "nobody@example.com"):
        codes = [
            ask(APIClient(), email.upper(), REMOTE_ADDR=f"10.0.0.{i}").status_code for i in range(5)
        ]
        r = ask(APIClient(), email, REMOTE_ADDR="10.0.0.99")
        assert (codes, r.status_code, r.json()["code"]) == ([200] * 5, 429, "throttled")
    assert len(mail.outbox) == 5


def test_reset_requests_for_other_emails_are_not_limited_by_it(ann):
    for i in range(5):
        ask(APIClient(), "nobody@example.com", REMOTE_ADDR=f"10.0.0.{i}")
    assert ask(APIClient(), "ann@example.com", REMOTE_ADDR="10.0.1.1").status_code == 200
    assert len(mail.outbox) == 1


def test_sixth_reset_request_in_an_hour_from_one_ip_is_429(ann):
    codes = [ask(APIClient(), f"u{i}@example.com").status_code for i in range(5)]
    r = ask(APIClient(), "ann@example.com")
    assert (codes, r.status_code) == ([200] * 5, 429)
    assert mail.outbox == []


def test_reset_ip_limit_follows_cf_connecting_ip_when_trusted(ann, settings):
    settings.TRUST_CF_HEADER = True
    for i in range(5):
        ask(APIClient(), f"u{i}@example.com", HTTP_CF_CONNECTING_IP="203.0.113.7")
    assert (
        ask(APIClient(), "ann@example.com", HTTP_CF_CONNECTING_IP="203.0.113.7").status_code == 429
    )
    r = ask(APIClient(), "ann@example.com", HTTP_CF_CONNECTING_IP="203.0.113.8")
    assert r.status_code == 200
    assert len(mail.outbox) == 1


def test_reset_limit_frees_after_an_hour(ann):
    for i in range(5):
        ask(APIClient(), "ann@example.com", REMOTE_ADDR=f"10.0.0.{i}")
    assert ask(APIClient(), "ann@example.com", REMOTE_ADDR="10.0.0.9").status_code == 429
    EmailRequest.objects.update(created_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC))
    assert ask(APIClient(), "ann@example.com", REMOTE_ADDR="10.0.0.9").status_code == 200
    # The aged rows were deleted by that request: only it remains.
    assert EmailRequest.objects.count() == 1


def test_verification_sends_do_not_count_against_reset_limit(ann):
    c = APIClient()
    login(c, PASSWORD)
    EmailRequest.objects.all().delete()  # the sign-up mail
    for _ in range(5):
        assert c.post("/api/auth/verify-email/send").status_code == 200
    assert c.post("/api/auth/verify-email/send").status_code == 429
    mail.outbox.clear()
    assert ask(c, "ann@example.com").status_code == 200
    assert len(mail.outbox) == 1


def test_reset_requests_do_not_count_against_verification_limit(ann):
    c = APIClient()
    login(c, PASSWORD)
    for _ in range(5):
        assert ask(c, "ann@example.com").status_code == 200
    assert ask(c, "ann@example.com").status_code == 429
    assert c.post("/api/auth/verify-email/send").status_code == 200


def test_reset_send_failure_is_logged_and_still_200(ann, settings, caplog):
    settings.EMAIL_BACKEND = "tests.email_stubs.FailingBackend"
    r = ask(APIClient(), "ann@example.com")
    assert (r.status_code, r.json()) == (200, {})
    assert "password reset email failed" in caplog.text
    assert default_token_generator.make_token(ann) not in caplog.text


def test_reset_link_uses_request_origin(ann, settings):
    settings.SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    ask(APIClient(), "ann@example.com", HTTP_X_FORWARDED_PROTO="https", SERVER_PORT="443")
    origin, _, _ = link_from(mail.outbox[0])
    assert origin == "https://testserver"
    html = mail.outbox[0].alternatives[0][0]
    assert "https://testserver/reset/" in html


def test_signing_in_after_the_mail_voids_the_link(ann):
    ask(APIClient(), "ann@example.com")
    _, uid, token = link_from(mail.outbox[0])
    assert login(APIClient(), PASSWORD).status_code == 200
    r = confirm(APIClient(), uid, token)
    assert (r.status_code, r.json()["code"]) == (400, "reset_link_invalid")


def test_reset_endpoints_need_csrf(ann):
    c = APIClient(enforce_csrf_checks=True)
    r = ask(c, "ann@example.com")
    assert (r.status_code, r.json()["code"]) == (403, "csrf_failed")
    r = confirm(c, "x", "y")
    assert (r.status_code, r.json()["code"]) == (403, "csrf_failed")
    assert mail.outbox == []
    # With the cookie the same client is accepted.
    c.get("/api/me")
    token = c.cookies["csrftoken"].value
    assert ask(c, "ann@example.com", HTTP_X_CSRFTOKEN=token).status_code == 200
