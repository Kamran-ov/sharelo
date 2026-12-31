"""The operator blocks an account (084): signed out everywhere, no new sign-in. Groups, members and
balances are not written, so nobody else notices. `access.refuse_blocked` is asked at sign-in."""

from django.contrib.auth import get_user_model
from django.db import transaction

from accounts.models import Profile
from accounts.services import account, push
from ledger.errors import LedgerError

User = get_user_model()


@transaction.atomic
def block(profile: Profile) -> None:
    user = User.objects.select_for_update().get(pk=profile.user_id)
    if user.is_superuser:
        raise LedgerError("cannot_block", "A superuser cannot be blocked.")
    # A sign-in that runs now still makes a session, but Django loads no inactive user from it.
    User.objects.filter(pk=user.pk).update(is_active=False)
    account.delete_sessions(user.pk)
    push.forget_devices(profile)


def unblock(profile: Profile) -> None:
    User.objects.filter(pk=profile.user_id).update(is_active=True)
