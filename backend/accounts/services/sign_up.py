"""Sign-up that continues in the inbox (075, ADR 033): it answers the same for every address, and
the password is chosen after the click, so only the person who reads the inbox ever knows it.
Nothing is stored while the mail is unanswered; the signed link carries what is needed."""

import datetime
import logging
from dataclasses import dataclass

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

from accounts.models import EmailRequestKind, Profile
from accounts.services import access, auth, email_limits, emails
from ledger.errors import LedgerError
from ledger.models import Member
from ledger.services import groups
from sharelo.background import after_answer

logger = logging.getLogger(__name__)

SALT = "sharelo.sign-up"
MAX_AGE_SECONDS = 24 * 3600
INVALID = "This link is not valid or older than 24 hours."
TAKEN = "This address already has an account. Sign in."
BY_MAIL = "Sign-up now continues with a mail. Reload this page."


@dataclass(frozen=True)
class SignedUp:
    profile: Profile
    invite: str | None


def refuse_direct() -> None:
    if settings.EMAIL_ENABLED:
        raise LedgerError("sign_up_by_mail", BY_MAIL)


def request_sign_up(
    email: str,
    display_name: str,
    *,
    invite: str | None,
    guest_ids: list[int],
    ip: str | None,
    origin: str,
) -> None:
    if not settings.EMAIL_ENABLED:
        raise LedgerError("email_disabled", "This server sends no email.")
    display_name = auth.clean_display_name(display_name)
    email = auth.normalize_email(email)
    email_limits.record(EmailRequestKind.SIGNUP, email, ip)
    # Both kinds of address cost the same work: one token, one lookup, one mail after the answer.
    token = _token(email, display_name, invite, guest_ids)
    if auth.is_taken(email):
        message = emails.email_taken_message(email, origin)
    else:
        message = emails.sign_up_message(email, origin, token)
    after_answer(lambda: _send(message))


def _token(email: str, display_name: str, invite: str | None, guest_ids: list[int]) -> str:
    held = access.held_guests(guest_ids).order_by("id").values_list("id", "guest_claimed_at")
    names = [[member_id, claimed_at.isoformat()] for member_id, claimed_at in held]
    return signing.dumps({"e": email, "n": display_name, "j": invite, "g": names}, salt=SALT)


def _send(message) -> None:
    try:
        message.send()
    except Exception:
        # Never shown: a failure that only one kind of address can have would tell them apart.
        logger.exception("sign-up email failed")


def confirm(token: str, password: str) -> SignedUp:
    try:
        data = signing.loads(token or "", salt=SALT, max_age=MAX_AGE_SECONDS)
        email, display_name, invite = data["e"], data["n"], data["j"]
        names = {int(m): datetime.datetime.fromisoformat(at) for m, at in data["g"]}
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        raise LedgerError("sign_up_link_invalid", INVALID) from None
    if auth.is_taken(email):
        # Only the holder of the link, so the reader of this inbox, gets to see this.
        raise LedgerError("email_taken", TAKEN)
    with transaction.atomic():
        held = _still_held(names)
        if not (settings.REGISTRATION_OPEN or held or access.invited_group(invite)):
            raise access.closed()
        try:
            profile = auth.register(email, password, display_name, verified_at=timezone.now())
        except LedgerError as exc:
            if exc.code == "email_taken":  # the race: made between the check and the insert
                raise LedgerError("email_taken", TAKEN) from exc
            raise
        for member_id in groups.adopt_guest_members(profile, held).attached:
            # A browser from before must not get the group back if this account is deleted.
            access.forget_guest(member_id)
    return SignedUp(profile, invite)


def _still_held(names: dict[int, datetime.datetime]) -> list[int]:
    """The guest names of the link that are still that guest's: nobody took them since (a name
    given back and claimed again has a new `guest_claimed_at`), and a session still holds them. A
    used link holds none: `confirm` took them out of every session (ADR 012)."""
    # Locked: a sign-out in the old browser waits, and then finds a name with an account.
    members = access.held_guests(names).select_for_update().order_by("id")
    same = [m.id for m in members if m.guest_claimed_at == names[m.id]]
    in_sessions = access.sessions_hold(same)
    return [m for m in same if m in in_sessions]


def landing(done: SignedUp) -> tuple[int | None, str | None]:
    """(group to open, share link to open). Nobody joins by themselves: an invited person without
    a name in the group says on the join page who they are."""
    mine = Member.objects.filter(profile=done.profile)
    group = access.invited_group(done.invite)
    if group is not None:
        return (group.id, None) if mine.filter(group=group).exists() else (None, done.invite)
    newest = mine.order_by("-guest_claimed_at", "-id").first()
    return (newest.group_id if newest else None), None
