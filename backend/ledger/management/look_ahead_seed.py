"""E2E fixture of ticket 080: a household whose running month looks ahead, whatever today is.

Three full months of everyday spending (and an older expense, so the first of them is full), a sofa
last month, and in Home, split by Alice and Bea:

  tracked   Netflix 17.99, expected today · Spotify 12.99, expected today and waiting as 14.99 in
            Alice's bank review
  rule      Internet 30.00, ten days from today
  found     Landlord 700.00, paid three days ago and never answered
"""

import datetime

from django.utils import timezone

from importers.models import PendingBankRow
from ledger.management.found_payments_seed import _Seed
from ledger.models import Category, Group, ImportBatch
from ledger.services import recurring
from ledger.services.recurring_finder import step

# (day of the month, shop, cents); no two months alike, so none of it looks recurring.
EVERYDAY = (
    ((4, "Market", 21000), (17, "Butcher", 14000), (26, "Baker", 9000)),
    ((7, "Fishmonger", 18000), (13, "Cheese shop", 12500), (22, "Wine shop", 16000)),
    ((2, "Greengrocer", 17500), (11, "Delicatessen", 15000), (28, "Pasta shop", 12000)),
)


def seed_look_ahead(home: Group) -> None:
    seed = _Seed(home)
    seed.category = Category.objects.get(
        is_default=True, parent__name="Food and drink", name="Groceries"
    )
    first = seed.today.replace(day=1)
    seed.pay("Older", 100, step(first, "monthly", -4))
    for n, rows in enumerate(EVERYDAY):
        month = step(first, "monthly", n - 3)
        for day, shop, cents in rows:
            seed.pay(shop, cents, month.replace(day=day))
    seed.pay("Sofa", 90000, step(first, "monthly", -1).replace(day=14))

    last = step(seed.today, "monthly", -1)
    seed.run("Netflix", [1799] * 3, last)
    seed.run("Spotify", [1299] * 3, last)
    seed.track(last)
    seed.run("Landlord", [70000] * 4, seed.ago(3))
    PendingBankRow.objects.create(
        group=home,
        uploaded_by=seed.alice,
        source="bank",
        import_batch=ImportBatch.objects.create(group=home, source="bank", rows_seen=1),
        date=seed.today,
        amount_cents=1499,
        currency="EUR",
        description="Spotify",
        external_id="bkref:0:look-ahead",
        raw={},
    )
    due = timezone.localdate() + datetime.timedelta(days=10)
    recurring.create_rule(
        home,
        description="Internet",
        amount_cents=3000,
        payer=seed.alice,
        split_type="equal",
        category=seed.category,
        frequency="monthly",
        day_of_month=due.day,
        start_date=due,
    )
