"""084: what the privacy page says is what the program does. The words are in
`frontend/src/lib/legal.ts`; a new table or a new outgoing address needs a sentence there first."""

import re
from pathlib import Path

import pytest
from django.apps import apps
from rest_framework.test import APIClient

from accounts.services import clean_up, email_limits, limits, operator_overview, verification
from ledger.services import receipts
from sharelo.demo import demos
from tests.source_scan import BACKEND, backend_sources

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
    "sessions.Session": "where you are signed in now",
}

# Every address in the program's source → the words that name who is there, or why nothing goes.
ADDRESSES = {
    "accounts.google.com": "the sign-in page loads Google's button",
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


# ---- GET /api/about/ ----


@pytest.fixture
def full(settings):
    settings.OPERATOR_NAME = "Ada Example"
    settings.OPERATOR_CONTACT = "ada@example.com"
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
        "hosting": "Example Host, Milan",
        "backup_days": 10,
        "backup_remote_days": 60,
        "receipt_days": receipts.KEEP_DELETED.days,
        "behind_cloudflare": True,
        "email_enabled": False,
        "push_enabled": False,
        "google_enabled": False,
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
    for name in ("OPERATOR_NAME", "OPERATOR_CONTACT", "HOSTING"):
        setattr(settings, name, "")
    settings.BACKUP_REMOTE_ON = False
    body = APIClient().get("/api/about/").json()
    empty = ("operator_name", "operator_contact", "hosting", "backup_remote_days")
    assert [body[k] for k in empty] == [None] * 4
    assert len(operator_overview.missing_settings()) == 3


def test_the_scripts_and_the_page_use_the_same_numbers():
    script = (ROOT / "deploy/backup.sh").read_text()
    assert "keep=${BACKUP_KEEP:-14}" in script
    compose = (ROOT / "compose.prod.yml").read_text()
    assert "BACKUP_KEEP: ${BACKUP_KEEP:-14}" in compose
    assert "BACKUP_REMOTE_DAYS: ${BACKUP_REMOTE_DAYS:-90}" in compose
    for name in ("OPERATOR_NAME", "OPERATOR_CONTACT", "HOSTING"):
        assert f"{name}: ${{{name}:-}}" in compose
    # The app only needs to know that there is a remote; it is given in the server file.
    assert "BACKUP_REMOTE: ${BACKUP_REMOTE:-}" in (ROOT / "deploy/compose.server.yml").read_text()
    assert limits.MIB == 1024 * 1024
