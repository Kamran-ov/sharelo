"""E2E fixture of ticket 081: trips of Alice and Bea in every state, with dates relative to today.

Bali     fifth day of ten, budget 1,000.00, 500.00 in advance; the plan's worked example, so
         30.00 can still be spent today. The last three days are paid in USD.
Lisbon   the same days and expenses with a budget of 700.00: over by 30.00
Oslo     the same without a budget
Paris    starts in 12 days, budget 600.00, a flight of 300.00 is paid
Plain    a trip without dates or budget
"""

import datetime
from decimal import Decimal

from django.utils import timezone

from accounts.models import Profile
from ledger.models import Category, Group, GroupKind, Member
from ledger.services import expenses, groups, trips

DAY = datetime.timedelta(days=1)
# Per day from the first day on, and whether it was paid in USD (1.10 per EUR).
DAILY = ((4000, False), (6500, False), (3500, True), (7200, True), (1800, True))


class _Trip:
    def __init__(self, name: str, alice: Profile, bea: Profile) -> None:
        self.owner = alice
        self.group: Group = groups.create_group(alice, name, "EUR")
        groups.join_group_by_token(self.group.share_token, "Bea", bea)
        groups.set_kind(self.group, GroupKind.TRIP)
        self.payer = Member.objects.get(group=self.group, profile=alice)

    def spend(self, description: str, cents: int, day, category: tuple[str, str], usd=False):
        foreign = {}
        if usd:
            foreign = {
                "original_amount_cents": cents * 11 // 10,
                "original_currency": "USD",
                "rate_used": Decimal(10) / Decimal(11),
            }
        expenses.create_expense_from_preset(
            self.group,
            preset="equal",
            payer_id=self.payer.pk,
            description=description,
            currency="EUR",
            date=day,
            category=Category.objects.get(
                is_default=True, parent__name=category[0], name=category[1]
            ),
            amount_cents=cents,
            **foreign,
        )

    def plan(self, start, end, budget: int | None) -> None:
        trips.set_dates(self.group, {"start_date": start, "end_date": end})
        if budget is not None:
            trips.create_budget(self.group, budget, self.owner, personal=False)


def seed_trips() -> None:
    alice = Profile.objects.get(user__username="a@example.com")
    bea = Profile.objects.get(user__username="b@example.com")
    today = timezone.localdate()
    start, end = today - 4 * DAY, today + 5 * DAY
    for name, budget in (("Bali", 100000), ("Lisbon", 70000), ("Oslo", None)):
        trip = _Trip(name, alice, bea)
        trip.spend("Flight", 30000, start - 20 * DAY, ("Transportation", "Plane"))
        trip.spend("Hotel", 20000, start, ("Transportation", "Hotel"))
        for n, (cents, usd) in enumerate(DAILY):
            trip.spend(
                f"Dinner {n + 1}", cents, start + n * DAY, ("Food and drink", "Dining out"), usd
            )
        trip.plan(start, end, budget)
    paris = _Trip("Paris", alice, bea)
    paris.spend("Flight", 30000, today - 3 * DAY, ("Transportation", "Plane"))
    paris.plan(today + 12 * DAY, today + 16 * DAY, 60000)
    _Trip("Plain", alice, bea).spend("Museum", 1200, today, ("Entertainment", "Other"))
