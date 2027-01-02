"""Groups, membership and the link between a profile's main group and its other groups.

A profile with a main group gets an active `GroupLink` to every other group it creates or joins;
`_auto_link` is the single place that rule lives. Every link write and every main-group change
first locks the profile row (`_locked_profile`, 051). Guests (no profile) never get a link or a main
group. `as_main` adopts a group as the profile's main group instead of linking it, which is how
two partners end up sharing one Home.

Claim state (017): a member with a profile is joined; without one it is a guest when
`guest_claimed_at` is set and unclaimed otherwise. Only `add_placeholder_member` creates unclaimed
members, and every claim is one guarded UPDATE so two people can never take the same name.

`move_debt_to_home` writes the twin settlement pair in one transaction, with the trip group row
locked so two concurrent calls cannot both spend the same debt.

Solo groups (036): a group with exactly one member (placeholders and guests count) is a personal
tracker. It is computed from the member count and never stored, so every group is solo from
creation until a second member exists, and there is no way back (members are never removed).
"""

import datetime
from collections.abc import Iterable
from dataclasses import dataclass, field

from django.db import IntegrityError, connection, transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from accounts.models import Profile
from accounts.services import limits
from accounts.services.access import forget_guest, require_confirmed
from ledger.errors import LedgerError
from ledger.models import (
    Group,
    GroupKind,
    GroupLink,
    GroupPreference,
    Member,
    RecurringRule,
    Settlement,
    new_share_token,
)
from ledger.services import insights
from ledger.services.balances import net_balances, simplify_debts
from ledger.services.recurring import pause_rules_needing

SOLO_SPLIT_KEYS = ("payer_member", "preset", "params", "payers", "splits", "split_type")
SOLO_RULE_SPLIT_KEYS = ("payer", "split_type", "split_params")


def is_solo(group: Group) -> bool:
    return group.members.count() == 1


def solo_member(group: Group) -> Member | None:
    """The only member of a solo group, else None. One query."""
    members = list(group.members.all()[:2])
    return members[0] if len(members) == 1 else None


def require_shared(group: Group) -> None:
    """Balances, settle-up, the share summary and move-to-home make no sense for one person."""
    if is_solo(group):
        raise LedgerError("solo_group", "this group has one person: nothing to settle or share")


def check_solo_body(group: Group, keys: Iterable[str], split_keys: Iterable[str]) -> Member | None:
    """In a solo group the payer and split are fixed (the only member, `personal`), so a body that
    names either is refused rather than silently overridden. Returns the solo member, or None for
    a shared group (whose normal rules then apply)."""
    member = solo_member(group)
    if member is None:
        return None
    named = sorted(set(keys) & set(split_keys))
    if named:
        raise LedgerError("solo_group_no_split", f"a one-person group takes no {', '.join(named)}")
    return member


def _locked_profile(profile: Profile) -> Profile:
    """The profile row, locked until the caller's transaction commits: the one lock every link
    write and every main-group change takes (051, ADR 016), so a join racing a change of main
    group links to whichever main group commits first. Read `main_group_id` from the returned
    row, never from the caller's possibly stale instance."""
    if not connection.in_atomic_block:
        raise RuntimeError("the profile lock needs a transaction to hold it until commit")
    return Profile.objects.select_for_update().get(pk=profile.pk)


def _adopt_main(profile: Profile, group: Group) -> None:
    locked = _locked_profile(profile)
    if locked.main_group_id is not None:
        raise LedgerError("main_group_exists", f"profile {profile.pk} already has a main group")
    locked.main_group = group
    locked.save(update_fields=["main_group"])
    profile.main_group = group
    _make_home(group)


def _auto_link(profile: Profile, group: Group) -> None:
    main_group_id = _locked_profile(profile).main_group_id
    if main_group_id is None or main_group_id == group.pk:
        return
    # get_or_create: an existing, possibly deactivated, link must stay as the user left it.
    GroupLink.objects.get_or_create(
        profile_id=profile.pk, sub_group=group, defaults={"main_group_id": main_group_id}
    )


@transaction.atomic
def set_main_group(profile: Profile, group: Group) -> Profile:
    """Makes `group` the profile's main group (051, ADR 016). Only this profile's row and links
    change; a partner who shares the old main group keeps it.

    No main group yet: every other group of the profile is linked to the new one (the 006 rule).
    Otherwise ALL of the person's links move to the new main group, each keeping its `active`
    flag, and the link whose sub-group is the new main group is turned around into a link from
    the old main group (active: the old Home was wholly in Home). No row is deleted, and no link
    ever has `sub_group == main_group` of its profile.
    """
    locked = _locked_profile(profile)
    if not _profile_in_group(locked, group):
        raise LedgerError("member_not_in_group", f"profile {profile.pk} is not in group {group.pk}")
    old = locked.main_group_id
    if old == group.pk:
        return locked
    locked.main_group = group
    locked.save(update_fields=["main_group"])
    profile.main_group = group
    _make_home(group)
    if old is None:
        others = Group.objects.filter(members__profile=locked).exclude(pk=group.pk).order_by("pk")
        for other in others:
            _auto_link(locked, other)
        return locked
    links = GroupLink.objects.filter(profile=locked)
    # Turned first: moving every link while this one still has sub_group == group would break
    # the sub_group != main_group check.
    turned = links.filter(sub_group=group).update(sub_group_id=old, main_group=group, active=True)
    links.update(main_group=group)
    if not turned:
        _auto_link(locked, Group.objects.get(pk=old))
    return locked


@transaction.atomic
def create_group(profile: Profile, name: str, currency: str, as_main: bool = False) -> Group:
    if as_main and profile.main_group_id is not None:
        raise LedgerError("main_group_exists", f"profile {profile.pk} already has a main group")
    limits.check_groups(profile)
    kind = GroupKind.HOME if as_main else GroupKind.OTHER
    group = Group.objects.create(name=name, currency=currency, kind=kind, created_by=profile)
    Member.objects.create(
        group=group,
        display_name=profile.display_name,
        profile=profile,
        guest_claimed_at=timezone.now(),
    )
    if as_main:
        _adopt_main(profile, group)
    else:
        _auto_link(profile, group)
    return group


@transaction.atomic
def join_group_by_token(
    token: str, display_name: str, profile: Profile | None = None, as_main: bool = False
) -> Member:
    group = Group.objects.filter(share_token=token).first()
    if group is None:
        raise LedgerError("unknown_group", "no group has this share token")
    if profile is None:
        if as_main:
            raise LedgerError("guest_cannot_have_main", "a guest has no profile")
        return _new_member(group, display_name, None, acting=None)
    member = Member.objects.filter(group=group, profile=profile).first()
    if as_main and profile.main_group_id != group.pk:
        _adopt_main(profile, group)
    if member is not None:
        return member
    member = _new_member(group, display_name, profile, acting=profile)
    if not as_main:
        _auto_link(profile, group)
    return member


def _new_member(
    group: Group,
    display_name: str,
    profile: Profile | None,
    claimed: bool = True,
    *,
    acting: Profile | None,
) -> Member:
    """`acting`: the account that adds the name, for the limit (084); None for a guest."""
    if Member.objects.filter(group=group, display_name=display_name).exists():
        raise LedgerError("name_taken", f"{display_name!r} is already in group {group.pk}")
    limits.check_members(group, acting)
    return Member.objects.create(
        group=group,
        display_name=display_name,
        profile=profile,
        guest_claimed_at=timezone.now() if claimed else None,
    )


def _clean_name(display_name: str) -> str:
    name = (display_name or "").strip()
    if not 1 <= len(name) <= 100:
        raise LedgerError("invalid_display_name", "a name has 1 to 100 characters")
    return name


@transaction.atomic
def add_placeholder_member(group: Group, display_name: str, by_member: Member) -> Member:
    """A name only; anyone with the share link may later claim it."""
    if by_member.group_id != group.pk:
        raise LedgerError("not_a_member", f"member {by_member.pk} is not in group {group.pk}")
    name = _clean_name(display_name)
    return _new_member(group, name, None, claimed=False, acting=by_member.profile)


@transaction.atomic
def correct_name(display_name: str, *, member_id: int | None = None, email: str = "") -> int:
    """The operator corrects a name on request (090; the app itself never changes one): one name in
    one group, or an account's name and its name in every group. All or nothing, with the rules
    of a new name. Writes names only, so no balance can move. Returns how many names changed."""
    name = _clean_name(display_name)
    if email:
        profile = Profile.objects.select_for_update().filter(user__email__iexact=email).first()
        if profile is None:
            raise LedgerError("not_found", f"no account {email}")
        found = Member.objects.filter(profile=profile)
    else:
        profile = None
        found = Member.objects.filter(pk=member_id)
        if not found.exists():
            raise LedgerError("not_found", f"member {member_id}")
    members = list(found.select_for_update().order_by("pk"))
    for member in members:
        others = Member.objects.filter(group_id=member.group_id).exclude(pk=member.pk)
        if others.filter(display_name=name).exists():
            raise LedgerError("name_taken", f"{name!r} is already in group {member.group_id}")
    if profile is not None:
        profile.display_name = name
        profile.save(update_fields=["display_name"])
    Member.objects.filter(pk__in=[m.pk for m in members]).update(display_name=name)
    return len(members) + (profile is not None)


PROFILE_NOT_SHARED = "Choose someone you already share a group with"


def shareable_profiles(profile: Profile):
    """Every OTHER profile with a member in at least one group where `profile` has a member: the
    only accounts an importer may add to a group (050, ADR 015)."""
    mine = Member.objects.filter(profile=profile).values("group_id")
    return Profile.objects.filter(
        Exists(Member.objects.filter(profile=OuterRef("pk"), group_id__in=mine))
    ).exclude(pk=profile.pk)


def is_shareable(by: Profile, profile_id: int) -> bool:
    return profile_id == by.pk or shareable_profiles(by).filter(pk=profile_id).exists()


@transaction.atomic
def add_profile_member(group: Group, profile: Profile, by_member: Member) -> Member:
    """Adds `profile` to `group` on `by_member`'s say-so (050): the member a join would create,
    and the same link rule. A profile already in the group keeps its member."""
    if by_member.group_id != group.pk:
        raise LedgerError("not_a_member", f"member {by_member.pk} is not in group {group.pk}")
    if by_member.profile is None or not is_shareable(by_member.profile, profile.pk):
        raise LedgerError("profile_not_shared", PROFILE_NOT_SHARED)
    existing = Member.objects.filter(group=group, profile=profile).first()
    if existing is not None:
        return existing
    require_confirmed(by_member.profile)
    name = _clean_name(profile.display_name)
    member = _new_member(group, name, profile, acting=by_member.profile)
    _auto_link(profile, group)
    return member


def _profile_in_group(profile: Profile, group: Group) -> bool:
    return Member.objects.filter(group=group, profile=profile).exists()


def _take(member_id: int, group: Group, profile: Profile | None) -> bool:
    """The one guarded write; False when someone else holds the member.

    The WHERE re-checks the claim under Postgres' row lock, so of two concurrent calls exactly one
    updates a row. The savepoint keeps a unique-constraint race from poisoning the caller's
    transaction; the caller decides what the IntegrityError means.
    """
    values: dict = {"guest_claimed_at": timezone.now()}
    if profile is not None:
        values["profile"] = profile
    with transaction.atomic():
        updated = Member.objects.filter(
            pk=member_id, group=group, profile__isnull=True, guest_claimed_at__isnull=True
        ).update(**values)
    return updated == 1


@transaction.atomic
def claim_member(
    token: str, member_id: int, guest_member_ids: list[int], profile: Profile | None = None
) -> Member:
    """Take an unclaimed member of the group behind `token`.

    The view passes the guest ids its session still holds (`access.guest_ids`)
    and writes the claimed id back for a guest; the service never touches request objects.
    """
    group = Group.objects.filter(share_token=token).first()
    if group is None:
        raise LedgerError("not_found", "no group has this share token")
    if not Member.objects.filter(pk=member_id, group=group).exists():
        raise LedgerError("not_found", f"member {member_id} is not in group {group.pk}")
    if profile is not None:
        if _profile_in_group(profile, group):
            raise LedgerError("profile_already_in_group", f"profile {profile.pk} is in it")
    elif guest_member_ids and Member.objects.filter(group=group, id__in=guest_member_ids).exists():
        raise LedgerError("already_in_group", "this session already holds a member here")
    try:
        taken = _take(member_id, group, profile)
    except IntegrityError as exc:
        # Only uniq_member_group_profile can fire: the profile joined between check and write.
        raise LedgerError("profile_already_in_group", f"profile {profile.pk} is in it") from exc
    if not taken:
        raise LedgerError("member_already_claimed", f"member {member_id} is taken")
    if profile is not None:
        _auto_link(profile, group)
    return Member.objects.get(pk=member_id)


def release_guest(member: Member) -> None:
    """Guest logout: the name becomes claimable again. A member with a profile is never freed, nor
    one whose access was ended."""
    Member.objects.filter(pk=member.pk, profile__isnull=True, access_ended_at__isnull=True).update(
        guest_claimed_at=None
    )


def replace_share_link(group: Group) -> str:
    """A new share token; the old link stops working at once (067). `share_token` is a secret that
    changes, never an identity: groups are named by id."""
    group.share_token = new_share_token()
    Group.objects.filter(pk=group.pk).update(share_token=group.share_token)
    return group.share_token


def can_end_access(viewer: Member, target: Member) -> bool:
    """Who may end whose access (ADR 025). Groups have no owner, so only a member with an account
    who took their place EARLIER may: a newcomer can never put the household out."""
    return (
        viewer.profile_id is not None
        and viewer.pk != target.pk
        and _has_access(target)
        and viewer.guest_claimed_at is not None
        and target.guest_claimed_at is not None
        and viewer.guest_claimed_at < target.guest_claimed_at
    )


def _has_access(member: Member) -> bool:
    # A deleted account's name looks like a guest here: nothing in the data tells them apart.
    return member.access_ended_at is None and (
        member.profile_id is not None or member.guest_claimed_at is not None
    )


def _locked_members(group: Group) -> dict[int, Member]:
    """The group's members, read once its row is locked. Ending, leaving and giving back take this
    lock; an expense, settlement or rule being saved holds a key lock on the row, so a balance read
    after it is the real one."""
    Group.objects.select_for_update().get(pk=group.pk)
    return {m.pk: m for m in Member.objects.filter(group=group).select_related("profile")}


@transaction.atomic
def end_access(group: Group, viewer: Member, member_id: int) -> list[RecurringRule]:
    """The person stops seeing the group at once and the name stays, as after deleting an account
    (ADR 012, 025). No expense, payer, split or settlement is written, so no balance moves.
    The share link is replaced too, or the old one would let them straight back in. Returns the
    recurring rules that were paused because they need the person (076)."""
    members = _locked_members(group)
    target, me = members.get(member_id), members.get(viewer.pk)
    if target is None or me is None:
        raise LedgerError("not_found", f"member {member_id}")
    if target.pk == me.pk:
        raise LedgerError("own_access", "you cannot end your own access")
    if not _has_access(target):
        raise LedgerError("no_access_to_end", "nobody uses this name")
    if not can_end_access(me, target):
        raise LedgerError("joined_earlier", "only someone who joined earlier can do this")
    paused = _close_access(group, target)
    replace_share_link(group)
    return paused


@transaction.atomic
def leave_group(
    group: Group, viewer: Member, accept_open_balance: bool = False
) -> list[RecurringRule]:
    """The person ends their own access (076, ADR 032). The share link stays: they go by choice,
    and invitations already sent should keep working."""
    members = _locked_members(group)
    me = members.get(viewer.pk)
    if me is None or not _has_access(me):
        raise LedgerError("not_found", f"member {viewer.pk}")
    if not any(m.profile_id is not None for m in members.values() if m.pk != me.pk):
        # Nobody could manage the group any more, or even open it.
        raise LedgerError("last_account", "nobody else in this group has an account")
    net = net_balances(group)[me.pk]
    if net != 0 and not accept_open_balance:
        raise LedgerError(
            "open_balance", "your balance here is not settled", data={"net_cents": net}
        )
    return _close_access(group, me)


def _close_access(group: Group, target: Member) -> list[RecurringRule]:
    from importers.models import BankRowDraft, BankRowStatus, PendingBankRow

    if target.profile is not None:
        locked = _locked_profile(target.profile)
        if locked.main_group_id == group.pk:
            locked.main_group = None
            locked.save(update_fields=["main_group"])
            GroupLink.objects.filter(profile=locked, main_group=group).delete()
        GroupLink.objects.filter(profile=locked, sub_group=group).delete()
        GroupPreference.objects.filter(profile=locked, group=group).delete()
    # Statements are uploader-only (020): nobody could decide these rows any more.
    pending = PendingBankRow.objects.filter(uploaded_by=target, status=BankRowStatus.PENDING)
    BankRowDraft.objects.filter(row__in=pending).delete()
    pending.update(status=BankRowStatus.SKIPPED)
    target.profile = None
    target.access_ended_at = timezone.now()
    target.save(update_fields=["profile", "access_ended_at"])
    return pause_rules_needing(group, target)


def can_restore_access(viewer: Member, target: Member) -> bool:
    """Any member with an account. "Only who joined earlier" cannot hold here: when the first
    member leaves, nobody did. A newcomer gains nothing by it, they see the share link anyway."""
    return viewer.profile_id is not None and target.access_ended_at is not None


@transaction.atomic
def restore_access(group: Group, viewer: Member, member_id: int) -> Member:
    """The name can be taken again through the share link, with its old balance (076). Nobody is put
    back in: the account was not remembered, and a person who left decides themselves. Rules stay
    paused, somebody may have entered the bill again meanwhile."""
    members = _locked_members(group)
    target, me = members.get(member_id), members.get(viewer.pk)
    if target is None or me is None:
        raise LedgerError("not_found", f"member {member_id}")
    if target.access_ended_at is None:
        raise LedgerError("access_not_ended", "this person's access was not ended")
    if not can_restore_access(me, target):
        raise LedgerError("not_authenticated", "sign in to do this")
    target.access_ended_at = target.guest_claimed_at = None
    target.save(update_fields=["access_ended_at", "guest_claimed_at"])
    forget_guest(target.pk)
    return target


@dataclass
class AdoptResult:
    attached: list[int] = field(default_factory=list)
    kept: list[int] = field(default_factory=list)
    refused: list[tuple[int, int, str]] = field(default_factory=list)  # (member, group, code)


@transaction.atomic
def adopt_guest_members(profile: Profile, member_ids: list[int]) -> AdoptResult:
    """Sign-in: the session's guest members become the profile's, same id and history.

    A group where the profile already has a member keeps the guest as it is (`kept`). Ids whose
    member is gone or already has a profile are dropped. No main group → no link (006).
    """
    result = AdoptResult()
    guests = Member.objects.filter(
        id__in=member_ids or [], profile__isnull=True, access_ended_at__isnull=True
    ).select_related("group")
    for member in sorted(guests, key=lambda m: m.id):
        if _profile_in_group(profile, member.group):
            result.kept.append(member.id)
            result.refused.append((member.id, member.group_id, "profile_already_in_group"))
            continue
        try:
            with transaction.atomic():
                updated = Member.objects.filter(
                    pk=member.pk, profile__isnull=True, access_ended_at__isnull=True
                ).update(profile=profile)
        except IntegrityError:
            result.kept.append(member.id)
            result.refused.append((member.id, member.group_id, "profile_already_in_group"))
            continue
        if updated == 1:
            result.attached.append(member.id)
            _auto_link(profile, member.group)
    return result


@transaction.atomic
def set_link_active(profile: Profile, group: Group, active: bool) -> GroupLink:
    _locked_profile(profile)
    link = GroupLink.objects.filter(profile=profile, sub_group=group).first()
    if link is None:
        raise LedgerError("no_link", f"profile {profile.pk} has no link to group {group.pk}")
    link.active = active
    link.save(update_fields=["active"])
    return link


def _member_in(group: Group, profile: Profile) -> Member:
    member = Member.objects.filter(group=group, profile=profile).first()
    if member is None:
        raise LedgerError("not_a_member", f"profile {profile.pk} is not in group {group.pk}")
    return member


def can_move_to_home(
    group: Group, home: Group | None, viewer: Member, from_member: Member, to_member: Member
) -> bool:
    """Display hint for the Move to Home button; `move_debt_to_home` stays the authority.

    `home` is the viewer's main group (None when they have none). Only the debtor's own session
    may move the debt: `move_debt_to_home` takes the caller as `from_profile`. Members arrive with
    `profile` already loaded so a page of transfers costs no extra queries.
    """
    if home is None or viewer.profile is None or to_member.profile is None:
        return False
    return (
        from_member.pk == viewer.pk
        and group.pk != home.pk
        and to_member.profile.main_group_id == home.pk
        and group.currency == home.currency
    )


@transaction.atomic
def move_debt_to_home(
    trip_group: Group,
    from_profile: Profile,
    to_profile: Profile,
    amount_cents: int,
    date: datetime.date,
) -> tuple[Settlement, Settlement]:
    if amount_cents <= 0:
        raise LedgerError("amount_not_positive", f"amount_cents={amount_cents}")
    if from_profile.pk == to_profile.pk:
        raise LedgerError("same_profile", "a debt needs two different people")
    if from_profile.main_group_id is None or to_profile.main_group_id is None:
        raise LedgerError("no_main_group", "both profiles need a main group")
    if from_profile.main_group_id != to_profile.main_group_id:
        raise LedgerError("main_group_mismatch", "the profiles do not share a main group")
    if trip_group.pk == from_profile.main_group_id:
        raise LedgerError("trip_is_main_group", "the group is already the main group")

    # Lock before reading nets: a second concurrent call must see this one's settlement.
    trip = Group.objects.select_for_update().get(pk=trip_group.pk)
    home = Group.objects.get(pk=from_profile.main_group_id)
    if trip.currency != home.currency:
        raise LedgerError("currency_mismatch", f"{trip.currency} trip, {home.currency} main group")

    trip_from, trip_to = _member_in(trip, from_profile), _member_in(trip, to_profile)
    home_from, home_to = _member_in(home, from_profile), _member_in(home, to_profile)

    owed = sum(
        cents
        for debtor, creditor, cents in simplify_debts(net_balances(trip))
        if (debtor, creditor) == (trip_from.pk, trip_to.pk)
    )
    if amount_cents > owed:
        raise LedgerError("exceeds_debt", f"{amount_cents} requested, {owed} owed")

    # The trip payment settles the debt there; the mirror runs the other way so the same
    # amount is now owed at Home.
    in_trip = Settlement.objects.create(
        group=trip,
        from_member=trip_from,
        to_member=trip_to,
        amount_cents=amount_cents,
        currency=trip.currency,
        date=date,
        notes=f"Moved to {home.name}",
    )
    in_home = Settlement.objects.create(
        group=home,
        from_member=home_to,
        to_member=home_from,
        amount_cents=amount_cents,
        currency=home.currency,
        date=date,
        notes=f"{trip.name}: moved to Home",
    )
    in_trip.twin, in_home.twin = in_home, in_trip
    in_trip.save(update_fields=["twin"])
    in_home.save(update_fields=["twin"])
    return in_trip, in_home


def kind_for_span(first: datetime.date, last: datetime.date) -> str:
    """056: a group whose live expenses span at most 60 days (inclusive, 051's By-day rule) is a
    trip; anything longer is something else."""
    days = (last - first).days + 1
    return GroupKind.TRIP if days <= insights.DAY_CARD_MAX_DAYS else GroupKind.OTHER


def default_kind(group: Group) -> str:
    """The kind a group gets when nobody chose one: home for anyone's main group, else by span;
    no live expense = other. The migration `ledger 0017` applied the same rule once."""
    if Profile.objects.filter(main_group=group).exists():
        return GroupKind.HOME
    span = insights.expense_span(group)
    return GroupKind.OTHER if span is None else kind_for_span(*span)


def had_expenses(group: Group) -> bool:
    """Imports set the kind only on a group nobody has used yet (056 Q3): call before writing."""
    from ledger.models import Expense

    return Expense.objects.filter(group=group).exists()


def apply_default_kind(group: Group) -> None:
    group.kind = default_kind(group)
    Group.objects.filter(pk=group.pk).update(kind=group.kind)


def _make_home(group: Group) -> None:
    if group.kind != GroupKind.HOME:
        group.kind = GroupKind.HOME
        Group.objects.filter(pk=group.pk).update(kind=GroupKind.HOME)


def set_kind(group: Group, kind: str) -> Group:
    if kind not in GroupKind.values:
        raise LedgerError("invalid_kind", f"kind must be one of {', '.join(GroupKind.values)}")
    Group.objects.filter(pk=group.pk).update(kind=kind)
    group.kind = kind
    return group


def switch_pantry(group: Group, on: bool) -> None:
    """Pantry & meals (093). Off hides the shopping list and deletes nothing; changes that waited
    on a phone are still taken."""
    Group.objects.filter(pk=group.pk).update(pantry_on=on)
    group.pantry_on = on


@transaction.atomic
def set_hidden(profile: Profile, group: Group, hidden: bool) -> GroupPreference:
    """Hides a group from this person's list only (056). Only a settled group can be hidden: an
    open balance is exactly what brings a hidden group back. Unhiding is always allowed."""
    from ledger.services import group_list

    if not _profile_in_group(profile, group):
        raise LedgerError("member_not_in_group", f"profile {profile.pk} is not in group {group.pk}")
    if hidden:
        if profile.main_group_id == group.pk:
            raise LedgerError("main_group_hidden", "your main group cannot be hidden")
        if not group_list.is_settled(group):
            raise LedgerError("group_not_settled", "only a settled group can be hidden")
    pref, _ = GroupPreference.objects.update_or_create(
        profile=profile,
        group=group,
        defaults={"hidden_at": timezone.now() if hidden else None},
    )
    return pref


def purge_order() -> tuple:
    """Every model holding a solo group's rows, in an order no `PROTECT` FK can refuse.

    The only hard delete of ledger rows (account deletion, ADR 012). A test compares this tuple
    with every model that points at a group or a member, so a new model cannot be forgotten.
    """
    from importers.models import BankUpload, PendingBankRow, ShopRule
    from ledger.models import (
        Budget,
        CategoryDefault,
        Expense,
        ImportBatch,
        MerchantMemory,
        RecurringRule,
        SubscriptionAnswer,
        TripBudget,
    )
    from pantry.models import (
        FoodRule,
        Meal,
        MealRound,
        PantryItem,
        PlannedMeal,
        Product,
        ReceiptReading,
        ReceiptWord,
        ShoppingChange,
        ShoppingItem,
    )

    return (
        ReceiptReading,
        ReceiptWord,
        ShoppingItem,
        PantryItem,
        PlannedMeal,  # before Meal, and Meal before its round (096)
        Meal,
        MealRound,
        FoodRule,
        Product,
        ShoppingChange,
        PendingBankRow,
        ShopRule,
        BankUpload,  # before ImportBatch: it holds the batch (060)
        MerchantMemory,
        Expense,  # payers and splits cascade
        Settlement,
        SubscriptionAnswer,  # before RecurringRule: it may name one (066)
        RecurringRule,
        Budget,  # limits cascade
        TripBudget,
        ImportBatch,
        CategoryDefault,
        GroupLink,
        GroupPreference,
        Member,
    )


def _all(model):
    return getattr(model, "all_objects", model._default_manager)


def purge_group(group: Group) -> None:
    """Hard-delete one group and every row in it. Callers hold the transaction and the lock."""
    # Both directions: a twin's FK is SET_NULL, so a missed pair would break silently.
    twins_outside = (
        Settlement.all_objects.filter(group=group, twin__isnull=False)
        .exclude(twin__group=group)
        .exists()
        or Settlement.all_objects.filter(twin__group=group).exclude(group=group).exists()
    )
    if twins_outside:
        raise LedgerError("purge_twin_outside", f"group {group.pk} has a settlement twinned away")
    for model in purge_order():
        if model is GroupLink:
            GroupLink.objects.filter(sub_group=group).delete()
            GroupLink.objects.filter(main_group=group).delete()
        else:
            _all(model).filter(group=group).delete()
    Group.objects.filter(pk=group.pk).delete()
