"""What one account may add (084, ADR 039). Every number, every count and every message of the
limits is here; the values are in the settings (`LIMIT_*`). The one for the shopping list (093)
is per group: its rows say nothing about who made them.

They protect the disk of one small server, not money: a few requests at the same moment can each
see "one below" and go over together. No lock, or a person's own expenses would wait for each other.

Not here: the limits for Claude (095, `ai/spending.py`). Those protect money, are exact, and count
for everybody, also for an account that `exempt` lets through.
"""

import datetime
from collections.abc import Collection
from dataclasses import dataclass

from django.conf import settings
from django.db.models import QuerySet, Sum
from django.utils import timezone

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import Expense, Group, ImportBatch, Member, Receipt, Source

MIB = 1024 * 1024
ASK = "The operator of this server can change it."


@dataclass(frozen=True)
class Whom:
    """The account a write counts for. None = nobody in the group has one: the group's own rows
    without an account are counted instead."""

    group: Group | None
    profile: Profile | None
    free: bool

    def rows(self, queryset: QuerySet, group_path: str) -> QuerySet:
        if self.profile is not None:
            return queryset.filter(counts_for=self.profile)
        return queryset.filter(counts_for__isnull=True, **{group_path: self.group})


def exempt(profile: Profile) -> bool:
    return bool(profile.no_limits) or profile.user.is_superuser


def _carrier(group: Group) -> Profile | None:
    """Who a guest's write counts for: the account that made the group; else one without limits, so
    that a household from before 084 stays free; else the one that has been here longest."""
    rows = Member.objects.filter(group=group, profile__isnull=False).select_related("profile__user")
    members = list(rows.order_by("guest_claimed_at", "id"))
    creator = [m for m in members if m.profile_id == group.created_by_id]
    free = [m for m in members if exempt(m.profile)]
    found = creator or free or members
    return found[0].profile if found else None


def whom(group: Group, acting: Profile | None) -> Whom:
    profile = acting or _carrier(group)
    return Whom(group, profile, profile is not None and exempt(profile))


def day_start() -> datetime.datetime:
    """Midnight in the server's zone, the start of "today" everywhere."""
    return timezone.make_aware(datetime.datetime.combine(timezone.localdate(), datetime.time.min))


def typed_today() -> QuerySet[Expense]:
    """What counts for the day, deleted ones too. Rules come from a job, and imported rows were
    counted at the import."""
    return Expense.all_objects.filter(source=Source.MANUAL, created_at__gte=day_start())


def imports_today() -> QuerySet[ImportBatch]:
    return ImportBatch.objects.filter(started_at__gte=day_start())


def _refuse(code: str, message: str, limit: int) -> LedgerError:
    return LedgerError(code, message, {"limit": limit})


def check_groups(profile: Profile) -> None:
    limit = settings.LIMIT_GROUPS
    if not exempt(profile) and Group.objects.filter(created_by=profile).count() >= limit:
        raise _refuse(
            "limit_groups",
            f"You have created {limit} groups, the most for one account. {ASK}",
            limit,
        )


def check_members(group: Group | None, acting: Profile | None, adding: int = 1) -> None:
    """Everybody the group ever had counts, also people who left: their names and rows stay.
    `group` None = one that `acting` is about to make, where they are the first."""
    limit = settings.LIMIT_GROUP_MEMBERS
    held = 1 if group is None else group.members.count()
    if held + adding <= limit or (acting is not None and exempt(acting)):
        return
    if group is not None and whom(group, None).free:
        return
    raise _refuse(
        "limit_members",
        f"A group can have {limit} people, also counting those who left. {ASK}",
        limit,
    )


def check_expenses(who: Whom) -> None:
    limit = settings.LIMIT_EXPENSES_PER_DAY
    if who.free:
        return
    if who.rows(typed_today(), "group").count() >= limit:
        raise _refuse(
            "limit_expenses",
            f"{limit} expenses were added today, the most for one day. "
            "This one can be added tomorrow.",
            limit,
        )


def check_shopping(who: Whom, group: Group, adding: int) -> None:
    """`adding` without repeats. The device keeps what is refused and sends it again."""
    from pantry.models import ShoppingChange

    limit = settings.LIMIT_SHOPPING_PER_DAY
    if who.free:
        return
    today = ShoppingChange.objects.filter(group=group, created_at__gte=day_start())
    if today.count() + adding > limit:
        raise _refuse(
            "limit_shopping",
            f"The list was changed {limit:,} times today, the most for one day. "
            "This goes out tomorrow.",
            limit,
        )


def check_import_rows(who: Whom, new_rows: int) -> None:
    """`new_rows` without duplicates. One import and all imports of a day have the same limit, or
    one account could import the limit a thousand times."""
    limit = settings.LIMIT_IMPORT_ROWS
    if who.free or new_rows == 0:
        return
    before = who.rows(imports_today(), "group").aggregate(n=Sum("rows_created"))["n"] or 0
    if before + new_rows <= limit:
        return
    rows = "1 new row" if new_rows == 1 else f"{new_rows:,} new rows"
    already = f" You have imported {before:,} today." if before else ""
    raise _refuse(
        "limit_import_rows",
        f"This would add {rows}. {limit:,} can be imported in one day.{already} "
        "Nothing was imported.",
        limit,
    )


def check_receipts(who: Whom, new_bytes: int) -> None:
    """Deleted receipts count until their file is erased, because they are still on the disk."""
    limit = settings.LIMIT_RECEIPT_MB
    if who.free:
        return
    held = who.rows(Receipt.all_objects.all(), "expense__group").aggregate(n=Sum("bytes"))["n"] or 0
    if held + new_bytes > limit * MIB:
        raise _refuse(
            "limit_receipts",
            f"Receipts can take {limit} MB in total, and this one does not fit. "
            f"Deleted receipts count for 30 more days. {ASK}",
            limit,
        )


def check_import(
    group: Group | None, profile: Profile, new_rows: int, new_people: Collection
) -> None:
    """Everything a Splitwise import would add, asked before it adds anything: the preview says it.
    `group` None = the import makes the group."""
    if group is None:
        check_groups(profile)
    if new_people:
        check_members(group, profile, len(new_people))
    check_import_rows(Whom(group, profile, exempt(profile)), new_rows)
