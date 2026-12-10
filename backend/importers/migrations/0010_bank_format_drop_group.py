from django.db import migrations, models


class Migration(migrations.Migration):
    """060: a format no longer belongs to a group. Reverse re-adds both columns empty."""

    dependencies = [("importers", "0009_bank_formats_backfill")]

    operations = [
        migrations.RemoveField(model_name="bankformat", name="group"),
        migrations.RemoveField(model_name="bankformat", name="created_by"),
        migrations.AddConstraint(
            model_name="bankformat",
            constraint=models.CheckConstraint(
                condition=models.Q(("owner__isnull", False))
                | models.Q(("deleted_at__isnull", False)),
                name="bankformat_live_has_owner",
            ),
        ),
    ]


