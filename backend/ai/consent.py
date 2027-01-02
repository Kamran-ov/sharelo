"""Who may use Claude, and who agreed to it (095, ADR 043). Every route that causes a call asks
`require`; `/api/me` shows `state`, and the app has no button while that is None."""

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.models import Profile
from ai.models import AiConsent
from ledger.errors import LedgerError

# Of the text in frontend/src/lib/aiConsent.ts. Raise both when it says something new: everybody is
# asked again.
VERSION = 2  # 096: meals, and the food rules of a group


def may_use(profile: Profile | None) -> bool:
    """A key on the server, and the operator's switch for this account. A guest never."""
    return bool(settings.ANTHROPIC_API_KEY) and profile is not None and profile.ai_allowed


def _in_force(profile: Profile):
    return AiConsent.objects.filter(profile=profile, version=VERSION, taken_back_at__isnull=True)


def state(profile: Profile | None) -> dict | None:
    return {"agreed": _in_force(profile).exists()} if may_use(profile) else None


def require(profile: Profile | None) -> Profile:
    if profile is None or not may_use(profile):
        raise LedgerError("ai_off", "This account cannot use it.")
    if not _in_force(profile).exists():
        raise LedgerError("ai_consent_needed", "Read and agree first what is sent, and to whom.")
    return profile


@transaction.atomic
def agree(profile: Profile, version: int) -> None:
    if version != VERSION:
        raise LedgerError("ai_consent_needed", "The text has changed. Load the page again.")
    AiConsent.objects.bulk_create(
        [AiConsent(profile=profile, version=VERSION, agreed_at=timezone.now())],
        ignore_conflicts=True,  # agreed already, perhaps in another tab
    )


def take_back(profile: Profile) -> None:
    """Of every version. The rows stay, with the time."""
    rows = AiConsent.objects.filter(profile=profile, taken_back_at__isnull=True)
    rows.update(taken_back_at=timezone.now())


def since(profile: Profile) -> str | None:
    """For the account's download."""
    row = _in_force(profile).first()
    return row.agreed_at.isoformat() if row else None
