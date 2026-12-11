"""Stage an uploaded bank file as pending rows. The only writer of PendingBankRow.

Since 060 every file is read with a format the uploader picked from their own (ADR 019); there
are no built-in banks. Nothing here creates an expense: only a decision in review does.
"""

import datetime
import hashlib
from collections import Counter
from dataclasses import dataclass, field
from typing import Protocol

from django.db import transaction
from django.utils import timezone

from importers.banks import formats
from importers.banks.common import BankRow
from importers.models import BankFormat, BankSource, BankUpload, PendingBankRow
from ledger.errors import LedgerError
from ledger.models import Group, ImportBatch, Member

MAX_BYTES = 2 * 1024 * 1024


class UploadedFile(Protocol):
    name: str
    size: int

    def read(self) -> bytes: ...


@dataclass
class Parsed:
    rows: list[BankRow]
    ignored: int
    skipped: dict[str, int]
    file_sha256: str = ""
    before_start: int = 0


@dataclass
class StageResult:
    batch: ImportBatch
    format: BankFormat
    created: int
    duplicate: int  # rows whose id this group already holds: nothing new, said so (060)
    ignored: int
    skipped: dict[str, int] = field(default_factory=dict)
    before_start: int = 0


@dataclass
class DryRun:
    format: BankFormat
    rows_seen: int
    ignored: int
    would_create: int
    would_skip: int
    skipped: dict[str, int] = field(default_factory=dict)
    cents_by_currency: dict[str, int] = field(default_factory=dict)
    rows_by_currency: dict[str, int] = field(default_factory=dict)
    money_in: int = 0
    before_start: int = 0
    already_uploaded_on: datetime.date | None = None


def read_upload(file: UploadedFile) -> bytes:
    """The one size check for every bank upload route (staging and the format routes)."""
    if file.size > MAX_BYTES:
        raise LedgerError("file_too_large", f"{file.size} bytes; the limit is {MAX_BYTES}")
    return file.read()


def _check(group: Group, member: Member, fmt: BankFormat) -> None:
    if member.group_id != group.id:
        raise LedgerError("member_not_in_group", "the uploader must belong to the group")
    if member.profile_id is None:
        raise LedgerError("profile_required", "create an account to import bank files")
    # A format is its owner's alone (060): anyone else's id reads as unknown.
    if fmt.owner_id != member.profile_id or fmt.deleted_at is not None:
        raise LedgerError("not_found")


def parse_file(
    group: Group, fmt: BankFormat, file: UploadedFile, from_date: datetime.date | None = None
) -> Parsed:
    """Read and parse with the picked format. Every refusal happens here, before any write.

    Ids are computed over the whole file before `from_date` drops older rows, so the start date
    can never shift an id.
    """
    data = read_upload(file)
    result = formats.parse_for_import(fmt, data, group.currency)
    kept = [r for r in result.rows if from_date is None or r.date >= from_date]
    return Parsed(
        kept,
        ignored=result.ignored,
        skipped=result.skipped,
        file_sha256=hashlib.sha256(data).hexdigest(),
        before_start=len(result.rows) - len(kept),
    )


def _earlier_uploads(group: Group, parsed: Parsed) -> list[ImportBatch]:
    return list(
        ImportBatch.objects.filter(
            group=group, source__in=BankSource.values, file_sha256=parsed.file_sha256
        ).order_by("started_at", "id")
    )


def _covers(earlier: ImportBatch, from_date: datetime.date | None) -> bool:
    """True when the earlier upload of these bytes already staged everything this one could."""
    return earlier.from_date is None or (from_date is not None and from_date >= earlier.from_date)


def _day_text(moment: datetime.datetime) -> str:
    day = timezone.localtime(moment).date()
    text = f"{day.day} {day.strftime('%b')}"
    return text if day.year == timezone.localdate().year else f"{text} {day.year}"


def dry_run(
    group: Group,
    member: Member,
    fmt: BankFormat,
    file: UploadedFile,
    from_date: datetime.date | None = None,
) -> DryRun:
    """Never refuses on the file hash: a production check dry-runs files already uploaded."""
    _check(group, member, fmt)
    parsed = parse_file(group, fmt, file, from_date)
    earlier = next(iter(_earlier_uploads(group, parsed)), None)
    ids = {r.external_id for r in parsed.rows}
    existing = set(
        PendingBankRow.objects.filter(
            group=group, source=BankSource.BANK, external_id__in=ids
        ).values_list("external_id", flat=True)
    )
    would_create = len(ids - existing)
    cents: Counter[str] = Counter()
    count: Counter[str] = Counter()
    for r in parsed.rows:
        if r.direction == "out":
            cents[r.currency] += r.amount_cents
            count[r.currency] += 1
    return DryRun(
        format=fmt,
        rows_seen=len(parsed.rows),
        ignored=parsed.ignored,
        would_create=would_create,
        would_skip=len(parsed.rows) - would_create,
        skipped=parsed.skipped,
        cents_by_currency=dict(cents),
        rows_by_currency=dict(count),
        money_in=sum(1 for r in parsed.rows if r.direction == "in"),
        before_start=parsed.before_start,
        already_uploaded_on=timezone.localtime(earlier.started_at).date() if earlier else None,
    )


def stage_bank_file(
    group: Group,
    member: Member,
    fmt: BankFormat,
    file: UploadedFile,
    from_date: datetime.date | None = None,
) -> StageResult:
    _check(group, member, fmt)
    parsed = parse_file(group, fmt, file, from_date)
    # UX only, no lock: two identical uploads racing both pass, and the unique constraint then
    # skips every row of the second one.
    earlier = next((b for b in _earlier_uploads(group, parsed) if _covers(b, from_date)), None)
    if earlier is not None:
        raise LedgerError(
            "file_already_uploaded",
            f"This file was already uploaded on {_day_text(earlier.started_at)}",
        )
    with transaction.atomic():
        batch = ImportBatch.objects.create(
            group=group,
            source=BankSource.BANK,
            label=(file.name or "")[:200],
            file_sha256=parsed.file_sha256,
            from_date=from_date,
        )
        # No lookup first: the unique constraint is the only duplicate guard, so a concurrent
        # upload of the same file and in-file repeats are both absorbed by ON CONFLICT.
        PendingBankRow.objects.bulk_create(
            [
                PendingBankRow(
                    group=group,
                    uploaded_by=member,
                    source=BankSource.BANK,
                    import_batch=batch,
                    date=r.date,
                    amount_cents=r.amount_cents,
                    currency=r.currency,
                    description=r.description,
                    merchant=r.merchant,
                    external_id=r.external_id,
                    raw=r.raw,
                    direction=r.direction,
                    hints=[{"column": c, "value": v} for c, v in r.hints],
                )
                # Sorted, so two overlapping uploads lock conflicting rows in the same order and
                # can never deadlock each other (038).
                for r in sorted(parsed.rows, key=lambda r: r.external_id)
            ],
            ignore_conflicts=True,
        )
        created = batch.bank_rows.count()
        batch.rows_seen = len(parsed.rows)
        batch.rows_created = created
        batch.rows_skipped = batch.rows_seen - created
        batch.finished_at = timezone.now()
        batch.save()
        BankUpload.objects.create(group=group, batch=batch, format=fmt, skipped=parsed.skipped)
        formats.touch(fmt)
    return StageResult(
        batch,
        fmt,
        created=created,
        duplicate=len(parsed.rows) - created,
        ignored=parsed.ignored,
        skipped=parsed.skipped,
        before_start=parsed.before_start,
    )
