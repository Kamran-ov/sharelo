import re

from django.db import migrations, models

# The label `importer._write` has written since 019: "splitwise group <id> <name>".
LABEL = re.compile(r"^splitwise group (\d+) ")


def backfill(apps, schema_editor):
    ImportBatch = apps.get_model("ledger", "ImportBatch")
    for batch in ImportBatch.objects.filter(source="splitwise", splitwise_group_id__isnull=True):
        match = LABEL.match(batch.label)
        if match:
            batch.splitwise_group_id = int(match.group(1))
            batch.save(update_fields=["splitwise_group_id"])


class Migration(migrations.Migration):
    dependencies = [("ledger", "0014_source_bank")]

    operations = [
        migrations.AddField(
            model_name="importbatch",
            name="splitwise_group_id",
            field=models.BigIntegerField(blank=True, null=True),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
