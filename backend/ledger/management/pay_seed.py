"""E2E fixture of ticket 083: Alice owes Bea 34.20 in Home, and Bea owes Alice 12.00 in "Weekend".

Bea has entered payment details, with the address of the owner's mail as in the real form, and has a
device, so a reminder reaches somebody (E2E sends no push).
"""

from django.utils import timezone

from accounts.models import Profile, PushSubscription
from accounts.services import payment_details
from ledger.models import Category, Group, Member
from ledger.services import expenses, groups

BEA = {
    "revolut": "beajansen7",
    "wise": "beaj123",
    "paypal": "beajansen",
    "iban": "NL91 ABNA 0417 1643 00",
    "iban_holder": "Bea Jansen",
}


def _owes(group: Group, debtor: Profile, payer: Profile, cents: int, what: str) -> None:
    owing = Member.objects.get(group=group, profile=debtor)
    paying = Member.objects.get(group=group, profile=payer)
    expenses.create_expense(
        group,
        description=what,
        amount_cents=cents,
        currency=group.currency,
        date=timezone.localdate(),
        category=Category.objects.get(is_default=True, name="General"),
        payers={paying.id: cents},
        splits={owing.id: cents},
        split_type="exact",
    )


def seed_payment_details(home: Group, password: str) -> None:
    alice = Profile.objects.get(user__username="a@example.com")
    bea = Profile.objects.get(user__username="b@example.com")
    payment_details.change(bea, BEA, password, None, "http://localhost")
    PushSubscription.objects.create(
        profile=bea,
        endpoint="https://fcm.googleapis.com/fcm/send/e2e-bea",
        p256dh="BPk" + "x" * 84,
        auth="authsecret",
    )
    _owes(home, alice, bea, 3420, "Concert tickets")
    weekend = groups.create_group(alice, "Weekend", "EUR")
    groups.add_profile_member(weekend, bea, Member.objects.get(group=weekend, profile=alice))
    _owes(weekend, bea, alice, 1200, "Ferry")
