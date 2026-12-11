"""060 backfill: each group format becomes its creator's (or, for a guest's, its last uploader's);
mappings gain the 060 keys with their pre-060 meaning; batches remember the format that read them.

Rows already imported, their ids and their expenses are not touched (spec 060 §1).
"""

from django.db import migrations
from django.utils import timezone

NEW_KEYS = {
    "file_type": "csv",
    "sheet": None,
    "hint_columns": [],
    "status": None,
    "money_in": False,
    "fee_column": None,
}


def _format_pk(external_id: str) -> int | None:
    # `bk:<pk>:<sha>` / `bkref:<pk>:<ref>` (ADR 010).
    prefix, _, rest = external_id.partition(":")
    if prefix not in ("bk", "bkref"):
        return None
    pk, sep, _ = rest.partition(":")
    return int(pk) if sep and pk.isdigit() else None


def forwards(apps, schema_editor):
    BankFormat = apps.get_model("importers", "BankFormat")
    BankUpload = apps.get_model("importers", "BankUpload")
    PendingBankRow = apps.get_model("importers", "PendingBankRow")
    ImportBatch = apps.get_model("ledger", "ImportBatch")

    bank_rows = list(
        PendingBankRow.objects.filter(source="bank")
        .select_related("uploaded_by")
        .order_by("-created_at", "-id")
        .values_list("external_id", "uploaded_by__profile_id", "import_batch_id")
    )
    last_uploader: dict[int, int] = {}
    formats_by_batch: dict[int, set[int]] = {}
    for external_id, profile_id, batch_id in bank_rows:
        pk = _format_pk(external_id)
        if pk is None:
            continue
        formats_by_batch.setdefault(batch_id, set()).add(pk)
        if profile_id is not None:
            last_uploader.setdefault(pk, profile_id)  # newest first

    now = timezone.now()
    for fmt in BankFormat.objects.all().select_related("created_by"):
        owner = fmt.created_by.profile_id if fmt.created_by_id else None
        owner = owner or last_uploader.get(fmt.pk)
        mapping = dict(fmt.mapping)
        for key, value in NEW_KEYS.items():
            mapping.setdefault(key, value)
        fmt.mapping = mapping
        fmt.file_type = "csv"
        fmt.owner_id = owner
        if owner is None and fmt.deleted_at is None:
            fmt.deleted_at = now  # nobody left who could use or see it; the pk stays reserved
        fmt.save(update_fields=["mapping", "file_type", "owner", "deleted_at"])

    existing = set(BankFormat.objects.values_list("pk", flat=True))
    for batch in ImportBatch.objects.filter(source="bank", pk__in=list(formats_by_batch)):
        pks = formats_by_batch[batch.pk]
        if len(pks) == 1 and next(iter(pks)) in existing:
            BankUpload.objects.get_or_create(
                batch=batch, defaults={"group_id": batch.group_id, "format_id": next(iter(pks))}
            )


class Migration(migrations.Migration):
    dependencies = [("importers", "0008_bank_formats_per_profile")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
