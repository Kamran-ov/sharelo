"""084: accounts nobody ever confirmed and nobody ever used are deleted, after a mail (ADR 039)."""

import datetime
import re

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.db import models
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import PaymentDetails, Profile, PushSubscription
from accounts.services import block, clean_up
from accounts.services.auth import register
from importers.banks import own_names
from ledger.models import Category, Expense, Group, ImportBatch, Member
from ledger.services import budgets, categories, expenses, groups, recurring
from tests.bank_formats_kit import make_format
from tests.limits_kit import PASSWORD

pytestmark = pytest.mark.django_db
User = get_user_model()
DAY = datetime.timedelta(days=1)
NOW = datetime.datetime(2026, 12, 29, 5, 0, tzinfo=datetime.UTC)


@pytest.fixture(autouse=True)
def _mail_is_on(settings):
    settings.EMAIL_ENABLED = True


@pytest.fixture
def food():
    return Category.objects.get(name="Groceries")


def make(name: str, *, days: int = 40, reminded: int | None = 9, signed_in: int = 40, **fields):
    """An account that qualifies, unless told otherwise. Everything in days before NOW."""
    profile = register(f"{name}@example.com", PASSWORD, "Somebody")
    groups.create_group(profile, "Mine", "EUR")
    User.objects.filter(pk=profile.user_id).update(last_login=NOW - signed_in * DAY)
    Profile.objects.filter(pk=profile.pk).update(
        created_at=NOW - days * DAY,
        clean_up_reminded_at=None if reminded is None else NOW - reminded * DAY,
        **fields,
    )
    profile.refresh_from_db()
    return profile


def group_of(profile) -> Group:
    return Group.objects.get(members__profile=profile)


def spend(profile, food) -> Expense:
    group = group_of(profile)
    me = Member.objects.get(group=group, profile=profile)
    return expenses.create_expense(
        group,
        description="Bread",
        amount_cents=250,
        currency="EUR",
        date=datetime.date(2026, 12, 1),
        category=food,
        payers={me.id: 250},
        splits={me.id: 250},
        split_type="personal",
    )


def share(profile, other) -> Group:
    group = group_of(profile)
    groups.join_group_by_token(group.share_token, "Other", other)
    return group


def left(names: set[str]) -> set[str]:
    there = User.objects.filter(username__in=[f"{n}@example.com" for n in names])
    return {u.split("@")[0] for u in there.values_list("username", flat=True)}


def test_clean_up_deletes_only_the_unused_unconfirmed_new_account(food, monkeypatch):
    """KEY 2. One run over every kind of account at once; exactly one of them goes."""
    make("unused")

    make("before-084", no_limits="before_084")
    make("marked-by-operator", no_limits="operator")
    make("confirmed", email_verified_at=NOW - 39 * DAY)
    make("google", google_sub="sub-1")
    make("too-young", days=29)
    make("signed-in-lately", signed_in=5)
    make("reminded-too-lately", reminded=7)
    make("signed-in-after-the-mail", reminded=60, signed_in=30)
    make("never-reminded", reminded=None)
    User.objects.filter(pk=make("superuser").user_id).update(is_superuser=True)
    User.objects.filter(pk=make("staff").user_id).update(is_staff=True)
    block.block(make("blocked"))

    spend(make("one-expense"), food)
    expenses.delete_expense(spend(make("one-deleted-expense"), food))
    ruled = make("rule")
    recurring.create_rule(
        group_of(ruled),
        description="Rent",
        amount_cents=1000,
        payer=Member.objects.get(profile=ruled),
        split_type="personal",
        split_params={},
        category=food,
        frequency="monthly",
        day_of_month=1,
        start_date=datetime.date(2026, 12, 1),
    )
    budgeted = make("budget")
    groups.set_main_group(budgeted, group_of(budgeted))
    budgets.create_budget(group_of(budgeted), food, 1000, budgeted)
    ImportBatch.objects.create(group=group_of(make("import")), source="bank")
    categorised = make("own-category")
    groups.set_main_group(categorised, group_of(categorised))
    categories.create_category(group_of(categorised).id, "Pets")
    make_format(make("bank-format"), "wise")
    own_names.add_name(make("own-name"), "Ann A")
    PaymentDetails.objects.create(profile=make("payment-details"), paypal="ann")
    PushSubscription.objects.create(
        profile=make("device"), endpoint="https://fcm.googleapis.com/x", p256dh="k", auth="a"
    )
    other = make("other", email_verified_at=NOW)
    share(make("in-a-shared-group"), other)
    member_of_expenses = make("in-a-group-with-expenses")
    share(member_of_expenses, other)
    spend(member_of_expenses, food)

    names = {u.split("@")[0] for u in User.objects.values_list("username", flat=True)}
    assert len(names) == 26
    before = {
        "expenses": Expense.all_objects.count(),
        "members": Member.objects.count(),
        "groups": Group.objects.count(),
    }
    done = clean_up.run(NOW)

    assert names - left(names) == {"unused"}
    assert done.deleted == 1 and done.failed == 0
    assert {
        "expenses": Expense.all_objects.count(),
        "members": Member.objects.count() + 1,
        "groups": Group.objects.count() + 1,
    } == before


# ---- the mail ----


def test_the_mail_comes_first_and_its_link_keeps_the_account():
    ann = make("ann", days=22, reminded=None)
    done = clean_up.run(NOW)
    assert (done.reminded, done.deleted) == (1, 0)
    message = mail.outbox[0]
    assert message.to == ["ann@example.com"]
    assert "6 January" in message.body  # 8 days after the mail
    ann.refresh_from_db()
    assert ann.clean_up_reminded_at == NOW

    clean_up.run(NOW + DAY)
    assert len(mail.outbox) == 1, "one mail, not one a day"
    token = re.search(r"/verify/(\S+)", message.body).group(1)
    r = APIClient().post("/api/auth/verify-email/confirm", {"token": token}, format="json")
    assert r.status_code == 200
    assert clean_up.run(NOW + 30 * DAY).deleted == 0
    assert left({"ann"}) == {"ann"}


@pytest.mark.parametrize(("days", "reminded"), [(21, 0), (22, 1)])
def test_the_mail_goes_out_on_day_22(days, reminded):
    make("ann", days=days, signed_in=days, reminded=None)
    assert clean_up.run(NOW).reminded == reminded


@pytest.mark.parametrize(
    ("days", "reminded", "deleted"), [(30, 8, 1), (29, 8, 0), (30, 7, 0), (400, 7, 0)]
)
def test_not_before_day_30_and_not_before_8_days_after_the_mail(days, reminded, deleted):
    make("ann", days=days, signed_in=days, reminded=reminded)
    assert clean_up.run(NOW).deleted == deleted


def test_a_sign_in_after_the_mail_needs_a_new_mail():
    make("ann", days=90, reminded=60, signed_in=25)
    done = clean_up.run(NOW)
    assert (done.reminded, done.deleted) == (1, 0)


def test_no_mail_no_deletion(settings, caplog):
    make("ann")
    make("bob", reminded=None)
    settings.EMAIL_ENABLED = False
    assert clean_up.run(NOW) == clean_up.Done()
    settings.EMAIL_ENABLED = True
    settings.EMAIL_BACKEND = "tests.email_stubs.FailingBackend"
    done = clean_up.run(NOW)
    assert (done.reminded, done.failed) == (0, 1)
    assert Profile.objects.get(user__username="bob@example.com").clean_up_reminded_at is None
    assert left({"ann", "bob"}) == {"bob"}


def test_somebody_who_acts_at_that_moment_keeps_the_account(food, monkeypatch):
    """The list was read, then she adds an expense. The conditions are read again, locked."""
    ann = make("ann")
    real = clean_up._delete

    def she_was_faster(pk, now):
        spend(ann, food)
        return real(pk, now)

    monkeypatch.setattr(clean_up, "_delete", she_was_faster)
    assert clean_up.run(NOW).deleted == 0
    assert left({"ann"}) == {"ann"}


def test_one_failure_does_not_stop_the_others(monkeypatch):
    first, _ = make("ann"), make("bob")
    real = clean_up.account.delete_account

    def fails_for_ann(profile, ids):
        if profile.pk == first.pk:
            raise RuntimeError("boom")
        real(profile, ids)

    monkeypatch.setattr(clean_up.account, "delete_account", fails_for_ann)
    done = clean_up.run(NOW)
    assert (done.deleted, done.failed) == (1, 1)
    assert left({"ann", "bob"}) == {"ann"}


def test_run_daily_prints_numbers_only(monkeypatch, capsys):
    make("ann", days=60, signed_in=60)
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    monkeypatch.setattr("ledger.management.commands.run_daily.fetch_ecb_rates", lambda: 0)
    call_command("run_daily", today="2026-12-29")
    out = capsys.readouterr().out
    assert "accounts reminded: 0, deleted: 1" in out
    assert "ann" not in out


# ---- what counts as used ----


def test_every_model_that_points_at_an_account_or_group_counts_as_used():
    """A new table makes an account "used" by itself. Only these say nothing about use."""
    pointing = {
        (m._meta.label, f.name)
        for m in apps.get_models()
        for f in m._meta.get_fields()
        if isinstance(f, models.ForeignKey) and f.related_model in (Profile, Group)
    }
    assert clean_up.SAYS_NOTHING <= pointing
    assert clean_up.SAYS_NOTHING == {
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
    assert {(m._meta.label, f) for m, f in clean_up.uses()} == pointing - clean_up.SAYS_NOTHING
