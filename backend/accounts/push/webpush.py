"""The only module that sends Web Push (ticket 033). Tests stub `_webpush`.

A push failure never raises into the caller: an expense write or the cron job must not fail
because a phone's push service is down.
"""

import json
import logging
from enum import Enum
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.utils import timezone

from accounts.models import PushSubscription
from accounts.push.endpoints import endpoint_allowed
from sharelo.demo import schemas

logger = logging.getLogger(__name__)

# requests has no default timeout; event pushes run in the actor's request (on_commit).
PUSH_TIMEOUT_SECONDS = 5
TTL_SECONDS = 24 * 3600
GONE = (404, 410)


class Outcome(Enum):
    SENT = "sent"
    GONE = "gone"
    FAILED = "failed"


def _webpush(subscription_info: dict, data: str, timeout: float) -> int:
    """POST one push; returns the push service's HTTP status. The seam tests replace."""
    if settings.E2E:
        # Playwright servers never reach a push service (docs/e2e.md).
        logger.info("E2E: push to %s not sent", urlsplit(subscription_info["endpoint"]).hostname)
        return 201
    from pywebpush import WebPushException, webpush

    try:
        response = webpush(
            subscription_info,
            data=data,
            vapid_private_key=settings.VAPID_PRIVATE_KEY,
            vapid_claims={"sub": settings.VAPID_SUBJECT},
            timeout=timeout,
            ttl=TTL_SECONDS,
        )
    except WebPushException as exc:
        if exc.response is None:
            raise requests.ConnectionError(str(exc)) from exc
        return exc.response.status_code
    return response.status_code  # type: ignore[union-attr]


def send(sub: PushSubscription, payload: dict) -> Outcome:
    host = urlsplit(sub.endpoint).hostname
    if schemas.current() is not None:
        logger.warning("push skipped: a demo sends none")
        return Outcome.FAILED
    if not endpoint_allowed(sub.endpoint):
        logger.warning("push skipped: endpoint host %s is not a push service", host)
        return Outcome.FAILED
    info = {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}}
    try:
        status = _webpush(info, json.dumps(payload), PUSH_TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        logger.warning("push to %s failed: %s", host, type(exc).__name__)
        return Outcome.FAILED
    except Exception:
        # e.g. keys the browser sent that do not encrypt; never fail the caller's write.
        logger.exception("push to %s failed", host)
        return Outcome.FAILED
    if status in GONE:
        PushSubscription.objects.filter(pk=sub.pk).delete()
        return Outcome.GONE
    if 200 <= status < 300:
        PushSubscription.objects.filter(pk=sub.pk).update(last_success_at=timezone.now())
        return Outcome.SENT
    logger.warning("push to %s failed: HTTP %s", host, status)
    return Outcome.FAILED
