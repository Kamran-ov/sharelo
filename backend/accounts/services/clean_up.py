"""Accounts nobody confirmed and nobody used go after 30 days, with a mail 8 days before (084,
ADR 039). The only code that deletes an account without its owner asking, so every doubt keeps it:
no mail sent, any row at all, a second person in a group, or a sign-in lately."""

import datetime
import logging
from collections.abc import Iterator
from dataclasses import dataclass

from django.apps import apps
from django.conf import settings
from django.db import models, transaction
from django.db.models import F, Q
from django.utils import timezone

from accounts.models import NoLimits, Profile
from accounts.services import account, emails, verification
from ledger.models import Group, Member

log = logging.getLogger(__name__)

UNUSED_FOR = datetime.timedelta(days=22)  # then the mail
MIN_AGE = datetime.timedelta(days=30)
AFTER_THE_MAIL = datetime.timedelta(days=8)  # its link works for 7

# Being in one's own empty group is not a use. Every other table that points at a person or a
# group is one, so a new table keeps accounts until somebody decides otherwise.
SAYS_NOTHING = {
    ("accounts.Profile", "main_group"),
    ("ledger.Member", "group"),
    ("ledger.Member", "profile"),
    ("ledger.GroupLink", "profile"),
    ("ledger.GroupLink", "sub_group"),
    ("ledger.GroupLink", "main_group"),
    ("ledger.GroupPreference", "profile"),
    ("ledger.GroupPreference", "group"),
    ("ledger.Group", "created_by"),
}


@dataclass
class Done:
    reminded: int = 0
    deleted: int = 0
    failed: int = 0


def uses() -> Iterator[tuple[type[models.Model], str]]:
    for model in apps.get_models():
        for field in model._meta.get_fields():
            if (
                isinstance(field, models.ForeignKey)
                and field.related_model in (Profile, Group)
                and (model._meta.label, field.name) not in SAYS_NOTHING
            ):
                yield model, field.name


def candidates(now: datetime.datetime) -> models.QuerySet[Profile]:
    """Everything that can be asked of the account's own row."""
    quiet = now - UNUSED_FOR
    return (
        Profile.objects.filter(
            email_verified_at__isnull=True,
            google_sub__isnull=True,
            no_limits=NoLimits.NONE,
            created_at__lte=quiet,
            user__is_active=True,
            user__is_staff=False,
            user__is_superuser=False,
        )
        .filter(Q(user__last_login__isnull=True) | Q(user__last_login__lte=quiet))
        .select_related("user")
        .order_by("pk")
    )


def _due(now: datetime.datetime) -> models.QuerySet[Profile]:
    """Old enough, and nobody signed in since a mail that is 8 days old."""
    return candidates(now).filter(
        Q(user__last_login__isnull=True) | Q(user__last_login__lt=F("clean_up_reminded_at")),
        created_at__lte=now - MIN_AGE,
        clean_up_reminded_at__lte=now - AFTER_THE_MAIL,
    )


def _is_unused(profile: Profile) -> bool:
    mine = list(Member.objects.filter(profile=profile).values_list("group_id", flat=True))
    if Member.objects.filter(group__in=mine).count() != len(mine):
        return False  # somebody else is in one of them
    if Group.objects.filter(created_by=profile).exclude(pk__in=mine).exists():
        return False
    for model, field in uses():
        rows = getattr(model, "all_objects", model._default_manager)
        points_at = model._meta.get_field(field).related_model
        wanted = {field: profile} if points_at is Profile else {f"{field}__in": mine}
        if rows.filter(**wanted).exists():
            return False
    return True


def _remind(profile: Profile, now: datetime.datetime) -> None:
    day = timezone.localtime(now + AFTER_THE_MAIL).date()
    token = verification.make_token(profile)
    emails.clean_up_message(profile.user, emails.default_origin(), token, day).send()
    Profile.objects.filter(pk=profile.pk).update(clean_up_reminded_at=now)


def _delete(pk: int, now: datetime.datetime) -> bool:
    """Asked again with the account and its groups locked: an expense being saved holds its
    group's row, a sign-in and a confirmation write the rows locked here."""
    with transaction.atomic():
        locked = Profile.objects.select_for_update().select_related("user").filter(pk=pk)
        if locked.first() is None:
            return False
        groups = Group.objects.filter(members__profile=pk).order_by("pk")
        ids = [g.pk for g in groups.select_for_update(of=("self",))]
        profile = _due(now).filter(pk=pk).first()
        if profile is None or not _is_unused(profile):
            return False
        account.delete_account(profile, ids)
    return True


def run(now: datetime.datetime) -> Done:
    done = Done()
    if not settings.EMAIL_ENABLED:
        return done
    due = set(_due(now).values_list("pk", flat=True))
    for profile in candidates(now):
        try:
            if profile.pk in due:
                done.deleted += _delete(profile.pk, now)
            elif _wants_mail(profile) and _is_unused(profile):
                _remind(profile, now)
                done.reminded += 1
        except Exception:
            # One account must not keep the others, and no address belongs in the log.
            log.exception("clean-up failed (profile %s)", profile.pk)
            done.failed += 1
    return done


def _wants_mail(profile: Profile) -> bool:
    sent, signed_in = profile.clean_up_reminded_at, profile.user.last_login
    return sent is None or (signed_in is not None and signed_in >= sent)
