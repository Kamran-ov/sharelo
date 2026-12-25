"""060 migration: group formats become their creator's (or last uploader's), keep their pk and
meaning, and batches remember the format that read them. Rows already imported never change."""

import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from importers.banks import formats, staging
from importers.models import BankFormat, BankUpload, PendingBankRow
from ledger.models import Member
from tests.bank_formats_kit import mapping, read

# Every app whose rows the old world creates: a column added later (accounts 0009, ticket 066) is
# NOT NULL in the database and unknown to the old models.
BEFORE = [
    ("importers", "0007_splitwise_person_map"),
    ("ledger", "0018_household_categories"),
    ("accounts", "0008_email_change"),
]
INTESA = "intesa_dare_avere.csv"

# A pre-060 mapping as 042 stored it (normalised names, no 060 keys).
OLD_MAPPING = {
    "date_column": "data contabile",
    "date_format": "DD/MM/YYYY",
    "amount": {"mode": "debit_credit", "debit": "dare", "credit": "avere"},
    "decimal": ",",
    "thousands": ".",
    "description_columns": ["descrizione"],
    "merchant_column": None,
    "reference_column": None,
    "currency_column": None,
    "encoding": None,
    "delimiter": ";",
}


def _old_world():
    executor = MigrationExecutor(connection)
    executor.migrate(BEFORE)
    apps = executor.loader.project_state(BEFORE).apps
    m = {
        name: apps.get_model(app, name)
        for app, name in [
            ("ledger", "Group"),
            ("ledger", "Member"),
            ("ledger", "ImportBatch"),
            ("accounts", "Profile"),
            ("auth", "User"),
            ("importers", "BankFormat"),
            ("importers", "PendingBankRow"),
        ]
    }
    group = m["Group"].objects.create(name="Home", currency="EUR", share_token="t-home")

    def person(name):
        user = m["User"].objects.create(username=name.lower())
        profile = m["Profile"].objects.create(user=user, display_name=name, main_group=group)
        return m["Member"].objects.create(group=group, display_name=name, profile=profile)

    ann, bea = person("Ann"), person("Bea")
    gus = m["Member"].objects.create(group=group, display_name="Gus")  # a guest

    def fmt(name, creator, letter, deleted=False):
        return m["BankFormat"].objects.create(
            group=group,
            name=name,
            columns=["Data contabile", "Descrizione", "Dare", "Avere"],
            header_fingerprint=letter * 64,
            mapping=dict(OLD_MAPPING),
            created_by=creator,
            deleted_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC) if deleted else None,
        )

    by_ann = fmt("Intesa", ann, "a")
    by_gus_used_by_bea = fmt("Gus bank", gus, "b")
    by_gus_unused = fmt("Gus unused", gus, "c")
    batch = m["ImportBatch"].objects.create(group=group, source="bank", label="x.csv")
    legacy = m["ImportBatch"].objects.create(group=group, source="revolut", label="r.csv")

    def row(batch, member, external_id, source="bank", status="pending"):
        return m["PendingBankRow"].objects.create(
            group=group,
            uploaded_by=member,
            source=source,
            import_batch=batch,
            date=datetime.date(2026, 11, 2),
            amount_cents=1234,
            currency="EUR",
            description="Esselunga",
            external_id=external_id,
            raw={},
            status=status,
        )

    row(batch, ann, f"bk:{by_ann.pk}:aaa")
    row(batch, ann, f"bkref:{by_ann.pk}:R1", status="skipped")
    other = m["ImportBatch"].objects.create(group=group, source="bank", label="y.csv")
    row(other, bea, f"bk:{by_gus_used_by_bea.pk}:bbb")
    row(legacy, ann, "rv:" + "c" * 64, source="revolut", status="shared")
    snapshot = list(
        m["PendingBankRow"]
        .objects.order_by("id")
        .values_list("id", "external_id", "source", "status", "amount_cents")
    )
    return {
        "ann": ann.profile_id,
        "bea": bea.profile_id,
        "by_ann": by_ann.pk,
        "gus_used": by_gus_used_by_bea.pk,
        "gus_unused": by_gus_unused.pk,
        "batch": batch.pk,
        "other": other.pk,
        "legacy": legacy.pk,
        "rows": snapshot,
    }


def _migrate_to_latest():
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())


@pytest.mark.serial  # migrates the shared test database back and forth
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_0009_moves_formats_to_people_and_keeps_every_row():
    old = _old_world()
    _migrate_to_latest()

    # test_0009_moves_format_to_creator_profile
    by_ann = BankFormat.all_objects.get(pk=old["by_ann"])
    assert (by_ann.owner_id, by_ann.deleted_at, by_ann.file_type) == (old["ann"], None, "csv")
    # test_0009_guest_format_goes_to_uploader
    used = BankFormat.all_objects.get(pk=old["gus_used"])
    assert (used.owner_id, used.deleted_at) == (old["bea"], None)
    # test_0009_unowned_format_soft_deleted
    unused = BankFormat.all_objects.get(pk=old["gus_unused"])
    assert unused.owner_id is None and unused.deleted_at is not None
    # test_0009_old_mapping_means_the_same: the 060 keys with their pre-060 meaning.
    assert by_ann.mapping == {
        **OLD_MAPPING,
        "file_type": "csv",
        "sheet": None,
        "hint_columns": [],
        "status": None,
        "money_in": False,
        "fee_column": None,
    }
    assert formats.clean_mapping(by_ann.mapping) == by_ann.mapping
    # test_0009_backfills_bank_upload
    uploads = dict(BankUpload.objects.values_list("batch_id", "format_id"))
    assert uploads == {old["batch"]: old["by_ann"], old["other"]: old["gus_used"]}
    # Nothing imported changed.
    assert (
        list(
            PendingBankRow.objects.order_by("id").values_list(
                "id", "external_id", "source", "status", "amount_cents"
            )
        )
        == old["rows"]
    )
    assert set(PendingBankRow.objects.values_list("direction", flat=True)) == {"out"}


@pytest.mark.serial
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_old_mapping_reads_the_same_rows_and_ids_after_the_migration():
    """A 042 mapping, migrated, reads the Intesa fixture to the same ids it gave before."""
    _old_world()
    _migrate_to_latest()
    data = read(INTESA)
    raw = {**OLD_MAPPING, "date_column": "Data contabile"}
    before = formats.preview_file(data, raw, format_id=41)
    migrated = dict(raw)
    migrated.update(file_type="csv", sheet=None, hint_columns=[], status=None, money_in=False)
    after = formats.preview_file(data, migrated, format_id=41)
    ids = [r.row.external_id for r in before.preview.lines if r.row]
    assert ids and ids == [r.row.external_id for r in after.preview.lines if r.row]


@pytest.mark.serial
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_migrated_format_owner_change_still_flags_old_rows():
    """A group format created by A and used by B goes to A; B's next upload of the same rows
    through B's own new format is flagged as possibly re-imported, never silently staged."""
    executor = MigrationExecutor(connection)
    executor.migrate(BEFORE)
    _migrate_to_latest()
    from importers.banks import review
    from tests.conftest import World

    world = World()
    ann = world.member(world.a, world.home)
    bea = world.member(world.b, world.home)
    data = read(INTESA)
    intesa = {
        **mapping("wise_old"),
        **{k: v for k, v in OLD_MAPPING.items() if k not in ("date_column",)},
        "date_column": "Data contabile",
        "reference_column": None,
        "merchant_column": None,
        "currency_column": None,
        "hint_columns": [],
    }
    # A's format (after the migration); B had uploaded through it.
    group_format = formats.create_format(world.a, "Intesa", data, intesa)
    staging.stage_bank_file(world.home, ann, group_format, SimpleUploadedFile("a.csv", data))
    rows = PendingBankRow.objects.all()
    rows.update(uploaded_by=bea)
    assert Member.objects.get(pk=bea.pk).profile_id == world.b.pk
    # B now makes their own format and uploads the same statement again.
    mine = formats.create_format(world.b, "Intesa", data, intesa)
    again = staging.stage_bank_file(
        world.home, bea, mine, SimpleUploadedFile("b.csv", data + b"\n")
    )
    new_rows = list(again.batch.bank_rows.all())
    assert new_rows
    hints = review.suggest_many(world.home, new_rows)
    assert all(hints[r.id].possibly_reimported is not None for r in new_rows)
