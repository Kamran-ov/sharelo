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
from ledger.models import Category, ExchangeRate, Group, GroupKind, Member
from ledger.services import balances, expenses, groups, trips

DAY = datetime.timedelta(days=1)
# Per day from the first day on, and whether it was paid in USD (1.10 per EUR).
DAILY = ((4000, False), (6500, False), (3500, True), (7200, True), (1800, True))


class _Trip:
    def __init__(self, name: str, alice: Profile, bea: Profile, currency: str = "EUR") -> None:
        self.owner = alice
        self.group: Group = groups.create_group(alice, name, currency)
        groups.set_kind(self.group, GroupKind.TRIP)
        self.payer = Member.objects.get(group=self.group, profile=alice)
        groups.add_profile_member(self.group, bea, self.payer)

    def spend(
        self, description: str, cents: int, day, category: tuple[str, str], usd=False, who=None
    ):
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
            member_ids=[m.pk for m in who] if who else None,
            description=description,
            currency=self.group.currency,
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


# 082: the ten days of the plan's worked example; the texts hold an amount, a member's name and the
# name of somebody who is not in the group, and are among the five biggest expenses.
TEN_DAYS = (
    (4000, "Market"),
    (6500, "Boat for Bea"),
    (3500, "Lunch"),
    (7200, "Gift 50.00 for Bea"),
    (1800, "Museum"),
    (6100, "Trattoria"),
    (4000, "Taxi"),
    (10000, "Dinner with Carla"),
    (2000, "Coffee"),
    (6000, "Souvenirs"),
)


def seed_finished_trips() -> None:
    """Ticket 082, dates relative to today.

    Bea and Alice in Rome   ended three days ago: 1,011.00, budget 1,000.00, Alice's own 500.00.
                            Carl shares one expense, Dan none; balances are open
    New York                USD, ended 40 days ago, 440.00 at 1.10 = 400.00 EUR, settled
    Old weekend             no dates, two days long, the last expense 30 days ago
    Bali                    its fifth day of ten is today
    """
    alice = Profile.objects.get(user__username="a@example.com")
    bea = Profile.objects.get(user__username="b@example.com")
    today = timezone.localdate()
    food = ("Food and drink", "Dining out")

    rome = _Trip("Bea and Alice in Rome", alice, bea)
    carl = groups.add_placeholder_member(rome.group, "Carl", rome.payer)
    groups.add_placeholder_member(rome.group, "Dan", rome.payer)
    pair = list(Member.objects.filter(group=rome.group, profile__isnull=False).order_by("id"))
    start = today - 12 * DAY
    rome.spend("Flight", 30000, start - 20 * DAY, ("Transportation", "Plane"), who=pair)
    rome.spend("Hotel", 20000, start, ("Transportation", "Hotel"), who=pair)
    for n, (cents, text) in enumerate(TEN_DAYS):
        who = [*pair, carl] if cents == 10000 else pair
        rome.spend(text, cents, start + n * DAY, food, who=who)
    rome.plan(start, start + 9 * DAY, 100000)
    trips.create_budget(rome.group, 50000, alice, personal=True)

    york = _Trip("New York", alice, bea, "USD")
    first = today - 43 * DAY
    for n in range(4):
        ExchangeRate.objects.update_or_create(
            date=first + n * DAY,
            currency="USD",
            defaults={"rate_to_eur": Decimal("1.10"), "source": "ecb"},
        )
        york.spend(f"Diner {n + 1}", 11000, first + n * DAY, food)
    york.plan(first, first + 3 * DAY, None)
    payer = york.payer
    other = Member.objects.get(group=york.group, profile=bea)
    balances.record_settlement(york.group, other, payer, 22000, first + 3 * DAY)

    old = _Trip("Old weekend", alice, bea)
    for n in (31, 30):
        old.spend("Pizza", 5000, today - n * DAY, food)

    bali = _Trip("Bali", alice, bea)
    bali.spend("Dinner", 4000, today, food)
    bali.plan(today - 4 * DAY, today + 5 * DAY, None)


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
