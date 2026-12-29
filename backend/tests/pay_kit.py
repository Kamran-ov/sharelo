"""Ticket 083: who owes whom, and payment details that can be recognised in any answer."""

import datetime

from accounts.services.auth import register
from ledger.models import Category, Group, Member
from ledger.services import expenses, groups

PASSWORD = "correct-horse-battery-9"  # noqa: S105
DAY = datetime.date(2026, 10, 1)

# Valid values, so they could have been typed. Nothing else in a test contains them.
DETAILS = {
    "revolut": "zqxrevtag7",
    "wise": "zqxwisetag8",
    "paypal": "zqxpaypal9",
    "iban": "NL91ABNA0417164300",
    "iban_holder": "Zqxholder de Vries",
}
MARKERS = [*DETAILS.values(), "NL91 ABNA 0417 1643 00"]


def give_details(profile, **over):
    """Straight into the table: what is under test is who reads them."""
    from accounts.models import PaymentDetails

    row, _ = PaymentDetails.objects.update_or_create(profile=profile, defaults={**DETAILS, **over})
    return row


def account(email: str, name: str, *into: Group):
    profile = register(email, PASSWORD, name)
    for group in into:
        groups.join_group_by_token(group.share_token, name, profile)
    return profile


def member(profile, group) -> Member:
    return Member.objects.get(profile=profile, group=group)


def owes(group: Group, debtor: Member, payer: Member, cents: int):
    """`payer` paid something that was only for `debtor`."""
    return expenses.create_expense(
        group,
        description="Tickets",
        amount_cents=cents,
        currency=group.currency,
        date=DAY,
        category=Category.objects.get(name="Groceries"),
        payers={payer.id: cents},
        splits={debtor.id: cents},
        split_type="exact",
    )


def found_in(content: bytes) -> list[str]:
    text = content.decode("utf-8", "replace").lower()
    return [m for m in MARKERS if m.lower() in text]
