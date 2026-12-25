"""067: limits per account, the same work for every address, and what a new password ends."""

import datetime
import threading

import pytest
import time_machine
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import PBKDF2PasswordHasher
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import EmailRequest, Profile, PushSubscription
from accounts.services import auth, email_limits, emails
from sharelo import background
from sharelo.net import rate_ident
from tests.push_stub import device
from tests.test_password_reset import link_from

pytestmark = pytest.mark.django_db

User = get_user_model()
PASSWORD = "correct-horse-battery-9"  # noqa: S105
EMAIL = "ann@example.com"


@pytest.fixture
def ann():
    return auth.register(EMAIL, PASSWORD, "Ann")


def sign_in(email=EMAIL, password="wrong", client=None, visitor=1):  # noqa: S107
    """Each attempt from its own address: the limit under test is the account's, not theirs."""
    cache.clear()
    return (client or APIClient()).post(
        "/api/auth/login",
        {"email": email, "password": password},
        format="json",
        REMOTE_ADDR=f"10.0.{visitor // 250}.{visitor % 250 + 1}",
    )


def admin_sign_in(email=EMAIL, password="wrong", visitor=1):  # noqa: S107
    cache.clear()
    return Client().post(
        "/admin/login/",
        {"username": email, "password": password},
        REMOTE_ADDR=f"10.1.0.{visitor}",
    )


# ---- 20 wrong passwords an hour per account ----


@pytest.mark.parametrize("email", [EMAIL, "nobody@example.com"])
def test_the_21st_wrong_password_is_429_for_known_and_unknown_addresses(ann, email):
    codes = [sign_in(email, visitor=n).status_code for n in range(21)]
    assert codes == [401] * 20 + [429]


def test_a_limited_account_refuses_the_right_password_for_an_hour_and_nobody_else(ann):
    auth.register("bea@example.com", PASSWORD, "Bea")
    for n in range(20):
        sign_in(visitor=n)
    refused = sign_in(password=PASSWORD)
    assert (refused.status_code, refused.json()["code"]) == (429, "throttled")
    assert sign_in("bea@example.com", PASSWORD).status_code == 200
    with time_machine.travel(timezone.now() + datetime.timedelta(minutes=61)):
        assert sign_in(password=PASSWORD).status_code == 200


def test_a_right_password_counts_nothing(ann):
    for n in range(25):
        assert sign_in(password=PASSWORD, visitor=n).status_code == 200
    assert not EmailRequest.objects.filter(kind="login").exists()


def test_google_and_reset_work_while_the_password_is_limited(ann, monkeypatch, settings):
    settings.GOOGLE_CLIENT_ID = "client-id"
    claims = {"email": EMAIL, "sub": "s", "name": "Ann", "email_verified": True}
    monkeypatch.setattr("accounts.services.google.verify_id_token", lambda token: claims)
    for n in range(20):
        sign_in(visitor=n)
    c = APIClient()
    assert c.post("/api/auth/google", {"id_token": "x"}, format="json").status_code == 200
    r = APIClient().post("/api/auth/password-reset", {"email": EMAIL}, format="json")
    assert (r.status_code, len(mail.outbox)) == (200, 1)


def test_wrong_passwords_in_account_count_too(ann):
    c = APIClient()
    c.force_login(ann.user)
    body = {"current_password": "wrong", "new_password": "another-horse-77"}
    codes = []
    for _ in range(21):
        cache.clear()
        codes.append(c.post("/api/account/password", body, format="json").status_code)
    assert codes == [400] * 20 + [429]


# ---- the admin door ----


@pytest.fixture
def boss():
    profile = auth.register("boss@example.com", PASSWORD, "Boss")
    User.objects.filter(pk=profile.user_id).update(is_staff=True, is_superuser=True)
    return profile


def test_admin_sign_in_shares_the_account_limit(boss):
    codes = [admin_sign_in("boss@example.com", visitor=n + 1).status_code for n in range(21)]
    assert codes == [200] * 20 + [429]
    assert admin_sign_in("boss@example.com", PASSWORD).status_code == 429
    assert sign_in("boss@example.com", PASSWORD).status_code == 429


def test_admin_sign_in_shares_the_visitor_limit():
    c = Client()
    body = {"username": "x@example.com", "password": "wrong"}
    codes = [c.post("/admin/login/", body).status_code for _ in range(11)]
    assert codes == [200] * 10 + [429]


def test_admin_sign_in_works_with_the_right_password(boss):
    assert admin_sign_in("boss@example.com", PASSWORD).status_code == 302
    assert Client().get("/admin/login/").status_code == 200


# ---- per visitor ----


def test_two_addresses_of_one_ipv6_network_share_a_limit():
    def attempt(ip):
        return APIClient().post(
            "/api/auth/login", {"email": "x@y.zz", "password": "p"}, format="json", REMOTE_ADDR=ip
        )

    codes = [attempt(f"2001:db8:1:2::{n:x}").status_code for n in range(1, 12)]
    assert codes == [401] * 10 + [429]
    assert attempt("2001:db8:1:3::1").status_code == 401


def test_rate_ident_keeps_ipv4_and_odd_values():
    assert rate_ident("203.0.113.7") == "203.0.113.7"
    assert rate_ident("::ffff:203.0.113.7") == "203.0.113.7"
    assert rate_ident("") == ""


def test_the_31st_look_or_claim_in_a_minute_is_429(world):
    c = APIClient()
    url = f"/api/join/{world.rome.share_token}/"
    codes = [c.post(f"{url}claim", {"member_id": 0}, format="json").status_code for _ in range(29)]
    assert set(codes) == {404}
    assert c.get(url).status_code == 200
    assert c.get(url).status_code == 429
    assert c.post(f"{url}claim", {"member_id": 0}, format="json").status_code == 429


# ---- rows: how long, and what is stored ----


def test_rows_go_after_an_hour_with_the_next_attempt_and_with_run_daily(ann, monkeypatch):
    from ledger.management.commands import run_daily

    monkeypatch.setattr(run_daily, "fetch_ecb_rates", lambda: 0)
    now = timezone.now()

    def old_and_young():
        EmailRequest.objects.all().delete()
        for minutes in (61, 30):
            EmailRequest.objects.create(
                kind="login",
                email_hash="x" * 64,
                created_at=now - datetime.timedelta(minutes=minutes),
            )

    old_and_young()
    sign_in()
    assert EmailRequest.objects.count() == 2  # the young one and this attempt
    old_and_young()
    call_command("run_daily", stdout=open("/dev/null", "w"))  # noqa: SIM115
    assert EmailRequest.objects.count() == 1


def test_the_stored_address_is_keyed_not_a_plain_hash(ann, settings):
    import hashlib

    sign_in()
    stored = EmailRequest.objects.get(kind="login").email_hash
    assert stored != hashlib.sha256(EMAIL.encode()).hexdigest()
    assert stored == email_limits.email_hash(EMAIL)
    settings.SECRET_KEY = "another-key"  # noqa: S105
    assert stored != email_limits.email_hash(EMAIL)


# ---- the same work for every address ----


def test_sign_in_hashes_once_for_known_and_unknown_addresses(ann, monkeypatch, settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.PBKDF2PasswordHasher"]
    monkeypatch.setattr(PBKDF2PasswordHasher, "iterations", 10)
    ann.user.set_password(PASSWORD)
    ann.user.save()
    runs = []
    encode = PBKDF2PasswordHasher.encode
    monkeypatch.setattr(
        PBKDF2PasswordHasher,
        "encode",
        lambda self, *a, **k: runs.append(1) or encode(self, *a, **k),
    )
    counts = []
    for email in (EMAIL, "nobody@example.com"):
        runs.clear()
        assert sign_in(email).status_code == 401
        counts.append(len(runs))
    assert counts == [1, 1]


def test_reset_limit_is_the_same_for_known_and_unknown_addresses(ann):
    seen = {}
    for n, email in enumerate((EMAIL, "nobody@example.com")):
        EmailRequest.objects.all().delete()

        def ask(email=email, n=n):
            cache.clear()
            r = APIClient().post(
                "/api/auth/password-reset",
                {"email": email},
                format="json",
                REMOTE_ADDR=f"10.2.{n}.1",
            )
            return r.status_code, r.content

        answers = [ask() for _ in range(6)]
        rows = EmailRequest.objects.filter(kind="reset").count()
        with time_machine.travel(timezone.now() + datetime.timedelta(minutes=61)):
            later = ask()
        seen[email] = (answers, rows, later)
    assert seen[EMAIL] == seen["nobody@example.com"]
    answers, rows, later = seen[EMAIL]
    assert [code for code, _ in answers] == [200] * 5 + [429]
    assert (rows, later[0]) == (5, 200)


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_reset_answers_before_the_mail_is_sent(settings, monkeypatch):
    settings.WORK_AFTER_ANSWER = True
    auth.register(EMAIL, PASSWORD, "Ann")
    mail.outbox.clear()
    threads: list[threading.Thread] = []
    spawn = background._spawn
    monkeypatch.setattr(background, "_spawn", lambda work: threads.append(spawn(work)))
    let_go = threading.Event()
    real = emails.reset_message

    def slow(*args):
        message = real(*args)
        send = message.send
        message.send = lambda: let_go.wait(30) and send()
        return message

    monkeypatch.setattr(emails, "reset_message", slow)
    r = APIClient().post("/api/auth/password-reset", {"email": EMAIL}, format="json")
    assert r.status_code == 200
    assert (len(threads), threads[0].is_alive(), mail.outbox) == (1, True, [])
    let_go.set()
    threads[0].join(30)
    assert not threads[0].is_alive()
    assert [m.to for m in mail.outbox] == [[EMAIL]]
    # Nobody to write to: no thread either, and the same answer.
    again = APIClient().post(
        "/api/auth/password-reset", {"email": "nobody@example.com"}, format="json"
    )
    assert (again.status_code, again.content, len(threads)) == (200, r.content, 1)


# ---- an unverified account and Google ----


@pytest.fixture
def google(settings, monkeypatch):
    settings.GOOGLE_CLIENT_ID = "client-id"
    claims = {"email": EMAIL, "sub": "sub-1", "name": "Ann", "email_verified": True}
    monkeypatch.setattr("accounts.services.google.verify_id_token", lambda token: claims)

    def call():
        c = APIClient()
        return c, c.post("/api/auth/google", {"id_token": "x"}, format="json")

    return call


def test_google_ends_the_password_sessions_and_devices_of_an_unverified_account(ann, google):
    """Somebody registered this address before its owner came (finding 1)."""
    first = APIClient()
    assert sign_in(password=PASSWORD, client=first).status_code == 200
    device(ann, "their-phone")
    owner, r = google()
    assert (r.status_code, r.json()["profile"]["has_password"]) == (200, False)
    assert owner.get("/api/me").json()["authenticated"] is True
    assert first.get("/api/me").json()["authenticated"] is False
    assert sign_in(password=PASSWORD).status_code == 401
    assert not PushSubscription.objects.filter(profile=ann).exists()


def test_google_keeps_the_password_sessions_and_devices_of_a_verified_account(ann, google):
    Profile.objects.filter(pk=ann.pk).update(email_verified_at=timezone.now())
    first = APIClient()
    sign_in(password=PASSWORD, client=first)
    device(ann, "my-phone")
    _, r = google()
    assert r.json()["profile"]["has_password"] is True
    assert first.get("/api/me").json()["authenticated"] is True
    assert sign_in(password=PASSWORD).status_code == 200
    assert PushSubscription.objects.filter(profile=ann).count() == 1


def reset(password="a-new-horse-7731"):  # noqa: S107
    mail.outbox.clear()
    APIClient().post("/api/auth/password-reset", {"email": EMAIL}, format="json")
    _, uid, token = link_from(mail.outbox[0])
    r = APIClient().post(
        "/api/auth/password-reset/confirm",
        {"uid": uid, "token": token, "new_password": password},
        format="json",
    )
    assert r.status_code == 200, r.content


def test_a_finished_reset_verifies_the_address_so_google_keeps_the_password(ann, google):
    reset("a-new-horse-7731")
    ann.refresh_from_db()
    assert ann.email_verified_at is not None
    google()
    assert sign_in(password="a-new-horse-7731").status_code == 200


# ---- what a new password ends ----


def change_password(profile, new="a-new-horse-7731"):
    c = APIClient()
    c.force_login(profile.user)
    body = {"current_password": PASSWORD, "new_password": new}
    assert c.post("/api/account/password", body, format="json").status_code == 200


@pytest.mark.parametrize("how", ["reset", "change"])
def test_a_new_password_ends_the_persons_devices_only(ann, how):
    bea = auth.register("bea@example.com", PASSWORD, "Bea")
    device(ann, "ann-phone")
    device(bea, "bea-phone")
    reset() if how == "reset" else change_password(ann)
    assert list(PushSubscription.objects.values_list("profile_id", flat=True)) == [bea.id]


@pytest.mark.parametrize("how", ["reset", "change", None])
def test_a_change_email_link_ends_with_the_password_it_was_asked_with(ann, how):
    c = APIClient()
    c.force_login(ann.user)
    mail.outbox.clear()
    body = {"new_email": "thief@example.com", "password": PASSWORD}
    assert c.post("/api/account/email", body, format="json").status_code == 200
    token = mail.outbox[0].body.split("/confirm-email/")[1].split()[0]
    if how == "reset":
        reset()
    elif how == "change":
        change_password(ann)
    r = APIClient().post("/api/auth/email-change/confirm", {"token": token}, format="json")
    ann.user.refresh_from_db()
    if how is None:
        assert (r.status_code, ann.user.email) == (200, "thief@example.com")
    else:
        assert (r.status_code, r.json()["code"]) == (400, "email_change_link_invalid")
        assert ann.user.email == EMAIL
