import datetime
import re
from collections.abc import Collection, Mapping
from decimal import Decimal
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import QuerySet, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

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
    original_amount_cents: int | None = None,
    original_currency: str | None = None,
    rate_used: Decimal | None = None,
    notes: str = "",
    solo_member: Member | None = None,
) -> Expense:
    """`solo_member` (036): the only member of a solo group. An edit that changes the amount then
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
        for field, value in _original_fields(
            amount_cents, currency, original_amount_cents, original_currency, rate_used
        ).items():
            setattr(expense, field, value)
        expense.save()
        expense.payers.all().delete()
        expense.splits.all().delete()
        _write_rows(expense, payers, splits)
    return expense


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
        member_ids = sorted(group.members.values_list("id", flat=True))
    return amount_cents, split_for_preset(preset, amount_cents, member_ids, payer_id, params)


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
    **rest: Any,
) -> Expense:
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
            **rest,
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
