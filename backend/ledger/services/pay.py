"""Paying somebody outside the app (ticket 083, ADR 038).

`details` is the only place that shows one person's payment details to another, and only while
the group's suggested payments hold one from the viewer to that person. Reading them, opening a link
or scanning the code records nothing; `record_paid` does, once the payer says they paid.
"""

import datetime
from typing import Any

import segno
from django.db import transaction

from accounts.models import PaymentDetails
from accounts.services.payment_details import name_ok
from ledger.errors import LedgerError
from ledger.models import Group, Member, Settlement, Source
from ledger.services import balances, groups
from ledger.services.one_moment import one_moment

SERVICES = ("revolut", "wise", "paypal")
# A fixed address per service, only where its own help documents it. Revolut and Wise do not print
# theirs: the name is shown and copied (ADR 038 has the addresses that were found).
ADDRESSES = {"paypal": "https://paypal.me/"}
# PayPal's currencies that take cents and work in every country (its page "Currency codes").
PAYPAL_CURRENCIES = frozenset(
    "AUD CAD CHF CZK DKK EUR GBP HKD ILS MXN NOK NZD PHP PLN RUB SEK SGD THB USD".split()
)

# EPC069-12: only inside the EEA may the bank's BIC be left out, and we do not ask for one.
EEA = frozenset(
    "AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IS IT LI LT LU LV MT NL NO PL PT RO SE SI SK"
    "".split()
)
QR_MAX_BYTES = 331
REFERENCE_MAX = 140


def amount_text(cents: int) -> str:
    units, rest = divmod(cents, 100)
    return f"{units}.{rest:02d}"


def owed(group: Group, debtor: Member, creditor_id: int) -> int | None:
    """Cents of the suggested payment from one to the other, as Balances shows it now."""
    for sender, receiver, cents in balances.simplify_debts(balances.net_balances(group)):
        if (sender, receiver) == (debtor.pk, creditor_id):
            return cents
    return None


def other_member(group: Group, member_id: int) -> Member:
    groups.require_shared(group)
    found = Member.objects.select_related("profile").filter(group=group, pk=member_id).first()
    if found is None:
        raise LedgerError("not_found", f"member {member_id}")
    return found


def services(row: PaymentDetails, cents: int, currency: str) -> list[dict[str, Any]]:
    out = []
    for service in SERVICES:
        name = getattr(row, service)
        if not name_ok(service, name):  # also a value that got into the table another way
            continue
        address = ADDRESSES.get(service)
        with_amount = service == "paypal" and currency in PAYPAL_CURRENCIES
        url = None if address is None else address + name
        if url is not None and with_amount:
            url += f"/{amount_text(cents)}{currency}"
        out.append({"service": service, "name": name, "url": url, "amount_in_link": with_amount})
    return out


def reference(group_name: str) -> str:
    """One line: a line break in a group's name would add an element to the code."""
    clean = "".join(c if c.isprintable() else " " for c in group_name)
    return f"Sharelo: {' '.join(clean.split())}"[:REFERENCE_MAX].rstrip()


def qr_content(holder: str, iban: str, cents: int, text: str) -> str | None:
    """The European payment code (EPC069-12 v3.0, version 002), or None when it cannot be made.
    Elements in their fixed order; nothing follows the last filled one."""
    if iban[:2] not in EEA:
        return None
    head = ["BCD", "002", "1", "SCT", "", holder, iban, f"EUR{amount_text(cents)}"]
    for lines in ([*head, "", "", text], head):
        content = "\n".join(lines)
        if len(content.encode()) <= QR_MAX_BYTES:
            return content
    return None


def _qr_rows(content: str) -> list[str]:
    # Error level M as the standard says; 331 bytes at M are version 13 at most.
    code = segno.make(content, error="m", boost_error=False, micro=False, encoding="utf-8")
    return ["".join("1" if dark else "0" for dark in row) for row in code.matrix]


def _bank(row: PaymentDetails, group: Group, cents: int) -> dict[str, Any] | None:
    if not row.iban:
        return None
    text = reference(group.name)
    content = None
    if group.currency == "EUR":
        content = qr_content(row.iban_holder, row.iban, cents, text)
    return {
        "iban": row.iban,
        "holder": row.iban_holder,
        "reference": text,
        "qr": None if content is None else _qr_rows(content),
    }


def _between(group: Group, sender: Member, receiver: Member):
    """Every payment from one to the other, undone ones too."""
    return Settlement.all_objects.filter(group=group, from_member=sender, to_member=receiver)


@one_moment()
def details(group: Group, viewer: Member, member_id: int) -> dict[str, Any]:
    payee = other_member(group, member_id)
    cents = owed(group, viewer, payee.pk)
    if cents is None:
        # The same words whether or not there are details to see.
        raise LedgerError("no_debt", f"You don't owe {payee.display_name} anything in this group.")
    row = None
    if payee.profile_id is not None:
        row = PaymentDetails.objects.filter(profile_id=payee.profile_id).first()
    newest = _between(group, viewer, payee).order_by("-id").first()
    return {
        "to_member": payee.pk,
        "name": payee.display_name,
        "amount_cents": cents,
        "currency": group.currency,
        "after": newest.pk if newest else 0,
        "services": services(row, cents, group.currency) if row else [],
        "bank": _bank(row, group, cents) if row else None,
    }


def _short(day: datetime.date) -> str:
    return f"{day.day} {day:%b}"


@transaction.atomic
def record_paid(
    group: Group,
    payer: Member,
    member_id: int,
    amount_cents: int,
    after: int,
    date: datetime.date,
) -> tuple[Settlement, bool]:
    """The payment the payer says they made, and whether this call recorded it.

    `after` is the newest payment between the two that the payer's device had seen. Two devices
    that saw the same debt send the same one, so they make the same `external_id`; an id made on
    the device could not tell that it is one payment.
    """
    # Before anything is read: a second Yes waits here and then finds the first.
    Group.objects.select_for_update(no_key=True).get(pk=group.pk)
    payee = other_member(group, member_id)
    between = _between(group, payer, payee)
    if after != 0 and not between.filter(pk=after).exists():
        raise LedgerError("invalid_parameter", "after: not a payment between you two")
    key = f"pay:{payer.pk}:{payee.pk}:{after}"
    held = Settlement.all_objects.filter(source=Source.MANUAL, external_id=key).first()
    if held is not None:
        if held.deleted_at is not None:
            raise LedgerError("payment_undone", "This payment was recorded and taken back.")
        if held.amount_cents != amount_cents:
            raise LedgerError(
                "payment_amount_differs",
                f"This payment was recorded with {amount_text(held.amount_cents)}.",
            )
        return held, False
    newer = between.filter(pk__gt=after, deleted_at__isnull=True).order_by("-id").first()
    if newer is not None:
        raise LedgerError(
            "payment_recorded_meanwhile",
            f"A payment of {amount_text(newer.amount_cents)} to {payee.display_name} was recorded "
            f"on {_short(newer.date)}.",
        )
    made = balances.record_settlement(group, payer, payee, amount_cents, date, external_id=key)
    return made, True
