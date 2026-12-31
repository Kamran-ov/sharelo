"""Splitwise group -> one of our groups. The service layer of the import (rule 8).

Order matters and is the safety of the import: fetch everything, check the user map, map every
row collecting every error, look up ids already imported, and only then write, all inside one
transaction. A refusal at any step writes nothing.
"""

import datetime
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import (
    Category,
    Expense,
    ExpensePayer,
    ExpenseSplit,
    Group,
    ImportBatch,
    Member,
    Settlement,
    Source,
)
from ledger.services import groups, rates
from ledger.services.balances import record_settlement
from ledger.services.expenses import create_expense

from . import rates_needed
from .client import SplitwiseClient
from .mapper import (
    CategoryMap,
    CentAdjustment,
    Mapped,
    MappedExpense,
    MappedSettlement,
    Skipped,
    format_cents,
    map_expense,
    parse_cents,
    row_currency_day,
)

SOURCE = Source.SPLITWISE


@dataclass
class ImportResult:
    sw_group_id: int
    sw_group_name: str
    dry_run: bool
    seen: int = 0
    rows: list[Mapped] = field(default_factory=list)
    # Refusals; at most one kind is non-empty, and any of them means nothing was written.
    unmapped_users: list[tuple[int, str]] = field(default_factory=list)
    errors: list[tuple[int, str, str]] = field(default_factory=list)
    other_groups: dict[int, int] = field(default_factory=dict)
    batch: ImportBatch | None = None
    balance_lines: list[str] = field(default_factory=list)
    balance_mismatches: int = 0

    @property
    def refused(self) -> bool:
        return bool(self.unmapped_users or self.errors or self.other_groups)

    @property
    def to_write(self) -> list[MappedExpense | MappedSettlement]:
        return [r for r in self.rows if not isinstance(r, Skipped)]

    @property
    def skipped(self) -> Counter:
        return Counter(r.reason for r in self.rows if isinstance(r, Skipped))

    @property
    def expenses(self) -> list[MappedExpense]:
        return [r for r in self.rows if isinstance(r, MappedExpense)]

    @property
    def settlements(self) -> list[MappedSettlement]:
        return [r for r in self.rows if isinstance(r, MappedSettlement)]

    @property
    def adjustments(self) -> list[CentAdjustment]:
        return [a for r in self.to_write for a in r.adjustments]

    @property
    def unknown_categories(self) -> list[tuple[int, str]]:
        return [(r.sw_id, r.unknown_category) for r in self.expenses if r.unknown_category]

    @property
    def date_shifted(self) -> list[MappedExpense | MappedSettlement]:
        return [r for r in self.to_write if r.date != r.utc_date]


def parse_user_map(values: Iterable[str]) -> dict[int, int]:
    """`--map 101=21` values -> {Splitwise user id: our member id}."""
    out: dict[int, int] = {}
    for value in values:
        left, sep, right = value.partition("=")
        if not sep or not left.strip().isdigit() or not right.strip().isdigit():
            raise LedgerError(
                "bad_map", f"--map {value!r}: expected <splitwise_user_id>=<member_id>"
            )
        if int(left) in out:
            raise LedgerError("bad_map", f"--map: Splitwise user {left} given twice")
        out[int(left)] = int(right)
    return out


def parse_signed_cents(value: Any) -> int:
    text = str(value).strip()
    if text.startswith("-"):
        return -parse_cents(text[1:])
    return parse_cents(text)


def _user_name(user: Mapping[str, Any]) -> str:
    return " ".join(p for p in (user.get("first_name"), user.get("last_name")) if p) or "?"


def _check_map(group: Group, user_map: Mapping[int, int]) -> None:
    targets = list(user_map.values())
    if len(set(targets)) != len(targets):
        raise LedgerError("map_not_one_to_one", "two Splitwise users map to one member")
    in_group = set(Member.objects.filter(group=group, id__in=targets).values_list("id", flat=True))
    if in_group != set(targets):
        raise LedgerError("member_not_in_group", f"ids {sorted(set(targets) - in_group)}")


def _unmapped_users(
    sw_group: Mapping[str, Any], expenses: Iterable[Mapping[str, Any]], user_map: Mapping[int, int]
) -> list[tuple[int, str]]:
    names = {int(m["id"]): _user_name(m) for m in sw_group.get("members") or []}
    missing: dict[int, str] = {}
    for raw in expenses:
        if raw.get("deleted_at"):
            continue
        for entry in raw.get("users") or []:
            user_id = int(entry.get("user_id") or entry["user"]["id"])
            if user_id in user_map or user_id in missing:
                continue
            shares = (entry.get("paid_share") or "0", entry.get("owed_share") or "0")
            if any(s not in ("0", "0.0", "0.00") for s in shares):
                # People who left the group are not in its member list; their expense entry
                # still carries the name.
                missing[user_id] = names.get(user_id) or _user_name(entry.get("user") or {})
    return sorted(missing.items())


def _existing(ids: list[str]) -> dict[str, int]:
    """external id -> group id, for every Splitwise row we already hold (deleted ones too)."""
    out: dict[str, int] = {}
    for model in (Expense, Settlement):
        rows = model.all_objects.filter(source=SOURCE, external_id__in=ids)
        out.update(dict(rows.values_list("external_id", "group_id")))
    return out


@dataclass
class Prepared:
    result: ImportResult
    sw_group: dict[str, Any]


def prepare(
    client: SplitwiseClient,
    *,
    splitwise_group_id: int,
    group: Group,
    user_map: Mapping[int, int],
    dry_run: bool = True,
    fill_rates: bool = False,
) -> Prepared:
    """Fetch and map every row, collecting every refusal. Reads only, except that the import
    (`fill_rates`, 049) first downloads the rates it lacks; the check stays read-only. The
    import and the check both start here so they see Splitwise through the same mapping."""
    fetched = fetch(client, splitwise_group_id)
    _check_map(group, user_map)
    if fill_rates:
        needed = rates_needed.needed_days(rate_pairs(fetched), group.currency)
        rates_needed.ensure_all(needed, deadline=None)
    return map_fetched(fetched, currency=group.currency, user_map=user_map, dry_run=dry_run)


@dataclass(frozen=True)
class Fetched:
    """Everything one import reads from Splitwise, held in memory (046: fetched before any
    transaction opens, so no lock is held while Splitwise answers)."""

    sw_group_id: int
    sw_group: dict[str, Any]
    categories_json: list[dict[str, Any]]
    raw_expenses: list[dict[str, Any]]


def rate_pairs(fetched: Fetched) -> list[tuple[str, datetime.date]]:
    """(currency, date) of every row the mapper would convert (049)."""
    return [p for raw in fetched.raw_expenses if (p := row_currency_day(raw)) is not None]


def fetch(client: SplitwiseClient, splitwise_group_id: int) -> Fetched:
    """Network only; no database access."""
    sw_group = client.get_group(splitwise_group_id)
    categories_json = client.get_categories()
    raw_expenses = client.get_expenses(splitwise_group_id)
    return Fetched(splitwise_group_id, sw_group, categories_json, raw_expenses)


def map_fetched(
    fetched: Fetched,
    *,
    currency: str,
    user_map: Mapping[int, int],
    dry_run: bool = True,
    manual: rates.ManualRates | None = None,
) -> Prepared:
    """Map every fetched row for a group in `currency`; reads categories and rates only."""
    sw_group, raw_expenses = fetched.sw_group, fetched.raw_expenses
    result = ImportResult(
        sw_group_id=fetched.sw_group_id,
        sw_group_name=str(sw_group.get("name") or ""),
        dry_run=dry_run,
        seen=len(raw_expenses),
    )
    prepared = Prepared(result=result, sw_group=sw_group)
    result.unmapped_users = _unmapped_users(sw_group, raw_expenses, user_map)
    if result.unmapped_users:
        return prepared

    categories = CategoryMap.build(
        # Defaults only (058): a household's "Groceries" must never catch an import by name.
        fetched.categories_json,
        Category.objects.filter(is_default=True).values_list("id", "parent__name", "name"),
    )

    def rate_for(day: datetime.date, from_currency: str):
        return rates.rate(day, from_currency, currency, manual)

    for raw in raw_expenses:
        try:
            result.rows.append(
                map_expense(
                    raw,
                    user_map=user_map,
                    categories=categories,
                    group_currency=currency,
                    rate_for=rate_for,
                )
            )
        except LedgerError as exc:
            result.errors.append((int(raw.get("id") or 0), exc.code, str(exc)))
    return prepared


def import_group(
    client: SplitwiseClient,
    *,
    splitwise_group_id: int,
    group: Group,
    user_map: Mapping[int, int],
    dry_run: bool,
) -> ImportResult:
    prepared = prepare(
        client,
        splitwise_group_id=splitwise_group_id,
        group=group,
        user_map=user_map,
        dry_run=dry_run,
        fill_rates=True,
    )
    result, sw_group = prepared.result, prepared.sw_group
    if result.refused:
        return result

    # Every Splitwise row we already hold is skipped: this lookup is what makes a re-run create
    # nothing. A row held by another group stops the run instead of reading as "created 0".
    existing = _existing([r.external_id for r in result.to_write])
    for group_id in existing.values():
        if group_id != group.pk:
            result.other_groups[group_id] = result.other_groups.get(group_id, 0) + 1
    if result.other_groups:
        return result
    currency_by_sw_id = {r.sw_id: r.sw_currency for r in result.to_write}
    adjustments = result.adjustments
    result.rows = [
        Skipped(r.sw_id, "existing")
        if not isinstance(r, Skipped) and r.external_id in existing
        else r
        for r in result.rows
    ]

    if dry_run:
        return result

    _write(result, group)
    result.balance_lines, result.balance_mismatches = balance_check(
        group, sw_group, currency_by_sw_id, adjustments, user_map
    )
    return result


def _write(result: ImportResult, group: Group, counts_for: Profile | None = None) -> None:
    """`counts_for`: the importing account (084); the operator's own command has none."""
    with transaction.atomic():
        batch = ImportBatch.objects.create(
            group=group,
            source=SOURCE,
            label=f"splitwise group {result.sw_group_id} {result.sw_group_name}"[:200],
            splitwise_group_id=result.sw_group_id,
            counts_for=counts_for,
        )
        _write_rows(group, result.to_write, batch)
        batch.rows_seen = result.seen
        batch.rows_created = len(result.to_write)
        batch.rows_skipped = sum(result.skipped.values())
        if batch.rows_seen != batch.rows_created + batch.rows_skipped:
            raise LedgerError("import_count_mismatch", f"{batch.rows_seen} seen")
        batch.finished_at = timezone.now()
        batch.save()
    result.batch = batch


def _write_rows(group: Group, rows: Iterable[Any], batch: ImportBatch) -> None:
    """Expense-like rows (`payers`/`splits`) through `create_expense`, payment-like rows
    (`from_member_id`/`to_member_id`) through `record_settlement`. Shared by the API import
    (019) and the CSV import (035); the caller owns the transaction.

    A group with no live expense before the import gets its kind from what was imported (056);
    a group someone already uses keeps the kind it has."""
    fresh = not groups.had_expenses(group)
    categories = Category.objects.in_bulk()
    members = Member.objects.filter(group=group).in_bulk()
    for row in rows:
        if hasattr(row, "from_member_id"):
            record_settlement(
                group,
                members[row.from_member_id],
                members[row.to_member_id],
                row.amount_cents,
                row.date,
                row.notes,
                source=SOURCE,
                external_id=row.external_id,
                import_batch=batch,
            )
        else:
            create_expense(
                group,
                description=row.description,
                amount_cents=row.amount_cents,
                currency=group.currency,
                date=row.date,
                category=categories[row.category_id],
                payers=row.payers,
                splits=row.splits,
                split_type=row.split_type,
                source=SOURCE,
                external_id=row.external_id,
                original_amount_cents=row.original_amount_cents,
                original_currency=row.original_currency,
                rate_used=row.rate_used,
                import_batch=batch,
                notes=row.notes,
            )
    if fresh:
        groups.apply_default_kind(group)


def row_nets(row: MappedExpense | MappedSettlement) -> dict[int, int]:
    """One mapped row's effect on each member's net, the same signs as `_imported_nets`."""
    nets: dict[int, int] = {}
    if isinstance(row, MappedSettlement):
        nets[row.from_member_id] = row.amount_cents
        nets[row.to_member_id] = nets.get(row.to_member_id, 0) - row.amount_cents
        return nets
    for member, cents in row.payers.items():
        nets[member] = nets.get(member, 0) + cents
    for member, cents in row.splits.items():
        nets[member] = nets.get(member, 0) - cents
    return nets


def _imported_nets(group: Group, external_ids: list[str]) -> dict[int, int]:
    """Per member net over this group's live Splitwise rows with these ids."""
    nets: dict[int, int] = {}

    def add(rows, key: str, field_name: str, sign: int) -> None:
        for r in rows.values(key).annotate(total=Sum(field_name)):
            nets[r[key]] = nets.get(r[key], 0) + sign * r["total"]

    live = {
        "expense__group": group,
        "expense__source": SOURCE,
        "expense__external_id__in": external_ids,
        "expense__deleted_at__isnull": True,
    }
    add(ExpensePayer.objects.filter(**live), "member_id", "paid_cents", 1)
    add(ExpenseSplit.objects.filter(**live), "member_id", "owed_cents", -1)
    settlements = Settlement.objects.filter(
        group=group, source=SOURCE, external_id__in=external_ids
    )
    add(settlements, "from_member_id", "amount_cents", 1)
    add(settlements, "to_member_id", "amount_cents", -1)
    return nets


def _signed(cents: int) -> str:
    return ("+" if cents > 0 else "") + format_cents(cents)


@dataclass(frozen=True)
class BalanceRow:
    """One member (or unmapped Splitwise user) in one currency.

    status: ok | ok_adjusted (equal after our cent adjustments, `adjusted_ids`) | diff |
    not_compared (a foreign currency: we converted at ECB rates, Splitwise did not).
    """

    currency: str
    name: str
    splitwise_cents: int
    ours_cents: int
    status: str
    member_id: int | None = None
    sw_user_id: int | None = None
    adjusted_ids: tuple[int, ...] = ()


def balance_rows(
    group: Group,
    sw_group: Mapping[str, Any],
    currency_by_sw_id: Mapping[int, str],
    adjustments: Iterable[CentAdjustment],
    user_map: Mapping[int, int],
) -> list[BalanceRow]:
    """Our nets over the given Splitwise rows against Splitwise's member balances, one currency
    at a time. The group-currency rows are exact: Splitwise's balance plus the member's
    cent-adjustment deltas (Splitwise keeps its unadjusted shares) must equal ours.
    """
    names = dict(Member.objects.filter(group=group).values_list("id", "display_name"))
    return planned_balance_rows(
        group.currency, names, sw_group, currency_by_sw_id, adjustments, user_map, held=group
    )


def planned_balance_rows(
    currency: str,
    names: Mapping[int, str],
    sw_group: Mapping[str, Any],
    currency_by_sw_id: Mapping[int, str],
    adjustments: Iterable[CentAdjustment],
    user_map: Mapping[int, int],
    *,
    held: Group | None,
    pending: Iterable[MappedExpense | MappedSettlement] = (),
) -> list[BalanceRow]:
    """`balance_rows` for what a group WILL hold (046): the live rows `held` already has with
    these Splitwise ids, plus the `pending` rows not written yet. `held=None` is a group that
    does not exist yet; `names` may then carry temporary member ids. After writing, the import
    calls it with no pending rows, so the check before and the check after are one function."""
    gc = currency
    pending_nets: dict[str, dict[int, int]] = {}
    for row in pending:
        per = pending_nets.setdefault(row.sw_currency, {})
        for member, cents in row_nets(row).items():
            per[member] = per.get(member, 0) + cents

    def ours_for(cur: str, ids: list[str]) -> dict[int, int]:
        nets = dict(_imported_nets(held, ids)) if held is not None else {}
        for member, cents in pending_nets.get(cur, {}).items():
            nets[member] = nets.get(member, 0) + cents
        return nets

    ids_by_currency: dict[str, list[str]] = {}
    for sw_id, row_currency in currency_by_sw_id.items():
        ids_by_currency.setdefault(row_currency, []).append(str(sw_id))
    delta: dict[int, int] = {}
    delta_ids: dict[int, list[int]] = {}
    for adj in adjustments:
        if adj.currency == gc:
            delta[adj.member_id] = delta.get(adj.member_id, 0) + adj.delta
            delta_ids.setdefault(adj.member_id, []).append(adj.sw_id)

    sw_balances: dict[int, dict[str, int]] = {}  # our member id -> currency -> cents
    unmapped_balances: list[tuple[int, str, str, int]] = []
    for m in sw_group.get("members") or []:
        for entry in m.get("balance") or []:
            cents = parse_signed_cents(entry.get("amount") or "0")
            code = str(entry.get("currency_code"))
            if int(m["id"]) in user_map:
                sw_balances.setdefault(user_map[int(m["id"])], {})[code] = cents
            elif cents:
                unmapped_balances.append((int(m["id"]), _user_name(m), code, cents))

    rows: list[BalanceRow] = []
    member_ids = sorted(set(user_map.values()))
    ours = ours_for(gc, ids_by_currency.get(gc, []))
    for member_id in member_ids:
        sw = sw_balances.get(member_id, {}).get(gc, 0)
        mine = ours.get(member_id, 0)
        adjusted: tuple[int, ...] = ()
        if mine == sw:
            status = "ok"
        elif mine == sw + delta.get(member_id, 0):
            status, adjusted = "ok_adjusted", tuple(sorted(delta_ids[member_id]))
        else:
            status = "diff"
        rows.append(BalanceRow(gc, names[member_id], sw, mine, status, member_id, None, adjusted))
    for sw_user, name, code, cents in unmapped_balances:
        rows.append(BalanceRow(code, name, cents, 0, "diff", None, sw_user))

    foreign = sorted(({c for b in sw_balances.values() for c in b} | set(ids_by_currency)) - {gc})
    for other in foreign:
        ours_foreign = ours_for(other, ids_by_currency.get(other, []))
        for member_id in member_ids:
            sw = sw_balances.get(member_id, {}).get(other, 0)
            rows.append(
                BalanceRow(
                    other,
                    names[member_id],
                    sw,
                    ours_foreign.get(member_id, 0),
                    "not_compared",
                    member_id,
                )
            )
    return rows


def balance_check(
    group: Group,
    sw_group: Mapping[str, Any],
    currency_by_sw_id: Mapping[int, str],
    adjustments: Iterable[CentAdjustment],
    user_map: Mapping[int, int],
) -> tuple[list[str], int]:
    """`balance_rows` as the import prints them. Returns (lines, number of ✗)."""
    gc = group.currency
    lines: list[str] = []
    for row in balance_rows(group, sw_group, currency_by_sw_id, adjustments, user_map):
        if row.sw_user_id is not None:
            lines.append(
                f"{row.currency}  {row.name} (Splitwise {row.sw_user_id}, not mapped)  "
                f"{_signed(row.splitwise_cents)}  ✗"
            )
        elif row.status == "not_compared":
            lines.append(
                f"{row.currency}  {row.name}  Splitwise {_signed(row.splitwise_cents)} "
                f"{row.currency}; ours {_signed(row.ours_cents)} {gc} at ECB rates, not compared"
            )
        else:
            line = (
                f"{row.currency}  {row.name}  splitwise {_signed(row.splitwise_cents)}  "
                f"ours {_signed(row.ours_cents)}"
            )
            if row.status == "ok_adjusted":
                ids = ", ".join(str(i) for i in row.adjusted_ids)
                line += f"  = after cent adjustment (sw ids {ids})"
            elif row.status == "diff":
                line += "  ✗"
            lines.append(line)
    return lines, sum(1 for line in lines if line.endswith("✗"))
