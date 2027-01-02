"""The money for Claude (095, ADR 043). Exact under load, unlike the limits of 084: those protect a
disk, these protect the operator's money and the app's threads. So nobody is exempt, neither
`Profile.no_limits` nor the operator, and `limits.exempt` is never asked here.

`reserve` counts the highest possible cost before the call, `settle` puts the real one in its place.
Whatever goes wrong in between, the higher number stays.
"""

import datetime
import logging

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Count, Q, QuerySet, Sum
from django.utils import timezone

from accounts.models import Profile
from accounts.services.limits import day_start
from ai import prices
from ai.models import AiCall, CallState
from ledger.errors import LedgerError

log = logging.getLogger(__name__)

# The server has 8 threads (ADR 028), and a call can take more than a minute.
AT_ONCE = 3
# Above the longest call: 10 s for a first try, 5 s of waiting, 75 s, and 30 s to spare. A call
# that was not finished by then never ended: the server was restarted or killed.
RUNNING_ENDS = datetime.timedelta(seconds=120)
KEEP = datetime.timedelta(days=400)

_LOCK = 95_095  # one for the whole server; nothing else uses this number


def month_start(now: datetime.datetime) -> datetime.datetime:
    """In UTC, as the Claude Console counts, so that the two can be compared."""
    utc = now.astimezone(datetime.UTC)
    return utc.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _next_month(now: datetime.datetime) -> datetime.datetime:
    return (month_start(now) + datetime.timedelta(days=32)).replace(day=1)


def month_limit_nano() -> int:
    return settings.AI_MONTHLY_LIMIT_USD * prices.NANO


def _of_the_month(now: datetime.datetime) -> QuerySet[AiCall]:
    return AiCall.objects.filter(created_at__gte=month_start(now))


def spent(now: datetime.datetime) -> int:
    rows = _of_the_month(now)
    return rows.aggregate(n=Sum("cost_nano"))["n"] or 0


def _end_the_lost(now: datetime.datetime) -> None:
    """They stop blocking others and keep their highest cost: nobody knows what they cost."""
    lost = AiCall.objects.filter(state=CallState.RUNNING, created_at__lte=now - RUNNING_ENDS)
    lost.update(state=CallState.FAILED, outcome="never_ended", finished_at=now)


def reserve(
    profile: Profile, purpose: str, model: str, highest: int, *, retry: bool = False
) -> AiCall:
    """Room for one call, or a refusal. `durable`: inside another transaction the lock would be
    held during the whole call, and the row would be invisible to everybody else."""
    now = timezone.now()
    refused: LedgerError | None = None
    with transaction.atomic(durable=True):
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [_LOCK])
        _end_the_lost(now)
        refused = _refusal(profile, highest, retry, now)
        if refused is None:
            return AiCall.objects.create(
                profile=profile,
                purpose=purpose,
                model=model,
                highest_nano=highest,
                cost_nano=highest,
                retry=retry,
                created_at=now,
            )
    raise refused  # outside, so that what `_end_the_lost` wrote stays


def _refusal(
    profile: Profile, highest: int, retry: bool, now: datetime.datetime
) -> LedgerError | None:
    if spent(now) + highest > month_limit_nano():
        again = _next_month(now)
        return LedgerError(
            "ai_month_limit",
            "This server has used its money for Claude this month. "
            f"It works again on {again.day} {again:%B}.",
        )
    limit = settings.AI_CALLS_PER_DAY
    mine = AiCall.objects.filter(profile=profile, retry=False, created_at__gte=day_start())
    if not retry and mine.count() >= limit:
        return LedgerError(
            "ai_day_limit",
            f"You have asked Claude {limit} times today, the most for one day.",
            {"limit": limit},
        )
    if AiCall.objects.filter(state=CallState.RUNNING).count() >= AT_ONCE:
        return LedgerError(
            "ai_busy", "Claude is busy with other questions of this server. Try again in a minute."
        )
    return None


def settle(call: AiCall, usage: prices.Usage, outcome: str = "") -> None:
    """The real cost. Also for an answer that is of no use: it was paid for."""
    real = prices.cost(call.model, usage)
    if real > call.highest_nano:
        log.error("call %d cost more than possible: %d > %d", call.pk, real, call.highest_nano)
    _end(
        call,
        state=CallState.FAILED if outcome else CallState.DONE,
        outcome=outcome,
        cost_nano=real,
        tokens_in=usage.prompt,
        tokens_out=usage.output,
    )


def fail(call: AiCall, outcome: str, *, free: bool) -> None:
    """`free`: Claude refused before its model ran. Otherwise the highest cost stays."""
    _end(
        call,
        state=CallState.FAILED,
        outcome=outcome[:40],
        cost_nano=0 if free else call.highest_nano,
    )


def _end(call: AiCall, **values) -> None:
    AiCall.objects.filter(pk=call.pk).update(finished_at=timezone.now(), **values)


def forget_old(now: datetime.datetime) -> int:
    """A record of costs, not of the ledger: nobody needs it after the year's bill (ADR 043)."""
    return AiCall.objects.filter(created_at__lt=now - KEEP).delete()[0]


# ---- for the operator's page ----


def overview(now: datetime.datetime) -> dict:
    rows = _of_the_month(now)
    found = rows.aggregate(
        nano=Sum("cost_nano"),
        calls=Count("id"),
        running=Count("id", filter=Q(state=CallState.RUNNING, created_at__gt=now - RUNNING_ENDS)),
    )
    failed = AiCall.objects.filter(state=CallState.FAILED).order_by("-created_at").first()
    return {
        "on": bool(settings.ANTHROPIC_API_KEY),
        "cost": prices.dollars(found["nano"] or 0),
        "limit": settings.AI_MONTHLY_LIMIT_USD,
        "calls": found["calls"],
        "running": found["running"],
        "prices_checked": prices.CHECKED,
        "failed": failed,
    }


def per_account(now: datetime.datetime, profile_ids: list[int]) -> dict[int, tuple[int, str]]:
    """(calls, cost) of this month, for the accounts that made any."""
    rows = _of_the_month(now).filter(profile__in=profile_ids)
    found = rows.values("profile").annotate(n=Count("id"), nano=Sum("cost_nano"))
    return {r["profile"]: (r["n"], prices.dollars(r["nano"])) for r in found}
