"""Ticket 033: the push seam (`accounts.push.webpush._webpush`) replaced by a recorder."""

import json

from accounts.models import PushSubscription


class PushStub:
    def __init__(self):
        self.calls: list[dict] = []
        self.status = 201
        self.raises: Exception | None = None
        # Endpoints that answer 500 (044: some devices fail, others take it).
        self.failing: set[str] = set()

    def __call__(self, subscription_info: dict, data: str, timeout: float) -> int:
        self.calls.append(
            {
                "endpoint": subscription_info["endpoint"],
                "payload": json.loads(data),
                "timeout": timeout,
            }
        )
        if self.raises is not None:
            raise self.raises
        if subscription_info["endpoint"] in self.failing:
            return 500
        return self.status

    def payloads(self, endpoint: str | None = None) -> list[dict]:
        return [c["payload"] for c in self.calls if endpoint is None or c["endpoint"] == endpoint]

    def bodies(self, endpoint: str | None = None) -> list[str]:
        return [p["body"] for p in self.payloads(endpoint)]


def device(profile, name: str | None = None) -> PushSubscription:
    name = name or f"dev-{profile.id}"
    return PushSubscription.objects.create(
        profile=profile,
        endpoint=f"https://fcm.googleapis.com/fcm/send/{name}",
        p256dh="BPk" + "x" * 84,
        auth="authsecret",
    )
