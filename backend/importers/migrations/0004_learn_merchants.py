"""Backfill merchant memory (030) from bank rows decided before this release.

Replays every Shared/Personal row with a live expense, oldest first, exactly as
`ledger.services.merchants.learn` would, and links each row to the memory it fed so a later
Undo relearns from it. Only the pure `merchant_key` is imported; models are the historical ones.
Reverse is a no-op: 0003's reverse drops the link columns and ledger/0011's drops the table.
"""

from django.db import migrations

from ledger.services.merchants import merchant_key


def _row_text(row) -> str:
    return " ".join(row.merchant.split()) or " ".join(row.description.split())


def learn_from_decided_rows(apps, schema_editor):
    PendingBankRow = apps.get_model("importers", "PendingBankRow")
    MerchantMemory = apps.get_model("ledger", "MerchantMemory")
    rows = (
        PendingBankRow.objects.filter(
            status__in=["shared", "personal"],
            expense__isnull=False,
            expense__deleted_at__isnull=True,
        )
        .select_related("expense")
        .order_by("expense__updated_at", "id")
    )
    memories: dict[tuple[int, str], object] = {}
    for row in rows:
        expense = row.expense
        key = (row.group_id, merchant_key(_row_text(row)))
        memory = memories.get(key)
        if memory is None:
            memory = MerchantMemory(group_id=row.group_id, merchant_key=key[1], times_used=0)
            memories[key] = memory
        memory.description = expense.description[:300]
        memory.category_id = expense.category_id
        memory.preset = row.split_preset
        memory.params = row.split_params
        memory.times_used += 1
        memory.last_used_at = expense.updated_at
        memory.save()
        row.merchant_memory_id = memory.pk
        row.decided_at = expense.updated_at
        row.save(update_fields=["merchant_memory", "decided_at"])


class Migration(migrations.Migration):
    dependencies = [
        ("importers", "0003_bankrow_merchant_memory"),
        ("ledger", "0011_merchantmemory"),
    ]

    operations = [migrations.RunPython(learn_from_decided_rows, migrations.RunPython.noop)]
