"""What a database holds, as figures that can be compared (ticket 068).

`collect` runs on the database a backup is taken from (in the dump's own snapshot), on the
restored copy and on the live database. The restored copy must equal the figures taken with the
backup; the live database may differ, that is what changed since.

Reads name their columns, so a copy with a slightly older schema can still be read.
"""

import hashlib
from pathlib import Path
from typing import Any

from django.db import connection
from django.db.models import Count, Sum

from ledger.models import Expense, Member, Receipt
from ledger.services.balances import nets_for_members

FORMAT = 1
# Rows of these tables disappear only when an account is deleted (ADR 012).
NEVER_FEWER = {
    "ledger_expense",
    "ledger_expensepayer",
    "ledger_expensesplit",
    "ledger_settlement",
}


def _table_counts() -> dict[str, int]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")
        names = [name for (name,) in cursor.fetchall()]
        counts = {}
        for name in names:
            cursor.execute(f"SELECT count(*) FROM public.{connection.ops.quote_name(name)}")
            counts[name] = cursor.fetchone()[0]
    return counts


def _files() -> list[list]:
    rows = Receipt.all_objects.order_by("pk")
    return [list(row) for row in rows.values_list("pk", "file_name", "bytes", "sha256")]


def collect() -> dict[str, Any]:
    """Call inside one REPEATABLE READ transaction, or the parts may not fit together."""
    sums = (
        Expense.objects.values("group_id", "currency")
        .annotate(count=Count("id"), cents=Sum("amount_cents"))
        .order_by("group_id", "currency")
    )
    groups = dict(Member.objects.order_by("id").values_list("id", "group_id"))
    nets = nets_for_members(list(groups))
    tables = _table_counts()
    return {
        "format": FORMAT,
        "tables": tables,
        # 070: every file the database names, also of deleted receipts that are not erased yet.
        # A copy from before 070 has no such table.
        "files": _files() if Receipt._meta.db_table in tables else [],
        "expenses": [[r["group_id"], r["currency"], r["count"], r["cents"]] for r in sums],
        "balances": [[groups[mid], mid, nets[mid]] for mid in groups],
    }


def compare(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Every figure that is not the same, `before -> after`; ids only, never names."""
    out = []
    a, b = before["tables"], after["tables"]
    for table in sorted(a.keys() | b.keys()):
        if a.get(table) != b.get(table):
            old, new = a.get(table), b.get(table)
            fewer = table in NEVER_FEWER and (new or 0) < (old or 0)
            out.append(f"{table}: {_shown(old)} -> {_shown(new)} rows{' FEWER' if fewer else ''}")
    a = {(g, c): (n, cents) for g, c, n, cents in before["expenses"]}
    b = {(g, c): (n, cents) for g, c, n, cents in after["expenses"]}
    for group, currency in sorted(a.keys() | b.keys()):
        old, new = a.get((group, currency), (0, 0)), b.get((group, currency), (0, 0))
        if old != new:
            out.append(
                f"group {group} {currency}: {old[0]} expenses {old[1]} -> "
                f"{new[0]} expenses {new[1]} cents"
            )
    a = {(g, m): net for g, m, net in before["balances"]}
    b = {(g, m): net for g, m, net in after["balances"]}
    for group, member in sorted(a.keys() | b.keys()):
        old, new = a.get((group, member)), b.get((group, member))
        if old != new:
            out.append(
                f"group {group} member {member}: balance {_shown(old)} -> {_shown(new)} cents"
            )
    a = {row[0]: row[1:] for row in before.get("files", [])}
    b = {row[0]: row[1:] for row in after.get("files", [])}
    for pk in sorted(a.keys() | b.keys()):
        if a.get(pk) != b.get(pk):
            word = "gone" if pk not in b else "new" if pk not in a else "not the same"
            out.append(f"receipt {pk}: {word}")
    return out


def _shown(value: int | None) -> str:
    return "none" if value is None else str(value)


def unbalanced_groups(figures: dict[str, Any]) -> list[int]:
    totals: dict[int, int] = {}
    for group, _, net in figures["balances"]:
        totals[group] = totals.get(group, 0) + net
    return sorted(group for group, total in totals.items() if total != 0)


def summary(figures: dict[str, Any]) -> str:
    count = sum(n for _, _, n, _ in figures["expenses"])
    groups = len({g for g, *_ in figures["expenses"]})
    return (
        f"{len(figures['tables'])} tables, {len(figures.get('files', []))} receipts, "
        f"{count} expenses in {groups} groups, "
        f"{len(figures['balances'])} balances"
    )


def file_facts(dump: Path) -> dict[str, Any]:
    with dump.open("rb") as fh:
        digest = hashlib.file_digest(fh, "sha256").hexdigest()
    return {"dump_bytes": dump.stat().st_size, "dump_sha256": digest}
