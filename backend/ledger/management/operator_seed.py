"""E2E fixture of ticket 084: the operator, a person whose day is full, and one who never confirmed.

Unlike Alice and Bea these accounts have limits, as everybody who signs up after 084.
"""

from django.contrib.auth import get_user_model
from django.utils import timezone

from accounts.models import Profile
from ledger.models import Category, Expense, ExpensePayer, ExpenseSplit, Group, Member
from ledger.services import groups


def _account(email: str, name: str, password: str, *, confirmed: bool) -> Profile:
    user = get_user_model().objects.create_user(username=email, email=email, password=password)
    return Profile.objects.create(
        user=user,
        display_name=name,
        email_verified_at=timezone.now() if confirmed else None,
    )


def _home(profile: Profile, name: str) -> Group:
    return groups.create_group(profile, name, "EUR", as_main=True)


def _fill_the_day(group: Group, profile: Profile, count: int) -> None:
    me = Member.objects.get(group=group, profile=profile)
    general = Category.objects.get(is_default=True, name="General")
    rows = Expense.objects.bulk_create(
        Expense(
            group=group,
            description=f"Entry {n}",
            amount_cents=100,
            currency="EUR",
            original_amount_cents=100,
            original_currency="EUR",
            rate_used=1,
            date=timezone.localdate(),
            category=general,
            split_type="personal",
            merchant_key="entry",
            counts_for=profile,
        )
        for n in range(1, count + 1)
    )
    ExpensePayer.objects.bulk_create(
        ExpensePayer(expense=e, member=me, paid_cents=100) for e in rows
    )
    ExpenseSplit.objects.bulk_create(
        ExpenseSplit(expense=e, member=me, owed_cents=100) for e in rows
    )


def seed_operator(password: str, expenses_per_day: int) -> None:
    olga = _account("operator@example.com", "Olga", password, confirmed=True)
    olga.user.is_staff = olga.user.is_superuser = True
    olga.user.save()
    nora = _account("nora@example.com", "Nora", password, confirmed=True)
    _fill_the_day(_home(nora, "Nora's diary"), nora, expenses_per_day)
    uma = _account("uma@example.com", "Uma", password, confirmed=False)
    flat = _home(uma, "Uma's flat")
    bea = Profile.objects.get(user__username="b@example.com")
    groups.join_group_by_token(flat.share_token, "Bea", bea)
