"""Devices and preferences for Web Push (ticket 033); sending is `accounts/push/webpush.py`."""

from django.conf import settings

from accounts.models import Profile, PushSubscription
from accounts.push.endpoints import check_endpoint
from ledger.errors import LedgerError

PREF_FIELDS = {
    "expenses": "notify_expenses",
    "payments": "notify_payments",
    "weekly": "notify_weekly",
    "budgets": "notify_budgets",
    "prices": "notify_prices",
    "reminders": "notify_reminders",
}
USER_AGENT_MAX = 300


def require_enabled() -> None:
    if not settings.PUSH_ENABLED:
        raise LedgerError("push_disabled", "push notifications are not configured")


def subscribe(
    profile: Profile, endpoint: str, p256dh: str, auth: str, user_agent: str = ""
) -> None:
    """Upsert on the endpoint: one browser is one row, owned by whoever registered it last."""
    require_enabled()
    check_endpoint(endpoint)
    PushSubscription.objects.update_or_create(
        endpoint=endpoint,
        defaults={
            "profile": profile,
            "p256dh": p256dh,
            "auth": auth,
            "user_agent": user_agent[:USER_AGENT_MAX],
        },
    )


def unsubscribe(profile: Profile, endpoint: str) -> None:
    """Only the caller's own row; an unknown endpoint is already gone."""
    PushSubscription.objects.filter(profile=profile, endpoint=endpoint).delete()


def forget_devices(profile: Profile) -> None:
    """A device keeps getting names and amounts after its session ended, so every event that
    ends sessions also ends the devices (067). The page registers its own device again."""
    PushSubscription.objects.filter(profile=profile).delete()


def preferences(profile: Profile) -> dict[str, bool]:
    return {name: getattr(profile, field) for name, field in PREF_FIELDS.items()}


def set_preferences(profile: Profile, changes: dict[str, bool]) -> dict[str, bool]:
    for name, value in changes.items():
        setattr(profile, PREF_FIELDS[name], value)
    profile.save(update_fields=[PREF_FIELDS[n] for n in changes])
    return preferences(profile)
