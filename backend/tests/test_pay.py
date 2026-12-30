"""Pay and "Did you pay?" (ticket 083): who sees payment details, the links and the QR code, and one
settlement however often Yes is tapped."""

import pytest
from django.db import transaction
from rest_framework.test import APIClient

from ledger.models import Settlement
from ledger.services import balances, groups
from tests.conftest import World
from tests.former_members import guest_session
from tests.pay_kit import DAY, DETAILS, account, found_in, give_details, member, owes
from tests.push_stub import device
from tests.shared_world import shared
from tests.test_api_access import (
    NON_GROUP_ROUTES,
    ROUTES,
    _non_group_call,
    call,
    make_rome_ids,
)
from tests.test_api_former_members import content

pytestmark = pytest.mark.django_db

PAY = "groups/{g}/pay/{p}/"


def pay_url(group, to) -> str:
    return f"/api/groups/{group.id}/pay/{to.id}/"


def say_yes(client, group, to, cents, after=0, day="2026-10-05"):
    body = {"amount_cents": cents, "after": after, "date": day}
    return client.post(f"{pay_url(group, to)}paid", body, format="json")


# ---- KEY 1: who sees the details ----


@shared
def people():
    """Bea has details. In Rome Dee and the guest Rob owe her, Eli owes only Ann, Gus nobody, and
    Fay owes her in Oslo only. In Home Bea owes Ann."""
    world = World()
    rome_ids = make_rome_ids(world)
    rome, bea = world.rome, member(world.b, world.rome)
    ann = member(world.a, rome)
    dee, eli = account("dee@example.com", "Dee", rome), account("eli@example.com", "Eli", rome)
    fay = account("fay@example.com", "Fay", rome)
    rob_client, rob = guest_session(world, "Rob")
    ended_client, ended = guest_session(world, "Rae")
    owes(rome, member(dee, rome), bea, 90000)
    owes(rome, rob, bea, 50000)
    owes(rome, member(eli, rome), ann, 20000)
    owes(world.home, member(world.b, world.home), member(world.a, world.home), 700)
    oslo = groups.create_group(world.b, "Oslo", "EUR")
    groups.join_group_by_token(oslo.share_token, "Fay", fay)
    owes(oslo, member(fay, oslo), member(world.b, oslo), 1200)
    owes(rome, ended, bea, 100)
    groups.end_access(rome, ann, ended.id)
    give_details(world.b)
    debtors = {"debtor": world.login(dee), "guest who owes": rob_client}
    others = {
        "somebody the payee owes": world.login(world.a),
        "owes somebody else": world.login(eli),
        "guest without a debt": world.guest_client(),
        "owes the payee in another group": world.login(fay),
        "former member who owes": ended_client,
        "stranger": world.login(world.c),
        "signed out": APIClient(),
    }
    return {
        "world": world,
        "rome_ids": rome_ids,
        "debtors": debtors,
        "others": others,
        "bea": bea,
        "oslo": oslo,
    }


def test_the_people_are_what_their_names_say(people):
    world = people["world"]
    names = {m.id: m.display_name for m in world.rome.members.all()}
    nets = balances.net_balances(world.rome)
    pairs = {(names[f], names[t]) for f, t, _ in balances.simplify_debts(nets)}
    assert {("Dee", "Bea"), ("Rob", "Bea"), ("Eli", "Ann")} <= pairs
    assert not {f for f, _ in pairs} & {"Ann", "Bea", "Gus", "Fay"}


ALL_ROUTES = [("group", *row[:3]) for row in ROUTES] + [
    ("other", t, m, None) for t, m, *_ in NON_GROUP_ROUTES
]


@pytest.mark.parametrize(
    ("kind", "template", "method", "body"),
    ALL_ROUTES,
    ids=[f"{m} {t}" for _, t, m, _ in ALL_ROUTES],
)
def test_payment_details_are_in_no_answer_for_somebody_who_does_not_owe(
    people,
    kind,
    template,
    method,
    body,
):
    """KEY. Every route of the app, as everybody. Whoever owes finds them in one place only."""
    world, rome_ids = people["world"], people["rome_ids"]
    for who, client in {**people["others"], **people["debtors"]}.items():
        with transaction.atomic():  # some routes delete what the next person looks at
            if kind == "group":
                got = call(client, rome_ids, template, method, body(world) if body else None)
            else:
                got = _non_group_call(world, client, template, method)
            shown = found_in(content(got))
            transaction.set_rollback(True)
        if who in people["debtors"] and (template, method) == (PAY, "GET"):
            continue
        assert shown == [], (who, method, template, got.status_code)


def test_whoever_owes_sees_all_of_them_until_it_is_settled(people):
    world, bea = people["world"], people["bea"]
    for client in people["debtors"].values():
        got = client.get(pay_url(world.rome, bea))
        assert got.status_code == 200, got.content
        assert set(DETAILS.values()) <= set(found_in(got.content))
    fay = people["others"]["owes the payee in another group"]
    in_oslo = fay.get(pay_url(people["oslo"], member(world.b, people["oslo"])))
    assert set(DETAILS.values()) <= set(found_in(in_oslo.content))

    dee = people["debtors"]["debtor"]
    amount = dee.get(pay_url(world.rome, bea)).json()["amount_cents"]
    assert say_yes(dee, world.rome, bea, amount).status_code == 201
    after = dee.get(pay_url(world.rome, bea))
    assert (after.status_code, after.json().get("code")) == (400, "no_debt")


def test_the_owner_sees_and_exports_them(world, api_b):
    give_details(world.b)
    assert api_b.get("/api/account/payment-details").json() == DETAILS
    assert set(DETAILS.values()) <= set(found_in(content(api_b.get("/api/account/export"))))


def test_the_refusal_does_not_say_whether_there_are_details(world, api_a):
    bea = member(world.b, world.rome)
    without = api_a.get(pay_url(world.rome, bea))
    give_details(world.b)
    assert without.status_code == 400
    assert api_a.get(pay_url(world.rome, bea)).content == without.content


# ---- KEY 3: one settlement however often Yes is tapped ----


@pytest.fixture
def debt(world):
    """Bea owes Ann 34.20 in Rome."""
    bea, ann = member(world.b, world.rome), member(world.a, world.rome)
    owes(world.rome, bea, ann, 3420)
    return bea, ann


def rows(group):
    return list(Settlement.objects.filter(group=group).values_list("amount_cents", flat=True))


def test_yes_twice_or_on_two_devices_records_one_settlement(
    world, debt, push, django_capture_on_commit_callbacks
):
    """KEY. Both devices saw the same debt, so they send the same `after`. The race with two threads
    is in test_api_races.py."""
    _, ann = debt
    device(world.a)
    phone, laptop = world.login(world.b), world.login(world.b)
    seen = [c.get(pay_url(world.rome, ann)).json() for c in (phone, laptop)]
    assert [(s["amount_cents"], s["currency"], s["after"]) for s in seen] == [(3420, "EUR", 0)] * 2
    with django_capture_on_commit_callbacks(execute=True):
        answers = [say_yes(c, world.rome, ann, 3420) for c in (phone, phone, laptop)]
    assert [a.status_code for a in answers] == [201, 200, 200]
    assert len({a.json()["id"] for a in answers}) == 1
    assert rows(world.rome) == [3420]
    assert set(balances.net_balances(world.rome).values()) == {0}
    assert push.bodies() == ["Bea paid Ann 34.20"]


def test_the_next_debt_of_the_same_amount_is_a_new_payment(world, debt, api_b):
    bea, ann = debt
    first = say_yes(api_b, world.rome, ann, 3420).json()["id"]
    owes(world.rome, bea, ann, 3420)
    seen = api_b.get(pay_url(world.rome, ann)).json()
    assert (seen["amount_cents"], seen["after"]) == (3420, first)
    assert say_yes(api_b, world.rome, ann, 3420, after=first).status_code == 201
    assert rows(world.rome) == [3420, 3420]


def test_two_devices_that_saw_different_debts_record_one(world, debt, api_b):
    _, ann = debt
    assert say_yes(api_b, world.rome, ann, 3000).status_code == 201
    again = say_yes(api_b, world.rome, ann, 3420)
    assert (again.status_code, again.json().get("code")) == (409, "payment_amount_differs")
    assert "30.00" in again.json()["detail"]
    assert rows(world.rome) == [3000]


def test_a_payment_typed_meanwhile_is_not_recorded_again(world, debt, api_a, api_b):
    """The payee wrote it down first, in the Settle form."""
    bea, ann = debt
    typed = {"from_member": bea.id, "to_member": ann.id, "amount_cents": 3420, "date": "2026-10-04"}
    url = f"/api/groups/{world.rome.id}/settlements/"
    assert api_a.post(url, typed, format="json").status_code == 201
    late = say_yes(api_b, world.rome, ann, 3420)
    assert (late.status_code, late.json().get("code")) == (409, "payment_recorded_meanwhile")
    assert "34.20 to Ann was recorded on 4 Oct" in late.json()["detail"]
    assert rows(world.rome) == [3420]


def test_a_payment_taken_back_stays_taken_back(world, debt, api_b):
    _, ann = debt
    made = say_yes(api_b, world.rome, ann, 3420).json()["id"]
    assert api_b.delete(f"/api/groups/{world.rome.id}/settlements/{made}/").status_code == 204
    late = say_yes(api_b, world.rome, ann, 3420)
    assert (late.status_code, late.json().get("code")) == (409, "payment_undone")
    assert rows(world.rome) == []
    # Asked anew, it is a new payment.
    seen = api_b.get(pay_url(world.rome, ann)).json()
    assert say_yes(api_b, world.rome, ann, 3420, after=seen["after"]).status_code == 201


def test_a_typed_payment_that_was_undone_is_not_in_the_way(world, debt, api_b):
    bea, ann = debt
    typed = balances.record_settlement(world.rome, bea, ann, 3420, DAY)
    balances.delete_settlement(world.rome, typed.id)
    assert say_yes(api_b, world.rome, ann, 3420).status_code == 201


def test_only_the_payer_says_yes_and_only_with_an_id_of_theirs(world, debt, api_a, api_b):
    bea, ann = debt
    other = balances.record_settlement(world.rome, ann, bea, 1, DAY)
    wrong = say_yes(api_b, world.rome, ann, 3420, after=other.id)
    assert (wrong.status_code, wrong.json().get("code")) == (400, "invalid_parameter")
    # Ann's Yes is about a payment from Ann, never one in Bea's name.
    assert say_yes(api_a, world.rome, bea, 5).status_code == 409
    assert Settlement.objects.filter(from_member=bea).count() == 0
    assert say_yes(api_b, world.rome, ann, 3420).status_code == 201


def test_a_guest_can_pay_and_say_yes(world):
    client, rob = guest_session(world, "Rob")
    ann = member(world.a, world.rome)
    give_details(world.a)
    owes(world.rome, rob, ann, 100)
    assert client.get(pay_url(world.rome, ann)).json()["bank"]["iban"] == DETAILS["iban"]
    assert say_yes(client, world.rome, ann, 100).status_code == 201


# ---- links and QR ----


def test_what_is_shown_when_nothing_was_entered(world, debt, api_b):
    got = api_b.get(pay_url(world.rome, debt[1])).json()
    assert (got["services"], got["bank"], got["name"]) == ([], None, "Ann")


@pytest.mark.parametrize(
    ("cents", "currency", "url", "with_amount"),
    [
        (1, "EUR", "https://paypal.me/joris/0.01EUR", True),
        (3420, "EUR", "https://paypal.me/joris/34.20EUR", True),
        (123450, "GBP", "https://paypal.me/joris/1234.50GBP", True),
        (3400, "HUF", "https://paypal.me/joris", False),  # takes no decimals
        (3400, "JPY", "https://paypal.me/joris", False),
        (3400, "BRL", "https://paypal.me/joris", False),  # inside one country only
        (3400, "TRY", "https://paypal.me/joris", False),  # not a PayPal currency
    ],
)
def test_links(cents, currency, url, with_amount):
    from accounts.models import PaymentDetails
    from ledger.services import pay

    details = PaymentDetails(paypal="joris", revolut="joris7", wise="jorisv123")
    assert pay.services(details, cents, currency) == [
        {"service": "revolut", "name": "joris7", "url": None, "amount_in_link": False},
        {"service": "wise", "name": "jorisv123", "url": None, "amount_in_link": False},
        {"service": "paypal", "name": "joris", "url": url, "amount_in_link": with_amount},
    ]


@pytest.mark.parametrize("bad", ["joris/../x", "a?b", "https://evil.example", "a:b", "joris/1EUR"])
def test_a_stored_name_is_checked_again(bad):
    from accounts.models import PaymentDetails
    from ledger.services import pay

    assert pay.services(PaymentDetails(paypal=bad), 100, "EUR") == []


def test_qr_content_matches_the_standard():
    """EPC069-12 v3.0, section 2.3, example V2. Two differences the standard allows: character set
    1 (UTF-8) instead of 2, and both decimals of the amount."""
    from ledger.services import pay

    example = [
        "BCD",
        "002",
        "2",
        "SCT",
        "",
        "François D'Alsace S.A.",
        "FR1420041010050500013M02606",
        "EUR12.3",
        "",
        "",
        "Client:Marie Louise La Lune",
    ]
    text = pay.qr_content(
        "François D'Alsace S.A.", "FR1420041010050500013M02606", 1230, "Client:Marie Louise La Lune"
    )
    assert text is not None
    ours = text.split("\n")
    assert {i: (a, b) for i, (a, b) in enumerate(zip(example, ours, strict=True)) if a != b} == {
        2: ("2", "1"),
        7: ("EUR12.3", "EUR12.30"),
    }


def test_the_code_of_a_debt_in_euros(world, debt, api_b):
    give_details(world.a, iban_holder="Ann Jansen")
    bank = api_b.get(pay_url(world.rome, debt[1])).json()["bank"]
    assert (bank["holder"], bank["reference"]) == ("Ann Jansen", "Sharelo: Rome")
    size = len(bank["qr"])
    assert size == 17 + 4 * ((size - 17) // 4) and size <= 69  # a QR size, at most version 13
    assert all(len(row) == size and set(row) == {"0", "1"} for row in bank["qr"])
    assert [row[:7] for row in bank["qr"][:3]] == ["1111111", "1000001", "1011101"]


@pytest.mark.parametrize(
    ("iban", "holder"),
    [
        ("GB29NWBK60161331926819", "Ann"),  # outside the EEA the standard wants a BIC
        ("CH9300762011623852957", "Ann"),
        ("NL91ABNA0417164300", "語" * 100),  # over 331 bytes even without a reference
    ],
)
def test_no_qr(iban, holder):
    from ledger.services import pay

    assert pay.qr_content(holder, iban, 3420, "Sharelo: Rome") is None


def test_no_qr_outside_euros_but_the_iban_is_shown(world, api_b):
    group = groups.create_group(world.a, "Boston", "USD")
    groups.join_group_by_token(group.share_token, "Bea", world.b)
    ann = member(world.a, group)
    owes(group, member(world.b, group), ann, 3420)
    give_details(world.a)
    bank = api_b.get(pay_url(group, ann)).json()["bank"]
    assert (bank["iban"], bank["qr"]) == (DETAILS["iban"], None)


def test_a_long_reference_is_left_out_before_the_code_is():
    from ledger.services import pay

    text = pay.qr_content("語" * 60, "NL91ABNA0417164300", 3420, "語" * 100)
    assert text is not None
    assert text.split("\n")[-1] == "EUR34.20"  # nothing after the last filled element


def test_a_group_name_cannot_add_a_line():
    from ledger.services import pay

    assert pay.reference("Rome\nEUR999\r\t x") == "Sharelo: Rome EUR999 x"
    assert len(pay.reference("x" * 300)) == 140


def test_a_solo_group_and_a_stranger_in_the_address(world, api_a, api_b, debt):
    alone = groups.create_group(world.a, "Mine", "EUR")
    solo = api_a.get(pay_url(alone, member(world.a, alone)))
    assert (solo.status_code, solo.json().get("code")) == (400, "solo_group")
    elsewhere = member(world.a, world.home)
    assert api_b.get(pay_url(world.rome, elsewhere)).status_code == 404
