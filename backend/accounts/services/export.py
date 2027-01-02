"""The "Download my data" file (043): the person's profile and, per group they are in, the rows that
involve them. Streamed one group at a time; money stays integer cents; no other person's
email, no share tokens, no device data. Since 070 a ZIP: that JSON and the receipts it names."""

import json
import zipfile
from collections.abc import Iterator
from pathlib import Path

from django.db.models import Exists, OuterRef, Prefetch, Q
from django.utils import timezone

from accounts.models import Profile
from accounts.services import payment_details
from ledger.errors import LedgerError
from ledger.models import (
    Budget,
    BudgetLimit,
    Category,
    Expense,
    ExpensePayer,
    ExpenseSplit,
    Group,
    Member,
    Receipt,
    RecurringRule,
    Settlement,
    TripBudget,
)
from ledger.services import receipts
from ledger.services.sharing import sharing_ids
from ledger.services.splits import split_for_preset

FORMAT = "sharelo-export/2"
JSON_NAME = "sharelo-export.json"
CHUNK = 256 * 1024


def filename() -> str:
    return f"sharelo-export-{timezone.localdate().isoformat()}.zip"


def _labels() -> dict[int, str]:
    rows = Category.objects.select_related("parent")
    return {c.id: f"{c.parent.name} › {c.name}" if c.parent else c.name for c in rows}


def _profile_part(profile: Profile) -> dict:
    from ai import consent
    from importers.banks.own_names import list_names

    return {
        "display_name": profile.display_name,
        "email": profile.user.email,
        "created_at": profile.created_at.isoformat(),
        "email_verified": profile.email_verified_at is not None,
        "main_group_id": profile.main_group_id,
        "notifications": {
            "expenses": profile.notify_expenses,
            "payments": profile.notify_payments,
            "weekly": profile.notify_weekly,
            "budgets": profile.notify_budgets,
            "prices": profile.notify_prices,
            "reminders": profile.notify_reminders,
        },
        # 083: my own; nobody else's are ever in here.
        "payment_details": payment_details.read(profile),
        # 060: my bank formats (header names and settings only, never a statement line).
        "bank_formats": _bank_formats(profile),
        # 064: my own names and account numbers, as I typed them.
        "own_account_names": [n.text for n in list_names(profile)],
        # 095: since when I agree that receipts are read by Claude; null = I do not.
        "reading_receipts_agreed_at": consent.since(profile),
    }


def _bank_formats(profile: Profile) -> list[dict]:
    from importers.models import BankFormat

    rows = BankFormat.objects.filter(owner=profile).order_by("id")
    return [
        {
            "id": f.id,
            "name": f.name,
            "file_type": f.file_type,
            "columns": f.columns,
            "mapping": f.mapping,
        }
        for f in rows
    ]


def _receipts(expense: Expense, files: dict[str, Path]) -> list[dict]:
    """The expense's receipts; `files` gains what goes into the ZIP. `file` is null when the file
    is gone from the server: the rest of the export is worth having anyway."""
    out = []
    for n, r in enumerate(expense.receipts.all(), 1):
        path = receipts.path_of(r)
        name = f"receipts/{expense.id}-{n}{path.suffix}"
        there = path.is_file()
        if there:
            files[name] = path
        out.append({"kind": r.kind, "file": name if there else None})
    return out


def _expenses(
    group: Group, me: Member, labels: dict[int, str], files: dict[str, Path]
) -> list[dict]:
    involves = Exists(ExpensePayer.objects.filter(expense=OuterRef("pk"), member=me)) | Exists(
        ExpenseSplit.objects.filter(expense=OuterRef("pk"), member=me)
    )
    rows = (
        Expense.objects.filter(involves, group=group)
        .prefetch_related(
            Prefetch("payers", queryset=ExpensePayer.objects.order_by("member_id")),
            Prefetch("splits", queryset=ExpenseSplit.objects.order_by("member_id")),
            Prefetch("receipts", queryset=Receipt.objects.order_by("id")),
        )
        .order_by("date", "id")
    )
    return [
        {
            "id": e.id,
            "date": e.date.isoformat(),
            "description": e.description,
            "notes": e.notes,
            "per_day": e.per_day,
            "amount_cents": e.amount_cents,
            "currency": e.currency,
            "original_amount_cents": e.original_amount_cents,
            "original_currency": e.original_currency,
            "rate_used": None if e.rate_used is None else str(e.rate_used),
            "category": labels.get(e.category_id, ""),
            "split_type": e.split_type,
            "source": e.source,
            "recurring_rule_id": e.recurring_rule_id,
            "payers": [
                {"member_id": p.member_id, "paid_cents": p.paid_cents} for p in e.payers.all()
            ],
            "splits": [
                {"member_id": s.member_id, "owed_cents": s.owed_cents} for s in e.splits.all()
            ],
            "receipts": _receipts(e, files),
        }
        for e in rows
    ]


def _settlements(group: Group, me: Member) -> list[dict]:
    rows = Settlement.objects.filter(Q(from_member=me) | Q(to_member=me), group=group)
    return [
        {
            "id": s.id,
            "date": s.date.isoformat(),
            "from_member_id": s.from_member_id,
            "to_member_id": s.to_member_id,
            "amount_cents": s.amount_cents,
            "currency": s.currency,
            "notes": s.notes,
            "source": s.source,
        }
        for s in rows.order_by("date", "id")
    ]


def _rule_involves(rule: RecurringRule, me: Member, sharing: list[int], named: list[int]) -> bool:
    if rule.payer_id == me.id:
        return True
    try:
        shares = split_for_preset(
            rule.split_type, rule.amount_cents, sharing, rule.payer_id, rule.split_params, named
        )
    except LedgerError:
        return False
    return shares.get(me.id, 0) > 0


def _rules(
    group: Group, me: Member, sharing: list[int], named: list[int], labels: dict[int, str]
) -> list[dict]:
    rows = RecurringRule.objects.filter(group=group).order_by("id")
    return [
        {
            "id": r.id,
            "description": r.description,
            "amount_cents": r.amount_cents,
            "payer_member_id": r.payer_id,
            "split_type": r.split_type,
            "split_params": r.split_params,
            "category": labels.get(r.category_id, ""),
            "frequency": r.frequency,
            "day_of_month": r.day_of_month,
            "month": r.month,
            "start_date": r.start_date.isoformat(),
            "next_date": r.next_date.isoformat(),
            "end_date": None if r.end_date is None else r.end_date.isoformat(),
            "paused": r.paused,
        }
        for r in rows
        if _rule_involves(r, me, sharing, named)
    ]


def _budgets(group: Group, profile: Profile, labels: dict[int, str]) -> list[dict]:
    """The whole group's and my own; never another person's, also when they share it (071)."""
    rows = (
        Budget.objects.filter(group=group)
        .filter(Q(owner=None) | Q(owner=profile))
        .prefetch_related(Prefetch("limits", queryset=BudgetLimit.objects.order_by("valid_from")))
        .order_by("id")
    )
    return [
        {
            "category": labels.get(b.category_id, ""),
            "period": b.period,
            "personal": b.owner_id is not None,
            "visible_to_others": b.visible_to_others,
            "limits": [
                {
                    "valid_from": lim.valid_from.isoformat(),
                    "amount_cents": lim.amount_cents,
                    "carry_over": lim.carry_over,
                }
                for lim in b.limits.all()
            ],
        }
        for b in rows
    ]


def _trip(group: Group, profile: Profile) -> dict:
    """The dates, the whole group's budget and my own; never another person's (081)."""
    rows = TripBudget.objects.filter(group=group).filter(Q(owner=None) | Q(owner=profile))
    return {
        "start_date": group.trip_start.isoformat() if group.trip_start else None,
        "end_date": group.trip_end.isoformat() if group.trip_end else None,
        "budgets": [
            {
                "amount_cents": b.amount_cents,
                "personal": b.owner_id is not None,
                "visible_to_others": b.visible_to_others,
            }
            for b in rows.order_by("id")
        ],
    }


def _group_part(
    group: Group, me: Member, profile: Profile, labels: dict[int, str], files: dict[str, Path]
) -> dict:
    from pantry.services import meals, pantry, receipt_reading, shopping
    from pantry.services.state import products_of

    members = list(Member.objects.filter(group=group).order_by("id").values("id", "display_name"))
    sharing, named = sharing_ids(group), [m["id"] for m in members]
    products = products_of(group)
    return {
        "id": group.id,
        "name": group.name,
        "currency": group.currency,
        "created_at": group.created_at.isoformat(),
        "is_main": group.id == profile.main_group_id,
        "my_member_id": me.id,
        "members": members,
        "expenses": _expenses(group, me, labels, files),
        "settlements": _settlements(group, me),
        "recurring_rules": _rules(group, me, sharing, named, labels),
        "budgets": _budgets(group, profile, labels),
        "trip": _trip(group, profile),
        # 093: everybody's; no table says who added or ticked a row.
        "shopping_list": shopping.export(group, products),
        "pantry": pantry.export(group, products),  # 094
        "receipt_names": receipt_reading.export(group),  # 095: names somebody corrected
        "meals": meals.export(group),  # 096: food rules, favourites and the plan
    }


class _Buffer:
    """What the ZIP writer wrote since the last `take`; it cannot seek, so nothing is kept."""

    def __init__(self) -> None:
        self.parts: list[bytes] = []

    def write(self, data) -> int:
        self.parts.append(bytes(data))
        return len(data)

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        data = b"".join(self.parts)
        self.parts.clear()
        return data


def iter_zip(profile: Profile) -> Iterator[bytes]:
    """The whole file, a piece at a time: never more than one group's rows or CHUNK in memory."""
    buffer = _Buffer()
    files: dict[str, Path] = {}
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        with archive.open(JSON_NAME, "w") as entry:
            for text in iter_json(profile, files):
                entry.write(text.encode())
                yield buffer.take()
        for name, path in files.items():
            with path.open("rb") as source, archive.open(name, "w") as entry:
                while chunk := source.read(CHUNK):
                    entry.write(chunk)
                    yield buffer.take()
    yield buffer.take()


def iter_json(profile: Profile, files: dict[str, Path]) -> Iterator[str]:
    """Valid JSON once joined. Groups are the ones holding a member with my profile."""
    labels = _labels()
    head = {"format": FORMAT, "exported_at": timezone.now().isoformat()}
    yield json.dumps(head)[:-1]
    yield ', "profile": ' + json.dumps(_profile_part(profile)) + ', "groups": ['
    mine = Member.objects.filter(profile=profile).select_related("group").order_by("group_id")
    for i, me in enumerate(mine):
        yield ("" if i == 0 else ", ") + json.dumps(
            _group_part(me.group, me, profile, labels, files)
        )
    yield "]}"
