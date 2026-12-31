"""084: what an account with an unconfirmed address cannot do yet, the limits on sign-up, and what
happens when the operator blocks an account."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.test import Client
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient

from accounts.models import EmailRequest, OperatorSwitch, Profile, PushSubscription
from accounts.services import block, google
from accounts.services.auth import register
from ledger.errors import LedgerError
from ledger.models import Expense, Group, Member
from ledger.services import groups
from tests import limits_kit as kit
from tests.limits_kit import PASSWORD, newcomer
from tests.push_stub import device
from tests.receipts_kit import photo, upload
from tests.test_api_splitwise_import import (  # noqa: F401  (fixtures)
    call,
    casa_new,
    sw,
    usd_rate,
)
from tests.test_limits import client_of, guest_of

pytestmark = pytest.mark.django_db
User = get_user_model()


@pytest.fixture
def mail_on(settings):
    settings.EMAIL_ENABLED = True


@pytest.fixture
def ann(mail_on) -> kit.Setup:
    """Not confirmed, on a server that sends mail. A friend shares the group with her."""
    s = newcomer("ann@example.com")
    friend = register("friend@example.com", PASSWORD, "Friend")
    groups.join_group_by_token(s.group.share_token, "Friend", friend)
    return s


def confirm(s: kit.Setup) -> None:
    Profile.objects.filter(pk=s.profile.pk).update(email_verified_at=timezone.now())


# ---- not confirmed ----


def see_the_link(client, s):
    r = client.get(f"/api/groups/{s.group.id}/")
    body = r.json()
    assert body["can_invite"] is (body["share_token"] is not None)
    return r.status_code if body["can_invite"] else 403


def replace_the_link(client, s):
    return client.post(f"/api/groups/{s.group.id}/share-link").status_code


def give_a_name_back(client, s):
    friend = Member.objects.get(group=s.group, display_name="Friend")
    if friend.access_ended_at is None:
        groups.end_access(s.group, s.member, friend.id)
    url = f"/api/groups/{s.group.id}/members/{friend.id}/restore-access"
    return client.post(url).status_code


def add_a_receipt(client, s):
    return upload(client, s.group.id, kit.stored_expense(s).id, photo()).status_code


def change_the_address(client, s):
    body = {"new_email": "stranger@example.com", "password": PASSWORD}
    return client.post("/api/account/email", body, format="json").status_code


def store_payment_details(client, s):
    body = {"paypal": "ann", "password": PASSWORD}
    return client.patch("/api/account/payment-details", body, format="json").status_code


REFUSED = [
    see_the_link,
    replace_the_link,
    give_a_name_back,
    add_a_receipt,
    change_the_address,
    store_payment_details,
]


@pytest.mark.parametrize("act", REFUSED, ids=lambda f: f.__name__)
def test_unconfirmed_is_refused_and_confirmed_is_not(ann, act):
    client = client_of(ann.profile)
    assert act(client, ann) == 403
    assert mail.outbox == []
    confirm(ann)
    assert act(client_of(ann.profile), ann) in (200, 201)


@pytest.mark.parametrize("why", ["no mail on this server", "from before 084", "marked"])
@pytest.mark.parametrize("act", REFUSED, ids=lambda f: f.__name__)
def test_who_does_not_need_to_confirm(ann, settings, act, why):
    if why == "no mail on this server":
        settings.EMAIL_ENABLED = False
    else:
        mark = {"from before 084": "before_084", "marked": "operator"}[why]
        Profile.objects.filter(pk=ann.profile.pk).update(no_limits=mark)
    assert act(client_of(ann.profile), ann) in (200, 201)


def test_unconfirmed_may_do_the_rest(ann):
    client = client_of(ann.profile)
    assert client.get("/api/me").json()["profile"]["must_confirm"] is True
    for step in (kit.add_group, kit.add_member, kit.add_expense, kit.add_rows):
        assert step(client, ann).status_code == 201
    assert client.get("/api/account/export").status_code == 200
    assert client.post("/api/auth/verify-email/send").status_code == 200
    body = {"confirm": "delete", "password": PASSWORD}
    body["solo_group_ids"] = [
        g["id"] for g in client.get("/api/account/delete").json()["solo_groups"]
    ]
    assert client.post("/api/account/delete", body, format="json").status_code == 200


def test_an_import_that_adds_an_account_needs_a_confirmed_address(ann, sw, usd_rate):  # noqa: F811
    """Placeholders are names; an account is a person who did not ask to be in the group."""
    client = client_of(ann.profile)
    friend = Profile.objects.get(user__username="friend@example.com")
    people = {**casa_new()["people"]}
    someone = next(k for k, v in people.items() if v == "new")
    body = casa_new(people={**people, someone: {"profile": friend.id}})
    assert call(client, "preview", casa_new()).json()["can_import"] is True
    preview = call(client, "preview", body).json()
    assert (preview["can_import"], preview["refusal_code"]) == (False, "email_not_confirmed")
    before = Group.objects.count()
    assert call(client, "import", body).status_code == 403
    assert Group.objects.count() == before
    confirm(ann)
    assert call(client_of(ann.profile), "import", body).status_code == 201


def test_a_guest_sees_the_link_as_before(ann):
    client, _ = guest_of(ann.group)
    assert client.get(f"/api/groups/{ann.group.id}/").json()["share_token"] == ann.group.share_token


# ---- sign-up: attempts ----


def sign_up(client, n: int, ip: str = "203.0.113.7", email: str | None = None):
    body = {"email": email or f"p{n}@example.com", "password": PASSWORD, "display_name": "P"}
    return client.post("/api/auth/register", body, format="json", REMOTE_ADDR=ip)


def test_register_is_limited_per_network_and_a_refusal_makes_no_account():
    assert [sign_up(APIClient(), n).status_code for n in range(5)] == [201] * 5
    refused = sign_up(APIClient(), 5)
    assert (refused.status_code, refused.json()["code"]) == (429, "throttled")
    assert User.objects.count() == 5
    assert sign_up(APIClient(), 6, ip="203.0.113.8").status_code == 201


def test_weak_passwords_do_not_use_up_the_attempts():
    body = {"email": "a@example.com", "password": "123", "display_name": "A"}
    for _ in range(7):
        r = APIClient().post("/api/auth/register", body, format="json", REMOTE_ADDR="203.0.113.7")
        assert r.json()["code"] == "weak_password"
    assert sign_up(APIClient(), 1).status_code == 201


def claims(n: int) -> dict:
    return {
        "email": f"g{n}@example.com",
        "sub": f"sub-{n}",
        "name": "G",
        "email_verified": True,
    }


def test_new_google_accounts_are_limited_and_known_ones_are_not(settings, monkeypatch):
    settings.GOOGLE_CLIENT_ID = "client"
    monkeypatch.setattr(google, "verify_id_token", lambda token: claims(int(token)))

    def with_google(n: int):
        return APIClient().post("/api/auth/google", {"id_token": str(n)}, format="json")

    assert [with_google(n).status_code for n in range(1, 6)] == [200] * 5
    assert with_google(6).json()["code"] == "throttled"
    assert not User.objects.filter(username="g6@example.com").exists()
    assert with_google(1).status_code == 200, "signing in is not a sign-up"
    assert EmailRequest.objects.filter(kind="signup").count() == 5


# ---- blocked ----


def everything_of(group: Group) -> list[bytes]:
    friend = client_of(Profile.objects.get(user__username="friend@example.com"))
    parts = ("", "expenses/", "balances/", "settlements/", "analytics/")
    return [friend.get(f"/api/groups/{group.id}/{p}").content for p in parts]


def test_a_blocked_account_is_signed_out_everywhere(ann, settings, monkeypatch):
    settings.OPERATOR_CONTACT = "help@example.com"
    settings.GOOGLE_CLIENT_ID = "client"
    Profile.objects.filter(pk=ann.profile.pk).update(google_sub="sub-ann")
    token = {"email": "ann@example.com", "sub": "sub-ann", "name": "A", "email_verified": True}
    monkeypatch.setattr(google, "verify_id_token", lambda _: token)
    assert kit.add_expense(client_of(ann.profile), ann).status_code == 201
    body = {"email": "ann@example.com", "password": PASSWORD}
    phones = [APIClient(), APIClient()]
    for phone in phones:
        assert phone.post("/api/auth/login", body, format="json").status_code == 200
    device(ann.profile)
    before = everything_of(ann.group)

    block.block(ann.profile)

    for phone in phones:
        assert phone.get("/api/me").json()["authenticated"] is False
        assert phone.get(f"/api/groups/{ann.group.id}/").status_code == 404
    assert not PushSubscription.objects.exists()
    assert everything_of(ann.group) == before
    assert Expense.objects.filter(group=ann.group).count() == 1

    told = "This account is blocked. Contact the operator: help@example.com"
    for path, sent in (("login", body), ("google", {"id_token": "x"})):
        r = APIClient().post(f"/api/auth/{path}", sent, format="json")
        assert (r.status_code, r.json()["code"]) == (403, "account_blocked")
        assert told in r.json()["detail"]
    # A wrong password is told what everybody is told.
    wrong = APIClient().post("/api/auth/login", body | {"password": "wrong-one"}, format="json")
    assert (wrong.status_code, wrong.json()["code"]) == (401, "invalid_credentials")
    admin = Client().post("/admin/login/", {"username": body["email"], "password": PASSWORD})
    assert admin.status_code == 200, "the form again, not a redirect"

    APIClient().post("/api/auth/password-reset", {"email": "ann@example.com"}, format="json")
    assert mail.outbox == []
    ann.profile.user.refresh_from_db()
    link = {
        "uid": urlsafe_base64_encode(force_bytes(ann.profile.user_id)),
        "token": default_token_generator.make_token(ann.profile.user),
        "new_password": "another-good-one-77",
    }
    r = APIClient().post("/api/auth/password-reset/confirm", link, format="json")
    assert r.status_code == 400

    block.unblock(ann.profile)
    assert APIClient().post("/api/auth/login", body, format="json").status_code == 200


def test_a_session_made_while_blocking_opens_nothing(ann):
    user = User.objects.get(pk=ann.profile.user_id)
    block.block(ann.profile)
    late = APIClient()
    late.force_login(user)
    assert late.get("/api/me").json()["authenticated"] is False


def test_a_superuser_cannot_be_blocked():
    s = newcomer()
    User.objects.filter(pk=s.profile.user_id).update(is_superuser=True)
    with pytest.raises(LedgerError) as exc:
        block.block(s.profile)
    assert exc.value.code == "cannot_block"
    assert User.objects.get(pk=s.profile.user_id).is_active


# ---- the switch ----


def test_closing_sign_up_works_at_once_and_share_links_go_on(settings, monkeypatch):
    group = Group.objects.create(name="Trip", currency="EUR")
    settings.GOOGLE_CLIENT_ID = "client"
    monkeypatch.setattr(google, "verify_id_token", lambda token: claims(9))
    switch = OperatorSwitch.objects.create(name=OperatorSwitch.SIGN_UP_CLOSED, on=True)

    client = APIClient()
    me = client.get("/api/me").json()
    assert (me["registration_open"], me["can_register"]) == (False, False)
    assert sign_up(client, 1).json()["code"] == "registration_closed"
    mailed = client.post(
        "/api/auth/sign-up", {"email": "a@example.com", "display_name": "A"}, format="json"
    )
    assert mailed.json()["code"] == "registration_closed"
    by_google = client.post("/api/auth/google", {"id_token": "9"}, format="json")
    assert by_google.json()["code"] == "registration_closed"

    assert client.get(f"/api/join/{group.share_token}/").status_code == 200
    assert client.get("/api/me").json()["can_register"] is True
    assert sign_up(client, 1).status_code == 201

    OperatorSwitch.objects.filter(pk=switch.pk).update(on=False)
    assert sign_up(APIClient(), 2).status_code == 201
    settings.REGISTRATION_OPEN = False  # .env has the last word
    assert sign_up(APIClient(), 3).json()["code"] == "registration_closed"
