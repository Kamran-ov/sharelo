import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import models
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import NotificationSent, Profile, PushSubscription
from accounts.services import account, google, verification
from accounts.services.auth import register
from importers.banks import formats, review, shop_rules
from importers.models import BankFormat, PendingBankRow, ShopRule
from ledger.models import (
    Budget,
    Category,
    ExchangeRate,
    Expense,
    Group,
    GroupLink,
    Member,
    RecurringRule,
    Settlement,
)
from ledger.services import balances, budgets, expenses, groups, home, recurring
from tests.bank_formats_kit import stage_upload
from tests.test_importers_bank_formats import INTESA

pytestmark = pytest.mark.django_db

User = get_user_model()
PASSWORD = "correct-horse-battery-staple"
D = datetime.date
DAY = D(2026, 10, 1)
FIXTURES = Path(__file__).parent / "fixtures" / "banks"


def spend(group, payer, cents, members, category, day=DAY, **extra):
    n = len(members)
    base, extra_cents = divmod(cents, n)
    ordered = sorted(members, key=lambda m: m.id)
    splits = {m.id: base + (1 if i < extra_cents else 0) for i, m in enumerate(ordered)}
    return expenses.create_expense(
        group,
        description="Spend",
        amount_cents=cents,
        currency=group.currency,
        date=day,
        category=category,
        payers={payer.id: cents},
        splits=splits,
        split_type="equal",
        **extra,
    )


class DeleteWorld:
    """Ann is deleted. Home (Ann+Bea, main), Rome trip (Ann+Bea+Cyd, a move-to-home pair, a
    foreign expense, a settlement, Ann's bank upload and a rule Ann pays), Flat (Ann + an
    unclaimed placeholder "Dad": NOT solo, must survive) and Diary (Ann alone: solo)."""

    def __init__(self):
        self.groceries = Category.objects.get(name="Groceries")
        self.a = register("ann@example.com", PASSWORD, "Ann")
        self.b = register("bea@example.com", PASSWORD, "Bea")
        self.c = register("cyd@example.com", PASSWORD, "Cyd")
        self.home = groups.create_group(self.a, "Home", "EUR", as_main=True)
        groups.join_group_by_token(self.home.share_token, "Bea", self.b, as_main=True)
        self.rome = groups.create_group(self.a, "Rome", "EUR")
        groups.join_group_by_token(self.rome.share_token, "Bea", self.b)
        groups.join_group_by_token(self.rome.share_token, "Cyd", self.c)
        self.flat = groups.create_group(self.a, "Flat", "EUR")
        self.diary = groups.create_group(self.a, "Diary", "EUR")
        self.a.refresh_from_db()

        h_ann, h_bea = self.m(self.home, self.a), self.m(self.home, self.b)
        self.ann_home_member_id = h_ann.id
        r_ann, r_bea, r_cyd = (self.m(self.rome, p) for p in (self.a, self.b, self.c))
        f_ann = self.m(self.flat, self.a)
        self.dad = groups.add_placeholder_member(self.flat, "Dad", f_ann)
        d_ann = self.m(self.diary, self.a)

        spend(self.home, h_ann, 4000, [h_ann, h_bea], self.groceries)
        spend(self.home, h_bea, 1500, [h_ann, h_bea], self.groceries)
        spend(self.rome, r_bea, 3000, [r_ann, r_bea, r_cyd], self.groceries)
        spend(self.rome, r_cyd, 1001, [r_ann, r_bea, r_cyd], self.groceries)
        ExchangeRate.objects.create(date=DAY, currency="USD", rate_to_eur=Decimal("1.2"))
        spend(
            self.rome,
            r_ann,
            1000,
            [r_ann, r_bea],
            self.groceries,
            original_amount_cents=1200,
            original_currency="USD",
            rate_used=Decimal("0.83333333"),
        )
        balances.record_settlement(self.rome, r_cyd, r_ann, 100, D(2026, 10, 2))
        groups.move_debt_to_home(self.rome, self.a, self.b, 500, D(2026, 10, 3))
        self.rule = recurring.create_rule(
            self.rome,
            description="Netflix",
            amount_cents=1500,
            payer=r_ann,
            split_type="equal",
            split_params={},
            category=self.groceries,
            frequency="monthly",
            day_of_month=1,
            start_date=D(2026, 10, 1),
        )
        recurring.generate_due(today=D(2026, 11, 1))
        staged = stage_upload(
            self.rome,
            r_ann,
            SimpleUploadedFile("r.csv", (FIXTURES / "revolut_review.csv").read_bytes()),
        )
        self.batch = staged.batch
        rows = list(PendingBankRow.objects.filter(import_batch=self.batch).order_by("id"))
        assert len(rows) >= 2
        review.resolve_row(rows[0], r_ann, "personal", category=self.groceries)
        self.decided_row_id = rows[0].id
        self.shop_rule = shop_rules.save_rule(
            self.rome, r_ann, match_text="Esselunga", category=self.groceries, preset="equal"
        )
        self.bank_format = formats.create_format(
            self.a, "Intesa", (FIXTURES / "intesa_dare_avere.csv").read_bytes(), INTESA
        )

        spend(self.flat, f_ann, 2000, [f_ann, self.dad], self.groceries)
        spend(self.flat, self.dad, 700, [f_ann, self.dad], self.groceries)
        expenses.create_expense(
            self.diary,
            description="Coffee",
            amount_cents=250,
            currency="EUR",
            date=DAY,
            category=self.groceries,
            payers={d_ann.id: 250},
            splits={d_ann.id: 250},
            split_type="personal",
        )
        budgets.create_budget(self.home, self.groceries, 40000, self.a)
        PushSubscription.objects.create(
            profile=self.a, endpoint="https://fcm.googleapis.com/x", p256dh="k", auth="a"
        )
        NotificationSent.objects.create(
            profile=self.a, key="weekly:2026-W40", created_at=timezone.now()
        )

    @staticmethod
    def m(group, profile):
        return Member.objects.get(group=group, profile=profile)

    def surviving(self):
        return [self.home, self.rome, self.flat]


@pytest.fixture
def w():
    return DeleteWorld()


def client_for(profile):
    c = APIClient()
    c.force_login(profile.user)
    return c


def preview(client):
    return client.get("/api/account/delete").json()


def delete(client, *, confirm="delete", password=PASSWORD, ids=None, **extra):
    if ids is None:
        ids = [g["id"] for g in preview(client)["solo_groups"]]
    body = {"confirm": confirm, "password": password, "solo_group_ids": ids, **extra}
    return client.post("/api/account/delete", body, format="json")


def per_member(group):
    names = dict(Member.objects.filter(group=group).values_list("id", "display_name"))
    return {names[mid]: cents for mid, cents in balances.net_balances(group).items()}


# ---- KEY ----


def test_delete_account_keeps_every_group_balance_per_member(w):
    before = {g.name: per_member(g) for g in w.surviving()}
    assert before["Flat"] == {"Ann": 650, "Dad": -650}
    r = delete(client_for(w.a))
    assert r.status_code == 200, r.content
    assert r.json()["authenticated"] is False
    after = {g.name: per_member(g) for g in Group.objects.filter(name__in=before)}
    assert after == before
    assert all(sum(nets.values()) == 0 for nets in after.values())
    assert not Group.objects.filter(pk=w.diary.pk).exists()


# ---- what points at the person ----

# (model label, field name, on_delete) → the decided outcome, mirrored from docs/specs/043.md.
PERSON_FKS = {
    ("accounts.Profile", "user", "CASCADE"): "profile removed with the user",
    ("admin.LogEntry", "user", "CASCADE"): "this person's admin log rows removed",
    ("auth.User_groups", "user", "CASCADE"): "M2M rows removed",
    ("auth.User_user_permissions", "user", "CASCADE"): "M2M rows removed",
    ("ledger.Member", "profile", "SET_NULL"): "set NULL explicitly first, member kept as guest",
    ("ledger.GroupLink", "profile", "CASCADE"): "own links removed",
    ("ledger.GroupPreference", "profile", "CASCADE"): "own view of a group (056), nobody else's",
    ("ledger.Budget", "created_by", "SET_NULL"): "budget kept without a creator",
    ("ledger.Budget", "owner", "CASCADE"): "my personal budgets removed (071), nobody else's",
    ("ledger.TripBudget", "created_by", "SET_NULL"): "trip budget kept without a creator",
    ("ledger.TripBudget", "owner", "CASCADE"): "my personal trip budgets removed (081)",
    ("accounts.PushSubscription", "profile", "CASCADE"): "devices removed",
    ("accounts.PaymentDetails", "profile", "CASCADE"): "my payment details removed (083)",
    ("accounts.NotificationSent", "profile", "CASCADE"): "claims removed",
    # 095: the month's sum must stay right, or a deleted account would give its money back.
    ("ai.AiCall", "profile", "SET_NULL"): "the cost stays, made by nobody (095)",
    ("ai.AiConsent", "profile", "CASCADE"): "my agreements removed (095)",
    ("importers.SplitwisePersonMap", "owner", "CASCADE"): "my remembered matches removed (050)",
    ("importers.SplitwisePersonMap", "profile", "CASCADE"): "a match pointing at me removed (050)",
    # 060: my bank formats are mine alone; their pks stay reserved by the sequence, so ids of
    # rows already staged with them in shared groups never collide.
    ("importers.BankFormat", "owner", "CASCADE"): "my bank formats removed (060)",
    # 084: whose limit a row counts for. The rows stay with the shared group and count for nobody.
    ("ledger.Group", "created_by", "SET_NULL"): "the group stays, made by nobody (084)",
    ("ledger.Expense", "counts_for", "SET_NULL"): "the expense stays (084)",
    ("ledger.Receipt", "counts_for", "SET_NULL"): "the receipt stays (084)",
    ("ledger.ImportBatch", "counts_for", "SET_NULL"): "the import stays (084)",
    ("importers.OwnAccountName", "owner", "CASCADE"): "my names and account numbers removed (064)",
}


def _person_fks():
    targets = {User, Profile}
    found = set()
    for model in apps.get_models(include_auto_created=True):
        for f in model._meta.get_fields():
            if isinstance(f, models.ForeignKey) and f.related_model in targets:
                found.add((model._meta.label, f.name, f.remote_field.on_delete.__name__))
            if isinstance(f, models.ManyToManyField) and f.related_model in targets:
                found.add((model._meta.label, f.name, "M2M"))
    return found


def test_every_fk_to_user_or_profile_has_a_decided_delete_policy():
    assert _person_fks() == set(PERSON_FKS)


def test_my_pending_bank_rows_in_a_shared_group_become_skipped(w):
    pending = set(
        PendingBankRow.objects.filter(import_batch=w.batch, status="pending").values_list(
            "id", flat=True
        )
    )
    assert pending
    delete(client_for(w.a))
    statuses = set(PendingBankRow.objects.filter(id__in=pending).values_list("status", flat=True))
    assert statuses == {"skipped"}


def test_my_decided_bank_rows_and_shop_rules_stay_and_my_formats_go(w):
    decided = PendingBankRow.objects.get(pk=w.decided_row_id)
    delete(client_for(w.a))
    again = PendingBankRow.objects.get(pk=w.decided_row_id)
    assert (again.status, again.expense_id) == (decided.status, decided.expense_id)
    assert again.expense_id is not None
    assert Expense.objects.filter(pk=again.expense_id).exists()
    bea = client_for(w.b)
    rules = bea.get(f"/api/groups/{w.rome.id}/shop-rules/").json()
    assert [r["match_text"] for r in rules] == ["Esselunga"]
    # 060: a bank format is the deleted person's own, so it goes with the account.
    assert bea.get("/api/bank-formats/").json() == []
    assert ShopRule.objects.filter(pk=w.shop_rule.pk).exists()
    assert not BankFormat.all_objects.filter(pk=w.bank_format.pk).exists()


# ---- identity after the delete ----


def test_deleted_member_is_not_offered_on_the_join_page(w):
    flat_ann = DeleteWorld.m(w.flat, w.a)
    # As if the member predated the 0009 stamp: the explicit COALESCE must still lock it.
    Member.objects.filter(pk=flat_ann.pk).update(guest_claimed_at=None)
    delete(client_for(w.a))
    offered = APIClient().get(f"/api/join/{w.flat.share_token}/").json()["unclaimed_members"]
    assert [m["display_name"] for m in offered] == ["Dad"]
    assert Member.objects.get(pk=flat_ann.pk).claim_state == "guest"


def test_login_with_old_credentials_fails_after_delete(w):
    delete(client_for(w.a))
    body = {"email": "ann@example.com", "password": PASSWORD}
    r = APIClient().post("/api/auth/login", body, format="json")
    assert (r.status_code, r.json()["code"]) == (401, "invalid_credentials")
    assert not User.objects.filter(username="ann@example.com").exists()


def test_same_address_can_register_again_as_an_empty_account(w, settings):
    settings.REGISTRATION_OPEN = True
    delete(client_for(w.a))
    again = register("ann@example.com", PASSWORD, "Ann")
    assert not Member.objects.filter(profile=again).exists()
    assert client_for(again).get("/api/groups/").json() == []


# ---- refusals and their passing companions ----


def test_delete_needs_the_word_delete(w):
    r = delete(client_for(w.a), confirm="yes")
    assert (r.status_code, r.json()["code"]) == (400, "confirm_mismatch")
    assert User.objects.filter(pk=w.a.user_id).exists()
    assert delete(client_for(w.a), confirm="  Delete ").status_code == 200


def test_delete_needs_the_password(w):
    r = delete(client_for(w.a), password="not-my-password")
    assert (r.status_code, r.json()["code"]) == (400, "wrong_password")
    assert User.objects.filter(pk=w.a.user_id).exists()


def test_delete_needs_a_signed_in_profile(w):
    r = APIClient().post("/api/account/delete", {}, format="json")
    assert (r.status_code, r.json()["code"]) == (401, "not_authenticated")


def _google_only(sub="sub-g"):
    user = User(username="g@example.com", email="g@example.com")
    user.set_unusable_password()
    user.save()
    return Profile.objects.create(user=user, display_name="Gil", google_sub=sub)


def test_google_only_delete_needs_a_matching_google_token(monkeypatch):
    gil = _google_only()
    c = client_for(gil)
    no_token = delete(c, password="")
    assert (no_token.status_code, no_token.json()["code"]) == (400, "google_reauth_required")
    monkeypatch.setattr(google, "verify_id_token", lambda t: {"sub": "someone-else"})
    other = delete(c, password="", id_token="tok")
    assert (other.status_code, other.json()["code"]) == (400, "google_mismatch")
    assert User.objects.filter(pk=gil.user_id).exists()
    monkeypatch.setattr(google, "verify_id_token", lambda t: {"sub": "sub-g"})
    assert delete(c, password="", id_token="tok").status_code == 200
    assert not User.objects.filter(pk=gil.user_id).exists()


def test_stale_preview_is_409_and_deletes_nothing(w):
    c = client_for(w.a)
    shown = [g["id"] for g in preview(c)["solo_groups"]]
    groups.create_group(w.a, "New tracker", "EUR")
    r = delete(c, ids=shown)
    assert (r.status_code, r.json()["code"]) == (409, "delete_preview_stale")
    assert User.objects.filter(pk=w.a.user_id).exists()
    assert Group.objects.filter(pk=w.diary.pk).exists()


def test_solo_groups_are_deleted_with_their_data_and_shared_groups_kept(w):
    c = client_for(w.a)
    shown = preview(c)
    assert shown == {
        "solo_groups": [{"id": w.diary.id, "name": "Diary", "expense_count": 1}],
        "shared_group_count": 3,
    }
    assert delete(c).status_code == 200
    assert not Group.objects.filter(pk=w.diary.pk).exists()
    assert Expense.all_objects.filter(group_id=w.diary.pk).count() == 0
    assert set(Group.objects.values_list("name", flat=True)) == {"Home", "Rome", "Flat"}


def test_delete_removes_sessions_push_subscriptions_and_pending_tokens(w):
    user = w.a.user
    reset_token = default_token_generator.make_token(user)
    verify_token = verification.make_token(w.a)
    other = APIClient()
    other.post("/api/auth/login", {"email": "ann@example.com", "password": PASSWORD}, format="json")
    assert other.get("/api/me").json()["authenticated"] is True
    profile_id = w.a.id
    delete(client_for(w.a))
    assert other.get("/api/me").json()["authenticated"] is False
    assert not PushSubscription.objects.filter(profile_id=profile_id).exists()
    assert not NotificationSent.objects.filter(profile_id=profile_id).exists()
    assert not GroupLink.objects.filter(profile_id=profile_id).exists()
    from django.contrib.sessions.models import Session

    assert not [
        s for s in Session.objects.all() if s.get_decoded().get("_auth_user_id") == str(user.pk)
    ]
    r = APIClient().post(
        "/api/auth/password-reset/confirm",
        {"uid": "MQ", "token": reset_token, "new_password": "violet-anchor-meadow-42"},
        format="json",
    )
    assert r.status_code == 400
    r = APIClient().post("/api/auth/verify-email/confirm", {"token": verify_token}, format="json")
    assert (r.status_code, r.json()["code"]) == (400, "verify_link_invalid")


def test_budget_of_the_shared_main_group_stays_without_a_creator(w):
    delete(client_for(w.a))
    budget = Budget.objects.get(group=w.home)
    assert budget.created_by_id is None


def test_recurring_rule_i_pay_keeps_running_for_the_group(w):
    delete(client_for(w.a))
    rule = RecurringRule.objects.get(pk=w.rule.pk)
    assert rule.payer.profile_id is None and rule.paused is False


def test_home_analytics_of_the_partner_drop_the_deleted_members_shares(w):
    oct_ = (D(2026, 10, 1), D(2026, 10, 31))
    before = home.home_spending_by_member(w.home, *oct_, viewer=w.b)
    h_bea = DeleteWorld.m(w.home, w.b)
    delete(client_for(w.a))
    after = home.home_spending_by_member(w.home, *oct_, viewer=w.b)
    # Home: Ann owed 2000 + 750; Rome feeds Ann's and Bea's owed shares (Bea's line stays).
    assert after == {h_bea.id: before[h_bea.id]}
    assert sum(before.values()) - sum(after.values()) == before[DeleteWorld_ann_home(w)]


def DeleteWorld_ann_home(w):
    return w.ann_home_member_id


def test_move_to_home_twins_survive_the_delete(w):
    pair = Settlement.objects.filter(twin__isnull=False)
    ids = sorted(pair.values_list("id", "twin_id"))
    delete(client_for(w.a))
    assert sorted(Settlement.objects.filter(twin__isnull=False).values_list("id", "twin_id")) == ids


def test_mixed_account_may_delete_with_its_password(w):
    w.a.google_sub = "sub-ann"
    w.a.save()
    assert delete(client_for(w.a)).status_code == 200


def test_reauthenticate_with_google_for_an_account_without_google_is_refused(w):
    with pytest.raises(Exception) as e:
        account.reauthenticate(w.a, None, {"sub": "x"})
    assert e.value.code == "google_mismatch"
