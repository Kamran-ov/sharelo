import datetime

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import EmailRequestKind, Profile
from accounts.services import access, email_limits, push
from ledger.errors import LedgerError

User = get_user_model()

USERNAME_CONSTRAINT = "auth_user_username_key"
MAX_USERNAME = 150


def normalize_email(email: str) -> str:
    email = (email or "").strip().lower()
    try:
        validate_email(email)
    except ValidationError as exc:
        raise LedgerError("invalid_email") from exc
    if len(email) > MAX_USERNAME:
        raise LedgerError("invalid_email")
    return email


def clean_display_name(display_name: str) -> str:
    display_name = (display_name or "").strip()
    if not 1 <= len(display_name) <= 100:
        raise LedgerError("invalid_display_name")
    return display_name


def is_taken(normalized_email: str) -> bool:
    return User.objects.filter(username=normalized_email).exists()


def register(
    email: str,
    password: str,
    display_name: str,
    *,
    verified_at: datetime.datetime | None = None,
) -> Profile:
    """`verified_at` is set when a click in a mail already proved the address (075)."""
    email = normalize_email(email)
    display_name = clean_display_name(display_name)
    if is_taken(email):
        raise LedgerError("email_taken")
    try:
        validate_password(password, User(username=email, email=email))
    except ValidationError as exc:
        raise LedgerError("weak_password", " ".join(exc.messages)) from exc
    try:
        with transaction.atomic():
            user = User.objects.create_user(username=email, email=email, password=password)
            return Profile.objects.create(
                user=user, display_name=display_name, email_verified_at=verified_at
            )
    except IntegrityError as exc:
        # A race on the username; any other integrity failure is a bug and must surface.
        if USERNAME_CONSTRAINT in str(exc):
            raise LedgerError("email_taken") from exc
        raise


def register_here(email: str, password: str, display_name: str, ip: str | None) -> Profile:
    """Sign-up on a server without email. Counted like a sign-up mail (084), but only when it
    worked: five passwords that are too weak must not lock anybody out."""
    with transaction.atomic():
        profile = register(email, password, display_name)
        email_limits.record(EmailRequestKind.SIGNUP, profile.user.email, ip)
    return profile


def authenticate_email(email: str, password: str):
    try:
        email = normalize_email(email)
    except LedgerError:
        raise LedgerError("invalid_credentials") from None
    email_limits.check_login(email)
    user = User.objects.filter(username=email).first()
    if user is None:
        # The same work as for an account, so the time taken does not tell them apart (067).
        make_password(password or "")
        ok = False
    else:
        ok = user.check_password(password or "")
        if ok:
            access.refuse_blocked(user)
    if not ok:
        email_limits.wrong_password(email)
        raise LedgerError("invalid_credentials")
    return user


def login_with_google(claims: dict, allow_create: bool, ip: str | None = None) -> Profile:
    """Existing accounts always sign in; only creating a new one needs `allow_create`, and counts
    for the sign-up limit (084)."""
    if not claims.get("email_verified"):
        raise LedgerError("google_invalid", "email not verified")
    sub = claims["sub"]
    email = normalize_email(claims["email"])
    profile = Profile.objects.select_related("user").filter(google_sub=sub).first()
    if profile is not None:
        access.refuse_blocked(profile.user)
        return _mark_verified(profile, email)
    user = User.objects.filter(username=email).first()
    if user is not None:
        access.refuse_blocked(user)
        profile = Profile.objects.select_related("user").filter(user=user).first()
        if profile is None:
            profile = Profile.objects.create(
                user=user, display_name=(claims.get("name") or email.split("@")[0])[:100]
            )
        if profile.google_sub and profile.google_sub != sub:
            raise LedgerError("google_conflict")
        with transaction.atomic():
            # The instance the caller signs in with: its password decides the new session's hash.
            user = profile.user
            if profile.email_verified_at is None and user.has_usable_password():
                # Nobody ever proved this address, so whoever chose the password may not be the
                # person Google vouches for (067): their password, sessions and devices end.
                user.set_unusable_password()
                user.save(update_fields=["password"])
                push.forget_devices(profile)
            profile.google_sub = sub
            profile.save(update_fields=["google_sub"])
            return _mark_verified(profile, email)
    if not allow_create:
        raise LedgerError("registration_closed", "Sign-up is closed. Ask for a group link to join.")
    with transaction.atomic():
        email_limits.record(EmailRequestKind.SIGNUP, email, ip)
        user = User(username=email, email=email)
        user.set_unusable_password()
        user.save()
        return Profile.objects.create(
            user=user,
            display_name=(claims.get("name") or email.split("@")[0])[:100],
            google_sub=sub,
            email_verified_at=timezone.now(),
        )


def _mark_verified(profile: Profile, google_email: str) -> Profile:
    """Google sign-in counts as verified, but only for the address Google vouched for."""
    if profile.email_verified_at is None and profile.user.email == google_email:
        profile.email_verified_at = timezone.now()
        profile.save(update_fields=["email_verified_at"])
    return profile
