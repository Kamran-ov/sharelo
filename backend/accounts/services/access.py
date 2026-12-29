from collections.abc import Iterable

from django.conf import settings
from django.contrib.sessions.models import Session
from django.db.models import Q
from django.utils import timezone

from accounts.models import OperatorSwitch, Profile
from accounts.services import limits
from ledger.errors import LedgerError
from ledger.models import Group, Member

GUEST_KEY = "guest_member_ids"
# Share links this session opened (GET join/{token}/): an invite to register. The token, not the
# group: a replaced link (067) invites nobody any more.
INVITE_KEY = "invite_tokens"
MAX_INVITES = 20

# What a guest session may hold (067): a member somebody took, no account has, and whose access
# was not ended. A released name, an adopted one or an ended one opens nothing.
_HELD = Q(profile__isnull=True, guest_claimed_at__isnull=False, access_ended_at__isnull=True)


def held_guests(ids: Iterable[int]):
    """The one check of a session's guest ids. Every reader of GUEST_KEY goes through it."""
    return Member.objects.filter(_HELD, id__in=list(ids))


def guest_ids(request) -> list[int]:
    """The guest members this session still holds, in the order it got them."""
    ids = request.session.get(GUEST_KEY) or []
    if not ids:
        return []
    held = set(held_guests(ids).values_list("id", flat=True))
    return [i for i in ids if i in held]


def member_for(request, group: Group) -> Member | None:
    """Profile member first, then a guest id that belongs to `group`, whatever the auth state."""
    user = request.user
    if user.is_authenticated:
        profile = getattr(user, "profile", None)
        if profile is not None:
            member = Member.objects.filter(group=group, profile=profile).first()
            if member is not None:
                return member
    ids = request.session.get(GUEST_KEY) or []
    if not ids:
        return None
    return held_guests(ids).filter(group=group).first()


def require_member(request, group: Group) -> Member:
    """404, not 403: a non-member must not learn that the group exists."""
    member = member_for(request, group)
    if member is None:
        raise LedgerError("not_found")
    return member


def add_guest_member(request, member: Member) -> None:
    ids = list(request.session.get(GUEST_KEY) or [])
    if member.id not in ids:
        ids.append(member.id)
        request.session[GUEST_KEY] = ids
        request.session.modified = True


def forget_guest(member_id: int) -> None:
    """Takes this member out of every stored session (076). A name can be given back after its
    access was ended, and claimed again; a browser from before (a lost phone) must not follow.
    Decoding every session is fine at this size, as in account deletion (043)."""
    store_class = Session.get_session_store_class()
    for row in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        if member_id not in (row.get_decoded().get(GUEST_KEY) or []):
            continue
        store = store_class(row.session_key)
        store[GUEST_KEY] = [i for i in store.get(GUEST_KEY) or [] if i != member_id]
        store.save()


def remember_invite(request, group: Group) -> None:
    tokens = [t for t in (request.session.get(INVITE_KEY) or []) if t != group.share_token]
    tokens.append(group.share_token)
    request.session[INVITE_KEY] = tokens[-MAX_INVITES:]
    request.session.modified = True


def sessions_hold(member_ids: Iterable[int]) -> set[int]:
    """Which of these members some stored session still holds as a guest (075)."""
    wanted, found = set(member_ids), set()
    if not wanted:
        return found
    for row in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        found |= wanted.intersection(row.get_decoded().get(GUEST_KEY) or [])
    return found


def newest_invite(request) -> str | None:
    """The token of the newest share link this session opened that still works (075)."""
    tokens = request.session.get(INVITE_KEY) or []
    if not tokens:
        return None
    works = set(Group.objects.filter(share_token__in=tokens).values_list("share_token", flat=True))
    return next((t for t in reversed(tokens) if t in works), None)


def invited_group(token: str | None) -> Group | None:
    """The group a share token opens now; None when it was replaced."""
    return Group.objects.filter(share_token=token).first() if token else None


def is_confirmed(profile: Profile) -> bool:
    """Whether the account may invite, upload and cause mails (084). On a server without email
    nobody could confirm, so nobody has to."""
    return (
        profile.email_verified_at is not None
        or not settings.EMAIL_ENABLED
        or limits.exempt(profile)
    )


def require_confirmed(profile: Profile) -> None:
    if not is_confirmed(profile):
        raise LedgerError(
            "email_not_confirmed",
            "Confirm your email first. You can send the mail again in your account settings.",
        )


def refuse_blocked(user) -> None:
    """Only for somebody who has proved who they are: it says that the account exists (084)."""
    if user.is_active:
        return
    contact = settings.OPERATOR_CONTACT
    how = f" Contact the operator: {contact}" if contact else ""
    raise LedgerError("account_blocked", f"This account is blocked.{how}")


def sign_up_open() -> bool:
    """`.env` allows it and the operator has not closed it on the page (084). The one reader of
    both."""
    if not settings.REGISTRATION_OPEN:
        return False
    return not OperatorSwitch.objects.filter(name=OperatorSwitch.SIGN_UP_CLOSED, on=True).exists()


def can_register(request) -> bool:
    """The one sign-up rule: the switch is open, or this session came through a share link
    (opened one that still works, or holds a guest membership)."""
    if sign_up_open():
        return True
    invites = request.session.get(INVITE_KEY) or []
    if invites and Group.objects.filter(share_token__in=invites).exists():
        return True
    return bool(guest_ids(request))


def closed() -> LedgerError:
    return LedgerError("registration_closed", "Sign-up is closed. Ask for a group link to join.")


def require_can_register(request) -> None:
    if not can_register(request):
        raise closed()
