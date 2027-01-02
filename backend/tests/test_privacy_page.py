"""084: what the privacy page says is what the program does. The words are in
`frontend/src/lib/legal.ts`; a new table or a new outgoing address needs a sentence there first."""

import re
import shlex
from pathlib import Path

import pytest
from django.apps import apps
from django.core.management import CommandError, call_command
from django.db import connection
from rest_framework.test import APIClient

from accounts.models import Profile
from accounts.services import (
    account,
    clean_up,
    email_limits,
    limits,
    operator_overview,
    payment_details,
    verification,
)
from importers.models import PendingBankRow, SplitwisePersonMap
from ledger.models import Member
from ledger.services import receipts
from ledger.services.balances import net_balances
from sharelo.demo import demos
from tests.export_kit import export_text
from tests.source_scan import BACKEND, backend_sources
from tests.test_account_delete import PASSWORD, DeleteWorld, client_for

ROOT = Path(BACKEND).parent
WORDS = (ROOT / "frontend/src/lib/legal.ts").read_text()
NOBODY = "no data about a person"

# Every table → the words of the page that tell people about it, or NOBODY.
TABLES = {
    "accounts.EmailRequest": "a scrambled form of the address and your network address",
    "accounts.NotificationSent": "which reminders were already sent",
    "accounts.OperatorSwitch": NOBODY,
    "accounts.PaymentDetails": "your PayPal, Revolut or Wise name and your IBAN",
    "accounts.Profile": "Your account: email address, name",
    "accounts.PushSubscription": "Devices that get notifications",
    "admin.LogEntry": NOBODY,  # what a superuser did in /admin/
    "ai.AiCall": "when your account asked and what it cost",
    "ai.AiConsent": "When you agreed that Claude is used, and when you took it back",
    "auth.Group": NOBODY,
    "auth.Permission": NOBODY,
    "auth.User": "a scrambled form of your password that cannot be turned back",
    "contenttypes.ContentType": NOBODY,
    "importers.BankFormat": "The way you told Sharelo to read your bank's files",
    "importers.BankRowDraft": "Bank rows you import",
    "importers.BankUpload": "Bank rows you import",
    "importers.OwnAccountName": "your own names and account numbers if you entered them",
    "importers.PendingBankRow": "date, amount, description and the other columns of the line",
    "importers.ShopRule": "your shop rules",
    "importers.SplitwisePersonMap": "Whom you matched to a Splitwise person",
    "ledger.Budget": "budgets and trips",
    "ledger.BudgetLimit": "budgets and trips",
    "ledger.Category": "categories",
    "ledger.CategoryDefault": "categories",
    "ledger.CategoryPreference": "categories",
    "ledger.ExchangeRate": NOBODY,
    "ledger.Expense": "expenses, who paid and who owes what",
    "ledger.ExpensePayer": "expenses, who paid and who owes what",
    "ledger.ExpenseSplit": "expenses, who paid and who owes what",
    "ledger.Group": "Your groups: their names, the names in them",
    "ledger.GroupLink": "your settings",
    "ledger.GroupPreference": "your settings",
    "ledger.ImportBatch": "Bank rows you import",
    "ledger.JobRun": NOBODY,
    "ledger.Member": "Your groups: their names, the names in them",
    "ledger.MerchantMemory": "the shops it learned",
    "ledger.Receipt": "Receipts you add",
    "ledger.RecurringRule": "recurring payments",
    "ledger.Settlement": "payments between people",
    "ledger.SubscriptionAnswer": "recurring payments",
    "ledger.TripBudget": "budgets and trips",
    "pantry.FoodRule": "what your group never uses, its diet and what it does not like",
    "pantry.Meal": "the ideas that were shown, favourites, when a meal was cooked",
    "pantry.MealRound": "what somebody chose on the page for meals",
    "pantry.PantryItem": "What you have at home",
    "pantry.PlannedMeal": "the plan for the week",
    "pantry.Product": "whether it is food, where you keep it and whether you always want it",
    "pantry.ReceiptReading": "What was read from a receipt",
    "pantry.ReceiptWord": "the names your group corrected",
    "pantry.ShoppingChange": "The app does not store who added or ticked something",
    "pantry.ShoppingItem": "Shopping lists of your groups",
    "sessions.Session": "where you are signed in now",
}

# Every address in the program's source → the words that name who is there, or why nothing goes.
ADDRESSES = {
    "accounts.google.com": "the sign-in page loads Google's button",
    "api.anthropic.com": "Anthropic gets, when somebody who agreed presses the button",
    "api.brevo.com": "Brevo sends the mails",
    "cdn.jsdelivr.net": "currency-api (at jsDelivr or Cloudflare Pages)",
    "{date}.currency-api.pages.dev": "currency-api (at jsDelivr or Cloudflare Pages)",
    "github.com": NOBODY,  # only named in the User-Agent
    "localhost": NOBODY,
    "paypal.me": "PayPal opens in your browser only when you press its button",
    "secure.splitwise.com": "the server asks Splitwise with your key",
    "www.ecb.europa.eu": "Exchange rates come from the European Central Bank",
}
# Not written as an address in the source: from a setting, or from the browser.
OTHERS = {
    "accounts/push/endpoints.py": "Google, Mozilla, Apple or Microsoft",
    "sharelo/healthchecks.py": "A monitoring service may be told that a nightly job ran",
}
_ADDRESS = re.compile(r"https?://([A-Za-z0-9.{}_-]*[A-Za-z0-9}])")


def addresses() -> set[str]:
    texts = [s.text for s in backend_sources() if "/management/" not in s.path]
    for path in (ROOT / "frontend/src").rglob("*.ts*"):
        # Tests, their fixtures and the generated types ship nothing.
        if not re.search(r"\.(test|fixture)\.|/api/|testkit|testing|setupTests|Fixture", str(path)):
            texts.append(path.read_text())
    return {host for text in texts for host in _ADDRESS.findall(text)}


def test_every_table_has_its_words_on_the_privacy_page():
    assert {m._meta.label for m in apps.get_models()} == set(TABLES)
    missing = {t: w for t, w in TABLES.items() if w is not NOBODY and w not in WORDS}
    assert missing == {}


def test_every_address_the_program_knows_is_on_the_privacy_page():
    found = {h for h in addresses() if h not in ("{hosts", "{hosts[0]}")}
    assert found == set(ADDRESSES)
    named = {**ADDRESSES, **OTHERS}
    assert {k: w for k, w in named.items() if w is not NOBODY and w not in WORDS} == {}
    assert all((BACKEND / path).is_file() for path in OTHERS)


def test_the_scan_sees_a_planted_address():
    assert _ADDRESS.findall('x = "https://api.example.org/v1"') == ["api.example.org"]


def test_the_days_in_the_words_are_the_days_in_the_code():
    assert clean_up.MIN_AGE.days == 30 and clean_up.AFTER_THE_MAIL.days == 8
    assert WORDS.count("deleted after 30 days") == 2
    assert WORDS.count("8 days before") == 2
    assert verification.MAX_AGE_SECONDS < clean_up.AFTER_THE_MAIL.total_seconds()
    assert email_limits.WINDOW.total_seconds() == 3600  # run_daily removes what is left


def test_the_words_about_the_demo_are_what_it_does():
    assert demos.LIFETIME.total_seconds() == 24 * 3600
    for words in (
        "After 24 hours all of it is deleted",
        "a scrambled form of your network address",
        "It is in no backup",
    ):
        assert words in WORDS


def test_the_words_about_claude_are_what_the_code_does():
    """095. The consent and the page say the same about what Anthropic keeps."""
    from ai import consent

    shown = (ROOT / "frontend/src/lib/aiConsent.ts").read_text()
    assert f"AI_CONSENT_VERSION = {consent.VERSION};" in shown
    for words in ("within 30 days", "does not train its models"):
        assert words in shown and words in WORDS


def test_the_page_names_the_operator_and_claims_nothing_else():
    """090, KEY 2: who runs a server may be a company, and nobody has checked the texts."""
    claims = (
        "private person",
        "private project",
        "lawyer",
        "compliant",
        "complies",
        "fulfil",
        "complete",
        "covers everything",
    )
    assert [c for c in claims if c in WORDS.lower()] == []
    assert WORDS.count("...operator(a)") == 2  # both pages name whoever the settings name


# ---- GET /api/about/ ----


@pytest.fixture
def full(settings):
    settings.OPERATOR_NAME = "Ada Example"
    settings.OPERATOR_CONTACT = "ada@example.com"
    settings.OPERATOR_ADDRESS = "Example Street 1, 20100 Milan"
    settings.OPERATOR_REGISTER = "MI-1234567"
    settings.HOSTING = "Example Host, Milan"
    settings.BACKUP_REMOTE_ON = True


@pytest.mark.django_db
def test_about_says_what_the_settings_say(full, settings, django_assert_num_queries):
    settings.BACKUP_KEEP, settings.BACKUP_REMOTE_DAYS = 10, 60
    settings.TRUST_CF_HEADER = True
    with django_assert_num_queries(0):
        answer = APIClient().get("/api/about/")
    assert answer.json() == {
        "operator_name": "Ada Example",
        "operator_contact": "ada@example.com",
        "operator_address": "Example Street 1, 20100 Milan",
        "operator_register": "MI-1234567",
        "hosting": "Example Host, Milan",
        "backup_days": 10,
        "backup_remote_days": 60,
        "receipt_days": receipts.KEEP_DELETED.days,
        "behind_cloudflare": True,
        "email_enabled": False,
        "push_enabled": False,
        "google_enabled": False,
        "ai_enabled": False,
        "ai_lines_days": 30,
        "demo_enabled": True,
        "limits": {
            "groups": settings.LIMIT_GROUPS,
            "group_members": settings.LIMIT_GROUP_MEMBERS,
            "expenses_per_day": settings.LIMIT_EXPENSES_PER_DAY,
            "import_rows": settings.LIMIT_IMPORT_ROWS,
            "receipt_mb": settings.LIMIT_RECEIPT_MB,
        },
    }
    assert operator_overview.missing_settings() == []


def test_about_says_null_for_what_nobody_entered(settings):
    optional = ("OPERATOR_ADDRESS", "OPERATOR_REGISTER")
    for name in ("OPERATOR_NAME", "OPERATOR_CONTACT", "HOSTING", *optional):
        setattr(settings, name, "")
    settings.BACKUP_REMOTE_ON = False
    body = APIClient().get("/api/about/").json()
    empty = ("operator_name", "operator_contact", "hosting", "backup_remote_days")
    assert [body[k] for k in (*empty, *map(str.lower, optional))] == [None] * 6
    # The two of 090 are optional: a private person has no company number.
    assert len(operator_overview.missing_settings()) == 3


def test_the_scripts_and_the_page_use_the_same_numbers():
    script = (ROOT / "deploy/backup.sh").read_text()
    assert "keep=${BACKUP_KEEP:-14}" in script
    compose = (ROOT / "compose.prod.yml").read_text()
    assert "BACKUP_KEEP: ${BACKUP_KEEP:-14}" in compose
    assert "BACKUP_REMOTE_DAYS: ${BACKUP_REMOTE_DAYS:-90}" in compose
    optional = ("OPERATOR_ADDRESS", "OPERATOR_REGISTER")
    for name in ("OPERATOR_NAME", "OPERATOR_CONTACT", "HOSTING", *optional):
        assert f"{name}: ${{{name}:-}}" in compose
    # The app only needs to know that there is a remote; it is given in the server file.
    assert "BACKUP_REMOTE: ${BACKUP_REMOTE:-}" in (ROOT / "deploy/compose.server.yml").read_text()
    assert limits.MIB == 1024 * 1024


# ---- 090: what the page says about the download, about deleting, and about names ----


def ops() -> str:
    return (ROOT / "docs/ops.md").read_text()


@pytest.fixture
def w(db) -> DeleteWorld:
    return DeleteWorld()


@pytest.fixture
def ann_with_marks(w):
    """One marker word in each thing the page says the download leaves out, and one in it."""
    waiting = PendingBankRow.objects.filter(uploaded_by__profile=w.a, status="pending").first()
    PendingBankRow.objects.filter(pk=waiting.pk).update(description="MARKROW")
    w.shop_rule.match_text = "MARKSHOP"
    w.shop_rule.save()
    SplitwisePersonMap.objects.create(owner=w.a, sw_key="id:1", placeholder_name="MARKMATCH")
    w.a.push_subscriptions.update(endpoint="https://fcm.googleapis.com/MARKDEVICE")
    payment_details.change(w.a, {"paypal": "MARKPAYPAL"}, PASSWORD, None, "http://testserver")
    return w


LEFT_OUT = {
    "waiting bank rows": "MARKROW",
    "shop rules": "MARKSHOP",
    "Splitwise matches": "MARKMATCH",
    "devices": "MARKDEVICE",
}


@pytest.mark.django_db
def test_what_the_page_says_about_the_download_is_so(ann_with_marks):
    text = export_text(client_for(ann_with_marks.a).get("/api/account/export")).decode()
    assert [m for m in LEFT_OUT.values() if m in text] == []
    inside = ("ann@example.com", "MARKPAYPAL", "Intesa", "Coffee", "Netflix", "Dad", "trip")
    assert [m for m in inside if m not in text] == []
    assert "waiting bank rows, shop rules, whom you matched in a Splitwise import" in WORDS


@pytest.mark.django_db
@pytest.mark.reads_docs
@pytest.mark.parametrize("what", LEFT_OUT)
def test_the_documented_query_finds_what_the_download_leaves_out(ann_with_marks, what):
    [query] = re.findall(rf"^-- request: {what}\n(SELECT .*);$", ops(), re.M)
    assert query.count("'bea@example.com'") == 1
    found = {}
    for email in ("ann@example.com", "bea@example.com"):
        with connection.cursor() as cursor:
            cursor.execute(query.replace("bea@example.com", email))
            found[email] = str(cursor.fetchall())
    assert LEFT_OUT[what] in found["ann@example.com"]
    assert LEFT_OUT[what] not in found["bea@example.com"]


def bank_rows_shown(profile, world) -> tuple[int, int]:
    """How many rows the review lists show this person, and the status of the upload's page."""
    client, base = client_for(profile), f"/api/groups/{world.rome.id}"
    shown = set()
    for state in ("to_review", "done", "skipped"):
        answer = client.get(f"{base}/bank-rows/?state={state}")
        assert answer.status_code == 200
        shown |= {row["id"] for row in answer.json()["rows"]}
    return len(shown), client.get(f"{base}/bank-imports/{world.batch.id}/").status_code


def test_bank_rows_stay_after_deletion_and_nobody_sees_them(w):
    before = PendingBankRow.objects.filter(group=w.rome).count()
    assert bank_rows_shown(w.a, w) == (before, 200) and before > 0  # the one who uploaded them
    account.delete_account(w.a, [w.diary.id])
    assert PendingBankRow.objects.filter(group=w.rome).count() == before
    assert [bank_rows_shown(p, w) for p in (w.b, w.c)] == [(0, 404)] * 2


def every_name() -> list:
    members = Member.objects.order_by("pk").values_list("pk", "display_name")
    return [*members, *Profile.objects.order_by("pk").values_list("pk", "display_name")]


def nets(world) -> dict:
    return {g.id: net_balances(g) for g in (world.home, world.rome, world.flat, world.diary)}


def documented_commands() -> list[list[str]]:
    found = re.findall(
        r"^sudo \$COMPOSE exec backend python manage\.py (correct_name .*)$", ops(), re.M
    )
    return [shlex.split(line) for line in found]


@pytest.mark.django_db
@pytest.mark.reads_docs
def test_the_documented_command_changes_a_name(w, capsys):
    find, by_member, by_email = documented_commands()
    names, money = every_name(), nets(w)
    call_command(*find)
    out = capsys.readouterr().out
    bea = Member.objects.get(group=w.rome, profile=w.b)
    assert "account bea@example.com: Bea" in out
    assert f"member {bea.pk}: Bea, in group 'Rome'" in out
    assert "Cyd" not in out
    assert every_name() == names

    # One name in one group; the account and its other group keep theirs.
    assert by_member[1:3] == ["--member", "12"]
    call_command("correct_name", "--member", str(bea.pk), *by_member[3:])
    changed = [new for old, new in zip(names, every_name(), strict=True) if old != new]
    assert changed == [(bea.pk, "Beatrice")]

    # The account, in all its groups.
    call_command(*by_email)
    assert {*Member.objects.filter(profile=w.b).values_list("display_name", flat=True)} == {
        "Beatrice"
    }
    w.b.refresh_from_db()
    assert w.b.display_name == "Beatrice"
    assert nets(w) == money and any(any(n.values()) for n in money.values())


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("args", "code"),
    [
        # Free in Home, taken in Rome: neither changes.
        (("--email", "bea@example.com", "--to", "Cyd"), "name_taken"),
        (("--email", "bea@example.com", "--to", "  "), "invalid_display_name"),
        (("--email", "bea@example.com", "--to", "x" * 101), "invalid_display_name"),
        (("--email", "nobody@example.com", "--to", "Zoe"), "not_found"),
        (("--member", "999999", "--to", "Zoe"), "not_found"),
        (("--email", "bea@example.com"), "--to is missing"),
    ],
)
def test_a_refused_name_writes_nothing(w, args, code):
    names, money = every_name(), nets(w)
    with pytest.raises(CommandError, match=code):
        call_command("correct_name", *args)
    assert every_name() == names
    assert nets(w) == money
    # The same command with a free name works.
    call_command("correct_name", "--email", "bea@example.com", "--to", "x" * 100)
    assert every_name() != names
