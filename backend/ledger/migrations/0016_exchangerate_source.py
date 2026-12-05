from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("ledger", "0015_importbatch_splitwise_group_id"),
    ]

    operations = [
        # Every row before 049 came from the ECB; the default only labels them and is then
        # dropped so every writer names its source.
        migrations.AddField(
            model_name="exchangerate",
            name="source",
            field=models.CharField(
                choices=[("ecb", "Ecb"), ("secondary", "Secondary"), ("manual", "Manual")],
                default="ecb",
                max_length=10,
            ),
            preserve_default=False,
        ),
    ]
