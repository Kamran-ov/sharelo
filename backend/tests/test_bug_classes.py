"""Ticket 044: tabloto's bug classes that sharelo already avoids, each pinned by a test.

Classes 6 (seeds reach old databases), 7 (every reader of "net" agrees), 8 (bank rows show the
live expense), 9 (missing input is refused, never 0 or equal), 12 (recipients re-read at send
time), 24 (first POST after a sign-in that rotates CSRF) and 31 (throttles under E2E).
The guards that read source for classes 5, 6, 7 and 19 are in `test_bug_class_guards.py`.
"""

import datetime
import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from django.contrib.auth.tokens import default_token_generator
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient

from accounts.models import EmailRequest, Profile, PushSubscription
from accounts.services import google
from accounts.services.auth import register
from ledger.errors import LedgerError
from ledger.management.commands import e2e_reset
from ledger.models import Category, CategoryDefault, ExchangeRate, Expense, Member
from ledger.services import balances, groups, notifications, splits
from ledger.services.expenses import create_expense_from_preset, delete_expense
from tests.bank_formats_kit import stage_upload
from tests.push_stub import device

pytestmark = pytest.mark.django_db
D = datetime.date
DAY = D(2026, 10, 1)
BACKEND = Path(__file__).resolve().parent.parent
BANK_FIXTURES = Path(__file__).parent / "fixtures" / "banks"


def spend(world, group, payer, cents, preset="equal", params=None, **over):
    return create_expense_from_preset(
        group,
        preset=preset,
        payer_id=payer.id,
        params=params,
        description=over.pop("description", "Thing"),
        currency=group.currency,
        date=over.pop("date", DAY),
        category=world.groceries,
        amount_cents=cents,
        **over,
    )


# ---- class 7: every reader of "net" ----


def test_every_net_reader_agrees_with_net_balances(world, api_a):
    rome = world.rome
    a, b, gus = world.member(world.a, rome), world.member(world.b, rome), world.gus
    spend(world, rome, a, 9000)
    spend(world, rome, b, 3000, preset="personal")
    spend(world, rome, a, 2000, preset="full_for_other", params={"other_id": gus.id})
    delete_expense(spend(world, rome, b, 5000))
    balances.record_settlement(rome, gus, a, 1000, DAY)
    gone = balances.record_settlement(rome, b, a, 500, DAY)
    balances.delete_settlement(rome, gone.id)
    groups.move_debt_to_home(rome, world.b, world.a, 1000, DAY)

    # By hand: A paid 110.00, owes 30.00 (+80.00), got 10.00 from Gus and 10.00 moved Home.
    expected = {a.id: 6000, b.id: -2000, gus.id: -4000}
    assert balances.net_balances(rome) == expected
    assert {m: r["net"] for m, r in balances.member_summaries(rome).items()} == expected
    for m in (a, b, gus):
        assert balances.member_summary(rome, m)["net"] == expected[m.id]
    api = api_a.get(f"/api/groups/{rome.id}/balances/").json()
    assert api["nets"] == {str(k): v for k, v in expected.items()}
    summary = api_a.get(f"/api/groups/{rome.id}/summary/").json()
    assert {r["member_id"]: r["net"] for r in summary["per_member"]} == expected
    assert sum(expected.values()) == 0


# ---- class 8: the bank review list reads the live expense ----


def test_bank_row_shows_the_expense_as_edited_then_deleted(world, api_a):
    member = world.member(world.a, world.home)
    data = (BANK_FIXTURES / "revolut_review.csv").read_bytes()
    batch = stage_upload(world.home, member, SimpleUploadedFile("revolut_review.csv", data)).batch
    row = batch.bank_rows.get(description="Esselunga")
    base = f"/api/groups/{world.home.id}/"
    body = {"decision": "shared", "category": world.groceries.id, "preset": "half", "params": {}}
    expense_id = api_a.post(f"{base}bank-rows/{row.id}/resolve", body, format="json").json()[
        "expense"
    ]
    pharmacy = Category.objects.get(name="Medical expenses")
    edit = {"description": "Weekly shop", "category": pharmacy.id, "amount_cents": 4600}
    assert api_a.patch(f"{base}expenses/{expense_id}/", edit, format="json").status_code == 200

    def result():
        rows = api_a.get(f"{base}bank-rows/?state=done").json()["rows"]
        return next(r["result"] for r in rows if r["id"] == row.id)

    assert result() == {
        "expense": expense_id,
        "description": "Weekly shop",
        "category_name": "Medical expenses",
        "deleted": False,
    }
    assert api_a.delete(f"{base}expenses/{expense_id}/").status_code == 204
    assert result()["deleted"] is True


# ---- class 9: missing input is refused, never 0 or equal ----


@pytest.mark.parametrize(
    ("preset", "params", "code"),
    [
        ("shares", lambda a, b, x: {"shares": {a: 0, b: 0}}, "invalid_share"),
        ("percentage", lambda a, b, x: {"basis_points": {a: 0, b: 0}}, "percent_sum_mismatch"),
        (
            "percentage",
            lambda a, b, x: {"basis_points": {a: 5000, b: 4999}},
            "percent_sum_mismatch",
        ),
        ("exact", lambda a, b, x: {"cents": {a: 2500, b: 2499}}, "exact_sum_mismatch"),
        ("percentage", lambda a, b, x: {"basis_points": {a: 5000, x: 5000}}, "member_not_in_group"),
    ],
)
def test_missing_or_zero_split_input_is_refused_and_writes_nothing(world, preset, params, code):
    a, b = world.member(world.a, world.home), world.member(world.b, world.home)
    outsider = world.gus
    with pytest.raises(LedgerError) as raised:
        spend(world, world.home, a, 5000, preset=preset, params=params(a.id, b.id, outsider.id))
    assert raised.value.code == code
    assert not Expense.all_objects.exists()


def test_one_member_at_zero_percent_is_a_real_split(world):
    a, b = world.member(world.a, world.home), world.member(world.b, world.home)
    e = spend(
        world,
        world.home,
        a,
        5000,
        preset="percentage",
        params={"basis_points": {a.id: 0, b.id: 10000}},
    )
    assert dict(e.splits.values_list("member_id", "owed_cents")) == {a.id: 0, b.id: 5000}


def foreign(world, day):
    a = world.member(world.a, world.home)
    return create_expense_from_preset(
        world.home,
        preset="equal",
        payer_id=a.id,
        description="Taxi",
        currency="EUR",
        date=day,
        category=world.groceries,
        original_amount_cents=1100,
        original_currency="USD",
    )


def test_foreign_amount_without_a_rate_within_seven_days_is_no_rate(world):
    ExchangeRate.objects.create(date=D(2026, 9, 23), currency="USD", rate_to_eur=Decimal("1.10"))
    with pytest.raises(LedgerError) as raised:
        foreign(world, DAY)  # 8 days after the last rate
    assert raised.value.code == "no_rate"
    assert not Expense.all_objects.exists()


def test_foreign_amount_with_a_seven_day_old_rate_converts(world):
    ExchangeRate.objects.create(date=D(2026, 9, 24), currency="USD", rate_to_eur=Decimal("1.10"))
    e = foreign(world, DAY)
    assert e.amount_cents == 1000  # 11.00 USD at 1.10 USD per EUR


def test_category_default_naming_a_deleted_accounts_member_still_applies(world):
    a, b = world.member(world.a, world.home), world.member(world.b, world.home)
    CategoryDefault.objects.create(
        group=world.home,
        category=world.groceries,
        split_type="percentage",
        split_params={"basis_points": {str(a.id): 3000, str(b.id): 7000}},
    )
    # What account deletion does to B (ADR 012): the member stays, as an unclaimable guest.
    Member.objects.filter(pk=b.pk).update(profile=None)
    world.b.user.delete()
    preset, params = splits.default_split_for(world.home, world.groceries)
    e = spend(world, world.home, a, 5000, preset=preset, params=params)
    assert dict(e.splits.values_list("member_id", "owed_cents")) == {a.id: 1500, b.id: 3500}


# ---- class 12: recipients are re-read at send time ----


def post_expense(world, client, profile, group):
    body = world.expense_body(group, profile, preset="equal")
    response = client.post(f"/api/groups/{group.id}/expenses/", body, format="json")
    assert response.status_code == 201, response.json()


def delete_account_like_adr_012(profile):
    Member.objects.filter(profile=profile).update(profile=None)
    profile.user.delete()


def test_deleted_account_gets_no_event_or_scheduled_push(
    world, api_a, push, django_capture_on_commit_callbacks
):
    device(world.b, "bea")
    Profile.objects.filter(pk=world.b.pk).update(notify_weekly=True)
    delete_account_like_adr_012(world.b)
    assert not PushSubscription.objects.exists()
    with django_capture_on_commit_callbacks(execute=True):
        post_expense(world, api_a, world.a, world.home)
    notifications.send_weekly_summaries(D(2026, 11, 16))
    notifications.send_budget_alerts(D(2026, 11, 16))
    assert push.calls == []


def test_inactive_link_still_gets_the_trips_expense_push(
    world, api_a, push, django_capture_on_commit_callbacks
):
    """A link decides Home analytics, never membership: Bea is still in the Rome trip."""
    device(world.b, "bea")
    groups.set_link_active(world.b, world.rome, False)
    with django_capture_on_commit_callbacks(execute=True):
        post_expense(world, api_a, world.a, world.rome)
    assert [c["endpoint"] for c in push.calls] == ["https://fcm.googleapis.com/fcm/send/bea"]


def test_recipients_captured_before_a_deletion_send_nothing_to_it(world, push):
    device(world.b, "bea")
    captured = [world.b.id]
    delete_account_like_adr_012(world.b)
    message = notifications.Message(title="t", body="b", url="/", tag="x")
    assert notifications.deliver(captured, "expenses", message) == 0
    assert push.calls == []


# ---- class 24: the first POST after a sign-in that rotates CSRF ----


def fresh_client():
    c = APIClient(enforce_csrf_checks=True)
    c.get("/api/me")
    return c, c.cookies["csrftoken"].value


def first_post_uses_the_rotated_token(c, before):
    after = c.cookies["csrftoken"].value
    assert after != before
    body = {"name": "Trip", "currency": "EUR"}
    stale = c.post("/api/groups/", body, format="json", HTTP_X_CSRFTOKEN=before)
    assert (stale.status_code, stale.json()["code"]) == (403, "csrf_failed")
    fresh = c.post("/api/groups/", body, format="json", HTTP_X_CSRFTOKEN=after)
    assert fresh.status_code == 201, fresh.content


def test_first_post_after_google_sign_in_works_with_the_rotated_token(settings, monkeypatch):
    settings.GOOGLE_CLIENT_ID = "client-id"
    claims = {"email": "g@example.com", "sub": "s-1", "name": "G", "email_verified": True}
    monkeypatch.setattr(google, "verify_id_token", lambda token: claims)
    c, before = fresh_client()
    r = c.post("/api/auth/google", {"id_token": "tok"}, format="json", HTTP_X_CSRFTOKEN=before)
    assert r.status_code == 200, r.content
    first_post_uses_the_rotated_token(c, before)


def test_first_post_after_password_reset_confirm_works_with_the_rotated_token():
    profile = register("ann@example.com", "correct-horse-battery-9", "Ann")
    user = profile.user
    uid, token = (
        urlsafe_base64_encode(force_bytes(user.pk)),
        default_token_generator.make_token(user),
    )
    c, before = fresh_client()
    body = {"uid": uid, "token": token, "new_password": "another-horse-battery-7"}
    r = c.post("/api/auth/password-reset/confirm", body, format="json", HTTP_X_CSRFTOKEN=before)
    assert r.status_code == 200, r.content
    first_post_uses_the_rotated_token(c, before)


# ---- class 6 and 31: e2e fixtures reach an old database; throttles under E2E ----


@pytest.fixture
def e2e_db(monkeypatch, settings):
    monkeypatch.setenv("E2E", "1")
    settings.E2E = True
    monkeypatch.setattr(e2e_reset, "database_name", lambda: "sharelo_e2e")


def test_e2e_reset_rewrites_fixture_rows_changed_on_an_old_database(e2e_db):
    call_command("e2e_reset")
    alice = Member.objects.get(display_name="Alice")
    today = ExchangeRate.objects.get(currency="USD")
    default = CategoryDefault.objects.get()
    ExchangeRate.objects.filter(pk=today.pk).update(rate_to_eur=Decimal("9.99"))
    CategoryDefault.objects.filter(pk=default.pk).update(split_type="personal")
    Member.objects.filter(pk=alice.pk).update(display_name="Old Alice")
    call_command("e2e_reset")
    assert ExchangeRate.objects.get(currency="USD").rate_to_eur == today.rate_to_eur
    assert CategoryDefault.objects.get().split_type == default.split_type
    assert Member.objects.filter(display_name="Alice").exists()
    assert not Member.objects.filter(display_name="Old Alice").exists()


def test_e2e_reset_empties_the_email_limit_table(e2e_db):
    call_command("e2e_reset")
    EmailRequest.objects.create(
        kind="reset", email_hash="x" * 64, ip="127.0.0.1", created_at=timezone.now()
    )
    call_command("e2e_reset")
    assert not EmailRequest.objects.exists()


def throttle_rates(extra_env: dict) -> dict:
    env = {k: v for k, v in os.environ.items() if k != "E2E"}
    env.update(extra_env)
    code = (
        "import json, django; django.setup(); from django.conf import settings; "
        "print(json.dumps(settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']))"
    )
    out = subprocess.run(  # noqa: S603 (fixed argv, our own interpreter)
        [sys.executable, "-c", code],
        cwd=BACKEND,
        env={**env, "DJANGO_SETTINGS_MODULE": "sharelo.settings"},
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_auth_throttle_is_raised_only_under_e2e(tmp_path):
    """e2e specs sign in ~60 times per run; under E2E=1 the per-IP auth limit is raised on
    purpose (settings.py, docs/e2e.md), and nowhere else."""
    url = os.environ["DATABASE_URL"].rsplit("/", 1)[0]
    e2e = {"E2E": "1", "DATABASE_URL": f"{url}/sharelo_e2e", "E2E_MAIL_DIR": str(tmp_path)}
    many = "100000/min"
    assert throttle_rates(e2e) == {"auth": many, "link": many, "demo": many}
    assert throttle_rates({}) == {"auth": "10/min", "link": "30/min", "demo": "10/min"}


# ---- class 10: guest adoption isolates each member ----


def test_one_guests_conflict_does_not_stop_the_others_adoption(world, monkeypatch):
    """A race (the profile joined the trip after the pre-check) makes one member's UPDATE hit
    the one-member-per-profile constraint; its savepoint catches it and the next guest is still
    adopted, in the same sign-in."""
    flat = groups.create_group(world.c, "Flat", "EUR")
    gil = groups.join_group_by_token(flat.share_token, "Gil", None)
    assert world.gus.id < gil.id  # the conflicting guest comes first
    monkeypatch.setattr(groups, "_profile_in_group", lambda profile, group: False)
    result = groups.adopt_guest_members(world.a, [world.gus.id, gil.id])
    assert result.attached == [gil.id]
    assert result.kept == [world.gus.id]
    assert Member.objects.get(pk=gil.id).profile_id == world.a.id
    assert Member.objects.get(pk=world.gus.id).profile_id is None
