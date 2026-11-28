import django.contrib.postgres.indexes
from django.contrib.postgres.operations import TrigramExtension, UnaccentExtension
from django.db import migrations, models

import ledger.search

# Every name inside both functions is schema-qualified: pg_restore runs with search_path = ''
# and rebuilds expense_search_trgm by calling them, so an unqualified inner name fails the
# restore ("function does not exist"). The two-argument unaccent with a qualified dictionary is
# what makes the wrapper safe to declare IMMUTABLE (plain unaccent(text) is STABLE).
FUNCTIONS = """
CREATE FUNCTION public.sharelo_fold(text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
AS $$ SELECT pg_catalog.lower(public.unaccent('public.unaccent'::regdictionary, $1)) $$;

CREATE FUNCTION public.sharelo_search_text(text, text, text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$ SELECT public.sharelo_fold(
    coalesce($1, '') OPERATOR(pg_catalog.||) ' '
    OPERATOR(pg_catalog.||) coalesce($2, '') OPERATOR(pg_catalog.||) ' '
    OPERATOR(pg_catalog.||) coalesce($3, '')
) $$;
"""

DROP_FUNCTIONS = """
DROP FUNCTION public.sharelo_search_text(text, text, text);
DROP FUNCTION public.sharelo_fold(text);
"""

SEARCH_INDEX = """
CREATE INDEX expense_search_trgm ON ledger_expense USING gin
    ((public.sharelo_search_text(description, notes, merchant_key)) public.gin_trgm_ops);
"""
DROP_SEARCH_INDEX = "DROP INDEX expense_search_trgm;"

BATCH = 2000


def backfill_merchant_keys(apps, schema_editor):
    # Trap: this uses the live merchant_key. If that function ever changes, add a new
    # migration that re-keys both Expense and MerchantMemory; never edit this one.
    from ledger.services.merchants import merchant_key

    Expense = apps.get_model("ledger", "Expense")
    rows = Expense._base_manager.only("id", "description").order_by("id")
    batch = []
    for expense in rows.iterator(chunk_size=BATCH):
        expense.merchant_key = merchant_key(expense.description)
        batch.append(expense)
        if len(batch) == BATCH:
            Expense._base_manager.bulk_update(batch, ["merchant_key"])
            batch = []
    if batch:
        Expense._base_manager.bulk_update(batch, ["merchant_key"])


class Migration(migrations.Migration):
    dependencies = [
        ("ledger", "0011_merchantmemory"),
    ]

    operations = [
        UnaccentExtension(),
        TrigramExtension(),
        migrations.RunSQL(FUNCTIONS, DROP_FUNCTIONS),
        migrations.AddField(
            model_name="expense",
            name="merchant_key",
            field=models.CharField(blank=True, default="", max_length=300),
        ),
        migrations.RunPython(backfill_merchant_keys, migrations.RunPython.noop),
        # Django renders OpClass(Func) as "(f(...) gin_trgm_ops)", which Postgres refuses; the
        # SQL is written by hand, the state keeps the model's index.
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(SEARCH_INDEX, DROP_SEARCH_INDEX)],
            state_operations=[
                migrations.AddIndex(
                    model_name="expense",
                    index=django.contrib.postgres.indexes.GinIndex(
                        django.contrib.postgres.indexes.OpClass(
                            ledger.search.SearchText(), name="gin_trgm_ops"
                        ),
                        name="expense_search_trgm",
                    ),
                )
            ],
        ),
        migrations.AddIndex(
            model_name="expense",
            index=models.Index(fields=["group", "merchant_key"], name="expense_group_merchant"),
        ),
    ]
