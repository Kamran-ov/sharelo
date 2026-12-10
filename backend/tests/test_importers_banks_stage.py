import datetime
import io
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.utils import timezone

from importers.banks import staging
from importers.models import PendingBankRow
from ledger.errors import LedgerError
from ledger.models import Group, ImportBatch, Member
from tests.bank_formats_kit import format_for, profile_of, stage_upload

FIXTURES = Path(__file__).parent / "fixtures" / "banks"

pytestmark = [pytest.mark.django_db, pytest.mark.calendar_matrix]  # 044 class 20


def upload(name: str, extra: bytes = b"") -> SimpleUploadedFile:
    # `extra` = a trailing blank line: the same rows in a file that is not byte-identical (a
    # byte-identical re-upload is refused since 041).
    data = (FIXTURES / name).read_bytes() + extra
    return SimpleUploadedFile(name, data, content_type="text/csv")


def stage(group, member, name, extra: bytes = b"", from_date=None):
    # 060: through the uploader's own format for this fixture's bank.
    return stage_upload(group, member, upload(name, extra), from_date)


def test_same_rows_twice_second_batch_creates_nothing_and_skips_every_row(group, members):
    ann = members[0]
    # 060: through a user's Revolut format the fee-only line has amount 0 and is skipped.
    first = stage(group, ann, "revolut_2026_09.csv").batch
    assert (first.rows_seen, first.rows_created, first.rows_skipped) == (6, 6, 0)

    second = stage(group, ann, "revolut_2026_09.csv", extra=b"\n").batch
    assert (second.rows_seen, second.rows_created, second.rows_skipped) == (6, 0, 6)
    assert PendingBankRow.objects.count() == 6
    assert not PendingBankRow.objects.filter(import_batch=second).exists()


def test_overlapping_months_skip_overlap_and_create_new_rows(group, members):
    ann = members[0]
    stage(group, ann, "revolut_2026_09.csv")
    oct_ = stage(group, ann, "revolut_2026_10.csv").batch
    assert (oct_.rows_seen, oct_.rows_created, oct_.rows_skipped) == (6, 4, 2)
    assert PendingBankRow.objects.count() == 10
    assert sorted(oct_.bank_rows.values_list("description", flat=True)) == [
        "Coop",
        "Netflix",
        "Pizzeria Da Gino",
        "To John Doe",
    ]

    stage(group, ann, "wise_2026_09.csv")
    wise_oct = stage(group, ann, "wise_2026_10.csv").batch
    assert (wise_oct.rows_seen, wise_oct.rows_created, wise_oct.rows_skipped) == (4, 2, 2)


def test_same_file_in_another_group_is_staged_there(group, members):
    other = Group.objects.create(name="Trip", currency="EUR")
    zed = Member.objects.create(group=other, display_name="Zed")
    stage(group, members[0], "wise_2026_09.csv")
    there = stage(other, zed, "wise_2026_09.csv").batch
    assert there.rows_created == 4
    assert PendingBankRow.objects.filter(group=other).count() == 4


def test_batch_counts_seen_created_skipped_and_finishes(group, members):
    result = stage(group, members[1], "wise_2026_09.csv")
    b = ImportBatch.objects.get(pk=result.batch.pk)
    assert b.source == "bank"  # 060: every file is read by a user's format
    assert b.label == "wise_2026_09.csv"
    assert b.group == group
    assert b.finished_at is not None
    assert b.rows_seen == b.rows_created + b.rows_skipped == 4
    assert result.skipped == {"money_in": 1}
    row = b.bank_rows.get(external_id=f"bkref:{result.format.pk}:CARD-1001")
    assert (row.amount_cents, row.currency, row.merchant, row.status) == (
        1820,
        "EUR",
        "Lidl",
        "pending",
    )
    assert row.uploaded_by == members[1]
    assert row.raw["running balance"] == "481.80"  # raw is keyed by normalised header


def test_dry_run_writes_nothing_and_reports_what_staging_would(group, members):
    ann = members[0]
    fmt = format_for(profile_of(ann), "revolut_2026_09.csv")
    dry = staging.dry_run(group, ann, fmt, upload("revolut_2026_09.csv"))
    assert not ImportBatch.objects.exists()
    assert not PendingBankRow.objects.exists()
    assert dry.format == fmt
    assert (dry.rows_seen, dry.ignored, dry.would_create, dry.would_skip) == (6, 0, 6, 0)
    # 2340 + 1250 + 120 + 120 + 10000 EUR; 875 USD (060: Amount only, no fee column)
    assert dry.cents_by_currency == {"EUR": 13830, "USD": 875}
    assert dry.skipped == {
        "money_in": 1,
        "status:DECLINED": 1,
        "status:REVERTED": 1,
        "zero": 1,
    }

    real = stage(group, ann, "revolut_2026_09.csv")
    b = real.batch
    assert (dry.rows_seen, dry.would_create, dry.would_skip, dry.skipped) == (
        b.rows_seen,
        b.rows_created,
        b.rows_skipped,
        real.skipped,
    )
    staged = {}
    for currency, cents in b.bank_rows.values_list("currency", "amount_cents"):
        staged[currency] = staged.get(currency, 0) + cents
    assert staged == dry.cents_by_currency

    # after a stage: the overlap file's dry run predicts the real stage's skip count
    dry_oct = staging.dry_run(group, ann, fmt, upload("revolut_2026_10.csv"))
    oct_ = stage(group, ann, "revolut_2026_10.csv").batch
    assert (dry_oct.would_create, dry_oct.would_skip) == (oct_.rows_created, oct_.rows_skipped)
    assert (dry_oct.would_create, dry_oct.would_skip) == (4, 2)

    # Two identical lines in one file are two purchases under a format's content id (ADR 010
    # occurrence): both paths create both.
    dry_rep = staging.dry_run(group, ann, fmt, upload("revolut_repeated_line.csv"))
    rep = stage(group, ann, "revolut_repeated_line.csv").batch
    assert (dry_rep.rows_seen, dry_rep.would_create, dry_rep.would_skip) == (3, 3, 0)
    assert (rep.rows_seen, rep.rows_created, rep.rows_skipped) == (3, 3, 0)


def test_bad_row_stages_nothing_and_creates_no_batch(group, members):
    bad = SimpleUploadedFile(
        "bad.csv",
        b"TransferWise ID,Date,Amount,Currency,Description,Payment Reference,Running Balance,"
        b"Merchant,Total fees\n"
        b"CARD-1,01-09-2026,-1.00,EUR,ok,,1,Shop,0\n"
        b"CARD-2,01-09-2026,-1.005,EUR,bad,,1,Shop,0\n",
    )
    with pytest.raises(LedgerError) as exc:
        stage_upload(group, members[0], bad)
    assert exc.value.code == "bad_bank_row"
    assert not ImportBatch.objects.exists()
    assert not PendingBankRow.objects.exists()


def test_member_of_another_group_is_refused(group, members):
    other = Group.objects.create(name="Trip", currency="EUR")
    zed = Member.objects.create(group=other, display_name="Zed")
    with pytest.raises(LedgerError) as exc:
        stage(group, zed, "wise_2026_09.csv")
    assert exc.value.code == "member_not_in_group"
    assert not PendingBankRow.objects.exists()


def test_oversized_file_is_refused_before_reading(group, members):
    class Huge:
        name = "huge.csv"
        size = staging.MAX_BYTES + 1

        def read(self):
            raise AssertionError("read before the size check")

    fmt = format_for(profile_of(members[0]), "wise_2026_09.csv")
    with pytest.raises(LedgerError) as exc:
        staging.stage_bank_file(group, members[0], fmt, Huge())
    assert exc.value.code == "file_too_large"


def test_amount_check_constraint_refuses_zero(group, members):
    batch = ImportBatch.objects.create(group=group, source="wise")
    fields = dict(
        group=group,
        uploaded_by=members[0],
        source="wise",
        import_batch=batch,
        date="2026-09-01",
        currency="EUR",
        description="x",
        raw={},
    )
    PendingBankRow.objects.create(amount_cents=1, external_id="wise:ok", **fields)
    with pytest.raises(IntegrityError), transaction.atomic():
        PendingBankRow.objects.create(amount_cents=0, external_id="wise:zero", **fields)


def test_stage_bank_file_command_dry_run_prints_totals_and_exits_0(group, members):
    fmt = format_for(profile_of(members[0]), "revolut_2026_09.csv")
    out = io.StringIO()
    call_command(
        "stage_bank_file",
        str(FIXTURES / "revolut_2026_09.csv"),
        "--group",
        str(group.pk),
        "--member",
        str(members[0].pk),
        "--format",
        str(fmt.pk),
        "--dry-run",
        stdout=out,
    )
    text = out.getvalue()
    assert "DRY RUN Revolut  seen 6  ignored 0  would create 6  would skip 0" in text
    assert "EUR  total 138.30  rows 5" in text
    assert "USD  total 8.75  rows 1" in text
    assert "skipped: money_in 1, status:DECLINED 1, status:REVERTED 1, zero 1" in text
    assert "Nothing written." in text
    assert not ImportBatch.objects.exists()

    out = io.StringIO()
    call_command(
        "stage_bank_file",
        str(FIXTURES / "revolut_2026_09.csv"),
        "--group",
        str(group.pk),
        "--member",
        str(members[0].pk),
        "--format",
        str(fmt.pk),
        stdout=out,
    )
    assert "seen 6  created 6  duplicate 0  ignored 0" in out.getvalue()
    assert PendingBankRow.objects.count() == 6


def test_stage_bank_file_command_mismatched_file_exits_1(group, members):
    fmt = format_for(profile_of(members[0]), "revolut_2026_09.csv")
    with pytest.raises(CommandError) as exc:
        call_command(
            "stage_bank_file",
            str(FIXTURES / "unknown.csv"),
            "--group",
            str(group.pk),
            "--member",
            str(members[0].pk),
            "--format",
            str(fmt.pk),
            "--dry-run",
        )
    assert "bank_format_mismatch" in str(exc.value)
    assert "Completed Date" in str(exc.value)


def test_stage_inserts_rows_in_external_id_order(group, members):
    """038: a fixed lock order, so two overlapping uploads can never deadlock each other."""
    batch = stage(group, members[0], "revolut_2026_09.csv").batch
    by_id = list(batch.bank_rows.order_by("id").values_list("external_id", flat=True))
    assert by_id == sorted(by_id)
    assert len(by_id) == 6


# ---- 041: byte-identical re-upload, from_date ----


def _first_upload_on_nov_3(batch):
    year = timezone.localdate().year
    moment = datetime.datetime(year, 11, 3, 10, 0, tzinfo=datetime.UTC)
    ImportBatch.objects.filter(pk=batch.pk).update(started_at=moment)


def test_byte_identical_reupload_refuses_naming_the_first_upload_date(group, members):
    ann = members[0]
    first = stage(group, ann, "revolut_2026_09.csv").batch
    _first_upload_on_nov_3(first)
    assert len(first.file_sha256) == 64
    with pytest.raises(LedgerError) as exc:
        stage(group, ann, "revolut_2026_09.csv")
    assert exc.value.code == "file_already_uploaded"
    assert exc.value.message == "This file was already uploaded on 3 Nov"
    assert ImportBatch.objects.count() == 1


def test_byte_identical_reupload_by_the_partner_is_refused_too(group, members):
    stage(group, members[0], "revolut_2026_09.csv")
    with pytest.raises(LedgerError) as exc:
        stage(group, members[1], "revolut_2026_09.csv")
    assert exc.value.code == "file_already_uploaded"


def test_refusal_names_the_year_of_an_older_upload(group, members):
    first = stage(group, members[0], "revolut_2026_09.csv").batch
    year = timezone.localdate().year - 1
    ImportBatch.objects.filter(pk=first.pk).update(
        started_at=datetime.datetime(year, 11, 3, 10, 0, tzinfo=datetime.UTC)
    )
    with pytest.raises(LedgerError) as exc:
        stage(group, members[0], "revolut_2026_09.csv")
    assert exc.value.message == f"This file was already uploaded on 3 Nov {year}"


def test_same_rows_in_a_different_file_still_stage_as_zero_new(group, members):
    ann = members[0]
    stage(group, ann, "revolut_2026_09.csv")
    second = stage(group, ann, "revolut_2026_09.csv", extra=b"\n").batch
    assert (second.rows_created, second.rows_skipped) == (0, 6)


def test_same_file_in_another_group_is_not_refused(group, members):
    stage(group, members[0], "revolut_2026_09.csv")
    other = Group.objects.create(name="Trip", currency="EUR")
    zed = Member.objects.create(group=other, display_name="Zed")
    assert stage(other, zed, "revolut_2026_09.csv").batch.rows_created == 6


def test_rows_before_from_date_are_counted_not_staged(group, members):
    result = stage(group, members[0], "revolut_2026_09.csv", from_date=datetime.date(2026, 9, 29))
    b = result.batch
    assert result.before_start == 3
    assert (b.rows_seen, b.rows_created, b.rows_skipped) == (3, 3, 0)
    assert b.from_date == datetime.date(2026, 9, 29)
    assert min(b.bank_rows.values_list("date", flat=True)) == datetime.date(2026, 9, 29)
    # not money out: unchanged by the start date
    assert result.skipped == {
        "money_in": 1,
        "status:DECLINED": 1,
        "status:REVERTED": 1,
        "zero": 1,
    }


def test_from_date_does_not_change_any_id(group, members):
    fmt = format_for(profile_of(members[0]), "revolut_2026_09.csv")
    whole = staging.parse_file(group, fmt, upload("revolut_2026_09.csv"))
    late = staging.parse_file(group, fmt, upload("revolut_2026_09.csv"), datetime.date(2026, 9, 29))
    assert {r.external_id for r in late.rows} <= {r.external_id for r in whole.rows}
    assert [r.external_id for r in whole.rows if r.date >= datetime.date(2026, 9, 29)] == [
        r.external_id for r in late.rows
    ]


def test_reupload_with_earlier_from_date_is_allowed_and_stages_the_older_rows(group, members):
    ann = members[0]
    stage(group, ann, "revolut_2026_09.csv", from_date=datetime.date(2026, 9, 29))
    with pytest.raises(LedgerError):
        stage(group, ann, "revolut_2026_09.csv", from_date=datetime.date(2026, 9, 30))
    again = stage(group, ann, "revolut_2026_09.csv", from_date=datetime.date(2026, 9, 1)).batch
    assert (again.rows_seen, again.rows_created, again.rows_skipped) == (6, 3, 3)
    # Now an upload without a start date covers everything: any later identical upload refuses.
    stage(group, ann, "revolut_2026_09.csv")
    with pytest.raises(LedgerError) as exc:
        stage(group, ann, "revolut_2026_09.csv", from_date=datetime.date(2026, 1, 1))
    assert exc.value.code == "file_already_uploaded"


def test_dry_run_reports_previous_upload_without_refusing(group, members):
    ann = members[0]
    fmt = format_for(profile_of(ann), "revolut_2026_09.csv")
    fresh = staging.dry_run(group, ann, fmt, upload("revolut_2026_09.csv"))
    assert fresh.already_uploaded_on is None
    first = stage(group, ann, "revolut_2026_09.csv").batch
    _first_upload_on_nov_3(first)
    dry = staging.dry_run(
        group, ann, fmt, upload("revolut_2026_09.csv"), datetime.date(2026, 9, 29)
    )
    assert dry.already_uploaded_on == datetime.date(timezone.localdate().year, 11, 3)
    assert (dry.would_create, dry.before_start) == (0, 3)


def test_stage_bank_file_command_takes_from_date(group, members):
    fmt = format_for(profile_of(members[0]), "revolut_2026_09.csv")
    out = io.StringIO()
    call_command(
        "stage_bank_file",
        str(FIXTURES / "revolut_2026_09.csv"),
        group=group.id,
        member=members[0].id,
        format=fmt.id,
        from_date=datetime.date(2026, 9, 29),
        stdout=out,
    )
    assert "created 3" in out.getvalue() and "before start 3" in out.getvalue()
