"""What the operator sees of the accounts (084): addresses and numbers. No name of a person or a
group, no expense, no description, no amount; `tests/test_operator_page.py` searches for them."""

import datetime
import shutil
from dataclasses import dataclass

from django.conf import settings
from django.db import connection
from django.db.models import BigIntegerField, Count, OuterRef, Q, QuerySet, Subquery, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from accounts.models import NoLimits, OperatorSwitch, Profile
from accounts.services import limits
from accounts.services.access import sign_up_open
from ai import spending
from ledger.errors import LedgerError
from ledger.models import Group, Receipt
from ledger.services import receipts

PAGE_SIZE = 50
NEAR_PERCENT = 80
SIGN_UP_DAYS = 30


def _per_account(rows: QuerySet, by: str, value) -> Coalesce:
    """One number per account, 0 without a row; a subquery each, so none multiplies another."""
    grouped = rows.filter(**{by: OuterRef("pk")}).order_by().values(by).annotate(n=value)
    return Coalesce(Subquery(grouped.values("n"), output_field=BigIntegerField()), 0)


def accounts() -> QuerySet[Profile]:
    made = Group.objects.filter(created_by=OuterRef("pk"))
    people = made.annotate(n=Count("members")).order_by("-n").values("n")[:1]
    return Profile.objects.select_related("user").annotate(
        receipt_bytes=_per_account(Receipt.all_objects.all(), "counts_for", Sum("bytes")),
        groups_made=_per_account(Group.objects.all(), "created_by", Count("pk")),
        largest_group=Coalesce(Subquery(people, output_field=BigIntegerField()), 0),
        expenses_today=_per_account(limits.typed_today(), "counts_for", Count("pk")),
        rows_today=_per_account(limits.imports_today(), "counts_for", Sum("rows_created")),
    )


def _near() -> Q:
    """80 % or more of any limit, for accounts that have limits."""

    def at(field: str, limit: int) -> Q:
        # The smallest whole number that is at least 80 % of the limit.
        return Q(**{f"{field}__gte": -(-limit * NEAR_PERCENT // 100)})

    return Q(no_limits=NoLimits.NONE, user__is_superuser=False) & (
        at("receipt_bytes", settings.LIMIT_RECEIPT_MB * limits.MIB)
        | at("groups_made", settings.LIMIT_GROUPS)
        | at("largest_group", settings.LIMIT_GROUP_MEMBERS)
        | at("expenses_today", settings.LIMIT_EXPENSES_PER_DAY)
        | at("rows_today", settings.LIMIT_IMPORT_ROWS)
    )


@dataclass(frozen=True)
class Page:
    rows: list[Profile]
    count: int
    number: int
    pages: int


def page(text: str, near: bool, number: int) -> Page:
    found = accounts()
    if text:
        found = found.filter(user__email__icontains=text)
    if near:
        found = found.filter(_near())
    count = found.count()
    pages = max(1, -(-count // PAGE_SIZE))
    number = min(max(1, number), pages)
    start = (number - 1) * PAGE_SIZE
    rows = list(found.order_by("-receipt_bytes", "pk")[start : start + PAGE_SIZE])
    ai = spending.per_account(timezone.now(), [p.pk for p in rows])
    for profile in rows:
        profile.ai_calls, profile.ai_cost = ai.get(profile.pk, (0, ""))
    return Page(rows, count, number, pages)


def totals() -> dict[str, int]:
    return Profile.objects.aggregate(
        accounts=Count("pk"),
        confirmed=Count("pk", filter=Q(email_verified_at__isnull=False)),
        blocked=Count("pk", filter=Q(user__is_active=False)),
        without_limits=Count("pk", filter=~Q(no_limits=NoLimits.NONE) | Q(user__is_superuser=True)),
    ) | {"near": accounts().filter(_near()).count()}


def sign_ups() -> list[tuple[datetime.date, int]]:
    """Newest day first; days without one are left out. Deleted accounts are not in it."""
    since = limits.day_start() - datetime.timedelta(days=SIGN_UP_DAYS - 1)
    new = Profile.objects.filter(created_at__gte=since).annotate(day=TruncDate("created_at"))
    counted = new.values("day").annotate(n=Count("pk")).order_by("-day")
    return [(r["day"], r["n"]) for r in counted]


def server() -> dict[str, int]:
    with connection.cursor() as cursor:
        # Only our own tables: pg_database_size would count the demos too (085).
        cursor.execute(
            "SELECT coalesce(sum(pg_total_relation_size(c.oid)), 0)::bigint FROM pg_class c "
            "WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'"
        )
        database = cursor.fetchone()[0]
    # Receipts from before 084, and those of accounts that were deleted.
    nobody = Receipt.all_objects.filter(counts_for__isnull=True).aggregate(n=Sum("bytes"))["n"]
    return {
        "database": database,
        "free": shutil.disk_usage(receipts.folder()).free,
        "nobody": nobody or 0,
    }


def sign_up_state() -> dict[str, bool]:
    return {"allowed": settings.REGISTRATION_OPEN, "open": sign_up_open()}


# ---- what the operator can change ----


def close_sign_up(closed: bool) -> None:
    OperatorSwitch.objects.update_or_create(
        name=OperatorSwitch.SIGN_UP_CLOSED, defaults={"on": closed}
    )


def set_no_limits(profile: Profile, on: bool) -> None:
    """`before_084` is a promise to those accounts and stays."""
    if profile.no_limits == NoLimits.BEFORE_084:
        raise LedgerError("always_free", "Accounts from before the limits never get any.")
    profile.no_limits = NoLimits.OPERATOR if on else NoLimits.NONE
    profile.save(update_fields=["no_limits"])


def set_ai(profile: Profile, on: bool) -> None:
    """Whether this account may use Claude (095). Also for the operator's own: off for everybody."""
    profile.ai_allowed = on
    profile.save(update_fields=["ai_allowed"])


def missing_settings() -> list[str]:
    """What the privacy page cannot say; shown on /admin/health/."""
    return [
        f"{name} is empty, so the privacy page cannot say it"
        for name in ("OPERATOR_NAME", "OPERATOR_CONTACT", "HOSTING")
        if not getattr(settings, name)
    ]
