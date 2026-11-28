from django.conf import settings

from ledger.errors import LedgerError
from ledger.models import Group, Member

GUEST_KEY = "guest_member_ids"
# Groups whose share link this session opened (GET join/{token}/): an invite to register.
INVITE_KEY = "invite_group_ids"
MAX_INVITES = 20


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
    return Member.objects.filter(group=group, id__in=ids).first()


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


def remember_invite(request, group: Group) -> None:
    ids = [i for i in (request.session.get(INVITE_KEY) or []) if i != group.id]
    ids.append(group.id)
    request.session[INVITE_KEY] = ids[-MAX_INVITES:]
    request.session.modified = True


def can_register(request) -> bool:
    """The one sign-up rule: the switch is open, or this session came through a share link
    (opened one for a group that still exists, or holds a guest membership)."""
    if settings.REGISTRATION_OPEN:
        return True
    invites = request.session.get(INVITE_KEY) or []
    if invites and Group.objects.filter(id__in=invites).exists():
        return True
    guests = request.session.get(GUEST_KEY) or []
    return bool(guests) and Member.objects.filter(id__in=guests).exists()


def require_can_register(request) -> None:
    if not can_register(request):
        raise LedgerError("registration_closed", "Sign-up is closed. Ask for a group link to join.")
