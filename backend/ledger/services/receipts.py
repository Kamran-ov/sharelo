"""Receipt photos and PDFs of an expense (070, ADR 028).

The row says what there is, the file in RECEIPTS_DIR holds the bytes. A file is written before its
row and removed before its row, so whatever stops half-way leaves a file nobody names, never a
row without its file. Files nobody names are counted (`unknown_files`) and never removed: with a
wrong or empty database that would be all of them.
"""

import contextlib
import datetime
import fcntl
import hashlib
import logging
import os
import re
import shutil
import unicodedata
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from accounts.models import Profile
from accounts.services import limits
from accounts.services.access import require_confirmed
from ledger.errors import LedgerError
from ledger.models import Expense, Group, Receipt, ReceiptKind
from ledger.services import receipt_images

log = logging.getLogger(__name__)

MAX_PER_EXPENSE = 5
MAX_FILE_BYTES = 10 * 1024 * 1024
# The multipart wrapping around the file: sharelo/headers.py allows this route the sum.
MULTIPART_BYTES = 64 * 1024
KEEP_DELETED = datetime.timedelta(days=30)
# The database is on the same disk, and a full disk stops the whole app.
MIN_FREE_BYTES = 2 * 1024**3
FILE_NAME = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\.(jpg|pdf)")
LOCK = ".lock"


def folder() -> Path:
    settings.RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
    return settings.RECEIPTS_DIR


def path_of(receipt: Receipt) -> Path:
    return settings.RECEIPTS_DIR / receipt.file_name


# ---- adding and removing ----


def add_receipt(
    group: Group,
    expense_id: int,
    upload: BinaryIO,
    size: int,
    upload_id: uuid.UUID,
    acting: Profile | None = None,
) -> tuple[Receipt, bool]:
    """The stored receipt, and whether it is new. The same `upload_id` again on this expense is
    the answer that got lost: the first receipt, no second copy. `acting`: the account that adds
    it, None for a guest (084)."""
    known = _known(group, expense_id, upload_id)
    if known is not None:
        return known, False
    if acting is not None:
        require_confirmed(acting)
    _check_room(expense_id)
    if size > MAX_FILE_BYTES:
        raise LedgerError("file_too_large", "The file is larger than 10 MB.", status=413)
    if shutil.disk_usage(folder()).free < MIN_FREE_BYTES:
        log.error("receipt refused: less than %d bytes free", MIN_FREE_BYTES)
        raise LedgerError("storage_full", "There is no room for files on the server right now.")

    kind = receipt_images.kind_of(upload)
    width = height = None
    if kind == ReceiptKind.PHOTO:
        data, width, height = receipt_images.clean_photo(upload)
    else:
        upload.seek(0)
        data = upload.read()
    # As stored: a photo is redrawn and much smaller than what was sent.
    who = limits.whom(group, acting)
    limits.check_receipts(who, len(data))
    name = f"{uuid.uuid4()}.{'jpg' if kind == ReceiptKind.PHOTO else 'pdf'}"
    _write(folder() / name, data)
    try:
        with transaction.atomic():
            # The lock counts: two uploads at once must not make six.
            live = Expense.objects.select_for_update().filter(group=group, pk=expense_id)
            if live.first() is None:
                raise LedgerError("not_found")
            row = _known(group, expense_id, upload_id)
            if row is None:
                _check_room(expense_id)
                row = Receipt.objects.create(
                    expense_id=expense_id,
                    kind=kind,
                    file_name=name,
                    bytes=len(data),
                    sha256=hashlib.sha256(data).hexdigest(),
                    width=width,
                    height=height,
                    upload_id=upload_id,
                    counts_for=who.profile,
                )
    except BaseException:
        (folder() / name).unlink(missing_ok=True)
        raise
    if row.file_name != name:
        (folder() / name).unlink(missing_ok=True)
        return row, False
    return row, True


def _known(group: Group, expense_id: int, upload_id: uuid.UUID) -> Receipt | None:
    return Receipt.objects.filter(
        expense__group=group,
        expense__deleted_at__isnull=True,
        expense_id=expense_id,
        upload_id=upload_id,
    ).first()


def _check_room(expense_id: int) -> None:
    if Receipt.objects.filter(expense_id=expense_id).count() >= MAX_PER_EXPENSE:
        raise LedgerError(
            "too_many_receipts", f"An expense can have {MAX_PER_EXPENSE} receipts at most."
        )


def _write(target: Path, data: bytes) -> None:
    partial = target.with_name(f".{target.name}.partial")
    try:
        with partial.open("wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        partial.rename(target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


def get_receipt(expense: Expense, public_id: uuid.UUID) -> Receipt:
    row = Receipt.objects.filter(expense=expense, public_id=public_id).first()
    if row is None:
        raise LedgerError("not_found")
    return row


def remove_receipt(receipt: Receipt) -> None:
    receipt.deleted_at = timezone.now()
    receipt.save(update_fields=["deleted_at"])


# ---- reading ----


def open_file(receipt: Receipt) -> BinaryIO:
    try:
        return path_of(receipt).open("rb")
    except FileNotFoundError:
        log.error("receipt %d: its file is missing", receipt.pk)
        raise LedgerError("receipt_file_missing", "The file is missing on the server.") from None


def download_name(expense: Expense, receipt: Receipt) -> str:
    """`2026-12-25-mercato-1.jpg`: ASCII, nothing a header or a file system could trip over."""
    plain = unicodedata.normalize("NFKD", expense.description).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:40].strip("-") or "expense"
    before = Receipt.objects.filter(expense=expense, pk__lte=receipt.pk).count()
    return f"{expense.date}-{words}-{before}{Path(receipt.file_name).suffix}"


@dataclass(frozen=True)
class Storage:
    files: int
    bytes: int
    deleted_bytes: int  # still on the disk, erased within 30 days


def storage(group: Group) -> Storage:
    live = Q(deleted_at__isnull=True, expense__deleted_at__isnull=True)
    found = Receipt.all_objects.filter(expense__group=group).aggregate(
        files=Count("id", filter=live), live=Sum("bytes", filter=live), all=Sum("bytes")
    )
    used = found["live"] or 0
    return Storage(found["files"], used, (found["all"] or 0) - used)


# ---- erasing ----


@contextlib.contextmanager
def files_lock() -> Iterator[bool]:
    """True when nobody else holds it. backup.sh holds the same lock from the dump to the last
    copied file, so that no file the dump names is erased in between."""
    with (folder() / LOCK).open("w") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def _due(now: datetime.datetime) -> Q:
    limit = now - KEEP_DELETED
    return Q(expense__isnull=True) | Q(deleted_at__lte=limit) | Q(expense__deleted_at__lte=limit)


def erase_due(now: datetime.datetime) -> int | None:
    """Erase the files deleted 30 days ago, then their rows. None: a backup is running, tomorrow."""
    with files_lock() as mine:
        if not mine:
            return None
        ids = Receipt.all_objects.filter(_due(now)).order_by("pk").values_list("pk", flat=True)
        return sum(_erase(pk, now) for pk in list(ids))


def _erase(pk: int, now: datetime.datetime) -> int:
    with transaction.atomic():
        found = Receipt.all_objects.filter(pk=pk).values_list("expense_id", flat=True).first()
        if found is not None:
            # Bringing the expense back waits here, or was first: then the receipt is not due.
            Expense.all_objects.select_for_update().filter(pk=found).first()
        row = Receipt.all_objects.filter(_due(now), pk=pk).first()
        if row is None:
            return 0
        path_of(row).unlink(missing_ok=True)
        row.delete()
        return 1


def unknown_files() -> int:
    """Files no row names. For the operator page; nothing removes them."""
    names = {p.name for p in folder().iterdir() if FILE_NAME.fullmatch(p.name)}
    return len(names - set(Receipt.all_objects.values_list("file_name", flat=True)))
