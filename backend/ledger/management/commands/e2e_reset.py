import datetime
import os
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from accounts.models import NoLimits, Profile
from ledger.management import (
    ai_seed,
    export_seed,
    found_payments_seed,
    look_ahead_seed,
    meals_seed,
    operator_seed,
    pantry_seed,
    pay_seed,
    shopping_seed,
    trip_seed,
    year_review_seed,
)
from ledger.models import Category, CategoryDefault, ExchangeRate, Expense, Group, Member
from ledger.services import expenses, groups, merchants, recurring
from sharelo.demo import demos
from sharelo.e2e import is_e2e_database, worker_database_name

# Reference data that migrations seed; wiping it would leave the app unusable.
KEEP_TABLES = {
    "django_migrations",
    "django_content_type",
    "auth_permission",
    "ledger_category",
    "ledger_exchangerate",
}
ROME_TOKEN = "e2e-rome-token"
# 044 class 32: one unbroken 60-character shop name and a five-digit amount.
LONG_SHOP = "SUPERMERCATOSUPERCONVENIENZAMEGASTOREVIALEDELLAREPUBBLICA123"
LONG_CENTS = 1234567
# Literals, not derived from today: the fixture and its assertions must not drift with the clock.
RECURRING_RUN_DAY = datetime.date(2026, 1, 15)
RECURRING_RUN_AT = datetime.datetime(2026, 1, 15, 7, 13, tzinfo=datetime.UTC)
PASSWORD = "password1234"


def database_name() -> str:
    return connection.settings_dict["NAME"]


def wipe() -> None:
    demos.drop_all()
    with connection.cursor() as cur:
        # Deferred FK checks from earlier writes in this transaction would block TRUNCATE.
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cur.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        tables = sorted(t for (t,) in cur.fetchall() if t not in KEEP_TABLES)
        quoted = ", ".join(connection.ops.quote_name(t) for t in tables)
        # Household categories (058) point at ledger_group, so the CASCADE below empties
        # ledger_category too: keep the default tree with its ids and put it back.
        cur.execute(
            "CREATE TEMP TABLE e2e_default_categories AS "
            "SELECT * FROM ledger_category WHERE is_default"
        )
        cur.execute(f"TRUNCATE {quoted} RESTART IDENTITY CASCADE")
        cur.execute(
            "INSERT INTO ledger_category SELECT * FROM e2e_default_categories "
            "ORDER BY parent_id NULLS FIRST, id"
        )
        cur.execute(
            "SELECT setval(pg_get_serial_sequence('ledger_category', 'id'), "
            "(SELECT max(id) FROM ledger_category))"
        )
        cur.execute("DROP TABLE e2e_default_categories")


def _profile(email: str, display_name: str) -> Profile:
    # Direct creation, not `register`: the ticket's fixture password is on the common-password list.
    user = get_user_model().objects.create_user(username=email, email=email, password=PASSWORD)
    # As accounts from before 084: their address is not confirmed, and that restricts nothing.
    return Profile.objects.create(
        user=user, display_name=display_name, no_limits=NoLimits.BEFORE_084
    )


def seed() -> None:
    alice = _profile("a@example.com", "Alice")
    bea = _profile("b@example.com", "Bea")
    home = groups.create_group(alice, "Home", "EUR", as_main=True)
    groups.join_group_by_token(home.share_token, "Bea", bea, as_main=True)
    rome = groups.create_group(bea, "Rome trip", "EUR")
    Group.objects.filter(pk=rome.pk).update(share_token=ROME_TOKEN)
    # General is the category the add sheet preselects in a group with no expenses.
    CategoryDefault.objects.create(
        group=home,
        category=Category.objects.get(is_default=True, name="General"),
        split_type="equal",
    )
    # ledger_exchangerate survives the wipe, so these are idempotent rather than created.
    ExchangeRate.objects.filter(currency="GBP").delete()
    ExchangeRate.objects.update_or_create(
        date=timezone.localdate(),
        currency="USD",
        defaults={"rate_to_eur": Decimal("1.10"), "source": "ecb"},
    )


def seed_recurring_run(home: Group) -> None:
    """One "Rent" rule and the expense the daily job creates for it.

    Calls the two services `run_daily` calls instead of the command: the command fetches ECB
    rates over the network.
    """
    alice = Member.objects.get(group=home, display_name="Alice")
    recurring.create_rule(
        home,
        description="Rent",
        amount_cents=95000,
        payer=alice,
        split_type="equal",
        split_params={},
        category=Category.objects.get(is_default=True, name="General"),
        frequency="monthly",
        day_of_month=1,
        start_date=datetime.date(2026, 1, 1),
    )
    recurring.generate_due(RECURRING_RUN_DAY)
    recurring.record_job_run("run_daily", RECURRING_RUN_AT)


def _cat(parent: str, name: str) -> Category:
    return Category.objects.get(is_default=True, parent__name=parent, name=name)


# (date, description, (parent, child), cents, from the Rent rule). Owed 50/50 by Alice and Bea.
INSIGHTS_HOME = [
    ("2024-01-01", "Rent", ("Home", "Rent"), 85000, True),
    ("2025-01-01", "Rent", ("Home", "Rent"), 90000, True),
    ("2025-11-01", "Rent", ("Home", "Rent"), 90000, True),
    ("2025-11-10", "Esselunga", ("Food and drink", "Groceries"), 30000, False),
    ("2025-11-20", "Dinner", ("Food and drink", "Dining out"), 10000, False),
    ("2026-10-01", "Rent", ("Home", "Rent"), 95000, True),
    ("2026-10-09", "Esselunga", ("Food and drink", "Groceries"), 29000, False),
    ("2026-10-17", "Dinner", ("Food and drink", "Dining out"), 12000, False),
    ("2026-10-21", "Train tickets", ("Transportation", "Bus/train"), 24660, False),
    ("2026-11-01", "Rent", ("Home", "Rent"), 95000, True),
    ("2026-11-06", "Esselunga", ("Food and drink", "Groceries"), 16820, False),
    ("2026-11-13", "Carrefour", ("Food and drink", "Groceries"), 14460, False),
    ("2026-11-18", "Pizza night", ("Food and drink", "Dining out"), 17360, False),
    ("2026-11-12", "Train tickets", ("Transportation", "Bus/train"), 17260, False),
    ("2026-11-15", "Electricity", ("Utilities", "Electricity"), 6380, False),
]
INSIGHTS_ROME = [
    ("2026-07-01", "Trattoria", ("Food and drink", "Dining out"), 90000),
    ("2026-07-05", "Hotel", ("Transportation", "Hotel"), 72000),
]


def seed_insights(home: Group) -> None:
    """Two years of Home spending at fixed dates, one Rent rule, and a linked Rome trip in July.

    Literal dates: the Insights e2e opens `?period=2026-11` and asserts these exact figures.
    """
    alice = Member.objects.get(group=home, display_name="Alice")
    bea = Member.objects.get(group=home, display_name="Bea")
    rome = Group.objects.get(share_token=ROME_TOKEN)
    groups.join_group_by_token(ROME_TOKEN, "Alice", alice.profile)
    r_alice = Member.objects.get(group=rome, display_name="Alice")
    r_bea = Member.objects.get(group=rome, display_name="Bea")
    rent = recurring.create_rule(
        home,
        description="Rent",
        amount_cents=95000,
        payer=alice,
        split_type="equal",
        split_params={},
        category=_cat("Home", "Rent"),
        frequency="monthly",
        day_of_month=1,
        start_date=datetime.date(2024, 1, 1),
    )
    for day, description, (parent, child), cents, ruled in INSIGHTS_HOME:
        expense = expenses.create_expense_from_preset(
            home,
            preset="equal",
            payer_id=alice.id,
            member_ids=[alice.id, bea.id],
            description=description,
            amount_cents=cents,
            currency="EUR",
            date=datetime.date.fromisoformat(day),
            category=_cat(parent, child),
        )
        if ruled:
            Expense.objects.filter(pk=expense.pk).update(recurring_rule=rent, source="recurring")
    for day, description, (parent, child), cents in INSIGHTS_ROME:
        expenses.create_expense_from_preset(
            rome,
            preset="equal",
            payer_id=r_bea.id,
            member_ids=[r_alice.id, r_bea.id],
            description=description,
            amount_cents=cents,
            currency="EUR",
            date=datetime.date.fromisoformat(day),
            category=_cat(parent, child),
        )


def seed_subscriptions(home: Group) -> None:
    """Ticket 031: the ticket's rules 50/50 with the flatmate Flo (no profile, so never "us")
    and a paused gym; shop expenses dated today (Rome) so the current month shows them."""
    alice = Member.objects.get(group=home, display_name="Alice")
    flo = groups.add_placeholder_member(home, "Flo", alice)
    half = {"basis_points": {str(alice.id): 5000, str(flo.id): 5000}}
    rent = _cat("Home", "Rent")
    for description, cents, frequency, month in (
        ("Rent", 95000, "monthly", None),
        ("Netflix", 1799, "monthly", None),
        ("Insurance", 24000, "yearly", 3),
        ("Gym", 4000, "monthly", None),
    ):
        rule = recurring.create_rule(
            home,
            description=description,
            amount_cents=cents,
            payer=alice,
            split_type="percentage",
            split_params=half,
            category=rent,
            frequency=frequency,
            month=month,
            day_of_month=1,
            start_date=datetime.date(2026, 1, 1),
        )
        if description == "Gym":
            recurring.pause_rule(rule)
    today = timezone.localdate()
    bea = Member.objects.get(group=home, display_name="Bea")
    groceries = _cat("Food and drink", "Groceries")
    for description, cents, source in (
        ("ESSELUNGA SPA 4417", 6000, "revolut"),
        ("Esselunga 0921", 4000, "wise"),
        ("Bar Mario", 1500, "manual"),
    ):
        expenses.create_expense_from_preset(
            home,
            preset="equal",
            payer_id=alice.id,
            member_ids=[alice.id, bea.id],
            description=description,
            amount_cents=cents,
            currency="EUR",
            date=today,
            category=groceries,
            source=source,
            external_id=None if source == "manual" else f"e2e-{description}",
        )
    merchants.learn(
        home, text="ESSELUNGA SPA 4417", description="Esselunga", category=groceries, preset="equal"
    )


# (date, description, (parent, child), cents, source). Paid by Alice, 50/50 with Bea.
SEARCH_HOME = [
    ("2024-12-31", "ESSELUNGA SPA 4417", ("Food and drink", "Groceries"), 2500, "revolut"),
    ("2025-01-01", "esselunga milano", ("Food and drink", "Groceries"), 1800, "wise"),
    ("2025-03-04", "ESSELUNGA SPA 4417", ("Food and drink", "Groceries"), 6000, "revolut"),
    ("2025-11-20", "Esselunga 0921", ("Food and drink", "Groceries"), 4000, "manual"),
    ("2025-02-02", "Café Rossi", ("Food and drink", "Dining out"), 350, "manual"),
    ("2025-05-05", "Farmacia Centrale", ("Life", "Medical expenses"), 1200, "manual"),
]


def seed_search(home: Group) -> None:
    """Ticket 032: Esselunga in every bank spelling around the 2024/2025 boundary (2025 =
    3 rows, 11800) and an accented café."""
    alice = Member.objects.get(group=home, display_name="Alice")
    bea = Member.objects.get(group=home, display_name="Bea")
    for i, (day, description, (parent, child), cents, source) in enumerate(SEARCH_HOME):
        expenses.create_expense_from_preset(
            home,
            preset="equal",
            payer_id=alice.id,
            member_ids=[alice.id, bea.id],
            description=description,
            amount_cents=cents,
            currency="EUR",
            date=datetime.date.fromisoformat(day),
            category=_cat(parent, child),
            source=source,
            external_id=None if source == "manual" else f"e2e-search-{i}",
        )


def seed_people(home: Group) -> None:
    """Ticket 063: November 2026 with uneven, Personal and Paid ≠ Spent rows, and a trip of three.

    Home  Groceries 100.01 Alice pays, half          → Alice 50.01, Bea 50.00
          Dining     60.00 Bea pays, Alice 25 %      → Alice 15.00, Bea 45.00
          Taxi       15.00 Alice pays, for herself   → Alice 15.00 personal
          Clothing   40.00 Alice pays, all for Bea   → Bea 40.00 personal
    Lisbon (Tim has no account), 21–23 November, linked by both:
          Dining     90.00 Tim pays, equal           → 30.00 each
          Groceries  10.00 Alice pays, equal         → Alice 3.34, Bea 3.33, Tim 3.33
    November: Alice 80.01 at home + 33.34; Bea 135.00 + 33.33. October: Groceries 80.00, half.
    """
    alice = Member.objects.get(group=home, display_name="Alice")
    bea = Member.objects.get(group=home, display_name="Bea")
    lisbon = groups.create_group(alice.profile, "Lisbon", "EUR")
    groups.join_group_by_token(lisbon.share_token, "Bea", profile=bea.profile)
    l_alice = Member.objects.get(group=lisbon, profile=alice.profile)
    l_bea = Member.objects.get(group=lisbon, profile=bea.profile)
    tim = groups.add_placeholder_member(lisbon, "Tim", l_alice)
    pair, three = [alice.id, bea.id], [l_alice.id, l_bea.id, tim.id]
    quarter = {"basis_points": {alice.id: 2500, bea.id: 7500}}
    groceries, dining = _cat("Food and drink", "Groceries"), _cat("Food and drink", "Dining out")
    taxi, clothing = _cat("Transportation", "Taxi"), _cat("Life", "Clothing")
    for group, payer, preset, params, ids, description, cents, category, day in (
        (home, bea, "equal", {}, pair, "Market", 8000, groceries, (10, 3)),
        (home, alice, "equal", {}, pair, "Market", 10001, groceries, (11, 3)),
        (home, bea, "percentage", quarter, pair, "Pizza", 6000, dining, (11, 5)),
        (home, alice, "personal", {}, None, "Cab", 1500, taxi, (11, 6)),
        (
            home,
            alice,
            "full_for_other",
            {"other_id": bea.id},
            pair,
            "Coat",
            4000,
            clothing,
            (11, 7),
        ),
        (lisbon, tim, "equal", {}, three, "Fado dinner", 9000, dining, (11, 21)),
        (lisbon, l_alice, "equal", {}, three, "Fruit", 1000, groceries, (11, 23)),
    ):
        expenses.create_expense_from_preset(
            group,
            preset=preset,
            params=params,
            payer_id=payer.id,
            member_ids=ids,
            description=description,
            amount_cents=cents,
            currency="EUR",
            date=datetime.date(2026, *day),
            category=category,
        )


def seed_solo() -> Profile:
    """A profile with no group at all (036): its first group, made as "Just me" in the browser,
    becomes its main group, so Insights speak of "my spending"."""
    return _profile("solo@example.com", "Sol")


def longest_category() -> Category:
    """The leaf with the longest "Parent › Child" label in the seeded tree."""
    leaves = Category.objects.filter(parent__isnull=False).select_related("parent")
    return max(leaves, key=lambda c: (len(c.parent.name) + len(c.name), -c.id))


def seed_long_text(home: Group) -> None:
    """Ticket 044 class 32: the longest texts and a large amount on every card at 390 px."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from importers.banks import e2e_formats, staging
    from ledger.services import budgets

    alice = Member.objects.get(group=home, display_name="Alice")
    category = longest_category()
    today = timezone.localdate()
    expenses.create_expense_from_preset(
        home,
        preset="equal",
        payer_id=alice.id,
        description=LONG_SHOP,
        currency="EUR",
        date=today,
        category=category,
        amount_cents=LONG_CENTS,
    )
    recurring.create_rule(
        home,
        description=LONG_SHOP,
        amount_cents=LONG_CENTS,
        payer=alice,
        split_type="equal",
        split_params={},
        category=category,
        frequency="monthly",
        day_of_month=1,
        start_date=today.replace(day=1) + datetime.timedelta(days=40),
    )
    budgets.create_budget(home, category, LONG_CENTS, alice.profile, today)
    csv = (
        "Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance\n"
        f"CARD_PAYMENT,Current,{today} 10:00:00,{today} 10:01:00,{LONG_SHOP},-12345.67,0.00,"
        "EUR,COMPLETED,99.00\n"
    )
    fmt = e2e_formats.seed_format(alice.profile, "Revolut")
    staging.stage_bank_file(home, alice, fmt, SimpleUploadedFile("long.csv", csv.encode()))


def seed_budgets(home: Group) -> None:
    """071: a group budget of 400.00 for Groceries that carries over since last month, when
    350.00 were spent: whatever today is, this month starts with +50.00."""
    from ledger.services import budgets

    alice = Member.objects.get(group=home, display_name="Alice")
    groceries = Category.objects.get(name="Groceries", parent__name="Food and drink", owner=None)
    last_month = budgets.add_months(timezone.localdate(), -1)
    expenses.create_expense_from_preset(
        home,
        preset="equal",
        payer_id=alice.id,
        description="Last month's market",
        currency="EUR",
        date=last_month,
        category=groceries,
        amount_cents=35000,
    )
    budgets.create_budget(home, groceries, 40000, alice.profile, last_month, carry_over=True)


# 056: twelve settled trips over two years (> 10, so the sidebar buckets Settled by year).
GROUP_LIST_SETTLED = [
    ("Bergen", "2024-03-02"),
    ("Cork", "2024-04-12"),
    ("Dublin", "2024-06-08"),
    ("Faro", "2024-07-20"),
    ("Ghent", "2024-09-14"),
    ("Hamburg", "2024-11-02"),
    ("Krakow", "2025-02-08"),
    ("Lyon", "2025-03-22"),
    ("Malaga", "2025-05-10"),
    ("Nice", "2025-06-28"),
    ("Oporto", "2025-08-16"),
    ("Pisa", "2025-09-27"),
]


def seed_group_list(home: Group) -> None:
    """Alice's groups list for 056: Home (main), Lisbon with an open balance (Active), twelve
    settled trips created long ago, and Oslo (settled, hidden by Alice, not by Bea)."""
    alice = Profile.objects.get(user__email="a@example.com")
    bea = Profile.objects.get(user__email="b@example.com")
    category = Category.objects.get(is_default=True, name="General")
    long_ago = timezone.make_aware(datetime.datetime(2023, 1, 1))

    def group(name: str, day: str, shared: bool) -> Group:
        g = groups.create_group(alice, name, "EUR")
        groups.join_group_by_token(g.share_token, "Bea", bea)
        a = Member.objects.get(group=g, profile=alice)
        b = Member.objects.get(group=g, profile=bea)
        expenses.create_expense(
            g,
            description="Dinner" if shared else "Museum",
            amount_cents=4000,
            currency="EUR",
            date=datetime.date.fromisoformat(day),
            category=category,
            payers={a.id: 4000},
            splits={a.id: 2000, b.id: 2000} if shared else {a.id: 4000},
            split_type="equal" if shared else "personal",
        )
        Group.objects.filter(pk=g.pk).update(created_at=long_ago)
        groups.apply_default_kind(g)
        return g

    group("Lisbon", "2025-05-01", shared=True)
    for name, day in GROUP_LIST_SETTLED:
        group(name, day, shared=False)
    oslo = group("Oslo", "2024-08-01", shared=False)
    groups.set_hidden(alice, oslo, True)


def seed_bank_formats() -> None:
    """060: every bank is a format a person made; the browser tests start from these."""
    from importers.banks import e2e_formats

    alice = Profile.objects.get(user__username="a@example.com")
    bea = Profile.objects.get(user__username="b@example.com")
    e2e_formats.seed_format(alice, "Revolut")
    e2e_formats.seed_format(alice, "Wise")
    e2e_formats.seed_format(bea, "Wise")


def seed_split_payments() -> None:
    """061: Alice's Wise format that merges payments paid from several balances, and the VND and
    THB rates of wise_split_payments.csv's days (BGN is fixed in code)."""
    from importers.banks import e2e_formats

    alice = Profile.objects.get(user__username="a@example.com")
    e2e_formats.seed_format(alice, "Wise split")
    for day, currency, rate, source in (
        (datetime.date(2026, 11, 5), "VND", "30000", "secondary"),
        (datetime.date(2026, 11, 6), "VND", "30000", "secondary"),
        (datetime.date(2026, 11, 9), "THB", "36", "ecb"),
    ):
        ExchangeRate.objects.update_or_create(
            date=day, currency=currency, defaults={"rate_to_eur": Decimal(rate), "source": source}
        )


class Command(BaseCommand):
    help = "Wipe user data and seed the fixed browser-test fixture. Only on a *_e2e database."

    def add_arguments(self, parser):
        parser.add_argument(
            "--with-export",
            action="store_true",
            help="also 130 expenses in Home, a payment and a linked GBP trip (072)",
        )
        parser.add_argument(
            "--with-budgets",
            action="store_true",
            help="also a Groceries budget that carries 50.00 over from last month (071)",
        )
        parser.add_argument(
            "--with-recurring-run",
            action="store_true",
            help="also seed the Rent rule in Home and the expense one daily run creates for it",
        )
        parser.add_argument(
            "--with-insights",
            action="store_true",
            help="also seed two years of Home spending and a linked Rome trip (Insights)",
        )
        parser.add_argument(
            "--with-subscriptions",
            action="store_true",
            help="also seed recurring rules with a flatmate and shop expenses today (031)",
        )

        parser.add_argument(
            "--worker",
            type=int,
            default=None,
            help="reset Playwright worker N's database instead of DATABASE_URL's (034)",
        )
        parser.add_argument(
            "--with-ai",
            action="store_true",
            help="the list of --with-shopping, and Alice may have receipts read (095)",
        )
        parser.add_argument(
            "--with-ai-used-up",
            action="store_true",
            help="like --with-ai, and this month's money for it is spent",
        )
        parser.add_argument(
            "--with-meals",
            action="store_true",
            help="like --with-pantry, and Alice may ask for meals (096)",
        )
        parser.add_argument(
            "--with-pantry",
            action="store_true",
            help="the list of --with-shopping, and nine packs at home (094)",
        )
        parser.add_argument(
            "--with-shopping",
            action="store_true",
            help="also switch on Pantry & meals in Home, with six products to buy (093)",
        )
        parser.add_argument(
            "--with-payment-details",
            action="store_true",
            help="also payment details of Bea, a debt to her and one to Alice (083)",
        )
        parser.add_argument(
            "--with-operator",
            action="store_true",
            help="also the operator, an account whose day is full and an unconfirmed one (084)",
        )
        parser.add_argument(
            "--with-solo",
            action="store_true",
            help="also seed solo@example.com, a profile with no group yet (036)",
        )
        parser.add_argument(
            "--with-people",
            action="store_true",
            help="also seed uneven, personal and Paid rows and a trip of three (063)",
        )
        parser.add_argument(
            "--with-long-text",
            action="store_true",
            help="also seed a 60-character shop name and 12,345.67 on every card (044)",
        )
        parser.add_argument(
            "--with-group-list",
            action="store_true",
            help="also seed an active trip, 12 settled trips and a hidden one for Alice (056)",
        )
        parser.add_argument(
            "--with-bank-formats",
            action="store_true",
            help="also seed Alice's Revolut and Wise formats and Bea's Wise format (060)",
        )
        parser.add_argument(
            "--with-split-payments",
            action="store_true",
            help="also seed Alice's 'Wise split' format and the VND/THB rates (061)",
        )
        parser.add_argument(
            "--with-found-payments",
            action="store_true",
            help="also seed payments that repeat, two of them tracked, ending near today (066)",
        )
        parser.add_argument(
            "--with-look-ahead",
            action="store_true",
            help="also seed three months of spending and payments due around today (080)",
        )
        parser.add_argument(
            "--with-trip",
            action="store_true",
            help="also seed five trips: running, over budget, no budget, before, nothing set (081)",
        )
        parser.add_argument(
            "--with-finished-trip",
            action="store_true",
            help="also seed three finished trips, one in USD, and a running one (082)",
        )
        parser.add_argument(
            "--tracked-payments",
            type=int,
            default=0,
            help="also seed N monthly payments of a year and track them all (066)",
        )
        parser.add_argument(
            "--with-year-review",
            action="store_true",
            help="also seed 2023-2025, the running year, two trips and a linked flat (065)",
        )
        parser.add_argument(
            "--many-expenses",
            type=int,
            default=0,
            help="also seed N expenses of 2024/2025 over Home and 8 linked trips (065, speed)",
        )
        parser.add_argument(
            "--with-search",
            action="store_true",
            help="also seed Esselunga spellings around 2024/2025 and a café (032)",
        )

    def handle(self, *args, **options):
        if os.environ.get("E2E") != "1" or not settings.E2E:
            raise CommandError("e2e_reset only runs with E2E=1")
        if not is_e2e_database(database_name()):
            raise CommandError(
                f"refusing to wipe {database_name()!r}: the database name must end in '_e2e'"
            )
        if options["worker"] is not None:
            try:
                target = worker_database_name(database_name(), options["worker"])
            except ImproperlyConfigured as exc:
                raise CommandError(str(exc)) from exc
            # Before the first query of this command: the next query connects to the worker's db.
            connection.close()
            connection.settings_dict["NAME"] = target
        with transaction.atomic():
            wipe()
            seed()
            if options["with_recurring_run"]:
                seed_recurring_run(Group.objects.get(name="Home"))
            if options["with_insights"]:
                seed_insights(Group.objects.get(name="Home"))
            if options["with_subscriptions"]:
                seed_subscriptions(Group.objects.get(name="Home"))
            if options["with_search"]:
                seed_search(Group.objects.get(name="Home"))
            if options["with_people"]:
                seed_people(Group.objects.get(name="Home"))
            if options["with_year_review"]:
                year_review_seed.seed_year_review(Group.objects.get(name="Home"))
            if options["many_expenses"]:
                year_review_seed.seed_many(Group.objects.get(name="Home"), options["many_expenses"])
            if options["with_found_payments"]:
                found_payments_seed.seed_found_payments(Group.objects.get(name="Home"))
            if options["with_look_ahead"]:
                look_ahead_seed.seed_look_ahead(Group.objects.get(name="Home"))
            if options["with_trip"]:
                trip_seed.seed_trips()
            if options["with_finished_trip"]:
                trip_seed.seed_finished_trips()
            if options["tracked_payments"]:
                found_payments_seed.seed_tracked(
                    Group.objects.get(name="Home"), options["tracked_payments"]
                )
            if options["with_export"]:
                export_seed.seed_export(Group.objects.get(name="Home"))
            if options["with_budgets"]:
                seed_budgets(Group.objects.get(name="Home"))
            if options["with_solo"]:
                seed_solo()
            if options["with_group_list"]:
                seed_group_list(Group.objects.get(name="Home"))
            if options["with_bank_formats"]:
                seed_bank_formats()
            if options["with_split_payments"]:
                seed_split_payments()
            if options["with_ai"] or options["with_ai_used_up"]:
                used = settings.AI_MONTHLY_LIMIT_USD if options["with_ai_used_up"] else 0
                ai_seed.seed_ai(Group.objects.get(name="Home"), used)
            if options["with_meals"]:
                meals_seed.seed_meals(Group.objects.get(name="Home"))
            if options["with_pantry"]:
                pantry_seed.seed_pantry(Group.objects.get(name="Home"))
            if options["with_shopping"]:
                shopping_seed.seed_shopping(Group.objects.get(name="Home"))
            if options["with_payment_details"]:
                pay_seed.seed_payment_details(Group.objects.get(name="Home"), PASSWORD)
            if options["with_operator"]:
                operator_seed.seed_operator(PASSWORD, settings.LIMIT_EXPENSES_PER_DAY)
            if options["with_long_text"]:
                seed_long_text(Group.objects.get(name="Home"))
        self.stdout.write("e2e fixture ready")
