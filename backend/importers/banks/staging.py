"""Stage an uploaded bank file as pending rows. The only writer of PendingBankRow."""

import datetime
import hashlib
from collections import Counter
from dataclasses import dataclass, field
from typing import Protocol

from django.db import transaction
from django.utils import timezone

from importers.banks import formats, revolut, wise
from importers.banks.common import REVOLUT, WISE, BankRow, canonical_lines, detect, read_csv
from importers.models import BankFormat, BankSource, PendingBankRow
from ledger.errors import LedgerError
from ledger.models import Group, ImportBatch, Member

MAX_BYTES = 2 * 1024 * 1024
PARSERS = {REVOLUT: revolut.parse, WISE: wise.parse}


class UploadedFile(Protocol):
    name: str
    size: int

    def read(self) -> bytes: ...


@dataclass
class Parsed:
    source: str
    rows: list[BankRow]
    ignored: int
    file_sha256: str = ""
    before_start: int = 0
    format: BankFormat | None = None  # the user-mapped format that read the file (042)


@dataclass
class StageResult:
    batch: ImportBatch
    ignored: int
    before_start: int = 0
    format: BankFormat | None = None


@dataclass
class DryRun:
    source: str
    rows_seen: int
    ignored: int
    would_create: int
    would_skip: int
    cents_by_currency: dict[str, int] = field(default_factory=dict)
    rows_by_currency: dict[str, int] = field(default_factory=dict)
    kind_counts: dict[str, int] = field(default_factory=dict)
    before_start: int = 0
    already_uploaded_on: datetime.date | None = None
    format: BankFormat | None = None


def read_upload(file: UploadedFile) -> bytes:
    """The one size check for every bank upload route (staging and the 042 format routes)."""
    if file.size > MAX_BYTES:
        raise LedgerError("file_too_large", f"{file.size} bytes; the limit is {MAX_BYTES}")
    return file.read()


def _builtin(data: bytes) -> tuple[str, list[BankRow], int] | str:
    """Revolut/Wise exactly as before 042 (ids frozen, ADR 002); the refusal text otherwise."""
    try:
        header, lines = read_csv(data)
        source = detect(header)
    except LedgerError as exc:
        return exc.message
    rows = PARSERS[source](canonical_lines(source, header, lines))
    return source, rows, len(lines) - len(rows)


def parse_file(group: Group, file: UploadedFile, from_date: datetime.date | None = None) -> Parsed:
    """Read, detect, parse. Every refusal happens here, before anything is written.

    Order (ADR 011): Revolut/Wise → a recognised format of this group → a near match
    (`bank_format_changed`) → `unknown_bank_format`, which opens the wizard.
    Ids are computed over the whole file before `from_date` drops older rows, so the start date
    can never shift an id.
    """
    data = read_upload(file)
    fmt: BankFormat | None = None
    builtin = _builtin(data)
    if isinstance(builtin, tuple):
        source, rows, ignored = builtin
    else:
        found = formats.recognise(group, data)
        if found is None:
            formats.near_match(group, data)
            raise LedgerError("unknown_bank_format", f"We don't know this bank yet ({builtin})")
        result = formats.parse_recognised(group, found)
        source, rows, ignored, fmt = BankSource.BANK, result.rows, result.ignored, found.format
    kept = [r for r in rows if from_date is None or r.date >= from_date]
    return Parsed(
        source,
        kept,
        ignored=ignored,
        file_sha256=hashlib.sha256(data).hexdigest(),
        before_start=len(rows) - len(kept),
        format=fmt,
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


def _check_member(group: Group, member: Member) -> None:
    if member.group_id != group.id:
        raise LedgerError("member_not_in_group", "the uploader must belong to the group")


def dry_run(
    group: Group, member: Member, file: UploadedFile, from_date: datetime.date | None = None
) -> DryRun:
    """Never refuses on the file hash: a production check dry-runs files already uploaded."""
    _check_member(group, member)
    parsed = parse_file(group, file, from_date)
    earlier = next(iter(_earlier_uploads(group, parsed)), None)
    ids = {r.external_id for r in parsed.rows}
    existing = set(
        PendingBankRow.objects.filter(
            group=group, source=parsed.source, external_id__in=ids
        ).values_list("external_id", flat=True)
    )
    # Same definition as the real path: an id repeated within the file is created once, and
    # every other occurrence counts as skipped.
    would_create = len(ids - existing)
    cents: Counter[str] = Counter()
    count: Counter[str] = Counter()
    for r in parsed.rows:
        cents[r.currency] += r.amount_cents
        count[r.currency] += 1
    return DryRun(
        source=parsed.source,
        rows_seen=len(parsed.rows),
        ignored=parsed.ignored,
        would_create=would_create,
        would_skip=len(parsed.rows) - would_create,
        cents_by_currency=dict(cents),
        rows_by_currency=dict(count),
        kind_counts=dict(Counter(r.kind or "-" for r in parsed.rows)),
        before_start=parsed.before_start,
        already_uploaded_on=timezone.localtime(earlier.started_at).date() if earlier else None,
        format=parsed.format,
    )


def stage_bank_file(
    group: Group, member: Member, file: UploadedFile, from_date: datetime.date | None = None
) -> StageResult:
    _check_member(group, member)
    parsed = parse_file(group, file, from_date)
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
            source=parsed.source,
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
                    source=parsed.source,
                    import_batch=batch,
                    date=r.date,
                    amount_cents=r.amount_cents,
                    currency=r.currency,
                    description=r.description,
                    merchant=r.merchant,
                    external_id=r.external_id,
                    raw=r.raw,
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
        if parsed.format is not None:
            formats.touch(parsed.format)
    return StageResult(batch, parsed.ignored, parsed.before_start, parsed.format)
