"""My payment details (ticket 083): what may be stored, and that a change needs the password and
tells the owner, because a changed IBAN is how money gets stolen."""

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from rest_framework.test import APIClient

from accounts.services import email_limits
from ledger.errors import LedgerError
from tests.pay_kit import DETAILS, PASSWORD, give_details

pytestmark = pytest.mark.django_db

URL = "/api/account/payment-details"
NEW_IBAN = "DE89370400440532013000"


def change(client, body, password=PASSWORD):
    sent = body if password is None else {**body, "password": password}
    return client.patch(URL, sent, format="json")


def stored(profile) -> dict:
    client = APIClient()
    client.force_login(get_user_model().objects.get(pk=profile.user_id))
    return client.get(URL).json()


@pytest.fixture
def google(monkeypatch):
    """`token` is accepted as the Google account of that name."""
    from accounts.services import google as service

    monkeypatch.setattr(service, "verify_id_token", lambda token: {"sub": token})


def test_changing_the_iban_needs_the_password_and_sends_one_mail(world, api_a, google):
    """KEY."""
    give_details(world.a)
    body = {"iban": NEW_IBAN}
    refused = [
        change(api_a, body, None),
        change(api_a, body, ""),
        change(api_a, body, "not-my-password"),
        change(api_a, {**body, "id_token": "somebody-else"}, None),
        change(api_a, {"iban": ""}, None),  # removing is a change too
    ]
    assert [(r.status_code, r.json().get("code")) for r in refused] == [
        (400, "wrong_password"),
        (400, "wrong_password"),
        (400, "wrong_password"),
        (400, "google_mismatch"),
        (400, "wrong_password"),
    ]
    assert stored(world.a) == DETAILS
    assert mail.outbox == []

    done = change(api_a, body)
    assert done.status_code == 200, done.content
    assert done.json() == stored(world.a) == {**DETAILS, "iban": NEW_IBAN}
    assert [m.to for m in mail.outbox] == [["a@example.com"]]
    sent = mail.outbox[0]
    whole = sent.subject + sent.body + sent.alternatives[0][0]
    assert "IBAN" in sent.body
    assert not [v for v in (NEW_IBAN, NEW_IBAN[-4:], *DETAILS.values()) if v in whole]


def test_the_first_entry_needs_the_password_too(world, api_a):
    assert change(api_a, {"revolut": "ann7"}, None).json().get("code") == "wrong_password"
    assert stored(world.a) == dict.fromkeys(DETAILS, "")
    assert change(api_a, {"revolut": "ann7"}).status_code == 200
    assert stored(world.a)["revolut"] == "ann7"
    assert len(mail.outbox) == 1


def test_the_mail_names_every_changed_field(world, api_a):
    give_details(world.a)
    change(api_a, {"iban": NEW_IBAN, "iban_holder": "Ann B", "paypal": "", "wise": DETAILS["wise"]})
    assert "PayPal.Me name, IBAN, account holder" in mail.outbox[0].body
    assert "Wise" not in mail.outbox[0].body


def test_saving_the_same_values_sends_nothing(world, api_a):
    give_details(world.a)
    same = change(api_a, {"iban": "nl91 abna 0417 1643 00", "revolut": f"@{DETAILS['revolut']}"})
    assert same.status_code == 200
    assert mail.outbox == []


def test_a_mail_that_cannot_be_sent_keeps_the_old_details(world, api_a, settings):
    give_details(world.a)
    settings.EMAIL_BACKEND = "tests.email_stubs.FailingBackend"
    failed = change(api_a, {"iban": NEW_IBAN})
    assert (failed.status_code, failed.json().get("code")) == (502, "email_send_failed")
    assert stored(world.a) == DETAILS


def test_wrong_passwords_count_towards_the_limit(world, api_a, monkeypatch):
    monkeypatch.setattr(email_limits, "LOGIN_LIMIT", 2)
    for _ in range(2):
        assert change(api_a, {"revolut": "ann7"}, "wrong").json().get("code") == "wrong_password"
    # Now the right one is refused as well, as at sign-in (067).
    assert change(api_a, {"revolut": "ann7"}).status_code == 429


def test_an_account_with_google_confirms_with_google(world, api_a, google):
    user = world.a.user
    user.set_unusable_password()
    user.save()
    world.a.google_sub = "ann-google"
    world.a.save()
    client = APIClient()
    client.force_login(user)
    ask = change(client, {"revolut": "ann7"}, None)
    assert (ask.status_code, ask.json().get("code")) == (400, "google_reauth_required")
    assert "delet" not in ask.json()["detail"]
    ok = change(client, {"revolut": "ann7", "id_token": "ann-google"}, None)
    assert ok.status_code == 200, ok.content


def test_guests_have_no_payment_details(world):
    for client in (world.guest_client(), APIClient()):
        assert client.get(URL).status_code == 401
        assert change(client, {"revolut": "x77"}).status_code == 401


def test_the_iban_goes_with_its_holder(world, api_a):
    alone = change(api_a, {"iban": NEW_IBAN})
    assert (alone.status_code, alone.json().get("code")) == (400, "iban_holder_required")
    both = change(api_a, {"iban": NEW_IBAN, "iban_holder": "  Ann   Jansen "})
    assert both.json()["iban_holder"] == "Ann Jansen"
    assert change(api_a, {"iban_holder": ""}).json().get("code") == "iban_holder_required"
    gone = change(api_a, {"iban": ""}).json()
    assert (gone["iban"], gone["iban_holder"]) == ("", "")


@pytest.mark.parametrize("holder", ["Ann\nEUR999", "Ann\r", "Ann\u2028B", "A\x00", "x" * 71])
def test_a_holder_that_could_write_into_the_code_is_refused(holder):
    from accounts.services import payment_details

    with pytest.raises(LedgerError) as refused:
        payment_details.clean_holder(holder)
    assert refused.value.code == "invalid_iban_holder"


# ---- IBAN ----


@pytest.mark.parametrize(
    "text",
    [
        # The examples of the SWIFT IBAN registry.
        "NL91ABNA0417164300",
        "BE68539007547034",
        "DE89370400440532013000",
        "FR1420041010050500013M02606",
        "IT60X0542811101000000123456",
        "GB29NWBK60161331926819",
        "NO9386011117947",
        "MT84MALT011000012345MTLCAST001S",
        "nl91 abna 0417 1643 00",
        "NL91\u00a0ABNA 0417164300",
    ],
)
def test_iban_check_digits(text):
    from accounts.services import payment_details

    clean = payment_details.clean_iban(text)
    assert clean == "".join(text.split()).upper()


@pytest.mark.parametrize(
    "text",
    [
        "NL91ABNA0417164301",  # one digit changed
        "NL91ABNA0417164030",  # two swapped
        "NL19ABNA0417164300",  # check digits swapped
        "NL91ABNA041716430",  # one short
        "NL91ABNA04171643000",
        "NLXXABNA0417164300",
        "9191ABNA0417164300",
        "NL91ABNA041716430０",  # a full-width zero
        "NL91-ABNA-0417-1643-00",
        "NL",
        "NL91ABNA0417164300/x",
    ],
)
def test_a_wrong_iban_is_refused(text):
    from accounts.services import payment_details

    with pytest.raises(LedgerError) as refused:
        payment_details.clean_iban(text)
    assert refused.value.code == "invalid_iban"


# ---- names ----

SERVICES = ("revolut", "wise", "paypal")
LONGEST = {"revolut": 16, "wise": 40, "paypal": 20}


@pytest.mark.parametrize("service", SERVICES)
@pytest.mark.parametrize(
    "text",
    [
        "joris/5EUR",
        "joris?x",
        "joris:x",
        "joris#x",
        "joris%2Fx",
        "joris.x",
        "joris\\x",
        "joris x",
        "joris\n",
        "https://paypal.me/joris",
        "jоris",  # a Cyrillic о
        "@@joris",
        "@",
    ],
)
def test_a_name_that_could_change_the_address_is_refused(service, text):
    from accounts.services import payment_details

    with pytest.raises(LedgerError) as refused:
        payment_details.clean_name(service, text)
    assert refused.value.code == "invalid_payment_name"


@pytest.mark.parametrize("service", SERVICES)
def test_ordinary_names_are_taken(service):
    from accounts.services import payment_details

    longest = "a" * LONGEST[service]
    for text, clean in (("joris", "joris"), (" @Joris7 ", "Joris7"), (longest, longest), ("", "")):
        assert payment_details.clean_name(service, text) == clean
    with pytest.raises(LedgerError):
        payment_details.clean_name(service, longest + "a")


def test_a_refused_value_is_not_stored(world, api_a):
    give_details(world.a)
    for body in ({"paypal": "a/b"}, {"iban": "NL00"}):
        assert change(api_a, body).status_code == 400
    assert change(api_a, {}).json().get("code") == "invalid_request"
    assert stored(world.a) == DETAILS
    assert mail.outbox == []
