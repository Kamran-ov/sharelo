import re

import pytest
from django.contrib.auth import get_user_model
from django.core import mail, signing
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from rest_framework.test import APIClient

from accounts.models import EmailRequest, Profile
from accounts.services import auth, google, verification
from accounts.services.email_limits import email_hash
from ledger.models import Group, Member

User = get_user_model()
PASSWORD = "correct-horse-battery-staple"
VERIFY_LINK = re.compile(r"https?://[^\s\"<]+/verify/([^\s\"<]+)")


def sign_up(client, email="ann@example.com", **extra):
    body = {"email": email, "password": PASSWORD, "display_name": "Ann"}
    return client.post("/api/auth/register", body, format="json", **extra)


def token_from(message):
    return VERIFY_LINK.search(message.body).group(1)


def confirm(client, token):
    return client.post("/api/auth/verify-email/confirm", {"token": token}, format="json")


@pytest.mark.django_db
def test_register_sends_one_verification_email_and_profile_starts_unverified():
    c = APIClient()
    assert sign_up(c).status_code == 201
    assert len(mail.outbox) == 1
    assert (mail.outbox[0].to, mail.outbox[0].subject) == (
        ["ann@example.com"],
        "Verify your email for Sharelo",
    )
    assert c.get("/api/me").json()["profile"]["email_verified"] is False
    assert Profile.objects.get().email_verified_at is None


@pytest.mark.django_db
def test_verify_link_sets_email_verified_at_and_me_reports_it():
    c = APIClient()
    sign_up(c)
    # Opened on another device, signed out.
    r = confirm(APIClient(), token_from(mail.outbox[0]))
    assert (r.status_code, r.json()) == (200, {"email_verified": True})
    assert Profile.objects.get().email_verified_at is not None
    assert c.get("/api/me").json()["profile"]["email_verified"] is True


@pytest.mark.django_db
def test_tampered_or_expired_verify_token_is_400_verify_link_invalid(monkeypatch):
    sign_up(APIClient())
    token = token_from(mail.outbox[0])
    for bad in (token[:-2] + "xx", "", "garbage"):
        r = confirm(APIClient(), bad)
        assert (r.status_code, r.json()["code"]) == (400, "verify_link_invalid")
    real_loads = signing.loads
    monkeypatch.setattr(
        signing,
        "loads",
        lambda t, **kw: real_loads(t, **(kw | {"max_age": -1})),
    )
    r = confirm(APIClient(), token)
    assert (r.status_code, r.json()["code"]) == (400, "verify_link_invalid")
    assert Profile.objects.get().email_verified_at is None


@pytest.mark.django_db
def test_verify_token_is_valid_for_three_days():
    assert verification.MAX_AGE_SECONDS == 3 * 24 * 3600


@pytest.mark.django_db
def test_verify_token_for_changed_email_is_400():
    sign_up(APIClient())
    token = token_from(mail.outbox[0])
    User.objects.update(email="other@example.com")
    r = confirm(APIClient(), token)
    assert (r.status_code, r.json()["code"]) == (400, "verify_link_invalid")


@pytest.mark.django_db
def test_verify_link_twice_is_200_and_keeps_first_timestamp():
    sign_up(APIClient())
    token = token_from(mail.outbox[0])
    assert confirm(APIClient(), token).status_code == 200
    first = Profile.objects.get().email_verified_at
    assert confirm(APIClient(), token).status_code == 200
    assert Profile.objects.get().email_verified_at == first


@pytest.mark.django_db
def test_send_from_settings_requires_profile():
    r = APIClient().post("/api/auth/verify-email/send")
    assert (r.status_code, r.json()["code"]) == (401, "not_authenticated")
    group = Group.objects.create(name="Trip", currency="EUR")
    guest = APIClient()
    r = guest.post(f"/api/join/{group.share_token}/", {"display_name": "Gus"}, format="json")
    assert r.status_code in (200, 201)
    assert Member.objects.filter(display_name="Gus").exists()
    r = guest.post("/api/auth/verify-email/send")
    assert (r.status_code, r.json()["code"]) == (401, "not_authenticated")
    assert mail.outbox == []


@pytest.mark.django_db
def test_send_from_settings_mails_a_working_link():
    c = APIClient()
    sign_up(c)
    mail.outbox.clear()
    assert c.post("/api/auth/verify-email/send").status_code == 200
    assert len(mail.outbox) == 1
    assert confirm(APIClient(), token_from(mail.outbox[0])).status_code == 200


@pytest.mark.django_db
def test_send_when_already_verified_is_400_already_verified():
    c = APIClient()
    sign_up(c)
    confirm(APIClient(), token_from(mail.outbox[0]))
    mail.outbox.clear()
    r = c.post("/api/auth/verify-email/send")
    assert (r.status_code, r.json()["code"]) == (400, "already_verified")
    assert mail.outbox == []


@pytest.mark.django_db
def test_send_failure_is_502_email_send_failed(settings, caplog):
    c = APIClient()
    sign_up(c)
    settings.EMAIL_BACKEND = "tests.email_stubs.FailingBackend"
    r = c.post("/api/auth/verify-email/send")
    assert (r.status_code, r.json()["code"]) == (502, "email_send_failed")
    assert "verification email failed" in caplog.text


@pytest.mark.django_db
def test_register_still_201_when_email_send_fails(settings, caplog):
    settings.EMAIL_BACKEND = "tests.email_stubs.FailingBackend"
    c = APIClient()
    assert sign_up(c).status_code == 201
    assert c.get("/api/me").json()["authenticated"] is True
    assert "verification email after register failed" in caplog.text


@pytest.mark.django_db
def test_sixth_verification_send_in_an_hour_is_429():
    c = APIClient()
    sign_up(c)
    EmailRequest.objects.all().delete()
    codes = [c.post("/api/auth/verify-email/send").status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
    assert len(mail.outbox) == 1 + 5


@pytest.mark.django_db
def test_register_records_a_verify_row_and_is_never_refused_by_it():
    digest = email_hash("ann@example.com")
    for _ in range(5):
        verify_row(digest, "127.0.0.1")
    c = APIClient()
    assert sign_up(c).status_code == 201
    assert len(mail.outbox) == 1
    assert EmailRequest.objects.filter(kind="verify", email_hash=digest).count() == 6


def verify_row(digest, ip):
    from django.utils import timezone

    EmailRequest.objects.create(kind="verify", email_hash=digest, ip=ip, created_at=timezone.now())


def google_claims(email="ann@example.com", sub="sub-1"):
    return {"email": email, "sub": sub, "name": "Ann G", "email_verified": True}


@pytest.mark.django_db
def test_google_sign_in_marks_email_verified(settings, monkeypatch):
    settings.GOOGLE_CLIENT_ID = "client-id"
    monkeypatch.setattr(google, "verify_id_token", lambda token: google_claims())
    c = APIClient()
    assert c.post("/api/auth/google", {"id_token": "t"}, format="json").status_code == 200
    assert c.get("/api/me").json()["profile"]["email_verified"] is True

    # Attach to an existing email account: verified from then on.
    auth.register("bea@example.com", PASSWORD, "Bea")
    assert Profile.objects.get(user__username="bea@example.com").email_verified_at is None
    monkeypatch.setattr(
        google, "verify_id_token", lambda token: google_claims("bea@example.com", "sub-2")
    )
    assert APIClient().post("/api/auth/google", {"id_token": "t"}, format="json").status_code == 200
    assert Profile.objects.get(user__username="bea@example.com").email_verified_at is not None


@pytest.mark.django_db
def test_google_sign_in_verifies_only_the_address_google_vouched_for():
    profile = auth.register("cy@example.com", PASSWORD, "Cy")
    profile.google_sub = "sub-3"
    profile.save()
    auth.login_with_google(google_claims("cy-new@example.com", "sub-3"), allow_create=False)
    profile.refresh_from_db()
    assert profile.email_verified_at is None
    auth.login_with_google(google_claims("cy@example.com", "sub-3"), allow_create=False)
    profile.refresh_from_db()
    assert profile.email_verified_at is not None


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_migration_marks_existing_google_profiles_verified():
    executor = MigrationExecutor(connection)
    executor.migrate([("accounts", "0005_email_verification_and_requests")])
    apps = executor.loader.project_state(
        [("accounts", "0005_email_verification_and_requests")]
    ).apps
    OldUser = apps.get_model("auth", "User")
    OldProfile = apps.get_model("accounts", "Profile")
    g = OldProfile.objects.create(
        user=OldUser.objects.create(username="g@example.com", email="g@example.com"),
        display_name="G",
        google_sub="sub-g",
    )
    e = OldProfile.objects.create(
        user=OldUser.objects.create(username="e@example.com", email="e@example.com"),
        display_name="E",
    )

    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())

    assert Profile.objects.get(pk=g.pk).email_verified_at is not None
    assert Profile.objects.get(pk=e.pk).email_verified_at is None
    Profile.objects.all().delete()
    User.objects.all().delete()
