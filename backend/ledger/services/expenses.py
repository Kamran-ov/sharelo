import datetime
import re
import uuid
from collections.abc import Callable, Collection, Mapping
from decimal import Decimal
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import QuerySet, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from accounts.models import Profile
from accounts.services import limits
from ledger.errors import LedgerError
from ledger.models import (
    Category,
    Expense,
    ExpensePayer,
    ExpenseSplit,
    Group,
    ImportBatch,
    Member,
    RecurringRule,
    Source,
    SplitType,
)
from ledger.services import merchants
from ledger.services.rates import convert_with_rate, quantize_rate, resolve_foreign_amount
from ledger.services.sharing import all_ids, people_of, sharing_ids
from ledger.services.splits import split_for_preset

_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_DUPLICATE_CONSTRAINT = "uniq_expense_source_external_id"


def _validate(
    group: Group,
    *,
    amount_cents: int,
    currency: str,
    split_type: str,
    source: str,
    payers: dict[int, int],
    splits: dict[int, int],
    original_amount_cents: int | None,
    original_currency: str | None,
    rate_used: Decimal | None,
) -> None:
    if amount_cents <= 0:
        raise LedgerError("amount_not_positive", f"amount_cents={amount_cents}")
    if not _CURRENCY_RE.match(currency):
        raise LedgerError("invalid_currency", repr(currency))
    if currency != group.currency:
        raise LedgerError("currency_mismatch", f"{currency} in a {group.currency} group")
    if split_type not in SplitType.values:
        raise LedgerError("invalid_split_type", repr(split_type))
    if source not in Source.values:
        raise LedgerError("invalid_source", repr(source))

    given = [original_amount_cents, original_currency, rate_used]
    if any(v is not None for v in given) and any(v is None for v in given):
        raise LedgerError("incomplete_original", "give original amount, currency and rate together")
    if original_currency is not None and not _CURRENCY_RE.match(original_currency):
        raise LedgerError("invalid_currency", repr(original_currency))
    if (
        original_amount_cents is not None
        and original_currency != group.currency
        and rate_used is not None
    ):
        expected = convert_with_rate(original_amount_cents, quantize_rate(rate_used))
        if expected != amount_cents:
            raise LedgerError("rate_mismatch", f"{amount_cents} != {expected} from the rate")

    if not payers:
        raise LedgerError("empty_payers")
    if not splits:
        raise LedgerError("empty_splits")
    if any(v < 0 for v in [*payers.values(), *splits.values()]):
        raise LedgerError("negative_share")

    member_ids = set(payers) | set(splits)
    in_group = set(
        Member.objects.filter(group=group, id__in=member_ids).values_list("id", flat=True)
    )
    if in_group != member_ids:
        raise LedgerError("member_not_in_group", f"ids {sorted(member_ids - in_group)}")

    if sum(payers.values()) != amount_cents:
        raise LedgerError("payers_sum_mismatch", f"{sum(payers.values())} != {amount_cents}")
    if sum(splits.values()) != amount_cents:
        raise LedgerError("splits_sum_mismatch", f"{sum(splits.values())} != {amount_cents}")


def _constraint_name(exc: IntegrityError) -> str | None:
    return getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)


def _original_fields(
    amount_cents: int,
    currency: str,
    original_amount_cents: int | None,
    original_currency: str | None,
    rate_used: Decimal | None,
) -> dict:
    if original_amount_cents is None:
        return {
            "original_amount_cents": amount_cents,
            "original_currency": currency,
            "rate_used": Decimal(1),
        }
    return {
        "original_amount_cents": original_amount_cents,
        "original_currency": original_currency,
        "rate_used": quantize_rate(rate_used),
    }


def _write_rows(expense: Expense, payers: dict[int, int], splits: dict[int, int]) -> None:
    ExpensePayer.objects.bulk_create(
        [ExpensePayer(expense=expense, member_id=m, paid_cents=c) for m, c in payers.items()]
    )
    ExpenseSplit.objects.bulk_create(
        [ExpenseSplit(expense=expense, member_id=m, owed_cents=c) for m, c in splits.items()]
    )


def create_expense(
    group: Group,
    *,
    description: str,
    amount_cents: int,
    currency: str,
    date: datetime.date,
    category: Category,
    payers: dict[int, int],
    splits: dict[int, int],
    split_type: str,
    source: str = Source.MANUAL,
    external_id: str | None = None,
    original_amount_cents: int | None = None,
    original_currency: str | None = None,
    rate_used: Decimal | None = None,
    import_batch: ImportBatch | None = None,
    recurring_rule: RecurringRule | None = None,
    notes: str = "",
    per_day: bool | None = None,
    counts_for: Profile | None = None,
) -> Expense:
    _validate(
        group,
        amount_cents=amount_cents,
        currency=currency,
        split_type=split_type,
        source=source,
        payers=payers,
        splits=splits,
        original_amount_cents=original_amount_cents,
        original_currency=original_currency,
        rate_used=rate_used,
    )
    with transaction.atomic():
        try:
            with transaction.atomic():  # savepoint: keeps the outer transaction usable
                expense = Expense.objects.create(
                    group=group,
                    description=description,
                    amount_cents=amount_cents,
                    currency=currency,
                    date=date,
                    category=category,
                    split_type=split_type,
                    source=source,
                    external_id=external_id,
                    import_batch=import_batch,
                    recurring_rule=recurring_rule,
                    notes=notes,
                    per_day=per_day,
                    counts_for=counts_for,
                    merchant_key=merchants.merchant_key(description),
                    **_original_fields(
                        amount_cents, currency, original_amount_cents, original_currency, rate_used
                    ),
                )
        except IntegrityError as exc:
            if _constraint_name(exc) == _DUPLICATE_CONSTRAINT:
                raise LedgerError("duplicate_external_id", f"{source}/{external_id}") from exc
            raise
        _write_rows(expense, payers, splits)
        # Same transaction: a manual expense for a known shop refreshes its memory (030).
        merchants.learn_from_expense(expense)
    return expense


# ---- an id made on the device (073, ADR 030) ----


def _client_external_id(client_id: uuid.UUID) -> str:
    return f"app:{client_id}"


def find_by_client_id(group: Group, client_id: uuid.UUID) -> Expense | None:
    """The expense this id made, a deleted one too: its id stays used, or a repeat after a lost
    answer would bring back what somebody deleted meanwhile."""
    found = Expense.all_objects.filter(
        source=Source.MANUAL, external_id=_client_external_id(client_id)
    ).first()
    if found is not None and found.group_id != group.pk:
        raise LedgerError("client_id_used", "this id belongs to another expense")
    return found


def create_once(
    group: Group,
    client_id: uuid.UUID | None,
    create: Callable[[str | None], Expense],
    who: limits.Whom | None = None,
) -> tuple[Expense, bool]:
    """`create(external_id)` unless this id already made an expense; the expense, and whether it is
    new. Two requests at once both find nothing; the unique constraint lets one of them through
    and the other reads the winner. `who`: the account whose day the expense counts for (084),
    asked after the id, because a repeat adds nothing."""
    known = find_by_client_id(group, client_id) if client_id is not None else None
    if known is not None:
        return known, False
    if who is not None:
        limits.check_expenses(who)
    if client_id is None:
        return create(None), True
    try:
        return create(_client_external_id(client_id)), True
    except LedgerError as exc:
        if exc.code != "duplicate_external_id":
            raise
        winner = find_by_client_id(group, client_id)
        if winner is None:
            raise
        return winner, False


def delete_by_client_id(group: Group, client_id: uuid.UUID) -> None:
    """For an expense whose answer got lost: the device cannot know whether it is here."""
    found = Expense.objects.filter(
        group=group, source=Source.MANUAL, external_id=_client_external_id(client_id)
    ).first()
    if found is not None:
        delete_expense(found)


def update_expense(
    expense: Expense,
    *,
    description: str,
    amount_cents: int,
    currency: str,
    date: datetime.date,
    category: Category,
    payers: dict[int, int],
    splits: dict[int, int],
    split_type: str,
    original_amount_cents: int | None,
    original_currency: str | None,
    rate_used: Decimal | None,
    notes: str,
    per_day: bool | None,
    solo_member: Member | None = None,
) -> Expense:
    """Writes every column it is handed: no defaults, so a caller that forgets `notes` or the
    original amount gets a TypeError instead of a blanked column (039). Partial edits go through
    `patch_expense`, which fills what was not given from the stored row.

    `solo_member` (036): the only member of a solo group. An edit that changes the amount then
    writes one payer and one split on that member and makes the expense `personal`, whatever its
    stored type: a legacy `equal`/`exact` row cannot re-derive its own split without params, and
    the only member already carried 100 %, so balances and analytics do not move."""
    if expense.deleted_at is not None:
        raise LedgerError("expense_deleted", f"expense {expense.pk}")
    if solo_member is not None and amount_cents != expense.amount_cents:
        payers = {solo_member.pk: amount_cents}
        splits = {solo_member.pk: amount_cents}
        split_type = SplitType.PERSONAL
    _validate(
        expense.group,
        amount_cents=amount_cents,
        currency=currency,
        split_type=split_type,
        source=expense.source,
        payers=payers,
        splits=splits,
        original_amount_cents=original_amount_cents,
        original_currency=original_currency,
        rate_used=rate_used,
    )
    with transaction.atomic():
        expense.description = description
        expense.merchant_key = merchants.merchant_key(description)
        expense.amount_cents = amount_cents
        expense.currency = currency
        expense.date = date
        expense.category = category
        expense.split_type = split_type
        expense.notes = notes
        expense.per_day = per_day
        for field, value in _original_fields(
            amount_cents, currency, original_amount_cents, original_currency, rate_used
        ).items():
            setattr(expense, field, value)
        expense.save()
        expense.payers.all().delete()
        expense.splits.all().delete()
        _write_rows(expense, payers, splits)
    return expense


ORIGINAL_KEYS = ("original_amount_cents", "original_currency", "rate_used")


def patch_expense(
    expense: Expense,
    changes: Mapping[str, Any],
    *,
    member_ids: Collection[int],
    solo_member: Member | None = None,
) -> Expense:
    """Apply a partial edit: every key absent from `changes` keeps its stored value (039).

    `changes` holds the keys given (`description`, `amount_cents`, `date`, `category`, `notes`,
    `per_day`, `payer_member`, `preset`+`params` already in service vocabulary, `payers`+`splits`+
    `split_type`, and the original-amount keys). `member_ids` are those who share now; whoever is
    in the expense already stays in its split (`sharing.people_of`, 076). An expense keeps its
    `split_type` but not the
    preset params, so splits are never guessed from the old ones: a changed amount or payer
    needs `preset` or `payers`+`splits`, unless the stored split reproduces from its split_type
    without params.
    """
    group = expense.group
    d = changes
    cur_payers = {p.member_id: p.paid_cents for p in expense.payers.all()}
    cur_splits = {s.member_id: s.owed_cents for s in expense.splits.all()}
    member_ids = people_of(expense, member_ids)
    date = d.get("date", expense.date)
    amount, original = _patched_amount(expense, d, date)

    payers, splits, split_type = cur_payers, cur_splits, expense.split_type
    if solo_member is not None:
        pass  # update_expense re-derives payer and split on the only member when the amount moves
    elif "payers" in d:
        payers, splits, split_type = d["payers"], d["splits"], d["split_type"]
    elif "preset" in d or amount != expense.amount_cents or "payer_member" in d:
        if len(cur_payers) != 1 and "payer_member" not in d:
            raise LedgerError("invalid_request", "send payers+splits for a multi-payer expense")
        payer = d.get("payer_member", next(iter(cur_payers)))
        if "preset" in d:
            split_type, params = d["preset"], dict(d.get("params") or {})
        else:
            split_type, params = expense.split_type, {}
            if not _reproduces(expense, cur_payers, cur_splits, member_ids):
                raise LedgerError(
                    "invalid_request",
                    f"a {expense.split_type} expense needs preset or payers+splits to change",
                )
        named = all_ids(group) if "preset" in d or "payer_member" in d else ()
        splits = split_for_preset(split_type, amount, member_ids, payer, params, named)
        payers = {payer: amount}

    return update_expense(
        expense,
        description=d.get("description", expense.description),
        amount_cents=amount,
        currency=group.currency,
        date=date,
        category=d.get("category", expense.category),
        payers=payers,
        splits=splits,
        split_type=split_type,
        notes=d.get("notes", expense.notes),
        per_day=d.get("per_day", expense.per_day),
        solo_member=solo_member,
        **original,
    )


def _patched_amount(
    e: Expense, d: Mapping[str, Any], date: datetime.date
) -> tuple[int, dict[str, Any]]:
    """Group-currency amount and the original-amount columns after a partial edit.

    Original keys not given come from the stored expense. The stored rate is kept while the
    currency and date are unchanged (it may be the user's override); a new currency or date
    looks the rate up again unless the body gives one.
    """
    foreign = e.original_currency != e.currency
    if not any(k in d for k in ORIGINAL_KEYS) and not (foreign and date != e.date):
        amount = d.get("amount_cents", e.amount_cents)
        if foreign:
            return amount, {
                "original_amount_cents": e.original_amount_cents,
                "original_currency": e.original_currency,
                "rate_used": e.rate_used,
            }
        return amount, {k: None for k in ORIGINAL_KEYS}
    stored = {k: getattr(e, k) for k in ORIGINAL_KEYS} if foreign else {}
    original_amount = d.get("original_amount_cents", stored.get("original_amount_cents"))
    currency = d.get("original_currency", stored.get("original_currency"))
    if original_amount is None or currency is None:
        raise LedgerError("incomplete_original", "give original amount and currency together")
    rate_used = d.get("rate_used")
    if rate_used is None and foreign and currency == e.original_currency and date == e.date:
        rate_used = e.rate_used
    converted, rate_used = resolve_foreign_amount(
        e.group, date, original_amount, currency, rate_used
    )
    return d.get("amount_cents", converted), {
        "original_amount_cents": original_amount,
        "original_currency": currency,
        "rate_used": rate_used,
    }


def _reproduces(
    e: Expense, payers: dict[int, int], splits: dict[int, int], member_ids: list[int]
) -> bool:
    """True when the stored splits are what the stored split_type gives without params."""
    if len(payers) != 1:
        return False
    try:
        payer = next(iter(payers))
        return split_for_preset(e.split_type, e.amount_cents, member_ids, payer, {}) == splits
    except LedgerError:
        return False


BULK_ACTIONS = ("set_category", "delete")


def bulk_update(
    group: Group, ids: Collection[int], action: str, category: Category | None = None
) -> int:
    """Desktop bulk bar (053): one category for many expenses, or delete many. One transaction,
    all or nothing (rule 2): an id that is not a live expense of `group` refuses the whole
    request. Each row goes through the same function as a single edit or delete."""
    if action not in BULK_ACTIONS:
        raise LedgerError("invalid_request", f"action must be one of {', '.join(BULK_ACTIONS)}")
    if action == "set_category" and category is None:
        raise LedgerError("invalid_request", "set_category needs a category")
    wanted = sorted(set(ids))
    with transaction.atomic():
        rows = list(
            Expense.objects.select_for_update().filter(group=group, pk__in=wanted).order_by("id")
        )
        found = {r.id for r in rows}
        missing = [i for i in wanted if i not in found]
        if missing:
            raise LedgerError("not_found", f"expense {missing[0]} is not in this group")
        member_ids = sharing_ids(group)
        for expense in rows:
            if action == "delete":
                delete_expense(expense)
            else:
                patch_expense(expense, {"category": category}, member_ids=member_ids)
    return len(rows)


def delete_expense(expense: Expense) -> None:
    if expense.deleted_at is not None:
        return  # keep the real deletion time
    expense.deleted_at = timezone.now()
    expense.save(update_fields=["deleted_at", "updated_at"])


def _preset_values(
    group: Group,
    *,
    preset: str,
    payer_id: int,
    member_ids: Collection[int] | None,
    params: Mapping[str, Any] | None,
    date: datetime.date,
    amount_cents: int | None,
    rest: dict[str, Any],
    named: Collection[int] = (),
) -> tuple[int, dict[int, int]]:
    """Amount and splits for a preset; the one computation behind create and revive."""
    if amount_cents is None:
        original_amount = rest.get("original_amount_cents")
        original_currency = rest.get("original_currency")
        if original_amount is None or original_currency is None:
            raise LedgerError("missing_amount", "give amount_cents or the original amount")
        amount_cents, rest["rate_used"] = resolve_foreign_amount(
            group, date, original_amount, original_currency, rest.get("rate_used")
        )
    if member_ids is None:
        member_ids = sharing_ids(group)
    return amount_cents, split_for_preset(preset, amount_cents, member_ids, payer_id, params, named)


def create_expense_from_preset(
    group: Group,
    *,
    preset: str,
    payer_id: int,
    member_ids: Collection[int] | None = None,
    params: Mapping[str, Any] | None = None,
    description: str,
    currency: str,
    date: datetime.date,
    category: Category,
    amount_cents: int | None = None,
    named: Collection[int] = (),
    **rest: Any,
) -> Expense:
    """`named`: who may be named on purpose besides those who share (`splits.split_for_preset`)."""
    amount_cents, splits = _preset_values(
        group,
        preset=preset,
        payer_id=payer_id,
        member_ids=member_ids,
        params=params,
        date=date,
        amount_cents=amount_cents,
        rest=rest,
        named=named,
    )
    return create_expense(
        group,
        description=description,
        amount_cents=amount_cents,
        currency=currency,
        date=date,
        category=category,
        payers={payer_id: amount_cents},
        splits=splits,
        split_type=preset,
        **rest,
    )


def revive_expense_from_preset(
    expense: Expense,
    *,
    preset: str,
    payer_id: int,
    member_ids: Collection[int] | None = None,
    params: Mapping[str, Any] | None = None,
    description: str,
    date: datetime.date,
    category: Category,
    amount_cents: int | None = None,
    **rest: Any,
) -> Expense:
    """Bring back a soft-deleted expense with a new decision, keeping its id and external_id.

    Needed because a soft-deleted expense still holds its (source, external_id): creating a new
    one for the same imported row would be refused as a duplicate.
    """
    if expense.deleted_at is None:
        raise LedgerError("expense_not_deleted", f"expense {expense.pk}")
    group = expense.group
    amount_cents, splits = _preset_values(
        group,
        preset=preset,
        payer_id=payer_id,
        member_ids=member_ids,
        params=params,
        date=date,
        amount_cents=amount_cents,
        rest=rest,
    )
    with transaction.atomic():
        expense.deleted_at = None
        update_expense(
            expense,
            description=description,
            amount_cents=amount_cents,
            currency=group.currency,
            date=date,
            category=category,
            payers={payer_id: amount_cents},
            splits=splits,
            split_type=preset,
            # A revive is a new decision on an imported row, which carries no notes.
            notes=rest.get("notes", ""),
            per_day=None,
            original_amount_cents=rest.get("original_amount_cents"),
            original_currency=rest.get("original_currency"),
            rate_used=rest.get("rate_used"),
        )
    return expense


def month_totals(rows: QuerySet[Expense], months: Collection[str]) -> dict[str, int]:
    """Sum of `amount_cents` per "YYYY-MM" over the whole filtered set, `personal` rows included."""
    if not months:
        return {}
    starts = [datetime.date.fromisoformat(f"{m}-01") for m in months]
    sums = (
        rows.filter(date__gte=min(starts), date__lt=_next_month(max(starts)))
        .annotate(month=TruncMonth("date"))
        .values("month")
        .annotate(total=Sum("amount_cents"))
    )
    wanted = set(months)
    return {key: row["total"] for row in sums if (key := row["month"].strftime("%Y-%m")) in wanted}


def _next_month(day: datetime.date) -> datetime.date:
    return (day.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
