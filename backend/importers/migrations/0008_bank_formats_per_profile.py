import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """060: formats move from the group to the profile (backfilled in 0009), money-in rows,
    hints, and which format read each batch."""

    dependencies = [
        ("accounts", "0008_email_change"),
        ("ledger", "0018_household_categories"),
        ("importers", "0007_splitwise_person_map"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="bankformat", name="uniq_live_bankformat_fingerprint"
        ),
        migrations.AddField(
            model_name="bankformat",
            name="owner",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="bank_formats",
                to="accounts.profile",
            ),
        ),
        migrations.AddField(
            model_name="bankformat",
            name="file_type",
            field=models.CharField(
                choices=[("csv", "CSV"), ("xlsx", "XLSX")], default="csv", max_length=4
            ),
        ),
        migrations.AlterField(
            model_name="bankformat",
            name="group",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="ledger.group",
            ),
        ),
        migrations.AlterField(
            model_name="bankformat",
            name="created_by",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="ledger.member",
            ),
        ),
        migrations.AddField(
            model_name="pendingbankrow",
            name="direction",
            field=models.CharField(
                choices=[("out", "Out"), ("in", "In")], default="out", max_length=3
            ),
        ),
        migrations.AddField(
            model_name="pendingbankrow",
            name="hints",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddConstraint(
            model_name="pendingbankrow",
            constraint=models.CheckConstraint(
                condition=models.Q(("direction__in", ["out", "in"])),
                name="bankrow_direction_valid",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="pendingbankrow", name="uniq_bankrow_linked_expense"
        ),
        migrations.AddConstraint(
            model_name="pendingbankrow",
            constraint=models.UniqueConstraint(
                condition=models.Q(("direction", "out"), ("status", "linked")),
                fields=("expense",),
                name="uniq_bankrow_linked_expense",
            ),
        ),
        migrations.CreateModel(
            name="BankUpload",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("skipped", models.JSONField(blank=True, default=dict)),
                (
                    "batch",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="bank_upload",
                        to="ledger.importbatch",
                    ),
                ),
                (
                    "format",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="uploads",
                        to="importers.bankformat",
                    ),
                ),
                (
                    "group",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="ledger.group",
                    ),
                ),
            ],
        ),
    ]
