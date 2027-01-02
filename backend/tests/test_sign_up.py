"""075: sign-up answers the same for every address and continues with a link in a mail (ADR 033)."""

import datetime
import re

import pytest
import time_machine
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import MD5PasswordHasher
from django.core import mail, signing
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import EmailRequest, Profile
from accounts.services import auth
from ledger.models import Member
from ledger.services import groups
from sharelo.logs import redact
from tests.test_api_claim import claim, flat, session_ids  # noqa: F401  (flat is a fixture)

pytestmark = pytest.mark.django_db

User = get_user_model()
PASSWORD = "correct-horse-battery-9"  # noqa: S105
OTHER_PASSWORD = "violet-anchor-meadow-42"  # noqa: S105
FREE, TAKEN = "new@example.com", "taken@example.com"
LINK = re.compile(r"https?://[^/\s]+/sign-up/(\S+)")
EMAIL_TAKEN_SUBJECT = "This address already has a Sharelo account"
SIGN_UP_SUBJECT = "Finish creating your Sharelo account"


@pytest.fixture(autouse=True)
def email_on(settings):
    settings.EMAIL_ENABLED = True


@pytest.fixture
def taken():
    return auth.register(TAKEN, PASSWORD, "Tina")


def ask(client=None, email=FREE, name="Nina", **extra):
    cache.clear()  # the 10-a-minute limit per visitor is not under test here
    body = {"email": email, "display_name": name} | extra
    return (client or APIClient()).post("/api/auth/sign-up", body, format="json")


def token_for(email=FREE) -> str:
    message = [m for m in mail.outbox if m.to == [email]][-1]
    return LINK.search(message.body).group(1)


def finish(token, client=None, password=PASSWORD):
    cache.clear()
    body = {"token": token, "password": password}
    return (client or APIClient()).post("/api/auth/sign-up/confirm", body, format="json")


def code(r):
    return r.status_code, r.json()["code"]


def invited(group):
    c = APIClient()
    assert c.get(f"/api/join/{group.share_token}/").status_code == 200
    return c


def guest_of(group, member):
    c = APIClient()
    assert claim(c, group, member.id).status_code == 200
    return c


# ---- KEY 1: the same answer and the same work ----


def _sql(queries) -> list[str]:
    out = []
    for q in queries:
        text = re.sub(r'"s\d+_x\d+"', '"savepoint"', q["sql"])
        out.append(re.sub(r"\b\d+\b", "?", re.sub(r"'(?:[^']|'')*'", "?", text)))
    return out


def _record(client, email, monkeypatch) -> dict:
    """Everything somebody could see or measure, in one value."""
    handed, hashed = [], []
    encode = MD5PasswordHasher.encode
    monkeypatch.setattr(
        MD5PasswordHasher, "encode", lambda self, *a, **k: hashed.append(1) or encode(self, *a, **k)
    )
    monkeypatch.setattr("accounts.services.sign_up.after_answer", handed.append)
    users, outbox = User.objects.count(), len(mail.outbox)
    with CaptureQueriesContext(connection) as queries:
        r = ask(client, email)
    sent_during_the_request = len(mail.outbox) - outbox
    for work in handed:
        work()
    monkeypatch.undo()
    return {
        "status": r.status_code,
        "body": r.content,
        "headers": sorted(r.headers),
        "cookies": sorted(r.cookies),
        "sql": _sql(queries.captured_queries),
        "sent during the request": sent_during_the_request,
        "mails after it": len(mail.outbox) - outbox,
        "passwords hashed": len(hashed),
        "new users": User.objects.count() - users,
    }


@pytest.mark.parametrize("who", ["anybody", "invited", "guest"])
def test_sign_up_answers_and_works_the_same_for_a_free_and_a_taken_address(
    who,
    flat,  # noqa: F811
    taken,
    monkeypatch,
):
    group, janet, _ = flat
    client = {"anybody": APIClient, "invited": lambda: invited(group)}.get(
        who, lambda: guest_of(group, janet)
    )()

    free = _record(client, FREE, monkeypatch)
    used = _record(client, TAKEN, monkeypatch)

    assert used == free
    assert (free["status"], free["body"]) == (200, b"{}")
    assert (free["mails after it"], free["sent during the request"]) == (1, 0)
    assert (free["new users"], free["passwords hashed"]) == (0, 0)


def test_each_inbox_gets_its_own_mail(taken):
    ask(email=FREE)
    ask(email="Taken@Example.com")
    new, old = mail.outbox
    assert (new.to, new.subject) == ([FREE], SIGN_UP_SUBJECT)
    assert LINK.search(new.body)
    assert (old.to, old.subject) == ([TAKEN], EMAIL_TAKEN_SUBJECT)
    assert "/sign-up/" not in old.body + old.alternatives[0][0]
    assert "http://testserver/login" in old.body


# ---- KEY 5: only the owner of the inbox chooses the password ----


@pytest.mark.parametrize("route", ["sign-up", "register"])
def test_nobody_can_choose_the_password_of_somebody_elses_address(route):
    def sign_in(password):
        body = {"email": FREE, "password": password}
        return APIClient().post("/api/auth/login", body, format="json").status_code

    stranger = {"email": FREE, "display_name": "Nina", "password": OTHER_PASSWORD}
    APIClient().post(f"/api/auth/{route}", stranger, format="json")
    assert sign_in(OTHER_PASSWORD) == 401  # before the owner does anything

    ask(email=FREE)
    assert finish(token_for(FREE)).status_code == 201
    assert sign_in(OTHER_PASSWORD) == 401
    assert sign_in(PASSWORD) == 200


# ---- KEY 4: a used link gives nothing back ----


def test_a_used_link_never_brings_a_guest_name_back_after_the_account_was_deleted(flat):  # noqa: F811
    group, janet, _ = flat
    phone = guest_of(group, janet)
    ask(phone)
    token = token_for()
    laptop = APIClient()
    assert finish(token, laptop).status_code == 201
    janet.refresh_from_db()
    assert janet.profile.user.email == FREE  # the companion: the first click takes the name over
    assert laptop.get(f"/api/groups/{group.id}/").json()["my_member_id"] == janet.id

    body = {"confirm": "delete", "password": PASSWORD, "solo_group_ids": []}
    assert laptop.post("/api/account/delete", body, format="json").status_code == 200

    assert phone.get(f"/api/groups/{group.id}/").status_code == 404
    again = APIClient()
    r = finish(token, again)
    assert r.status_code == 201
    janet.refresh_from_db()
    assert janet.profile is None
    assert not Member.objects.filter(profile__user__email=FREE).exists()
    assert again.get(f"/api/groups/{group.id}/").status_code == 404


# ---- limits ----


@pytest.mark.parametrize("email", [FREE, TAKEN])
def test_the_6th_sign_up_mail_in_an_hour_is_refused_for_both_kinds_of_address(taken, email):
    answers = [ask(email=email) for _ in range(6)]
    assert [r.status_code for r in answers] == [200] * 5 + [429]
    assert answers[-1].json()["code"] == "throttled"
    assert len(mail.outbox) == 5
    # Its own budget: the reset still works, and nothing was taken from the verify mails.
    assert set(EmailRequest.objects.values_list("kind", flat=True)) == {"signup"}
    r = APIClient().post("/api/auth/password-reset", {"email": email}, format="json")
    assert r.status_code == 200
    with time_machine.travel(timezone.now() + datetime.timedelta(minutes=61)):
        assert ask(email=email).status_code == 200


# ---- who may ----


def test_a_closed_server_refuses_before_it_reads_the_address(flat, taken, settings):  # noqa: F811
    settings.REGISTRATION_OPEN = False
    group, janet, _ = flat
    for email in (FREE, TAKEN, "not-an-address"):
        assert code(ask(email=email)) == (403, "registration_closed")
    assert mail.outbox == [] and not EmailRequest.objects.exists()
    assert ask(invited(group)).status_code == 200
    assert ask(guest_of(group, janet)).status_code == 200


def test_closing_sign_up_stops_links_already_sent(flat, settings):  # noqa: F811
    group, janet, _ = flat
    ask(email=FREE)
    ask(invited(group), "invited@example.com")
    ask(guest_of(group, janet), "guest@example.com")
    settings.REGISTRATION_OPEN = False
    assert code(finish(token_for(FREE))) == (403, "registration_closed")
    assert not User.objects.filter(username=FREE).exists()
    assert finish(token_for("invited@example.com")).status_code == 201
    assert finish(token_for("guest@example.com")).status_code == 201


def test_a_replaced_share_link_no_longer_carries_an_invitation(flat, settings):  # noqa: F811
    group, *_ = flat
    settings.REGISTRATION_OPEN = False
    ask(invited(group))
    groups.replace_share_link(group)
    assert code(finish(token_for())) == (403, "registration_closed")
    settings.REGISTRATION_OPEN = True
    assert finish(token_for()).json()["join_token"] is None


# ---- the link ----


def test_a_changed_or_24_hour_old_link_is_refused():
    ask()
    token = token_for()
    now = timezone.now()
    for bad in (token[:-1] + ("a" if token[-1] != "a" else "b"), "", "x:y:z"):
        assert code(finish(bad)) == (400, "sign_up_link_invalid")
    other = signing.dumps({"e": FREE, "n": "N", "j": None, "g": []}, salt="sharelo.verify-email")
    assert code(finish(other)) == (400, "sign_up_link_invalid")
    with time_machine.travel(now + datetime.timedelta(hours=24, minutes=1)):
        assert code(finish(token)) == (400, "sign_up_link_invalid")
    assert not User.objects.exists()
    with time_machine.travel(now + datetime.timedelta(hours=23, minutes=59)):
        assert finish(token).status_code == 201


def test_a_weak_password_keeps_the_link_usable():
    ask()
    assert code(finish(token_for(), password="12345678")) == (400, "weak_password")
    assert not User.objects.exists()
    assert finish(token_for()).status_code == 201


def test_two_confirms_make_one_account():
    ask()
    ask()
    first, second = (LINK.search(m.body).group(1) for m in mail.outbox)
    assert finish(first).status_code == 201
    for token in (first, second):
        r = finish(token, password=OTHER_PASSWORD)
        assert code(r) == (400, "email_taken")
        assert "Sign in." in r.json()["detail"]
    assert User.objects.get().check_password(PASSWORD)


def test_a_confirm_that_loses_the_race_says_taken_and_keeps_the_name_free(flat, monkeypatch):  # noqa: F811
    """The address gets its account between the check and the insert."""
    group, janet, _ = flat
    ask(guest_of(group, janet))
    auth.register(FREE, OTHER_PASSWORD, "First")
    monkeypatch.setattr("accounts.services.auth.is_taken", lambda email: False)
    assert code(finish(token_for())) == (400, "email_taken")
    janet.refresh_from_db()
    assert janet.profile is None


# ---- what the link carries ----


def test_a_guest_keeps_the_name_when_the_link_opens_elsewhere(flat):  # noqa: F811
    group, janet, _ = flat
    phone, laptop = guest_of(group, janet), APIClient()
    ask(phone)
    r = finish(token_for(), laptop)
    assert r.json()["group_id"] == group.id and r.json()["join_token"] is None
    assert laptop.get(f"/api/groups/{group.id}/").json()["my_member_id"] == janet.id
    assert session_ids(phone) == []
    assert phone.get(f"/api/groups/{group.id}/").status_code == 404
    # The phone signs in with the password chosen on the laptop.
    body = {"email": FREE, "password": PASSWORD}
    assert phone.post("/api/auth/login", body, format="json").status_code == 200
    assert phone.get(f"/api/groups/{group.id}/").json()["my_member_id"] == janet.id


def test_a_guest_keeps_the_name_when_the_link_opens_in_the_same_browser(flat):  # noqa: F811
    group, janet, _ = flat
    phone = guest_of(group, janet)
    ask(phone)
    r = finish(token_for(), phone)
    assert r.json()["me"]["guest_memberships"] == [] == r.json()["me"]["guest_refused"]
    assert phone.get(f"/api/groups/{group.id}/").json()["my_member_id"] == janet.id


def test_a_name_given_back_and_taken_by_somebody_else_does_not_come_along(flat):  # noqa: F811
    group, janet, _ = flat
    phone = guest_of(group, janet)
    ask(phone)
    phone.post("/api/auth/logout")
    somebody = guest_of(group, janet)
    r = finish(token_for())
    assert (r.status_code, r.json()["group_id"]) == (201, None)
    janet.refresh_from_db()
    assert janet.profile is None
    assert somebody.get(f"/api/groups/{group.id}/").status_code == 200


def test_a_name_whose_access_ended_does_not_come_along(flat, world):  # noqa: F811
    group, janet, _ = flat
    ask(guest_of(group, janet))
    r = world.login(world.a).post(f"/api/groups/{group.id}/members/{janet.id}/end-access")
    assert r.status_code == 200
    assert finish(token_for()).status_code == 201
    janet.refresh_from_db()
    assert janet.profile is None


def test_where_the_person_lands(flat):  # noqa: F811
    group, janet, nora = flat

    def land(client, email):
        ask(client, email)
        body = finish(token_for(email)).json()
        return body["group_id"], body["join_token"]

    assert land(APIClient(), "a1@example.com") == (None, None)
    assert land(invited(group), "a2@example.com") == (None, group.share_token)
    # Opened the link and took a name.
    both = invited(group)
    claim(both, group, janet.id)
    assert land(both, "a3@example.com") == (group.id, None)
    # Holds a name, and no invitation.
    assert land(guest_of(group, nora), "a4@example.com") == (group.id, None)


def test_a_name_taken_after_asking_leads_to_the_group_not_the_join_page(flat):  # noqa: F811
    group, janet, _ = flat
    c = invited(group)
    ask(c)
    claim(c, group, janet.id)
    r = finish(token_for(), c)
    assert (r.json()["group_id"], r.json()["join_token"]) == (group.id, None)


# ---- the account and the mails ----


def test_the_new_account_is_verified_and_gets_no_second_mail():
    ask(email=" New@Example.com ", name="  Nina ")
    c = APIClient()
    r = finish(token_for(), c)
    assert r.json()["me"] == c.get("/api/me").json()
    profile = Profile.objects.get()
    assert (profile.user.email, profile.display_name) == (FREE, "Nina")
    assert profile.email_verified_at is not None
    assert len(mail.outbox) == 1


def test_a_failed_mail_changes_nothing_in_the_answer(taken, monkeypatch, caplog):
    def down(self, *a, **k):
        raise OSError("brevo is down")

    monkeypatch.setattr("django.core.mail.EmailMultiAlternatives.send", down)
    free, used = ask(email=FREE), ask(email=TAKEN)
    assert (free.status_code, free.content) == (used.status_code, used.content) == (200, b"{}")
    assert caplog.text.count("sign-up email failed") == 2


def test_the_typed_name_is_not_in_the_mail():
    ask(name="Win a prize at evil.example")
    (message,) = mail.outbox
    assert "evil.example" not in message.subject + message.body + message.alternatives[0][0]


def test_a_missing_name_or_a_wrong_address_is_refused():
    assert code(ask(name=" ")) == (400, "invalid_display_name")
    assert code(ask(email="nope")) == (400, "invalid_email")
    assert ask().status_code == 200


LEAK = re.compile(r"(?<!/auth)/sign-up/(?!\[hidden\])")  # production check 5 in docs/ops.md


def test_the_sign_up_link_is_hidden_in_logs():
    ask()
    page, api = f"GET /sign-up/{token_for()}", "POST /api/auth/sign-up/confirm"
    assert redact(page) == "GET /sign-up/[hidden]"
    assert redact(api) == api
    assert LEAK.search(page)
    assert not LEAK.search(redact(page)) and not LEAK.search(api)


@pytest.mark.reads_docs
def test_the_runbook_searches_logs_with_the_tested_pattern():
    from tests.source_scan import BACKEND

    assert LEAK.pattern in (BACKEND.parent / "docs" / "ops.md").read_text()


# ---- email off ----


def _register(client=None, email=FREE):
    body = {"email": email, "password": PASSWORD, "display_name": "Nina"}
    return (client or APIClient()).post("/api/auth/register", body, format="json")


def test_without_email_sign_up_works_as_before(settings, taken):
    settings.EMAIL_ENABLED = False
    mail.outbox.clear()
    c = APIClient()
    assert _register(c).status_code == 201
    assert c.get("/api/me").json()["authenticated"] is True
    assert "/verify/" in mail.outbox[0].body
    assert code(_register(email=TAKEN)) == (400, "email_taken")
    assert code(ask(email="b@example.com")) == (503, "email_disabled")


def test_with_email_register_refuses_every_address_the_same(taken):
    free, used = _register(email=FREE), _register(email=TAKEN)
    assert code(free) == (400, "sign_up_by_mail")
    assert free.content == used.content
    assert User.objects.count() == 1 and mail.outbox == []
