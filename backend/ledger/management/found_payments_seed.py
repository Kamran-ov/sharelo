"""E2E fixture of ticket 066: payments that repeat, in Home, 50/50 by Alice and Bea.

Dates end a few days before today (Rome), because only current payments are suggested. Suggested:
Insurance 240.00 yearly, Cleaner 25.00 weekly, Hosting 20.00 USD monthly, Netflix 11.99 monthly
and Gym 40.00 monthly, which came from a bank file. Tracked: Spotify (10.99, two months ago
12.99) and Magazine 8.00, which stopped. Not suggested: Esselunga, twelve weekly receipts.
"""

import datetime
from decimal import Decimal

from django.utils import timezone

from ledger.models import Category, Group, Member
from ledger.services import subscriptions, tracked
from ledger.services.expenses import create_expense_from_preset
from ledger.services.recurring_finder import step

RECEIPTS = (4210, 8730, 3390, 6120, 9915, 5048, 7702, 3875, 10240, 6655, 4490, 8105)


class _Seed:
    def __init__(self, home: Group):
        self.home = home
        self.today = timezone.localdate()
        self.alice = Member.objects.get(group=home, display_name="Alice")
        self.category = Category.objects.get(
            is_default=True, parent__name="Uncategorized", name="General"
        )

    def ago(self, days: int) -> datetime.date:
        return self.today - datetime.timedelta(days=days)

    def pay(self, name: str, cents: int, day: datetime.date, **extra) -> None:
        create_expense_from_preset(
            self.home,
            preset="equal",
            payer_id=self.alice.id,
            description=name,
            currency="EUR",
            date=day,
            category=self.category,
            **(extra if "original_amount_cents" in extra else {"amount_cents": cents, **extra}),
        )

    def run(self, name: str, amounts, last: datetime.date, frequency="monthly", **extra) -> None:
        for n, cents in enumerate(amounts):
            more = {k: v(n) if callable(v) else v for k, v in extra.items()}
            self.pay(name, cents, step(last, frequency, n - len(amounts) + 1), **more)

    def track(self, day: datetime.date) -> None:
        """Track everything suggested on `day`."""
        rules = subscriptions.active_rules([self.home.id], day)
        for s in tracked.overview(self.home, rules, day).suggestions:
            tracked.answer(self.home, s.expense_id, "track", rules, day)


def seed_found_payments(home: Group) -> None:
    seed = _Seed(home)
    seed.run("Magazine", [800] * 4, seed.ago(70))
    seed.track(seed.ago(69))
    seed.run("Spotify", [1099] * 5 + [1299] * 2, seed.ago(4))
    seed.track(seed.today)
    seed.run("Netflix", [1199] * 5, seed.ago(3))
    seed.run("Cleaner", [2500] * 5, seed.ago(2), "weekly")
    seed.run("Insurance", [24000] * 2, seed.ago(40), "yearly")
    gym = {"source": "bank", "external_id": lambda n: f"bk:0:gym-{n}"}
    seed.run("Gym", [4000] * 4, seed.ago(6), **gym)
    rates = [Decimal(r) for r in ("0.90", "0.95", "0.88", "0.92")]
    seed.run(
        "Hosting",
        [0] * 4,
        seed.ago(5),
        original_amount_cents=2000,
        original_currency="USD",
        rate_used=lambda n: rates[n],
    )
    seed.run("Esselunga", RECEIPTS, seed.ago(1), "weekly")


def seed_tracked(home: Group, count: int) -> None:
    seed = _Seed(home)
    for n in range(count):
        name = f"Service {chr(65 + n)}"
        seed.run(name, [999 + 100 * n] * 12, seed.ago(3 + n % 20))
    seed.track(seed.today)
