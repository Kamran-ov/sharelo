"""Balances are computed on every call from expenses and settlements, never stored.

Sign convention: a positive net means the member is owed money, a negative net means they owe.
For each non-deleted expense a member's net grows by what they paid and shrinks by what they owe.
A settlement raises the sender's net and lowers the receiver's by the same amount. The nets of a
group therefore always sum to 0; if they do not, `LedgerError("balance_drift")` is raised rather
than returning wrong balances.

`simplify_debts` is greedy: the largest debtor pays the largest creditor, ties broken by lowest
member id, so the output is deterministic. Every step settles at least one person, so the
number of transfers is below the number of people involved.
"""

import datetime

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from ledger.errors import LedgerError
from ledger.models import ExpensePayer, ExpenseSplit, Group, ImportBatch, Member, Settlement, Source

_DUPLICATE_CONSTRAINT = "uniq_settlement_source_external_id"


def _sum_by_member(rows, field: str) -> dict[int, int]:
    return {r["member_id"]: r["total"] for r in rows.values("member_id").annotate(total=Sum(field))}


# The four sums below are the only definition of a net. `net_balances` scopes them to one
# group, `nets_for_members` (055, the groups list) to a set of members across groups; both go
# through the same managers and the same live filter, so the two routes cannot drift.


def _settlement_flows(group: Group) -> tuple[dict[int, int], dict[int, int]]:
    return _settlement_flows_where({"group": group}, {"group": group})


def _settlement_flows_where(
    sent_scope: dict, received_scope: dict
) -> tuple[dict[int, int], dict[int, int]]:
    sent = _sum_by_member_key(sent_scope, "from_member_id")
    received = _sum_by_member_key(received_scope, "to_member_id")
    return sent, received


def _sum_by_member_key(scope: dict, key: str) -> dict[int, int]:
    rows = Settlement.objects.filter(**scope).values(key).annotate(total=Sum("amount_cents"))
    return {r[key]: r["total"] for r in rows}


def _paid_and_owed(group: Group) -> tuple[dict[int, int], dict[int, int]]:
    return _paid_and_owed_where({"expense__group": group})


def _paid_and_owed_where(scope: dict) -> tuple[dict[int, int], dict[int, int]]:
    live = {**scope, "expense__deleted_at__isnull": True}
    paid = _sum_by_member(ExpensePayer.objects.filter(**live), "paid_cents")
    owed = _sum_by_member(ExpenseSplit.objects.filter(**live), "owed_cents")
    return paid, owed


def _net(mid: int, paid, owed, sent, received) -> int:
    return paid.get(mid, 0) - owed.get(mid, 0) + sent.get(mid, 0) - received.get(mid, 0)


def _check_balanced(nets: dict[int, int]) -> None:
    total = sum(nets.values())
    if total != 0:
        raise LedgerError("balance_drift", f"nets sum to {total}, not 0")


def net_balances(group: Group) -> dict[int, int]:
    paid, owed = _paid_and_owed(group)
    sent, received = _settlement_flows(group)
    nets = {
        member_id: _net(member_id, paid, owed, sent, received)
        for member_id in group.members.values_list("id", flat=True)
    }
    _check_balanced(nets)
    return nets


def nets_for_members(member_ids: list[int]) -> dict[int, int]:
    """The net of each given member in its own group, in 4 queries however many groups.

    Same sums and sign as `net_balances` (055: "my balance" on the groups list). A member's
    group is not checked for balance here; `net_balances` does that on the group's own pages."""
    ids = list(member_ids)
    if not ids:
        return {}
    paid, owed = _paid_and_owed_where({"member_id__in": ids})
    sent, received = _settlement_flows_where(
        {"from_member_id__in": ids}, {"to_member_id__in": ids}
    )
    return {mid: _net(mid, paid, owed, sent, received) for mid in ids}


def simplify_debts(nets: dict[int, int]) -> list[tuple[int, int, int]]:
    """Return (from_member_id, to_member_id, cents) transfers that bring every net to zero."""
    _check_balanced(nets)
    debtors = {m: -c for m, c in nets.items() if c < 0}
    creditors = {m: c for m, c in nets.items() if c > 0}
    transfers: list[tuple[int, int, int]] = []
    while debtors:
        debtor = min(debtors, key=lambda m: (-debtors[m], m))
        creditor = min(creditors, key=lambda m: (-creditors[m], m))
        cents = min(debtors[debtor], creditors[creditor])
        transfers.append((debtor, creditor, cents))
        for side, member in ((debtors, debtor), (creditors, creditor)):
            side[member] -= cents
            if side[member] == 0:
                del side[member]
    return transfers


def record_settlement(
    group: Group,
    from_member: Member,
    to_member: Member,
    amount_cents: int,
    date: datetime.date,
    notes: str = "",
    *,
    source: str = Source.MANUAL,
    external_id: str | None = None,
    import_batch: ImportBatch | None = None,
) -> Settlement:
    if amount_cents <= 0:
        raise LedgerError("amount_not_positive", f"amount_cents={amount_cents}")
    if from_member.pk == to_member.pk:
        raise LedgerError("same_member", "a settlement needs two different members")
    if from_member.group_id != group.pk or to_member.group_id != group.pk:
        raise LedgerError("member_not_in_group", "settlement members must belong to the group")
    if source not in Source.values:
        raise LedgerError("invalid_source", repr(source))
    try:
        with transaction.atomic():  # savepoint: keeps a caller's outer transaction usable
            return Settlement.objects.create(
                group=group,
                from_member=from_member,
                to_member=to_member,
                amount_cents=amount_cents,
                currency=group.currency,
                date=date,
                notes=notes,
                source=source,
                external_id=external_id,
                import_batch=import_batch,
            )
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
        if constraint == _DUPLICATE_CONSTRAINT:
            raise LedgerError("duplicate_external_id", f"{source}/{external_id}") from exc
        raise


def delete_settlement(group: Group, settlement_id: int) -> None:
    row = Settlement.objects.filter(group=group, pk=settlement_id).first()
    if row is None:
        raise LedgerError("not_found", f"settlement {settlement_id}")
    # A twin pair is undone together or not at all; half a pair would leave one side's books wrong.
    if row.twin_id is not None:
        raise LedgerError("twin_settlement", "a Move to Home settlement cannot be deleted alone")
    row.deleted_at = timezone.now()
    row.save(update_fields=["deleted_at"])


def member_summaries(group: Group) -> dict[int, dict[str, int]]:
    """`member_summary` for every member from one pass of the sums: O(1) queries."""
    paid, owed = _paid_and_owed(group)
    sent, received = _settlement_flows(group)
    out = {
        mid: {
            "paid": paid.get(mid, 0),
            "owed_share": owed.get(mid, 0),
            "net": _net(mid, paid, owed, sent, received),
        }
        for mid in group.members.values_list("id", flat=True)
    }
    _check_balanced({mid: row["net"] for mid, row in out.items()})
    return out


def member_summary(group: Group, member: Member) -> dict[str, int]:
    if member.group_id != group.pk:
        raise LedgerError("member_not_in_group", f"member {member.pk}")
    paid, owed = _paid_and_owed(group)
    sent, received = _settlement_flows(group)
    mid = member.pk
    return {
        "paid": paid.get(mid, 0),
        "owed_share": owed.get(mid, 0),
        "net": paid.get(mid, 0) - owed.get(mid, 0) + sent.get(mid, 0) - received.get(mid, 0),
    }
