"""Ticket 044: guards that read the backend source for tabloto's bug classes 5, 6, 7 and 19.

Each guard is a pure scan returning offenders plus a self-test that plants the bug, so a guard
that silently matches nothing is itself red.
"""

import ast

import pytest
from django.apps import apps
from django.db import models

from tests.source_scan import Source, backend_sources, calls

# ---- class 5: get_or_create / update_or_create through a filtering manager ----

UPSERTS = {"get_or_create", "update_or_create"}

# (path, stripped source line) -> why this upsert is safe although the guard cannot resolve it.
ALLOWED_UPSERTS: dict[tuple[str, str], str] = {}


def _models_by_name() -> dict[str, list[type[models.Model]]]:
    out: dict[str, list[type[models.Model]]] = {}
    for model in apps.get_models():
        out.setdefault(model.__name__, []).append(model)
    return out


def _plain_manager(model: type[models.Model], manager: str) -> bool | None:
    """True: the manager returns every row; False: it filters; None: no such manager."""
    found = getattr(model, manager, None)
    if not isinstance(found, models.Manager):
        return None
    return not found.get_queryset().query.where


def upsert_offenders(source: Source) -> list[str]:
    by_name = _models_by_name()
    out = []
    for call in calls(source.tree):
        func = call.func
        if not (isinstance(func, ast.Attribute) and func.attr in UPSERTS):
            continue
        line = source.line(call.lineno)
        if (source.path, line) in ALLOWED_UPSERTS:
            continue
        receiver = func.value
        verdict = "unresolvable receiver (chained queryset, related manager or a variable)"
        if isinstance(receiver, ast.Attribute) and isinstance(receiver.value, ast.Name):
            candidates = by_name.get(receiver.value.id, [])
            plain = [_plain_manager(m, receiver.attr) for m in candidates]
            if candidates and all(p is True for p in plain):
                continue
            if any(p is False for p in plain):
                verdict = f"{receiver.value.id}.{receiver.attr} filters rows"
        out.append(f"{source.path}:{call.lineno}: {line} — {verdict}")
    return out


def test_no_upsert_goes_through_a_filtering_or_unknown_manager():
    offenders = [o for s in backend_sources() for o in upsert_offenders(s)]
    assert offenders == []


@pytest.mark.parametrize(
    ("code", "flagged"),
    [
        ("Budget.objects.get_or_create(group=g, category=c)", True),
        ("Budget.objects.filter(group=g).get_or_create(category=c)", True),
        ("group.budget_set.update_or_create(category=c)", True),
        ("MerchantMemory.objects.update_or_create(group=g, key=k)", True),
        ("Nope.objects.get_or_create(x=1)", True),
        ("BudgetLimit.objects.update_or_create(budget=b, valid_from=d)", False),
        ("Budget.all_objects.get_or_create(group=g, category=c)", False),
        ("GroupLink.objects.get_or_create(profile=p, sub_group=g)", False),
    ],
)
def test_upsert_guard_catches_planted_calls(code, flagged):
    assert bool(upsert_offenders(Source("planted.py", code + "\n"))) is flagged


def test_upsert_guard_respects_its_allowlist(monkeypatch):
    code = "Budget.objects.get_or_create(group=g)"
    monkeypatch.setitem(ALLOWED_UPSERTS, ("planted.py", code), "reason")
    assert upsert_offenders(Source("planted.py", code + "\n")) == []


def test_upsert_guard_sees_todays_calls():
    """The scan is not vacuous: it reaches the six upserts that exist today."""
    hits = [
        (s.path, c.func.attr)
        for s in backend_sources()
        for c in calls(s.tree)
        if isinstance(c.func, ast.Attribute) and c.func.attr in UPSERTS
    ]
    paths = {p for p, _ in hits}
    assert {
        "ledger/services/groups.py",
        "ledger/services/budgets.py",
        "ledger/services/recurring.py",
        "accounts/services/push.py",
        "ledger/management/commands/e2e_reset.py",
        "ledger/migrations/0002_seed_categories.py",
    } <= paths


# ---- class 6: the category seed lives in migrations only ----

ROW_WRITERS = {"create", "get_or_create", "update_or_create", "bulk_create"}


# 058: household categories are created by this one service, always with an owner; the
# shipped (default) tree still changes only by migration.
CATEGORY_SERVICE = "ledger/services/categories.py"


def category_seed_offenders(source: Source) -> list[str]:
    if source.is_migration or source.path.endswith(CATEGORY_SERVICE):
        return []
    out = []
    for call in calls(source.tree):
        func = call.func
        if not (isinstance(func, ast.Attribute) and func.attr in ROW_WRITERS):
            continue
        receiver = func.value
        if (
            isinstance(receiver, ast.Attribute)
            and isinstance(receiver.value, ast.Name)
            and receiver.value.id == "Category"
        ):
            out.append(f"{source.path}:{call.lineno}: {source.line(call.lineno)}")
    return out


def test_categories_are_created_only_by_migrations_or_the_category_service():
    """A seed change must be a new data migration (update_or_create), never an edit of 0002 or
    a create in app code that old databases never run (docs/testing.md "Seeds"). The one app
    writer is the household-category service (058), whose creates always carry an owner (see
    test_category_service_creates_only_owned_rows)."""
    assert [o for s in backend_sources() for o in category_seed_offenders(s)] == []


def test_category_seed_guard_catches_a_planted_create():
    planted = "Category.objects.get_or_create(name='Pets', defaults={'is_default': True})\n"
    assert category_seed_offenders(Source("ledger/services/x.py", planted))
    assert category_seed_offenders(Source("ledger/migrations/0099_x.py", planted)) == []
    assert category_seed_offenders(Source("ledger/services/categories_extra.py", planted))


def test_category_service_creates_only_owned_rows():
    """The exemption above covers household rows only: every Category create in the service
    passes `owner_id=`, so it can never add a default."""
    src = next(s for s in backend_sources() if s.path.endswith(CATEGORY_SERVICE))
    creates = [
        c
        for c in calls(src.tree)
        if isinstance(c.func, ast.Attribute)
        and c.func.attr in ROW_WRITERS
        and isinstance(c.func.value, ast.Attribute)
        and isinstance(c.func.value.value, ast.Name)
        and c.func.value.value.id == "Category"
    ]
    assert creates, "the service no longer creates categories; drop the exemption"
    for c in creates:
        assert "owner_id" in {k.arg for k in c.keywords}, src.line(c.lineno)


# ---- class 7: who may sum paid/owed cents ----

# Modules that read paid_cents/owed_cents by name, and why each is not a second "net".
ALLOWED_MONEY_READERS = {
    "ledger/services/balances.py": "the one net: paid − owed ± settlements",
    "ledger/services/analytics.py": "owed-share spending, and Paid as its own measure (ADR 021)",
    "ledger/services/people.py": "names Spent and Paid side by side; sums home's cells only",
    "ledger/services/trip_summary.py": "names Spent and Paid side by side (082), from analytics",
    "ledger/services/search.py": "our-share total of a filtered list, owed share only",
    "ledger/services/tracked.py": "a tracked payment's shares × times a year (066), never a net",
    "ledger/services/look_ahead.py": "a coming payment takes the newest one's shares (080), no net",
    "importers/splitwise/importer.py": "import check: nets of its own source only",
    "importers/splitwise/csv_import.py": "import check: nets of its own source only",
    "ledger/api/serializers.py": "field lists of the payer/split rows",
    "ledger/services/exports.py": "a list's file (072): the rows' own Paid and Share, apart",
    "accounts/services/export.py": "export dump of the rows, no arithmetic",
}
MONEY_FIELDS = ("paid_cents", "owed_cents")


def money_readers(source: Source) -> set[str]:
    if source.is_migration:
        return set()
    for node in ast.walk(source.tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value.split("__")[-1] in MONEY_FIELDS:
                return {source.path}
    return set()


def test_only_listed_modules_read_paid_or_owed_cents():
    readers = set().union(*(money_readers(s) for s in backend_sources()))
    assert readers - set(ALLOWED_MONEY_READERS) == set()
    # A listed module that stopped reading is a stale reason: remove it from the list.
    assert set(ALLOWED_MONEY_READERS) - readers == set()


def test_money_reader_guard_catches_a_planted_sum():
    planted = 'Expense.objects.aggregate(t=Sum("splits__owed_cents"))\n'
    assert money_readers(Source("ledger/services/new.py", planted)) == {"ledger/services/new.py"}


# ---- class 19: date ranges on DateTimeField columns ----

RANGE_LOOKUPS = {"date", "range", "lte", "lt", "gte", "gt", "year", "month", "day"}
TRUNCS = {"TruncDate", "TruncDay", "TruncMonth", "TruncYear", "TruncWeek", "ExtractYear"}
# (path, stripped line) -> why this datetime comparison is not a date-range filter.
ALLOWED_DATETIME_RANGES = {
    (
        "accounts/services/access.py",
        "for row in Session.objects.filter(expire_date__gt=timezone.now()).iterator():",
    ): "076: a datetime vs now, no date involved",
    (
        "accounts/services/email_limits.py",
        "EmailRequest.objects.filter(created_at__lt=now - WINDOW).delete()",
    ): "a datetime vs a datetime window (now − 1 h), no date involved",
    (
        "accounts/services/email_limits.py",
        "recent = EmailRequest.objects.filter(kind=kind, created_at__gte=now - WINDOW)",
    ): "a datetime vs a datetime window (now − 1 h), no date involved",
    (
        "accounts/services/email_limits.py",
        "recent = EmailRequest.objects.filter(",
    ): "067: a datetime vs a datetime window (now − 1 h), no date involved",
    (
        "ledger/services/receipts.py",
        "return Q(expense__isnull=True) | Q(deleted_at__lte=limit) | "
        "Q(expense__deleted_at__lte=limit)",
    ): "070: a datetime vs a datetime window (now − 30 days), no date involved",
    # 084: midnight in the server's zone as a datetime (`limits.day_start`), tested at 23:59 and
    # 00:00 Rome in test_limits.
    (
        "accounts/services/limits.py",
        "return Expense.all_objects.filter(source=Source.MANUAL, created_at__gte=day_start())",
    ): "084: the start of today as a datetime",
    (
        "accounts/services/limits.py",
        "return ImportBatch.objects.filter(started_at__gte=day_start())",
    ): "084: the start of today as a datetime",
    (
        "accounts/services/limits.py",
        "today = ShoppingChange.objects.filter(group=group, created_at__gte=day_start())",
    ): "093: the start of today as a datetime",
    # 095: datetimes vs datetimes; the month's start is tested in test_ai_spending.
    (
        "ai/spending.py",
        "return AiCall.objects.filter(created_at__gte=month_start(now))",
    ): "095: the start of a month in UTC as a datetime",
    (
        "ai/spending.py",
        "lost = AiCall.objects.filter(state=CallState.RUNNING, created_at__lte=now - RUNNING_ENDS)",
    ): "095: a window of 120 s",
    (
        "ai/spending.py",
        "mine = AiCall.objects.filter(profile=profile, retry=False, created_at__gte=day_start())",
    ): "095: the start of today as a datetime",
    (
        "ai/spending.py",
        "return AiCall.objects.filter(created_at__lt=now - KEEP).delete()[0]",
    ): "095: a window of 400 days",
    (
        "ai/spending.py",
        'running=Count("id", filter=Q(state=CallState.RUNNING, '
        "created_at__gt=now - RUNNING_ENDS)),",
    ): "095: a window of 120 s",
    (
        "pantry/services/receipt_reading.py",
        "old = ReceiptReading.objects.filter(read_at__lte=now - KEEP_LINES, lines__isnull=False)",
    ): "095: a window of 30 days",
    (
        "pantry/services/meals.py",
        "rows = MealRound.objects.filter(group=group, started_at__gt=now - RUNNING_ENDS)",
    ): "096: a window of 120 s",
    (
        "pantry/services/meals_asking.py",
        'rows = Meal.objects.filter(group=group, not_this_at__gt=since).order_by("-not_this_at")',
    ): "096: a window of 30 days",
    (
        "accounts/services/operator_overview.py",
        'new = Profile.objects.filter(created_at__gte=since).annotate(day=TruncDate("created_at"))',
    ): "084: the start of a day as a datetime; TruncDate cuts in the server's zone",
    (
        "accounts/services/clean_up.py",
        "return candidates(now).filter(",
    ): "084: datetimes vs datetime windows (now − 30 and − 8 days)",
    (
        "accounts/services/clean_up.py",
        'Q(user__last_login__isnull=True) | Q(user__last_login__lt=F("clean_up_reminded_at")),',
    ): "084: two datetimes of the same row",
    (
        "accounts/services/clean_up.py",
        "Profile.objects.filter(",
    ): "084: a datetime vs a datetime window (now − 22 days)",
    (
        "accounts/services/clean_up.py",
        ".filter(Q(user__last_login__isnull=True) | Q(user__last_login__lte=quiet))",
    ): "084: a datetime vs a datetime window (now − 22 days)",
    (
        "accounts/services/account.py",
        "for s in Session.objects.filter(expire_date__gt=timezone.now()).iterator()",
    ): "a datetime vs now()",
    (
        "ledger/services/group_list.py",
        "Q(created_at__gt=hidden_ref) | Q(deleted_at__gt=hidden_ref)",
    ): "056: a datetime vs the stored hidden_at datetime, no date involved",
    (
        "ledger/services/analytics.py",
        'entered_month=TruncMonth("expense__created_at", output_field=DateField()),',
    ): "071: truncated in the server's zone (Rome); the edge is tested in test_ledger_budgets_071",
}


def _datetime_fields() -> set[str]:
    return {
        f.name
        for m in apps.get_models()
        for f in m._meta.get_fields()
        if isinstance(f, models.DateTimeField)
    }


def datetime_range_offenders(source: Source, names: set[str]) -> list[str]:
    if source.is_migration:
        return []
    out = []
    for call in calls(source.tree):
        hit = False
        for kw in call.keywords:
            parts = (kw.arg or "").split("__")
            if any(
                p in names and n in RANGE_LOOKUPS for p, n in zip(parts, parts[1:], strict=False)
            ):
                hit = True
        func = call.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
        if name in TRUNCS and call.args and isinstance(call.args[0], ast.Constant):
            if str(call.args[0].value).split("__")[-1] in names:
                hit = True
        line = source.line(call.lineno)
        if hit and (source.path, line) not in ALLOWED_DATETIME_RANGES:
            out.append(f"{source.path}:{call.lineno}: {line}")
    return out


# ---- 083: who may touch somebody's payment details ----

PAYMENT_DETAILS_READERS = {
    "accounts/models.py": "the model",
    "accounts/services/payment_details.py": "the owner reads and changes them",
    "ledger/services/pay.py": "`details`: only for somebody who owes the owner now",
}


def _names_payment_details(tree: ast.AST) -> bool:
    return any(
        (isinstance(n, ast.Name) and n.id == "PaymentDetails")
        or (isinstance(n, ast.ClassDef) and n.name == "PaymentDetails")
        or (isinstance(n, ast.alias) and n.name == "PaymentDetails")
        # the way from a profile, also as `select_related("payment_details")` or a lookup
        or (isinstance(n, ast.Constant) and str(n.value).startswith("payment_details__"))
        for n in ast.walk(tree)
    )


def test_only_listed_modules_touch_payment_details():
    found = {
        s.path for s in backend_sources() if not s.is_migration and _names_payment_details(s.tree)
    }
    assert found == set(PAYMENT_DETAILS_READERS)


def test_the_payment_details_guard_catches_a_planted_reader():
    assert _names_payment_details(ast.parse("from accounts.models import PaymentDetails"))
    assert _names_payment_details(ast.parse("Member.objects.values('payment_details__iban')"))
    assert not _names_payment_details(ast.parse("payment_details.read(profile)"))


def test_no_date_range_filter_on_a_datetime_column():
    """A [from, to] DATE range on a DateTimeField drops the last day (to = 00:00) and is
    evaluated in UTC; every date filter must be on a DateField (`Expense.date`, …)."""
    names = _datetime_fields()
    assert {"created_at", "decided_at", "deleted_at"} <= names
    assert [o for s in backend_sources() for o in datetime_range_offenders(s, names)] == []


@pytest.mark.parametrize(
    ("code", "flagged"),
    [
        ("PendingBankRow.objects.filter(decided_at__lte=to_date)", True),
        ("Expense.objects.filter(created_at__date__range=(a, b))", True),
        ("Expense.objects.filter(group=g).annotate(m=TruncMonth('created_at'))", True),
        ("Expense.objects.filter(date__lte=to_date)", False),
        ("Expense.objects.filter(deleted_at__isnull=True)", False),
    ],
)
def test_datetime_range_guard_catches_planted_filters(code, flagged):
    found = datetime_range_offenders(Source("planted.py", code + "\n"), _datetime_fields())
    assert bool(found) is flagged
