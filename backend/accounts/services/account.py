"""The signed-in person's own account (043): change email, change password, delete.

Every rule lives here; the views only move request data in and session plumbing out.
"""

import logging
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.sessions.models import Session
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.db.models.functions import Coalesce, Now
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from accounts.models import EmailRequestKind, Profile
from accounts.services import email_limits, emails, push
from accounts.services.access import require_confirmed
from accounts.services.auth import USERNAME_CONSTRAINT, normalize_email
from ledger.errors import LedgerError
from ledger.models import Group, Member
from ledger.services import groups

User = get_user_model()
logger = logging.getLogger(__name__)

CHANGE_SALT = "sharelo.change-email"
CHANGE_MAX_AGE_SECONDS = 3600
CHANGE_INVALID = "This link has expired or was already used."
GOOGLE_ACCOUNT = "Your account signs in with Google, so its email follows your Google account."
NO_PASSWORD = "Your account signs in with Google. Use Forgot password to add one."
CONFIRM_WORD = "delete"


def _check_password(user, password: str) -> None:
    email_limits.check_login(user.email)
    if not user.check_password(password or ""):
        email_limits.wrong_password(user.email)
        raise LedgerError("wrong_password", "That is not your current password.")


def _stamp(profile: Profile) -> str:
    return profile.email_changed_at.isoformat() if profile.email_changed_at else ""


def _password_mark(user) -> str:
    """Ties a change link to the password it was asked with (067): a reset or a change of the
    password ends every link requested before it."""
    return salted_hmac(CHANGE_SALT, user.password, algorithm="sha256").hexdigest()[:32]


# ---- change email ----


def request_email_change(
    profile: Profile, new_email: str, password: str, ip: str | None, origin: str
) -> None:
    """Mails a 1-hour link to the NEW address. A taken address gets a notice instead and the
    caller answers the same, so a signed-in user cannot probe which addresses have accounts."""
    user = profile.user
    if not user.has_usable_password():
        raise LedgerError("google_account", GOOGLE_ACCOUNT)
    # 084: the mail goes to an address nobody proved, asked for by an account nobody proved.
    require_confirmed(profile)
    new_email = normalize_email(new_email)
    if new_email == user.email:
        raise LedgerError("email_unchanged", "That is already your email.")
    _check_password(user, password)
    email_limits.record(EmailRequestKind.CHANGE, new_email, ip)
    if User.objects.filter(username=new_email).exists():
        message = emails.email_taken_message(new_email, origin)
    else:
        token = signing.dumps(
            {"p": profile.id, "o": user.email, "n": new_email, "c": _stamp(profile)}
            | {"h": _password_mark(user)},
            salt=CHANGE_SALT,
        )
        message = emails.change_email_message(new_email, origin, token)
    try:
        message.send()
    except Exception as exc:
        logger.exception("email change mail failed (profile %s)", profile.id)
        raise LedgerError("email_send_failed", "Couldn't send the email. Try again later.") from exc


def confirm_email_change(token: str, origin: str) -> str:
    """Not idempotent on purpose: a used link is 400 (the old address and the stamp no longer
    match). Returns the new address."""
    try:
        data = signing.loads(token or "", salt=CHANGE_SALT, max_age=CHANGE_MAX_AGE_SECONDS)
        profile_id, old, new, stamp = int(data["p"]), str(data["o"]), str(data["n"]), data["c"]
        mark = str(data["h"])
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        raise LedgerError("email_change_link_invalid", CHANGE_INVALID) from None
    try:
        with transaction.atomic():
            profile = (
                Profile.objects.select_for_update().select_related("user").filter(id=profile_id)
            ).first()
            if profile is None or profile.user.email != old or _stamp(profile) != stamp:
                raise LedgerError("email_change_link_invalid", CHANGE_INVALID)
            if not constant_time_compare(mark, _password_mark(profile.user)):
                raise LedgerError("email_change_link_invalid", CHANGE_INVALID)
            if User.objects.filter(username=new).exclude(pk=profile.user_id).exists():
                raise LedgerError("email_taken", "That address now has its own account.")
            now = timezone.now()
            User.objects.filter(pk=profile.user_id).update(username=new, email=new)
            Profile.objects.filter(pk=profile.pk).update(
                email_verified_at=now, email_changed_at=now
            )
            transaction.on_commit(lambda: _notify_old_address(old, new, origin))
    except IntegrityError as exc:
        if USERNAME_CONSTRAINT in str(exc):
            raise LedgerError("email_taken", "That address now has its own account.") from exc
        raise
    return new


def _notify_old_address(old: str, new: str, origin: str) -> None:
    try:
        emails.email_changed_message(old, new, origin).send()
    except Exception:
        # The change stands; only the courtesy notice is lost.
        logger.exception("email changed notice failed")


# ---- change password ----


def change_password(user, current_password: str, new_password: str) -> None:
    """The view calls update_session_auth_hash afterwards: this session stays, others end."""
    if not user.has_usable_password():
        raise LedgerError("no_password", NO_PASSWORD)
    _check_password(user, current_password)
    try:
        validate_password(new_password, user)
    except ValidationError as exc:
        raise LedgerError("weak_password", " ".join(exc.messages)) from exc
    with transaction.atomic():
        user.set_password(new_password)
        user.save(update_fields=["password"])
        push.forget_devices(user.profile)


# ---- delete account ----


@dataclass(frozen=True)
class SoloGroup:
    id: int
    name: str
    expense_count: int


@dataclass(frozen=True)
class DeletePreview:
    solo_groups: list[SoloGroup]
    shared_group_count: int


def _my_groups(profile: Profile):
    # A subquery, not `filter(members__profile=...)`: that join would also narrow the member
    # count below to my own member, and every group would look solo.
    return Group.objects.filter(id__in=Member.objects.filter(profile=profile).values("group_id"))


def delete_preview(profile: Profile) -> DeletePreview:
    """Solo = exactly one member (036), counting placeholders and guests: a group with me and a
    name I added is shared and survives."""
    rows = (
        _my_groups(profile)
        .annotate(n_members=Count("members", distinct=True))
        .order_by("id")
        .values_list("id", "name", "n_members")
    )
    solo_ids = [gid for gid, _, n in rows if n == 1]
    counts = dict(
        Group.objects.filter(id__in=solo_ids)
        .annotate(n=Count("expenses", filter=Q(expenses__deleted_at__isnull=True)))
        .values_list("id", "n")
    )
    solo = [SoloGroup(gid, name, counts.get(gid, 0)) for gid, name, n in rows if n == 1]
    return DeletePreview(solo, len(rows) - len(solo))


def reauthenticate(
    profile: Profile,
    password: str | None,
    google_claims: dict | None,
    what: str = "delete this account",
) -> None:
    user = profile.user
    if google_claims is not None:
        if not profile.google_sub or google_claims.get("sub") != profile.google_sub:
            raise LedgerError("google_mismatch", "That Google account is not this account.")
        return
    if not user.has_usable_password():
        raise LedgerError("google_reauth_required", f"Confirm with Google to {what}.")
    _check_password(user, password or "")


def check_confirm_word(word: str) -> None:
    if (word or "").strip().lower() != CONFIRM_WORD:
        raise LedgerError("confirm_mismatch", 'Type "delete" to confirm.')


@transaction.atomic
def delete_account(profile: Profile, solo_group_ids: list[int]) -> None:
    """One transaction: purge my solo groups, turn my other members into unclaimable guests,
    end my sessions, delete the user (cascades: profile, links, devices, claims). No expense,
    payer, split or settlement of a shared group is written, so every balance stays."""
    from importers.models import BankRowDraft, BankRowStatus, PendingBankRow

    profile = Profile.objects.select_for_update().get(pk=profile.pk)
    # Lock my groups in id order: a join into a solo group waits until this commits.
    list(_my_groups(profile).select_for_update().order_by("id"))
    preview = delete_preview(profile)
    if sorted(solo_group_ids) != [g.id for g in preview.solo_groups]:
        raise LedgerError(
            "delete_preview_stale", "Your groups changed. Check again before deleting."
        )
    for group in Group.objects.filter(id__in=[g.id for g in preview.solo_groups]):
        groups.purge_group(group)
    mine = Member.objects.filter(profile=profile)
    # Statements are uploader-only (020): nobody could ever decide these rows after today.
    BankRowDraft.objects.filter(row__uploaded_by__in=mine).delete()
    PendingBankRow.objects.filter(uploaded_by__in=mine, status=BankRowStatus.PENDING).update(
        status=BankRowStatus.SKIPPED
    )
    # Explicit, not left to the 0009 data invariant: a member without a claim stamp would
    # otherwise be offered on the join page to anyone with the link.
    mine.update(profile=None, guest_claimed_at=Coalesce("guest_claimed_at", Now()))
    delete_sessions(profile.user_id)
    User.objects.filter(pk=profile.user_id).delete()


def delete_sessions(user_id: int) -> None:
    """DB sessions (no SESSION_ENGINE override); decoding each is fine at this size."""
    doomed = [
        s.session_key
        for s in Session.objects.filter(expire_date__gt=timezone.now()).iterator()
        if str(s.get_decoded().get("_auth_user_id")) == str(user_id)
    ]
    Session.objects.filter(session_key__in=doomed).delete()
