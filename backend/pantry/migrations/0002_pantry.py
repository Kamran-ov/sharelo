import django.db.models.deletion
import django.db.models.manager
from django.db import migrations, models

SECTIONS = [
    ("produce", "Produce"),
    ("bakery", "Bakery"),
    ("dairy", "Dairy"),
    ("meat", "Meat"),
    ("frozen", "Frozen"),
    ("dry", "Dry"),
    ("snacks", "Snacks"),
    ("drinks", "Drinks"),
    ("household", "Household"),
    ("care", "Care"),
    ("baby", "Baby"),
    ("other", "Other"),
]
PLACES = [("fridge", "Fridge"), ("freezer", "Freezer"), ("cupboard", "Cupboard")]
UNITS = [("g", "Gram"), ("ml", "Millilitre"), ("piece", "Piece")]


class Migration(migrations.Migration):
    """094. The sections of 093 stay: the table is renamed and gets columns."""

    dependencies = [
        ("ledger", "0027_pantry_switch"),
        ("pantry", "0001_shopping_list"),
    ]

    operations = [
        migrations.RenameModel(old_name="ProductSection", new_name="Product"),
        migrations.AlterField(
            model_name="product",
            name="section",
            field=models.CharField(blank=True, choices=SECTIONS, default="", max_length=10),
        ),
        migrations.AddField(
            model_name="product",
            name="name",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="product",
            name="food",
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="product",
            name="place",
            field=models.CharField(blank=True, choices=PLACES, default="", max_length=8),
        ),
        migrations.AddField(
            model_name="product",
            name="always_have",
            field=models.BooleanField(default=False),
        ),
        migrations.CreateModel(
            name="PantryItem",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("uid", models.UUIDField(unique=True)),
                ("name", models.CharField(max_length=100)),
                ("name_key", models.CharField(max_length=400)),
                ("amount_milli", models.IntegerField(blank=True, null=True)),
                (
                    "unit",
                    models.CharField(blank=True, choices=UNITS, default="", max_length=5),
                ),
                ("little", models.BooleanField(default=False)),
                ("place", models.CharField(choices=PLACES, max_length=8)),
                ("best_before", models.DateField(blank=True, null=True)),
                ("since", models.DateField()),
                ("opened_on", models.DateField(blank=True, null=True)),
                ("touched_on", models.DateField(blank=True, null=True)),
                ("listed", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("used_up_at", models.DateTimeField(blank=True, null=True)),
                ("deleted_at", models.DateTimeField(blank=True, null=True)),
                (
                    "group",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="ledger.group",
                    ),
                ),
            ],
            options={
                "base_manager_name": "all_objects",
                "indexes": [
                    models.Index(
                        condition=models.Q(
                            ("deleted_at__isnull", True), ("used_up_at__isnull", True)
                        ),
                        fields=["group", "id"],
                        name="pantryitem_at_home",
                    )
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(("amount_milli__isnull", True), ("unit", "")),
                            models.Q(
                                ("amount_milli__gt", 0),
                                ("amount_milli__isnull", False),
                                ("amount_milli__lte", 999999999),
                                ("unit__in", ["g", "ml", "piece"]),
                            ),
                            _connector="OR",
                        ),
                        name="pantryitem_amount_has_a_unit",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("name_key", ""), _negated=True),
                        name="pantryitem_key_not_empty",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("little", False), ("amount_milli__isnull", True), _connector="OR"
                        ),
                        name="pantryitem_little_has_no_amount",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("place__in", ["fridge", "freezer", "cupboard"])),
                        name="pantryitem_known_place",
                    ),
                ],
            },
            managers=[
                ("objects", django.db.models.manager.Manager()),
                ("all_objects", django.db.models.manager.Manager()),
            ],
        ),
        migrations.AddField(
            model_name="shoppingitem",
            name="arrived_in",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="pantry.pantryitem",
            ),
        ),
    ]
