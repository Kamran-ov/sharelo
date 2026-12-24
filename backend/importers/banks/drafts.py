"""The uploader's unsaved choices on pending rows, kept on the server (064, ADR 022).

A draft holds only what differs from the suggestion (null = as suggested). It exists only while
its row is pending: whoever decides a row deletes its draft in the same transaction, and a save
checks the status under the same row lock.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from django.db import transaction

from importers.banks.common import collapse_spaces
from importers.models import BankDirection, BankRowDraft, BankRowStatus, PendingBankRow
from ledger.errors import LedgerError
from ledger.models import Group, Member
from ledger.services import categories as category_rules
from ledger.services.groups import is_solo

FIELDS = ("include", "category", "description", "decision", "remember")


@dataclass
class DraftResult:
    saved: list[int] = field(default_factory=list)
    refused: list[tuple[int, str, str]] = field(default_factory=list)  # row, code, detail


def _refusal(row: PendingBankRow | None, change: Mapping[str, Any], solo: bool) -> tuple | None:
    if row is None:
        return "not_found", "not one of your bank rows"
    if row.status != BankRowStatus.PENDING:
        return "not_pending", f"row {row.pk} is {row.status}"
    decision = change.get("decision")
    if row.direction == BankDirection.IN and (
        decision not in (None, "skip") or change.get("remember")
    ):
        return "money_in_row", "money in can be skipped or linked, never added"
    if solo and decision == "shared":
        return "solo_group_no_split", "a one-person group adds rows as personal only"
    return None


def save_drafts(group: Group, member: Member, items: list[dict[str, Any]]) -> DraftResult:
    """Merge each item's sent fields into its row's draft; a field sent as None returns to the
    suggestion, and a draft with nothing left is deleted."""
    if member.group_id != group.id:
        raise LedgerError("not_found")
    solo = is_solo(group)
    result = DraftResult()
    with transaction.atomic():
        wanted = [i["row"] for i in items]
        rows = {
            r.id: r
            for r in PendingBankRow.objects.select_for_update()
            .filter(group=group, uploaded_by=member, pk__in=wanted)
            .order_by("id")
        }
        held = {d.row_id: d for d in BankRowDraft.objects.filter(row_id__in=rows)}
        for item in items:
            row = rows.get(item["row"])
            change = {k: v for k, v in item.items() if k in FIELDS}
            refused = _refusal(row, change, solo)
            if refused is not None:
                result.refused.append((item["row"], *refused))
                continue
            draft = held.get(item["row"]) or BankRowDraft(row=row)
            if change.get("description") is not None:
                change["description"] = collapse_spaces(change["description"])
            for name, value in change.items():
                setattr(draft, name, value)
            if "include" in change:
                draft.seen_flag = item.get("seen_flag") or ""
            if all(getattr(draft, f) is None for f in FIELDS):
                if draft.pk is not None:
                    draft.delete()
            else:
                draft.save()
            result.saved.append(item["row"])
    return result


def drop_drafts(rows: Iterable[PendingBankRow]) -> None:
    """Called by whoever decides the rows, inside their transaction and lock."""
    BankRowDraft.objects.filter(row_id__in=[r.pk for r in rows]).delete()


def edited(draft: BankRowDraft | None) -> bool:
    """The person changed what the row would become. Bulk accept uses the suggestion, so it must
    leave such a row alone; Include alone is not such a change (062)."""
    return draft is not None and any(
        getattr(draft, f) is not None for f in FIELDS if f != "include"
    )


def pickable_ids(household: int | None) -> set[int]:
    """Leaves a picker offers now: visible, not archived, not hidden."""
    leaves = (n for root in category_rules.tree(household) for n in (root.children or [root]))
    return {n.id for n in leaves if not (n.archived or n.hidden)}


def shown(
    draft: BankRowDraft | None, flag_key: str, pickable: set[int], solo: bool
) -> dict[str, Any] | None:
    """The draft as the page may use it. A field that no longer holds falls back to the
    suggestion: a category nobody can pick any more, Shared in a group that became solo, and
    Include on a flag the person has not seen."""
    if draft is None:
        return None
    unseen = bool(draft.include) and bool(flag_key) and draft.seen_flag != flag_key
    return {
        "include": None if unseen else draft.include,
        "category": draft.category_id if draft.category_id in pickable else None,
        "description": draft.description,
        "decision": None if solo and draft.decision == "shared" else draft.decision,
        "remember": draft.remember,
    }
