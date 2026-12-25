import datetime
import re

import pytest
from django.contrib.auth import get_user_model
from django.core import mail, signing
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import EmailRequest, Profile
from accounts.services import account, verification
from accounts.services.auth import register

pytestmark = pytest.mark.django_db

User = get_user_model()
PASSWORD = "correct-horse-battery-staple"
LINK = re.compile(r"https?://[^\s\"<]+/confirm-email/([^\s\"<]+)")


@pytest.fixture
def ann():
    profile = register("ann@example.com", PASSWORD, "Ann")
    mail.outbox.clear()
    return profile


def client_for(profile):
    c = APIClient()
    c.force_login(profile.user)
    return c


def ask(client, new_email, password=PASSWORD):
    body = {"new_email": new_email, "password": password}
    return client.post("/api/account/email", body, format="json")


def confirm(client, token):
    return client.post("/api/auth/email-change/confirm", {"token": token}, format="json")


def token_from(message):
    return LINK.search(message.body).group(1)


def login(email, password=PASSWORD):
    body = {"email": email, "password": password}
    return APIClient().post("/api/auth/login", body, format="json")


def test_email_change_link_applies_once_and_a_reused_link_is_400(ann):
    assert ask(client_for(ann), "ann.new@example.com").status_code == 200
    token = token_from(mail.outbox[-1])
    r = confirm(APIClient(), token)
    assert (r.status_code, r.json()) == (200, {"email": "ann.new@example.com"})
    user = User.objects.get(pk=ann.user_id)
    assert (user.username, user.email) == ("ann.new@example.com", "ann.new@example.com")
    assert login("ann.new@example.com").status_code == 200
    assert login("ann@example.com").status_code == 401

    again = confirm(APIClient(), token)
    assert (again.status_code, again.json().get("code")) == (400, "email_change_link_invalid")
    assert User.objects.get(pk=ann.user_id).email == "ann.new@example.com"


def test_email_change_link_is_dead_after_a_round_trip(ann):
    """A→B applied, then B→A applied: the first link's old address matches again, the stamp
    does not."""
    ask(client_for(ann), "b@example.com")
    first = token_from(mail.outbox[-1])
    assert confirm(APIClient(), first).status_code == 200
    ann.refresh_from_db()
    ask(client_for(ann), "ann@example.com")
    assert confirm(APIClient(), token_from(mail.outbox[-1])).status_code == 200
    assert User.objects.get(pk=ann.user_id).email == "ann@example.com"
    r = confirm(APIClient(), first)
    assert (r.status_code, r.json()["code"]) == (400, "email_change_link_invalid")
    assert User.objects.get(pk=ann.user_id).email == "ann@example.com"


def test_email_change_link_older_than_an_hour_is_400(ann, monkeypatch):
    ask(client_for(ann), "ann.new@example.com")
    token = token_from(mail.outbox[-1])
    later = datetime.datetime.now().timestamp() + account.CHANGE_MAX_AGE_SECONDS + 1
    monkeypatch.setattr("django.core.signing.time.time", lambda: later)
    r = confirm(APIClient(), token)
    assert (r.status_code, r.json()["code"]) == (400, "email_change_link_invalid")
    assert User.objects.get(pk=ann.user_id).email == "ann@example.com"


def test_email_change_link_just_under_an_hour_applies(ann, monkeypatch):
    ask(client_for(ann), "ann.new@example.com")
    token = token_from(mail.outbox[-1])
    later = datetime.datetime.now().timestamp() + account.CHANGE_MAX_AGE_SECONDS - 5
    monkeypatch.setattr("django.core.signing.time.time", lambda: later)
    assert confirm(APIClient(), token).status_code == 200


def test_email_change_link_goes_to_the_new_address_and_the_notice_to_the_old(
    ann, django_capture_on_commit_callbacks
):
    ask(client_for(ann), "ann.new@example.com")
    assert [m.to for m in mail.outbox] == [["ann.new@example.com"]]
    assert mail.outbox[0].subject == "Confirm your new email for Sharelo"
    with django_capture_on_commit_callbacks(execute=True):
        confirm(APIClient(), token_from(mail.outbox[0]))
    assert [m.to for m in mail.outbox] == [["ann.new@example.com"], ["ann@example.com"]]
    notice = mail.outbox[1]
    assert notice.subject == "Your Sharelo email was changed"
    assert "ann.new@example.com" in notice.body
    assert "/reset/" not in notice.body and "/confirm-email/" not in notice.body


def test_applied_change_marks_the_new_address_verified(ann):
    assert ann.email_verified_at is None
    ask(client_for(ann), "ann.new@example.com")
    confirm(APIClient(), token_from(mail.outbox[-1]))
    assert Profile.objects.get(pk=ann.pk).email_verified_at is not None


def test_email_change_needs_the_current_password(ann):
    r = ask(client_for(ann), "ann.new@example.com", password="not-my-password")
    assert (r.status_code, r.json()["code"]) == (400, "wrong_password")
    assert mail.outbox == []


def test_email_change_refuses_the_same_address_in_another_case(ann):
    r = ask(client_for(ann), "ANN@example.com")
    assert (r.status_code, r.json()["code"]) == (400, "email_unchanged")


def test_email_change_needs_a_signed_in_profile(ann):
    r = ask(APIClient(), "ann.new@example.com")
    assert (r.status_code, r.json()["code"]) == (401, "not_authenticated")


def _google_only():
    user = User(username="g@example.com", email="g@example.com")
    user.set_unusable_password()
    user.save()
    return Profile.objects.create(user=user, display_name="Gil", google_sub="sub-g")


def test_google_only_account_cannot_change_email():
    gil = _google_only()
    r = ask(client_for(gil), "gil.new@example.com", password="")
    assert (r.status_code, r.json()["code"]) == (400, "google_account")
    assert mail.outbox == []


def test_google_linked_account_with_password_can_change_email(ann, monkeypatch):
    from accounts.services import auth

    ann.google_sub = "sub-ann"
    ann.save()
    ask(client_for(ann), "ann.new@example.com")
    assert confirm(APIClient(), token_from(mail.outbox[-1])).status_code == 200
    claims = {"sub": "sub-ann", "email": "ann@gmail.example", "email_verified": True}
    assert auth.login_with_google(claims, allow_create=False).pk == ann.pk


def test_taken_address_gets_a_notice_not_a_link_and_the_answer_is_the_same(ann):
    register("bea@example.com", PASSWORD, "Bea")
    mail.outbox.clear()
    taken = ask(client_for(ann), "bea@example.com")
    free = ask(client_for(ann), "free@example.com")
    assert (taken.status_code, taken.content) == (free.status_code, free.content)
    notice, link = mail.outbox
    assert notice.to == ["bea@example.com"]
    assert notice.subject == "This address already has a Sharelo account"
    assert LINK.search(notice.body) is None
    assert LINK.search(link.body) is not None


def test_address_taken_between_request_and_click_is_refused(ann):
    ask(client_for(ann), "ann.new@example.com")
    token = token_from(mail.outbox[-1])
    register("ann.new@example.com", PASSWORD, "Someone")
    r = confirm(APIClient(), token)
    assert (r.status_code, r.json()["code"]) == (400, "email_taken")
    assert User.objects.get(pk=ann.user_id).email == "ann@example.com"


def test_email_change_throttle_is_its_own_budget(ann):
    from accounts.services import email_limits

    for _ in range(5):
        email_limits.record("verify", "ann.new@example.com", "127.0.0.1")
    c = client_for(ann)
    assert ask(c, "ann.new@example.com").status_code == 200
    for _ in range(4):
        assert ask(c, "ann.new@example.com").status_code == 200
    r = ask(c, "ann.new@example.com")
    assert (r.status_code, r.json()["code"]) == (429, "throttled")
    assert EmailRequest.objects.filter(kind="change").count() == 5


def test_email_change_kills_pending_reset_and_verify_links(ann):
    from django.contrib.auth.tokens import default_token_generator

    verify_token = verification.make_token(ann)
    reset_token = default_token_generator.make_token(ann.user)
    ask(client_for(ann), "ann.new@example.com")
    confirm(APIClient(), token_from(mail.outbox[-1]))
    user = User.objects.get(pk=ann.user_id)
    assert default_token_generator.check_token(user, reset_token) is False
    r = APIClient().post("/api/auth/verify-email/confirm", {"token": verify_token}, format="json")
    assert (r.status_code, r.json()["code"]) == (400, "verify_link_invalid")


@override_settings(EMAIL_BACKEND="tests.email_stubs.FailingBackend")
def test_failed_notice_to_old_address_keeps_the_change(ann, django_capture_on_commit_callbacks):
    mark = account._password_mark(ann.user)
    token = signing.dumps(
        {"p": ann.id, "o": "ann@example.com", "n": "ann.new@example.com", "c": "", "h": mark},
        salt=account.CHANGE_SALT,
    )
    with django_capture_on_commit_callbacks(execute=True):
        r = confirm(APIClient(), token)
    assert r.status_code == 200
    assert User.objects.get(pk=ann.user_id).email == "ann.new@example.com"


def test_email_change_stamp_is_set_by_each_applied_change(ann):
    before = timezone.now()
    ask(client_for(ann), "ann.new@example.com")
    confirm(APIClient(), token_from(mail.outbox[-1]))
    assert Profile.objects.get(pk=ann.pk).email_changed_at >= before
