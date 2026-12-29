"""The groups list (`GET groups/`, 055 + 056): one row per group the session is in, with the
figures the list shows and filters on, and the section the row belongs in.

Everything is computed per request (FACTS "Balances are computed"), in a constant number of
queries however many groups the person has. The section rule lives here only; the client groups
rows by `section` and filters them, it never decides one.
"""

import datetime
from dataclasses import dataclass

from django.db.models import Count, Exists, Max, Min, OuterRef, Q, QuerySet, Subquery
from django.db.models.functions import ExtractYear
from django.utils import timezone

from accounts.models import Profile
from ledger.models import (
    Expense,
    ExpenseSplit,
    Group,
    GroupLink,
    GroupPreference,
    Member,
    Settlement,
    SplitType,
)
from ledger.services import balances, trips

# A settled group with activity (or created) this recently still counts as Active. Not 051's
# span rule: same number, different meaning.
ACTIVE_DAYS = 60

MAIN, ACTIVE, SETTLED, HIDDEN = "main", "active", "settled", "hidden"


@dataclass(frozen=True)
class GroupRow:
    group: Group
    member_count: int
    is_main: bool
    link_active: bool | None
    my_net_cents: int
    last_activity: datetime.date | None
    first_date: datetime.date | None
    last_date: datetime.date | None
    years: list[int]
    settled: bool
    has_my_personal: bool
    hidden_for_me: bool
    section: str


def _latest(model, group_ref: OuterRef):
    rows = model.objects.filter(group=group_ref).order_by().values("group")
    return Subquery(rows.annotate(last=Max("date")).values("last")[:1])


def _span(field: str, agg):
    rows = Expense.objects.filter(group=OuterRef("pk")).order_by().values("group")
    return Subquery(rows.annotate(v=agg(field)).values("v")[:1])


def is_settled(group: Group) -> bool:
    """Every member's net in the group is 0 (one currency per group, so that is all of it)."""
    nets = balances.net_balances(group)
    return all(cents == 0 for cents in nets.values())


def _activity_after(model, hidden_ref):
    return Exists(
        model.all_objects.filter(group=OuterRef("group_id")).filter(
            Q(created_at__gt=hidden_ref) | Q(deleted_at__gt=hidden_ref)
        )
    )


def section_for(
    *,
    is_main: bool,
    hidden_for_me: bool,
    settled: bool,
    last_activity: datetime.date | None,
    created: datetime.date,
    today: datetime.date,
    finished: bool = False,
) -> str:
    """`finished`: a trip that is over (082) is put away as soon as it is settled."""
    if is_main:
        return MAIN
    if hidden_for_me:
        return HIDDEN
    if not settled:
        return ACTIVE
    if finished:
        return SETTLED
    since = today - datetime.timedelta(days=ACTIVE_DAYS)
    recent = max(d for d in (last_activity, created) if d is not None)
    return ACTIVE if recent >= since else SETTLED


def groups_of(profile: Profile | None, guest_member_ids: list[int]) -> QuerySet[Group]:
    """The groups this session is in: the account's, and those of the guests it holds. The one
    condition behind every list of groups (082: also Compare trips)."""
    mine = Q(pk__in=[])
    if profile is not None:
        mine |= Q(members__profile=profile)
    if guest_member_ids:
        mine |= Q(members__id__in=guest_member_ids)
    return Group.objects.filter(pk__in=Group.objects.filter(mine).values("pk"))


def list_rows(
    profile: Profile | None, guest_member_ids: list[int], today: datetime.date
) -> list[GroupRow]:
    found = list(
        groups_of(profile, guest_member_ids)
        .annotate(
            member_count=Count("members", distinct=True),
            last_expense=_latest(Expense, OuterRef("pk")),
            last_settlement=_latest(Settlement, OuterRef("pk")),
            first_date=_span("date", Min),
            last_date=_span("date", Max),
        )
        .order_by("-id")
    )
    ids = [g.pk for g in found]
    # The session's own member per group: its profile's, else a guest member it holds.
    mine_members = Q(id__in=guest_member_ids) if guest_member_ids else Q(pk__in=[])
    if profile is not None:
        mine_members |= Q(profile=profile)
    members = list(
        Member.objects.filter(group_id__in=ids).values_list("id", "group_id", "profile_id")
    )
    guest_ids = set(guest_member_ids)
    my_member: dict[int, int] = {}
    for mid, gid, pid in members:
        if (profile is not None and pid == profile.pk) or (
            mid in guest_ids and gid not in my_member
        ):
            my_member[gid] = mid
    nets = balances.nets_for_members([mid for mid, _, _ in members])
    open_groups = {gid for mid, gid, _ in members if nets.get(mid, 0) != 0}

    years: dict[int, list[int]] = {}
    for gid, year in (
        Expense.objects.filter(group_id__in=ids)
        .annotate(year=ExtractYear("date"))
        .values_list("group_id", "year")
        .distinct()
        .order_by("year")
    ):
        years.setdefault(gid, []).append(year)
    personal = set(
        ExpenseSplit.objects.filter(
            member_id__in=list(my_member.values()),
            expense__split_type=SplitType.PERSONAL,
            expense__deleted_at__isnull=True,
        ).values_list("member__group_id", flat=True)
    )

    active: dict[int, bool] = {}
    hidden: dict[int, bool] = {}
    if profile is not None:
        active = dict(
            GroupLink.objects.filter(profile=profile, sub_group_id__in=ids).values_list(
                "sub_group_id", "active"
            )
        )
        for gid, after_e, after_s in (
            GroupPreference.objects.filter(
                profile=profile, group_id__in=ids, hidden_at__isnull=False
            )
            .annotate(
                after_e=_activity_after(Expense, OuterRef("hidden_at")),
                after_s=_activity_after(Settlement, OuterRef("hidden_at")),
            )
            .values_list("group_id", "after_e", "after_s")
        ):
            hidden[gid] = not (after_e or after_s)

    spans = trips.spans(found)
    rows = []
    for g in found:
        finished_from = spans[g.pk].finished_from if g.pk in spans else None
        is_main = profile is not None and profile.main_group_id == g.pk
        settled = g.pk not in open_groups
        last_activity = max(
            (d for d in (g.last_expense, g.last_settlement) if d is not None), default=None
        )
        hidden_for_me = settled and hidden.get(g.pk, False) and not is_main
        rows.append(
            GroupRow(
                group=g,
                member_count=g.member_count,
                is_main=is_main,
                link_active=active.get(g.pk),
                my_net_cents=nets.get(my_member.get(g.pk, -1), 0),
                last_activity=last_activity,
                first_date=g.first_date,
                last_date=g.last_date,
                years=years.get(g.pk, []),
                settled=settled,
                has_my_personal=g.pk in personal,
                hidden_for_me=hidden_for_me,
                section=section_for(
                    is_main=is_main,
                    hidden_for_me=hidden_for_me,
                    settled=settled,
                    last_activity=last_activity,
                    created=timezone.localdate(g.created_at),
                    today=today,
                    finished=finished_from is not None and finished_from <= today,
                ),
            )
        )
    return rows
