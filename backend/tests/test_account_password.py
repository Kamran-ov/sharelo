import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from accounts.models import Profile
from accounts.services.auth import register

pytestmark = pytest.mark.django_db

User = get_user_model()
PASSWORD = "correct-horse-battery-staple"
NEW = "violet-anchor-meadow-42"


def signed_in(email="ann@example.com", password=PASSWORD):
    c = APIClient()
    r = c.post("/api/auth/login", {"email": email, "password": password}, format="json")
    assert r.status_code == 200
    return c


def change(client, current=PASSWORD, new=NEW):
    body = {"current_password": current, "new_password": new}
    return client.post("/api/account/password", body, format="json")


def is_signed_in(client) -> bool:
    return client.get("/api/me").json()["authenticated"]


@pytest.fixture
def ann():
    return register("ann@example.com", PASSWORD, "Ann")


def test_password_change_ends_other_sessions_and_keeps_this_one(ann):
    here, there = signed_in(), signed_in()
    r = change(here)
    assert (r.status_code, r.json()) == (200, {})
    assert is_signed_in(here) is True
    assert is_signed_in(there) is False
    assert (
        APIClient()
        .post("/api/auth/login", {"email": "ann@example.com", "password": NEW}, format="json")
        .status_code
        == 200
    )
    assert (
        APIClient()
        .post("/api/auth/login", {"email": "ann@example.com", "password": PASSWORD}, format="json")
        .status_code
        == 401
    )


def test_password_change_needs_the_current_password(ann):
    c = signed_in()
    r = change(c, current="not-it-at-all-123")
    assert (r.status_code, r.json()["code"]) == (400, "wrong_password")
    assert User.objects.get(pk=ann.user_id).check_password(PASSWORD)
    assert is_signed_in(c) is True


def test_weak_new_password_is_400(ann):
    r = change(signed_in(), new="123")
    assert (r.status_code, r.json()["code"]) == (400, "weak_password")
    assert User.objects.get(pk=ann.user_id).check_password(PASSWORD)


def test_google_only_account_has_no_password_to_change():
    user = User(username="g@example.com", email="g@example.com")
    user.set_unusable_password()
    user.save()
    gil = Profile.objects.create(user=user, display_name="Gil", google_sub="sub-g")
    c = APIClient()
    c.force_login(gil.user)
    r = change(c, current="")
    assert (r.status_code, r.json()["code"]) == (400, "no_password")


def test_password_change_needs_a_signed_in_profile(ann):
    r = change(APIClient())
    assert (r.status_code, r.json()["code"]) == (401, "not_authenticated")


def test_me_says_whether_the_account_has_a_password(ann):
    body = signed_in().get("/api/me").json()["profile"]
    assert (body["has_password"], body["google_linked"]) == (True, False)
