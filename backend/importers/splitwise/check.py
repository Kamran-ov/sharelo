"""Compare one Splitwise group with what we hold for it. Read-only (rule 8: the service layer).

Splitwise is read through `importer.prepare`, the same mapping the import used. "Ours" is this
group's live rows with source splitwise. Counts and totals (per Rome-date year and per category,
in each row's original currency) are compared exactly; balances via `importer.balance_rows`.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from django.db import connection, transaction

from ledger.models import Category, Expense, Group, Settlement

from .client import SplitwiseClient
from .importer import SOURCE, ImportResult, balance_rows, prepare
from .mapper import MappedExpense, MappedSettlement

STATUS_DIFF = "diff"


@dataclass(frozen=True)
class CheckLine:
    """`unit` is "count" or "cents"; status ok | ok_adjusted | diff | not_compared."""

    section: str
    key: str
    splitwise: int
    ours: int
    status: str
    unit: str = "cents"
    note: str = ""


@dataclass
class CheckReport:
    sw_group_id: int
    sw_group_name: str
    group_id: int
    refusal: ImportResult | None = None
    lines: list[CheckLine] = field(default_factory=list)
    only_in_splitwise: list[int] = field(default_factory=list)
    only_ours: list[int] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)

    @property
    def diffs(self) -> int:
        return sum(1 for line in self.lines if line.status == STATUS_DIFF)


def _compare(section: str, sw: Mapping[str, int], ours: Mapping[str, int], unit: str):
    for key in sorted(set(sw) | set(ours)):
        a, b = sw.get(key, 0), ours.get(key, 0)
        yield CheckLine(section, key, a, b, "ok" if a == b else STATUS_DIFF, unit)


def _category_labels() -> dict[int, str]:
    rows = Category.objects.values_list("id", "parent__name", "name")
    return {cid: f"{parent} › {name}" if parent else name for cid, parent, name in rows}


def check_group(
    client: SplitwiseClient,
    *,
    splitwise_group_id: int,
    group: Group,
    user_map: Mapping[int, int],
) -> CheckReport:
    """Runs read-only and always rolls back.

    Outermost, that ends the transaction. Nested in a caller's transaction it is a savepoint,
    and Postgres restores the caller's `transaction_read_only` when the savepoint ends (pinned
    by the tests), so the caller can still write afterwards.
    """
    with transaction.atomic():
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
            return _check(client, splitwise_group_id, group, user_map)
        finally:
            transaction.set_rollback(True)


def _check(
    client: SplitwiseClient, splitwise_group_id: int, group: Group, user_map: Mapping[int, int]
) -> CheckReport:
    prepared = prepare(
        client, splitwise_group_id=splitwise_group_id, group=group, user_map=user_map
    )
    result = prepared.result
    report = CheckReport(splitwise_group_id, result.sw_group_name, group.pk)
    if result.refused:
        report.refusal = result
        return report
    report.skipped = dict(result.skipped)
    gc = group.currency
    labels = _category_labels()

    sw_expenses = {r.sw_id: r for r in result.to_write if isinstance(r, MappedExpense)}
    sw_payments = {r.sw_id: r for r in result.to_write if isinstance(r, MappedSettlement)}
    our_expenses = list(
        Expense.objects.filter(group=group, source=SOURCE).values(
            "external_id",
            "date",
            "category_id",
            "amount_cents",
            "original_amount_cents",
            "original_currency",
        )
    )
    our_payment_ids = [
        int(x)
        for x in Settlement.objects.filter(group=group, source=SOURCE).values_list(
            "external_id", flat=True
        )
    ]
    our_expense_ids = [int(e["external_id"]) for e in our_expenses]

    sw_ids = set(sw_expenses) | set(sw_payments)
    our_ids = set(our_expense_ids) | set(our_payment_ids)
    report.only_in_splitwise = sorted(sw_ids - our_ids)
    report.only_ours = sorted(our_ids - sw_ids)

    lines = report.lines
    lines.append(_count("expenses", len(sw_expenses), len(our_expense_ids)))
    lines.append(_count("payments", len(sw_payments), len(our_payment_ids)))

    # Each row of ours in the currency Splitwise kept its balance in. A settlement does not
    # store its original currency, so it takes the mapped one (group currency when unknown).
    currency_by_sw_id: dict[int, str] = {
        int(e["external_id"]): e["original_currency"] or gc for e in our_expenses
    }
    for sw_id in our_payment_ids:
        payment = sw_payments.get(sw_id)
        currency_by_sw_id[sw_id] = payment.sw_currency if payment else gc
    adjustments = [a for a in result.adjustments if a.sw_id in our_ids]
    for row in balance_rows(group, prepared.sw_group, currency_by_sw_id, adjustments, user_map):
        key = f"{row.currency} {row.name}"
        if row.sw_user_id is not None:
            key += f" (Splitwise {row.sw_user_id}, not mapped)"
        note = ""
        if row.status == "ok_adjusted":
            note = "cent adjustment, sw ids " + ", ".join(str(i) for i in row.adjusted_ids)
        elif row.status == "not_compared":
            note = f"ours in {gc} at ECB rates"
        lines.append(
            CheckLine("balance", key, row.splitwise_cents, row.ours_cents, row.status, note=note)
        )

    sw_year: dict[str, int] = {}
    sw_category: dict[str, int] = {}
    for r in sw_expenses.values():
        cents = r.original_amount_cents if r.original_amount_cents is not None else r.amount_cents
        _add(sw_year, f"{r.date.year} {r.sw_currency}", cents)
        _add(sw_category, f"{labels[r.category_id]} {r.sw_currency}", cents)
    our_year: dict[str, int] = {}
    our_category: dict[str, int] = {}
    for e in our_expenses:
        currency = e["original_currency"] or gc
        cents = e["original_amount_cents"] if e["original_currency"] else e["amount_cents"]
        _add(our_year, f"{e['date'].year} {currency}", cents)
        _add(our_category, f"{labels[e['category_id']]} {currency}", cents)
    lines.extend(_compare("year", sw_year, our_year, "cents"))
    lines.extend(_compare("category", sw_category, our_category, "cents"))
    return report


def _count(key: str, sw: int, ours: int) -> CheckLine:
    return CheckLine("count", key, sw, ours, "ok" if sw == ours else STATUS_DIFF, "count")


def _add(totals: dict[str, int], key: str, cents: int) -> None:
    totals[key] = totals.get(key, 0) + cents
