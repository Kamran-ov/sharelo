"""E2E fixture of ticket 096: the pantry of 094, and Alice may ask for meals and has not agreed yet.
The answer is in `ai/e2e_fake.py`."""

from accounts.models import Profile
from ledger.management.pantry_seed import seed_pantry
from ledger.models import Group


def seed_meals(home: Group) -> None:
    seed_pantry(home)
    Profile.objects.filter(user__email="a@example.com").update(ai_allowed=True)
