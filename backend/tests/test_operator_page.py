"""084: the operator page about accounts: addresses and numbers, and nothing of anybody."""

import re

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import DatabaseError, connection, models, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from accounts.models import OperatorSwitch, Profile, PushSubscription
from accounts.services import operator_overview
from accounts.services.auth import register
from ledger.models import Group, Member, Receipt
from sharelo import operator_health
from tests import limits_kit as kit
from tests.limits_kit import PASSWORD, newcomer
from tests.push_stub import device
from tests.test_api_access import rome_ids  # noqa: F401  (a fixture)
from tests.test_limits import client_of

pytestmark = pytest.mark.django_db
User = get_user_model()
MARK = "Zqxmark"
CENTS = 765432100
AMOUNTS = ("765432100", "7654321", "7,654,321", "7.654.321", "7 654 321")
ACTIONS = [*operator_health.CHANGES, *operator_health.SWITCHES]


@pytest.fixture
def boss() -> Client:
    profile = register("boss@example.com", PASSWORD, f"{MARK} boss")
    profile.user.is_staff = profile.user.is_superuser = True
    profile.user.save()
    client = Client()
    client.force_login(profile.user)
    return client


def row_of(client: Client, email: str, query: str = "") -> str:
    """The table row of one account, tags and line breaks taken out."""
    html = client.get(f"/admin/accounts/{query}").content.decode()
    rows = [r for r in re.findall(r"<tr>(.*?)</tr>", html, re.S) if email in r]
    assert len(rows) == 1, (email, len(rows))
    text = re.sub(r"<[^>]+>", " ", rows[0]).replace("\xa0", " ")
    return " ".join(text.split())


def press(client: Client, action: str, profile: Profile | None = None):
    body = {"account": profile.pk} if profile else {}
    return client.post(f"/admin/accounts/{action}", body)


# ---- KEY 3 ----


def fill_with_markers() -> set[str]:
    """Every free text and every amount of every group table, whatever is added later. A field a
    constraint protects keeps its value; the ones below must have taken the marker."""
    marked = set()
    for model in apps.get_models():
        if model._meta.app_label not in ("ledger", "importers") and model is not Profile:
            continue
        rows = getattr(model, "all_objects", model._default_manager)
        for field in model._meta.concrete_fields:
            if isinstance(field, models.CharField | models.TextField) and not field.choices:
                changes = {field.name: MARK}
            elif field.name.endswith("_cents"):
                changes = {field.name: CENTS}
            else:
                continue
            try:
                with transaction.atomic():
                    if rows.update(**changes):
                        marked.add(f"{model.__name__}.{field.name}")
            except DatabaseError:  # too short, unique, or checked by the database
                continue
    for number, group in enumerate(Group.objects.all()):
        Group.objects.filter(pk=group.pk).update(name=f"{MARK} {number}")
    for member in Member.objects.all():
        Member.objects.filter(pk=member.pk).update(display_name=f"{MARK} {member.pk}")
    return marked


def test_the_operator_page_holds_nothing_of_anybody(settings, world, rome_ids, boss):  # noqa: F811
    """KEY 3. Every page, filter and button; no word and no amount of any group in the answer."""
    settings.LIMIT_GROUPS = 3
    marked = fill_with_markers()
    assert {
        "Expense.description",
        "Expense.notes",
        "Expense.amount_cents",
        "ExpenseSplit.owed_cents",
        "Settlement.amount_cents",
        "RecurringRule.description",
        "PendingBankRow.description",
        "ImportBatch.label",
        "Profile.display_name",
        "BudgetLimit.amount_cents",
    } <= marked, sorted(marked)
    receipt = Receipt.objects.get()
    Receipt.objects.update(counts_for=world.a, bytes=3 * 1024 * 1024)

    pages = [
        "/admin/health/",
        "/admin/accounts/",
        "/admin/accounts/?near=1",
        "/admin/accounts/?q=example&page=1",
        f"/admin/accounts/?q={MARK[:3]}",
    ]
    answers = [boss.get(p) for p in pages]
    assert [a.status_code for a in answers] == [200] * len(pages)
    for action in ACTIONS:
        answer = press(boss, action, world.b)
        assert answer.status_code == 302, action
        answers += [answer, boss.get(answer["Location"])]
    answers.append(press(boss, "block", Profile.objects.get(user__username="boss@example.com")))
    for answer in answers:
        text = answer.content.decode() + str(answer.headers)
        assert MARK not in text
        assert str(receipt.public_id) not in text and receipt.file_name not in text
        for amount in AMOUNTS:
            assert amount not in text
    # What it is for is there.
    assert "3.0 MB" in row_of(boss, "a@example.com")


# ---- the numbers ----


def test_the_numbers_of_one_account(boss):
    s = newcomer()
    client = client_of(s.profile)
    for step in (kit.add_group, kit.add_member, kit.add_member, kit.add_expense, kit.add_rows):
        assert step(client, s).status_code == 201
    assert kit.add_receipt(client, s).status_code == 201
    today = timezone.localdate().isoformat()
    # Address, created, last sign-in, state, then the numbers in the order of the head.
    assert row_of(boss, "new@example.com") == (
        f"new@example.com {today} {today} not confirmed 512.0 KB 2 3 1 1 Block No limits"
    )
    text = boss.get("/admin/accounts/").content.decode()
    assert "2 accounts" in text and f"{today}: 2" in text


def test_numbers_do_not_multiply_each_other(boss):
    """Several groups, expenses and receipts at once: a single joined query would multiply them."""
    s = newcomer()
    client = client_of(s.profile)
    for step in (kit.add_group, kit.add_expense, kit.add_rows, kit.add_receipt):
        for _ in range(3):
            assert step(client, s).status_code == 201
    row = row_of(boss, "new@example.com")
    assert "1.5 MB 4 1 3 3 " in row


@pytest.mark.parametrize("name", kit.LIMITS)
def test_near_a_limit_begins_at_80_percent(settings, boss, name):
    settings.LIMIT_RECEIPT_MB = 1
    s = newcomer()
    client = client_of(s.profile)
    limit = kit.LIMITS[name]
    # 4 of 5 is 80 %; 3 of 5 is not. Receipts: half a MiB each, against 1 MiB.
    if name == "receipts":
        limit.step(client, s)
        Receipt.objects.update(bytes=838_861)
    else:
        setattr(settings, limit.setting, 5)
        for _ in range(3 if name in ("groups", "members") else 4):
            assert limit.step(client, s).status_code == 201
    assert "new@example.com" in boss.get("/admin/accounts/?near=1").content.decode()
    if name == "receipts":
        Receipt.objects.update(bytes=838_860)
    else:
        setattr(settings, limit.setting, 6)
    assert "new@example.com" not in boss.get("/admin/accounts/?near=1").content.decode()


def test_an_account_without_limits_is_never_near_one(settings, boss):
    settings.LIMIT_GROUPS = 1
    newcomer("old@example.com", no_limits="before_084")
    assert "old@example.com" not in boss.get("/admin/accounts/?near=1").content.decode()
    assert "0 near a limit" in boss.get("/admin/accounts/").content.decode()


def test_pages_and_search(monkeypatch, boss):
    monkeypatch.setattr(operator_overview, "PAGE_SIZE", 2)
    for n in range(4):
        register(f"p{n}@example.com", PASSWORD, "P")
    seen = []
    for number in (1, 2, 3):
        html = boss.get(f"/admin/accounts/?page={number}").content.decode()
        seen += re.findall(r"<td>(\S+@example\.com)</td>", html)
    assert sorted(seen) == ["boss@example.com", *(f"p{n}@example.com" for n in range(4))]
    for odd in ("0", "99", "-1", "x", "٣", "9" * 30):
        assert boss.get("/admin/accounts/", {"page": odd}).status_code == 200
    html = boss.get("/admin/accounts/", {"q": '"><script>P1'}).content.decode()
    assert "<script>" not in html
    assert "p1@example.com" in boss.get("/admin/accounts/?q=P1").content.decode()


def test_the_number_of_queries_does_not_grow_with_accounts(boss):
    def queries() -> int:
        with CaptureQueriesContext(
            connection,
        ) as found:
            assert boss.get("/admin/accounts/").status_code == 200
        return len(found)

    register("one@example.com", PASSWORD, "P")
    few = queries()
    for n in range(12):
        register(f"p{n}@example.com", PASSWORD, "P")
    assert queries() == few


# ---- the buttons ----


def test_block_and_unblock_from_the_page(boss):
    s = newcomer()
    device(s.profile)
    phone = client_of(s.profile)
    assert press(boss, "block", s.profile)["Location"] == "/admin/accounts/"
    assert phone.get("/api/me").json()["authenticated"] is False
    assert not PushSubscription.objects.exists()
    assert "⚠ blocked" in row_of(boss, "new@example.com")
    press(boss, "unblock", s.profile)
    assert User.objects.get(pk=s.profile.user_id).is_active


def test_no_limits_and_back_and_never_for_an_old_account(boss):
    s = newcomer()
    for action, value in (("free", "operator"), ("limit", "")):
        press(boss, action, s.profile)
        s.profile.refresh_from_db()
        assert s.profile.no_limits == value
    old = newcomer("old@example.com", no_limits="before_084").profile
    for action in ("free", "limit"):
        assert press(boss, action, old).status_code == 409
    old.refresh_from_db()
    assert old.no_limits == "before_084"
    assert "Set limits" not in row_of(boss, "old@example.com")


def test_the_operator_cannot_block_a_superuser(boss):
    me = Profile.objects.get(user__username="boss@example.com")
    refused = press(boss, "block", me)
    assert (refused.status_code, refused.content) == (409, b"A superuser cannot be blocked.")
    assert "Block" not in row_of(boss, "boss@example.com")


def test_the_sign_up_switch(boss, settings):
    assert "Close sign-up now" in boss.get("/admin/accounts/").content.decode()
    press(boss, "close-sign-up")
    assert client_of(newcomer().profile).get("/api/me").json()["registration_open"] is False
    assert "Open sign-up again" in boss.get("/admin/accounts/").content.decode()
    press(boss, "open-sign-up")
    assert OperatorSwitch.objects.get().on is False
    settings.REGISTRATION_OPEN = False
    text = boss.get("/admin/accounts/").content.decode()
    assert "Closed in .env" in text and "sign-up now" not in text


def test_an_unknown_account_or_action_is_404(boss):
    s = newcomer()
    assert press(boss, "delete", s.profile).status_code == 404
    for account in ("", "0", "x", "999999", "9" * 30):
        assert boss.post("/admin/accounts/block", {"account": account}).status_code == 404


# ---- who may ----


def snapshot() -> tuple:
    return (
        list(Profile.objects.order_by("pk").values_list("no_limits", "user__is_active")),
        list(OperatorSwitch.objects.values_list("name", "on")),
    )


@pytest.mark.parametrize("who", ["signed out", "member", "staff"])
def test_only_a_superuser_sees_or_changes_anything(who):
    s = newcomer()
    client = Client()
    if who != "signed out":
        other = register("ann@example.com", PASSWORD, "Ann")
        User.objects.filter(pk=other.user_id).update(is_staff=who == "staff")
        client.force_login(User.objects.get(pk=other.user_id))
    before = snapshot()
    status = 302 if who == "signed out" else 403
    answers = [client.get("/admin/accounts/"), *(press(client, a, s.profile) for a in ACTIONS)]
    for answer in answers:
        assert answer.status_code == status
        assert b"new@example.com" not in answer.content
        if who == "signed out":
            assert answer["Location"].startswith("/admin/login/")
    assert snapshot() == before


def test_a_button_needs_the_csrf_token_and_a_get_changes_nothing(boss):
    s = newcomer()
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(User.objects.get(username="boss@example.com"))
    before = snapshot()
    for action in ACTIONS:
        assert press(strict, action, s.profile).status_code == 403
        assert boss.get(f"/admin/accounts/{action}?account={s.profile.pk}").status_code == 405
    assert snapshot() == before
    token = re.search(
        r'name="csrfmiddlewaretoken" value="(\w+)"',
        strict.get("/admin/accounts/").content.decode(),
    ).group(1)
    body = {"account": s.profile.pk, "csrfmiddlewaretoken": token}
    assert strict.post("/admin/accounts/block", body).status_code == 302
    assert snapshot() != before


# ---- /admin/health/ ----


def test_health_says_what_the_privacy_page_is_missing(boss, settings):
    names = ("OPERATOR_NAME", "OPERATOR_CONTACT", "HOSTING")
    for name in names:
        setattr(settings, name, "")
    text = boss.get("/admin/health/").content.decode()
    assert all(f"{name} is empty" in text for name in names)
    for name in names:
        setattr(settings, name, "x")
    # 090: a private person has no company number, so these two are never a problem.
    settings.OPERATOR_ADDRESS = settings.OPERATOR_REGISTER = ""
    assert "is empty" not in boss.get("/admin/health/").content.decode()
