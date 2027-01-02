"""E2E fixture of ticket 095: Alice may have receipts read and has not agreed yet. Two products on
the receipt of `ai/e2e_fake.py` are ticked on the list, and one is at home since today."""

import uuid

from django.utils import timezone

from accounts.models import Profile
from ai.models import AiCall, CallState
from ai.prices import NANO
from ledger.management.shopping_seed import seed_shopping
from ledger.models import Group
from pantry.models import PantryItem, ShoppingItem


def seed_ai(home: Group, used_up_dollars: int = 0) -> None:
    """`used_up_dollars`: this month's calls cost that much already."""
    seed_shopping(home)
    Profile.objects.filter(user__email="a@example.com").update(ai_allowed=True)
    ShoppingItem.objects.filter(
        group=home, finished_at__isnull=True, name__in=["Milk", "Bread"]
    ).update(ticked_at=timezone.now())
    PantryItem.objects.create(
        group=home,
        uid=uuid.uuid4(),
        name="Butter",
        name_key="butter",
        amount_milli=250_000,
        unit="g",
        place="fridge",
        since=timezone.localdate(),
    )
    if used_up_dollars:
        AiCall.objects.create(
            purpose="receipt",
            model="claude-haiku-5-5",
            state=CallState.DONE,
            highest_nano=used_up_dollars * NANO,
            cost_nano=used_up_dollars * NANO,
            created_at=timezone.now(),
        )
