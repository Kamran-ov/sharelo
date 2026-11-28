"""Ticket 025: sign-up switch. REGISTRATION_OPEN closes sign-up; a session that opened a share
link (or holds a guest membership) may still create an account."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from accounts.models import Profile
from accounts.services import google
from ledger.models import Group, Member

pytestmark = pytest.mark.django_db

User = get_user_model()
PASSWORD = "correct-horse-battery-staple"
BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def closed(settings):
    settings.REGISTRATION_OPEN = False


@pytest.fixture
def opened(settings):
    settings.REGISTRATION_OPEN = True


@pytest.fixture
def trip(db):
    return Group.objects.create(name="Rome", currency="EUR")


def register(client, email="new@example.com"):
    body = {"email": email, "password": PASSWORD, "display_name": "New"}
    return client.post("/api/auth/register", body, format="json")


def open_share_link(client, group):
    return client.get(f"/api/join/{group.share_token}/")


def refused(response) -> bool:
    return (response.status_code, response.json()["code"]) == (403, "registration_closed")


# ---------------------------------------------------------------- register


def test_register_refused_when_registration_closed(closed):
    r = register(APIClient())
    assert refused(r), r.json()
    assert User.objects.count() == 0


def test_register_after_opening_share_link_is_allowed_while_closed(closed, trip):
    c = APIClient()
    assert open_share_link(c, trip).status_code == 200

    r = register(c)

    assert r.status_code == 201, r.json()
    assert Profile.objects.filter(user__username="new@example.com").exists()


def test_register_allowed_when_registration_open(opened):
    assert register(APIClient()).status_code == 201


def test_register_allowed_for_a_guest_session(closed, trip):
    c = APIClient()
    joined = c.post(f"/api/join/{trip.share_token}/", {"display_name": "Gus"}, format="json")
    assert joined.status_code == 200
    # A guest session has its membership, not necessarily a fresh preview, in the session.
    session = c.session
    session.pop("invite_group_ids", None)
    session.save()

    r = register(c)

    assert r.status_code == 201, r.json()
    profile = Profile.objects.get(user__username="new@example.com")
    assert Member.objects.get(id=joined.json()["member_id"]).profile == profile


def test_invite_for_a_group_that_no_longer_exists_does_not_allow_register(closed, trip):
    c = APIClient()
    open_share_link(c, trip)
    Group.objects.filter(pk=trip.pk).delete()

    assert refused(register(c))


def test_join_preview_with_unknown_token_records_no_invite(closed):
    c = APIClient()
    assert c.get("/api/join/no-such-token/").status_code == 404
    assert refused(register(c))


def test_closed_registration_does_not_reveal_taken_email(closed):
    User.objects.create_user(username="taken@example.com", email="taken@example.com")
    assert refused(register(APIClient(), email="taken@example.com"))


def test_taken_email_is_reported_when_open(opened):
    User.objects.create_user(username="taken@example.com", email="taken@example.com")
    r = register(APIClient(), email="taken@example.com")
    assert (r.status_code, r.json()["code"]) == (400, "email_taken")


def test_email_login_works_while_registration_closed(closed):
    User.objects.create_user(username="ann@example.com", email="ann@example.com", password=PASSWORD)
    r = APIClient().post(
        "/api/auth/login", {"email": "ann@example.com", "password": PASSWORD}, format="json"
    )
    assert r.status_code == 200


# ---------------------------------------------------------------- Google


@pytest.fixture
def google_claims(settings, monkeypatch):
    settings.GOOGLE_CLIENT_ID = "client-id"
    value = {"email": "g@example.com", "sub": "sub-g", "name": "G", "email_verified": True}
    monkeypatch.setattr(google, "verify_id_token", lambda token: value)
    return value


def google_post(client):
    return client.post("/api/auth/google", {"id_token": "tok"}, format="json")


def test_google_new_user_refused_when_registration_closed(closed, google_claims):
    assert refused(google_post(APIClient()))
    assert User.objects.count() == 0


def test_google_new_user_allowed_after_opening_share_link(closed, google_claims, trip):
    c = APIClient()
    open_share_link(c, trip)
    assert google_post(c).status_code == 200
    assert Profile.objects.get(google_sub="sub-g").user.username == "g@example.com"


def test_google_new_user_allowed_when_open(opened, google_claims):
    assert google_post(APIClient()).status_code == 200
    assert Profile.objects.filter(google_sub="sub-g").exists()


def test_google_existing_user_signs_in_while_closed(closed, google_claims):
    user = User.objects.create_user(username="other@example.com", email="other@example.com")
    Profile.objects.create(user=user, display_name="G", google_sub="sub-g")
    assert google_post(APIClient()).status_code == 200


def test_google_existing_email_account_signs_in_while_closed(closed, google_claims):
    user = User.objects.create_user(username="g@example.com", email="g@example.com")
    Profile.objects.create(user=user, display_name="G")

    assert google_post(APIClient()).status_code == 200
    assert Profile.objects.get(user=user).google_sub == "sub-g"


# ---------------------------------------------------------------- /api/me


def test_me_reports_registration_state(settings, trip):
    settings.REGISTRATION_OPEN = False
    c = APIClient()
    me = c.get("/api/me").json()
    assert (me["registration_open"], me["can_register"]) == (False, False)

    open_share_link(c, trip)
    me = c.get("/api/me").json()
    assert (me["registration_open"], me["can_register"]) == (False, True)

    settings.REGISTRATION_OPEN = True
    me = APIClient().get("/api/me").json()
    assert (me["registration_open"], me["can_register"]) == (True, True)


# ---------------------------------------------------------------- settings


def settings_value(env: dict[str, str]) -> subprocess.CompletedProcess:
    clean = {k: v for k, v in os.environ.items() if k not in {"E2E", "REGISTRATION_OPEN"}}
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "from django.conf import settings; print(settings.REGISTRATION_OPEN)",
        ],
        cwd=BACKEND,
        env={**clean, "DJANGO_SETTINGS_MODULE": "sharelo.settings", **env},
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_registration_closed_by_default():
    result = settings_value({})
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"


@pytest.mark.parametrize("value", ["true", "1", "TRUE"])
def test_registration_open_accepts_true_values(value):
    result = settings_value({"REGISTRATION_OPEN": value})
    assert result.stdout.strip() == "True", result.stderr


def test_registration_open_rejects_unknown_value():
    result = settings_value({"REGISTRATION_OPEN": "ture"})
    assert result.returncode != 0
    assert "REGISTRATION_OPEN" in result.stderr
