"""E2E fixture of ticket 094: packs at home in all three places. Every day is counted from today, so
the specs see the same picture on any date. It comes on top of 093's list."""

import datetime
import uuid

from django.utils import timezone

from ledger.management.shopping_seed import seed_shopping
from ledger.models import Group
from pantry.models import PantryItem
from pantry.services.names import name_key

# name, amount, unit, place, best before, in the house since, opened, last touched (days from today)
AT_HOME = [
    ("Yogurt", 500_000, "g", "fridge", 1, -2, None, None),
    ("Spinach", 250_000, "g", "fridge", None, -6, None, None),
    ("Butter", 250_000, "g", "fridge", 30, -3, -1, -1),
    ("Parmesan", None, "", "fridge", 40, -25, None, None),
    ("Frozen peas", 750_000, "g", "freezer", None, -20, None, None),
    ("Pasta", 500_000, "g", "cupboard", None, -10, None, None),
    ("Pasta", 500_000, "g", "cupboard", None, -3, None, None),
    ("Rice", None, "", "cupboard", None, -100, None, None),
    ("Olive oil", 1_000_000, "ml", "cupboard", 200, -12, None, None),
]


def seed_pantry(home: Group) -> None:
    seed_shopping(home)

    def day(n: int | None) -> datetime.date | None:
        return None if n is None else timezone.localdate() + datetime.timedelta(days=n)

    PantryItem.objects.bulk_create(
        PantryItem(
            group=home,
            uid=uuid.uuid4(),
            name=name,
            name_key=name_key(name),
            amount_milli=amount,
            unit=unit,
            place=place,
            best_before=day(best),
            since=day(since),
            opened_on=day(opened),
            touched_on=day(touched),
        )
        for name, amount, unit, place, best, since, opened, touched in AT_HOME
    )
