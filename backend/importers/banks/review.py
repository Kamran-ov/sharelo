"""The bank review list (021): suggest a category and split per row, turn a tap into an expense.

The only writer of a row's decision. Every decision is one transaction: the row, its expense
and an optional shop rule are written together or not at all.
"""

import datetime
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone

from importers.banks import shop_rules
from importers.banks.common import collapse_spaces
from importers.banks.mapped import fold_value
from importers.models import BankDirection, BankRowStatus, BankSource, PendingBankRow, ShopRule
from ledger.errors import LedgerError
from ledger.models import (
    Category,
    CategoryDefault,
    Expense,
    ExpensePayer,
    Group,
    Member,
    MerchantMemory,
    Source,
    SplitType,
)
from ledger.services import categories as category_rules
from ledger.services import merchants
from ledger.services.expenses import (
    create_expense_from_preset,
    delete_expense,
    revive_expense_from_preset,
)
from ledger.services.groups import is_solo
from ledger.services.splits import split_for_preset

SHARED = "shared"
PERSONAL = "personal"
SKIP = "skip"
DECISIONS = (SHARED, PERSONAL, SKIP)
# Suggestions confident enough for bulk accept (040): a shop rule or a remembered decision.
CONFIDENT = ("rule", "history")
# A hand-typed expense this many days either side of the bank date may be the same purchase.
MATCH_DAYS = 3
BULK_MAX_IDS = 500
# Ids built from the row's content (041): a bank editing a description, or a mapped format being
# recreated, gives the same transaction a new id. Wise ids are the bank's transfer id alone.
REIMPORT_ID_PREFIXES = ("rv:", "bk:", "bkin:", "bkref:")
# Format-read ids (060): formats are per person, so the same statement uploaded by two people
# gets two ids; these rows are compared with every earlier upload of the group (spec 060 §4).
FORMAT_ID_PREFIXES = ("bk:", "bkin:", "bkref:")
# A refund (money-in row) may link to a purchase this many days before it (060).
REFUND_LINK_DAYS = 90

Split = tuple[str, dict[str, Any]]


@dataclass
class Suggestion:
    category: Category
    decision: str  # which button is highlighted: shared | personal
    preset: str  # the split the Shared button uses; never `personal`
    params: dict[str, Any] = field(default_factory=dict)
    basis: str = "none"  # rule | history | none
    rule: ShopRule | None = None
    description: str = ""  # the remembered description, else the bank text
    times_used: int = 0  # the shop's memory count, 0 when nothing is remembered
    # The hand-typed expense this row may duplicate (040), best match first; computed, never stored.
    possibly_recorded: Expense | None = None
    # A row from an earlier upload this one may repeat (041); computed, never stored.
    possibly_reimported: PendingBankRow | None = None
    money_in: bool = False  # a refund/income row (060): Skip or Link only, never bulk

    @property
    def bulk_eligible(self) -> bool:
        """The one rule for "Accept from your rules": confident, not possibly typed by hand, not
        possibly imported before, not money in."""
        return (
            self.basis in CONFIDENT
            and self.possibly_recorded is None
            and self.possibly_reimported is None
            and not self.money_in
        )


@dataclass
class Resolved:
    row: PendingBankRow
    expense: Expense | None
    rule: ShopRule | None


def default_category() -> Category:
    # The shipped "Uncategorized › General": a household's own "General" never answers (058).
    return category_rules.default_named("Uncategorized", "General")


def leaf_categories(household: int | None = None) -> list[Category]:
    """Leaves the household can see (058): defaults plus its own."""
    return list(
        Category.objects.filter(category_rules.visible_q(household), children__isnull=True)
        .distinct()
        .order_by("id")
    )


def _valid(group_member_ids: list[int], payer_id: int, preset: str, params: Mapping) -> bool:
    try:
        split_for_preset(preset, 100, group_member_ids, payer_id, params)
    except LedgerError:
        return False
    return True


def _shared(split_type: str, params: Mapping[str, Any]) -> Split:
    if split_type == SplitType.PERSONAL:
        return SplitType.EQUAL.value, {}
    return split_type, dict(params)


def shared_split_for(group: Group, category: Category, payer_id: int | None = None) -> Split:
    """The Shared split for a category: its default, `equal` when that is personal or unusable.

    The one place this rule lives; `shared_splits_for_group` applies it to every category.
    """
    return shared_splits_for_group(group, payer_id, [category])[category.id]


def shared_splits_for_group(
    group: Group, payer_id: int | None = None, categories: Iterable[Category] | None = None
) -> dict[int, Split]:
    cats = list(categories) if categories is not None else leaf_categories()
    member_ids = sorted(group.members.values_list("id", flat=True))
    payer = payer_id if payer_id is not None else (member_ids[0] if member_ids else 0)
    defaults = {
        d.category_id: (d.split_type, d.split_params)
        for d in CategoryDefault.objects.filter(group=group, category__in=cats)
    }
    out: dict[int, Split] = {}
    for c in cats:
        preset, params = _shared(*defaults.get(c.id, (SplitType.EQUAL.value, {})))
        # A default saved before the members changed can hold stale params: never offer a split
        # the tap would refuse.
        if not _valid(member_ids, payer, preset, params):
            preset, params = SplitType.EQUAL.value, {}
        out[c.id] = (preset, params)
    return out


def _row_key(row: PendingBankRow) -> str:
    return merchants.merchant_key(shop_rules.row_text(row))


def recorded_candidates(group: Group, rows: Iterable[PendingBankRow]) -> dict[int, list[Expense]]:
    """Hand-typed expenses each pending row may duplicate, best match first. One query.

    A candidate is a live `manual` expense of the group, typed with the row's amount and currency
    (`original_*`, so a group-currency row compares in group currency), paid in full by the row's
    uploader, dated within MATCH_DAYS, and not already linked to a bank row. Best = closest
    date, then the same merchant key, then the lowest id.
    """
    rows = [
        r for r in rows if r.status == BankRowStatus.PENDING and r.direction == BankDirection.OUT
    ]
    if not rows:
        return {}
    window = datetime.timedelta(days=MATCH_DAYS)
    amounts = Q()
    for currency, cents in {(r.currency, r.amount_cents) for r in rows}:
        amounts |= Q(expense__original_currency=currency, expense__original_amount_cents=cents)
    # A refund linked to a purchase (060) does not make it "already linked".
    linked = PendingBankRow.objects.filter(
        status=BankRowStatus.LINKED,
        direction=BankDirection.OUT,
        expense_id=OuterRef("expense_id"),
    )
    payers = (
        ExpensePayer.objects.filter(
            amounts,
            member_id__in={r.uploaded_by_id for r in rows},
            paid_cents=F("expense__amount_cents"),
            expense__group=group,
            expense__source=Source.MANUAL,
            expense__deleted_at__isnull=True,
            expense__date__gte=min(r.date for r in rows) - window,
            expense__date__lte=max(r.date for r in rows) + window,
        )
        .exclude(Exists(linked))
        .select_related("expense")
    )
    found = list(payers)
    out: dict[int, list[Expense]] = {}
    for row in rows:
        key = _row_key(row)
        matches = [
            p.expense
            for p in found
            if p.member_id == row.uploaded_by_id
            and p.expense.original_currency == row.currency
            and p.expense.original_amount_cents == row.amount_cents
            and abs((p.expense.date - row.date).days) <= MATCH_DAYS
        ]
        matches.sort(
            key=lambda e: (abs((e.date - row.date).days), not (key and e.merchant_key == key), e.id)
        )
        if matches:
            out[row.id] = matches
    return out


def _reference(external_id: str) -> str | None:
    # `bkref:<format_id>:<ref>` (ADR 010) → the bank's reference.
    if not external_id.startswith("bkref:"):
        return None
    return external_id.split(":", 2)[2]


def _repeats(row: PendingBankRow, earlier: PendingBankRow) -> bool:
    if earlier.import_batch_id >= row.import_batch_id:
        return False
    same = (earlier.date, earlier.amount_cents, earlier.currency, earlier.direction) == (
        row.date,
        row.amount_cents,
        row.currency,
        row.direction,
    )
    if not same:
        return False
    if row.external_id.startswith(FORMAT_ID_PREFIXES):
        # Any uploader (two partners, or a format that changed owner in 060's migration), any
        # bank source; two references must agree.
        ref, other = _reference(row.external_id), _reference(earlier.external_id)
        return ref is None or other is None or ref == other
    return (earlier.uploaded_by_id, earlier.source) == (row.uploaded_by_id, row.source)


def reimport_candidates(group: Group, rows: Iterable[PendingBankRow]) -> dict[int, PendingBankRow]:
    """For each pending row with a content-derived or format-read id, a row from an EARLIER
    upload of the group it may repeat, any status. One query.

    `rv:` rows (041): same uploader, source, date, amount and currency. Format-read rows (060):
    same date, amount, currency and direction from ANY uploader and any bank source, with equal
    references when both have one — so two partners' real same-size purchases on one day are
    flagged too (a flag, never a refusal). Best match = the newest earlier batch, then the lowest
    id. Rows of the same batch never match each other (two identical coffees in one file are two
    purchases).
    """
    rows = [
        r
        for r in rows
        if r.status == BankRowStatus.PENDING and r.external_id.startswith(REIMPORT_ID_PREFIXES)
    ]
    if not rows:
        return {}
    keys = Q()
    for day, cents, currency in {(r.date, r.amount_cents, r.currency) for r in rows}:
        keys |= Q(date=day, amount_cents=cents, currency=currency)
    earlier = list(
        PendingBankRow.objects.filter(
            keys,
            group=group,
            source__in=BankSource.values,
            import_batch_id__lt=max(r.import_batch_id for r in rows),
        )
    )
    out: dict[int, PendingBankRow] = {}
    for row in rows:
        matches = [e for e in earlier if _repeats(row, e)]
        if matches:
            out[row.id] = min(matches, key=lambda e: (-e.import_batch_id, e.id))
    return out


def _hint_categories() -> dict[str, Category]:
    """Default leaf categories by folded name; FACTS: name lookups read defaults only. When two
    defaults share a name the lowest id answers."""
    out: dict[str, Category] = {}
    for c in Category.objects.filter(is_default=True, children__isnull=True).order_by("-id"):
        out[fold_value(c.name)] = c
    return out


def suggest_many(group: Group, rows: Iterable[PendingBankRow]) -> dict[int, Suggestion]:
    rows = list(rows)
    if not rows:
        return {}
    recorded = recorded_candidates(group, rows)
    reimported = reimport_candidates(group, rows)
    rules = list(ShopRule.objects.filter(group=group).select_related("category"))
    memory = merchants.lookup_many(group, [shop_rules.row_text(r) for r in rows])
    member_ids = sorted(group.members.values_list("id", flat=True))
    # A solo group (036) has no Shared button: every row is offered as Add (= personal).
    solo = len(member_ids) == 1
    general = default_category()
    by_hint = _hint_categories() if any(r.hints for r in rows) else {}
    split_cache: dict[tuple[int, int], Split] = {}

    def category_split(category: Category, payer_id: int) -> Split:
        key = (category.id, payer_id)
        if key not in split_cache:
            split_cache[key] = shared_split_for(group, category, payer_id)
        return split_cache[key]

    out: dict[int, Suggestion] = {}
    for row in rows:
        payer_id = row.uploaded_by_id
        rule = shop_rules.find_rule(rules, row)
        text = shop_rules.row_text(row)
        past = memory.get(merchants.merchant_key(text))
        description = past.description if past is not None else text
        times_used = past.times_used if past is not None else 0
        if rule is not None:
            category, basis = rule.category, "rule"
            decided, params = rule.preset, rule.params
        elif past is not None:
            category, basis = past.category, "history"
            decided, params = past.preset, past.params
        else:
            # A bank's own category hint naming a default category (060): never confident.
            hinted = next(
                (
                    by_hint[fold_value(h["value"])]
                    for h in row.hints
                    if fold_value(h["value"]) in by_hint
                ),
                None,
            )
            category, basis = (hinted, "hint") if hinted is not None else (general, "none")
            decided, params = category_split(category, payer_id)
        decision = PERSONAL if solo or decided == SplitType.PERSONAL else SHARED
        if decided == SplitType.PERSONAL or not _valid(member_ids, payer_id, decided, params):
            preset, params = category_split(category, payer_id)
        else:
            preset, params = decided, dict(params)
        candidates = recorded.get(row.id)
        out[row.id] = Suggestion(
            category,
            decision,
            preset,
            params,
            basis,
            rule,
            description[:300],
            times_used,
            candidates[0] if candidates else None,
            reimported.get(row.id),
            money_in=row.direction == BankDirection.IN,
        )
    return out


def suggest(row: PendingBankRow) -> Suggestion:
    return suggest_many(row.group, [row])[row.id]


def _locked(row: PendingBankRow) -> PendingBankRow:
    # of=self: the expense join is an outer join, which Postgres refuses to lock.
    rows = PendingBankRow.objects.select_for_update(of=("self",)).select_related("expense")
    return rows.get(pk=row.pk)


def _own_row(row: PendingBankRow, member: Member) -> None:
    # A statement is personal (020): only its uploader reads or decides its rows.
    if row.uploaded_by_id != member.id or row.group_id != member.group_id:
        raise LedgerError("not_found")


def resolve_row(
    row: PendingBankRow,
    member: Member,
    decision: str | None,
    *,
    category: Category | None = None,
    preset: str | None = None,
    params: Mapping[str, Any] | None = None,
    payer: Member | None = None,
    remember: bool = False,
    description: str | None = None,
    require_confident: bool = False,
    check_flags: bool = False,
) -> Resolved:
    """Decide one row. `require_confident` (bulk accept, 040) takes the suggested decision and
    refuses, inside the row lock, a row that is not confident or may be typed by hand already.
    `check_flags` (053 `resolve_chosen`) refuses, inside the same lock, a row flagged as
    possibly added or re-imported; the single resolve (the phone's "Add anyway") leaves it off.
    """
    _own_row(row, member)
    if decision is None and not require_confident:
        raise LedgerError("invalid_request", "a decision is required")
    if description is not None:
        description = collapse_spaces(description)
        if not description:
            raise LedgerError("invalid_request", "the description is empty")
    if decision is not None and decision not in DECISIONS:
        raise LedgerError("invalid_request", f"decision must be one of {', '.join(DECISIONS)}")
    if remember and decision == SKIP:
        raise LedgerError("remember_needs_category", "a skipped row has nothing to remember")
    group = row.group
    if row.direction == BankDirection.IN and (require_confident or decision != SKIP):
        raise LedgerError("money_in_row", "money in can be skipped or linked, never added")
    if decision == SHARED and is_solo(group):
        raise LedgerError("solo_group_no_split", "a one-person group adds rows as personal only")
    payer = payer or row.uploaded_by
    if payer.group_id != group.id:
        raise LedgerError("member_not_in_group", "the payer must belong to the group")

    with transaction.atomic():
        row = _locked(row)
        if row.status != BankRowStatus.PENDING:
            raise LedgerError("row_already_resolved", f"row {row.pk} is {row.status}")
        if decision == SKIP:
            row.status = BankRowStatus.SKIPPED
            row.save(update_fields=["status"])
            return Resolved(row, None, None)

        hint = suggest(row)
        if require_confident and hint.basis not in CONFIDENT:
            raise LedgerError("no_confident_suggestion", "no shop rule or history for this row")
        if require_confident or check_flags:
            # The only place a bulk decision refuses a flagged row: checked under the row lock,
            # so a manual expense typed (or a batch uploaded) after the page loaded is caught.
            if hint.possibly_recorded is not None:
                raise LedgerError("possibly_recorded", "this may already be added by hand")
            if hint.possibly_reimported is not None:
                raise LedgerError("possibly_reimported", "this may repeat a row uploaded before")
        if require_confident:
            decision = hint.decision
        category = category or hint.category
        description = (description or hint.description)[:300]
        if decision == PERSONAL:
            preset, params = SplitType.PERSONAL.value, {}
        elif preset is None:
            # Same rule as the page's rowChoice: the suggested category keeps the suggested
            # split, any other category takes its own Shared split.
            if category.id == hint.category.id:
                preset, params = hint.preset, hint.params
            else:
                preset, params = shared_split_for(group, category, payer.id)
        elif preset == SplitType.PERSONAL:
            raise LedgerError("shared_needs_split", "Shared needs a split other than personal")
        params = dict(params or {})

        amount: dict[str, Any]
        if row.currency == group.currency:
            amount = {"amount_cents": row.amount_cents}
        else:
            amount = {"original_amount_cents": row.amount_cents, "original_currency": row.currency}
        values = {
            "preset": preset,
            "payer_id": payer.id,
            "params": params,
            "description": description,
            "date": row.date,
            "category": category,
            **amount,
        }
        # The bank expense of an earlier decision, kept soft-deleted by Undo: it still holds the
        # row's (source, external_id), so it is revived. A Link's Undo cleared `row.expense`, so
        # it is found by that id (plan change during the 040 build).
        previous = row.expense or (
            Expense.all_objects.filter(
                group=group, source=row.source, external_id=row.external_id
            ).first()
        )
        if previous is not None:
            expense = revive_expense_from_preset(previous, **values)
        else:
            expense = create_expense_from_preset(
                group,
                currency=group.currency,
                source=row.source,
                external_id=row.external_id,
                import_batch=row.import_batch,
                **values,
            )
        row.status = BankRowStatus.SHARED if decision == SHARED else BankRowStatus.PERSONAL
        row.expense = expense
        row.split_preset = preset
        row.split_params = params
        # Every Shared/Personal decision is remembered, no tap needed (030).
        row.merchant_memory = merchants.learn(
            group,
            text=shop_rules.row_text(row),
            description=description,
            category=category,
            preset=preset,
            params=params,
        )
        row.decided_at = timezone.now()
        row.save(
            update_fields=[
                "status",
                "expense",
                "split_preset",
                "split_params",
                "merchant_memory",
                "decided_at",
            ]
        )

        rule = None
        if remember:
            rule = shop_rules.save_rule(
                group,
                member,
                match_text=shop_rules.row_text(row),
                category=category,
                preset=preset,
                params=params,
                upsert=True,
            )
        elif hint.rule is not None:
            rule = hint.rule
        if rule is not None:
            shop_rules.touch(rule)
    return Resolved(row, expense, rule)


def undo_row(row: PendingBankRow, member: Member) -> PendingBankRow:
    _own_row(row, member)
    with transaction.atomic():
        row = _locked(row)
        if row.status == BankRowStatus.PENDING:
            raise LedgerError("row_not_resolved", f"row {row.pk} has no decision to undo")
        fields = ["status", "split_preset", "split_params", "merchant_memory", "decided_at"]
        if row.status == BankRowStatus.LINKED:
            # The hand-typed expense is someone's own entry: it stays exactly as it was.
            row.expense = None
            fields.append("expense")
        elif row.expense is not None:
            delete_expense(row.expense)
        memory_id = row.merchant_memory_id
        row.status = BankRowStatus.PENDING
        row.split_preset = ""
        row.split_params = {}
        row.merchant_memory = None
        row.decided_at = None
        row.save(update_fields=fields)
        if memory_id is not None:
            _relearn(memory_id)
    return row


def _relearn(memory_id: int) -> None:
    """Reset a live memory to its newest remaining decision, or forget it when none is left.

    Only rows linked to this very memory count: rows from before a Forget point at the
    forgotten one, so they can never bring it back. A forgotten memory is left alone.
    The split comes only from a Shared/Personal row: a Link (040) never chose one, so a memory
    left with linked rows only is forgotten rather than kept bulk-eligible.
    """
    memory = MerchantMemory.objects.select_for_update().filter(pk=memory_id).first()
    if memory is None:
        return
    rows = list(
        PendingBankRow.objects.filter(
            merchant_memory=memory,
            status__in=[BankRowStatus.SHARED, BankRowStatus.PERSONAL, BankRowStatus.LINKED],
            expense__deleted_at__isnull=True,
        )
        .select_related("expense")
        .order_by("-decided_at", "-id")
    )
    decided = [r for r in rows if r.status != BankRowStatus.LINKED]
    if not decided:
        merchants.forget(memory)
        return
    newest = rows[0]
    memory.description = newest.expense.description
    memory.category_id = newest.expense.category_id
    memory.preset = decided[0].split_preset
    memory.params = decided[0].split_params
    memory.times_used = len(rows)
    memory.last_used_at = newest.decided_at or timezone.now()
    memory.save()


def refund_targets(row: PendingBankRow, expense_ids: Iterable[int] | None = None):
    """Expenses a money-in row may be noted against (060): live, in the row's group, paid at
    least partly by the uploader, at least the refund's size in the row's currency (the
    original amount for a foreign expense), dated on or up to REFUND_LINK_DAYS before it."""
    size = Q(currency=row.currency, amount_cents__gte=row.amount_cents) | Q(
        original_currency=row.currency, original_amount_cents__gte=row.amount_cents
    )
    qs = Expense.objects.filter(
        size,
        group_id=row.group_id,
        date__lte=row.date,
        date__gte=row.date - datetime.timedelta(days=REFUND_LINK_DAYS),
        payers__member_id=row.uploaded_by_id,
        payers__paid_cents__gt=0,
    ).distinct()
    if expense_ids is not None:
        qs = qs.filter(pk__in=list(expense_ids))
    return qs


def link_row(row: PendingBankRow, member: Member, expense_id: int) -> Resolved:
    """Mark a bank row as an expense already in the ledger. Creates nothing.

    A money-out row (040): the hand-typed expense it duplicates. A money-in row (060): the
    purchase a refund belongs to; no shop memory is written, and one purchase may take several
    refunds.
    """
    _own_row(row, member)
    with transaction.atomic():
        row = _locked(row)
        if row.status != BankRowStatus.PENDING:
            raise LedgerError("row_already_resolved", f"row {row.pk} is {row.status}")
        # Lock order: row, then expense. Two rows linking one expense serialise here.
        expense = (
            Expense.objects.select_for_update().filter(pk=expense_id, group_id=row.group_id).first()
        )
        if expense is None:
            raise LedgerError("not_found")
        if row.direction == BankDirection.IN:
            if not refund_targets(row, [expense.id]).exists():
                raise LedgerError(
                    "link_target_invalid",
                    f"a refund links to an expense you paid, at least as large, in "
                    f"{row.currency}, up to {REFUND_LINK_DAYS} days before it",
                )
            row.status = BankRowStatus.LINKED
            row.expense = expense
            row.decided_at = timezone.now()
            row.save(update_fields=["status", "expense", "decided_at"])
            return Resolved(row, expense, None)
        if PendingBankRow.objects.filter(
            status=BankRowStatus.LINKED, direction=BankDirection.OUT, expense=expense
        ).exists():
            raise LedgerError("expense_already_linked", "another bank row is linked to it")
        candidates = recorded_candidates(row.group, [row]).get(row.id, [])
        if expense.id not in {e.id for e in candidates}:
            raise LedgerError(
                "link_mismatch",
                "only a hand-typed expense you paid, same amount, within 3 days can be linked",
            )
        memory = merchants.learn_link(row.group, text=shop_rules.row_text(row), expense=expense)
        row.status = BankRowStatus.LINKED
        row.expense = expense
        # What the memory held, nothing new: a Link chooses no split (plan 040 round 1).
        row.split_preset = memory.preset if memory is not None else ""
        row.split_params = dict(memory.params) if memory is not None else {}
        row.merchant_memory = memory
        row.decided_at = timezone.now()
        row.save(
            update_fields=[
                "status",
                "expense",
                "split_preset",
                "split_params",
                "merchant_memory",
                "decided_at",
            ]
        )
    return Resolved(row, expense, None)


@dataclass
class Refused:
    row_id: int
    code: str
    detail: str


@dataclass
class BulkResult:
    created: list[Resolved] = field(default_factory=list)
    refused: list[Refused] = field(default_factory=list)
    skipped: list[Resolved] = field(default_factory=list)  # resolve_chosen's Skip decisions


def resolve_many(group: Group, member: Member, row_ids: list[int] | None) -> BulkResult:
    """Accept the suggestion of many rows (040); `None` = all my pending rows.

    Each row commits on its own: `resolve_row`'s atomic() is the outermost block (no atomic
    here, none in the view, no ATOMIC_REQUESTS), so a row's lock is released before the next
    starts and an unexpected error keeps the rows before it. Only LedgerError is a refusal.
    Eligibility is checked only inside resolve_row's lock, never filtered here first.
    """
    if member.group_id != group.id:
        raise LedgerError("not_found")
    mine = PendingBankRow.objects.filter(group=group, uploaded_by=member).select_related(
        "group", "uploaded_by", "import_batch"
    )
    if row_ids is None:
        rows = list(mine.filter(status=BankRowStatus.PENDING).order_by("id"))
        wanted = [r.id for r in rows]
    else:
        wanted = sorted(set(row_ids))
        rows = list(mine.filter(pk__in=wanted).order_by("id"))
    by_id = {r.id: r for r in rows}
    result = BulkResult()
    for rid in wanted:
        row = by_id.get(rid)
        if row is None:
            result.refused.append(Refused(rid, "not_found", "not one of your bank rows"))
            continue
        try:
            result.created.append(resolve_row(row, member, None, require_confident=True))
        except LedgerError as exc:
            code = "not_pending" if exc.code == "row_already_resolved" else exc.code
            result.refused.append(Refused(rid, code, exc.message))
    return result


@dataclass(frozen=True)
class Chosen:
    """One person-made decision for `resolve_chosen`; preset/params already in service form."""

    row: int
    decision: str
    category: Category | None = None
    preset: str | None = None
    params: Mapping[str, Any] | None = None
    description: str | None = None
    remember: bool = False
    add_anyway: bool = False


def resolve_chosen(group: Group, member: Member, items: list[Chosen]) -> BulkResult:
    """Decide many rows with the person's own choices (053 desktop review).

    Same commit rule as `resolve_many`: each row commits on its own (`resolve_row`'s atomic()
    is the outermost block), so one refusal never loses the other rows. A row is re-checked for
    the 040/041 flags under its lock unless the person saw the flag and sent `add_anyway`.
    Every refusal is per row; the caller has already refused a request naming a row twice.
    """
    if member.group_id != group.id:
        raise LedgerError("not_found")
    wanted = [c.row for c in items]
    if len(set(wanted)) != len(wanted):
        raise LedgerError("invalid_request", "a row appears twice")
    mine = PendingBankRow.objects.filter(group=group, uploaded_by=member).select_related(
        "group", "uploaded_by", "import_batch"
    )
    by_id = {r.id: r for r in mine.filter(pk__in=wanted)}
    result = BulkResult()
    for choice in sorted(items, key=lambda c: c.row):
        row = by_id.get(choice.row)
        if row is None:
            result.refused.append(Refused(choice.row, "not_found", "not one of your bank rows"))
            continue
        try:
            done = resolve_row(
                row,
                member,
                choice.decision,
                category=choice.category,
                preset=choice.preset,
                params=choice.params,
                remember=choice.remember,
                description=choice.description,
                check_flags=not choice.add_anyway,
            )
        except LedgerError as exc:
            code = "not_pending" if exc.code == "row_already_resolved" else exc.code
            result.refused.append(Refused(choice.row, code, exc.message))
            continue
        if done.expense is not None:
            result.created.append(done)
        else:
            result.skipped.append(done)
    return result
