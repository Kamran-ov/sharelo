from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from accounts.models import Profile
from importers.banks import staging
from importers.models import PendingBankRow
from ledger.models import ImportBatch
from tests.bank_formats_kit import format_for

FIXTURES = Path(__file__).parent / "fixtures" / "banks"

pytestmark = pytest.mark.django_db


def csv_file(name: str, extra: bytes = b"") -> SimpleUploadedFile:
    # `extra` = a trailing blank line: same rows, not byte-identical (041 refuses identical bytes).
    data = (FIXTURES / name).read_bytes() + extra
    return SimpleUploadedFile(name, data, content_type="text/csv")


def _profile(client):
    user_id = client.session.get("_auth_user_id")
    return Profile.objects.filter(user_id=user_id).first() if user_id else None


def post(client, group, name, extra: bytes = b"", **fields):
    """Upload through the signed-in person's own format for this fixture's bank (060)."""
    profile = _profile(client)
    if "format" not in fields and profile is not None:
        fields["format"] = format_for(profile, name).id
    return client.post(
        f"/api/groups/{group.id}/bank-imports/",
        {"file": csv_file(name, extra), **fields},
        format="multipart",
    )


def test_upload_returns_201_with_batch_counts_and_rows(world, api_a):
    res = post(api_a, world.home, "wise_2026_09.csv")
    assert res.status_code == 201, res.content
    body = res.json()
    assert body["skipped"] == {"money_in": 1}
    assert (body["created"], body["duplicate"]) == (4, 0)
    fid = body["format"]["id"]
    batch = body["batch"]
    assert batch["source"] == "bank"
    assert batch["label"] == "wise_2026_09.csv"
    assert (batch["rows_seen"], batch["rows_created"], batch["rows_skipped"]) == (4, 4, 0)
    first = body["rows"][0]
    assert first == {
        "id": first["id"],
        "date": "2026-09-03",
        "amount_cents": 1820,
        "currency": "EUR",
        "description": "Card transaction of 18.20 EUR issued by Lidl",
        "merchant": "Lidl",
        "external_id": f"bkref:{fid}:CARD-1001",
        "direction": "out",
        "status": "pending",
    }
    assert "raw" not in first
    assert PendingBankRow.objects.get(pk=first["id"]).uploaded_by == world.member(
        world.a, world.home
    )


def test_upload_same_rows_again_returns_created_0(world, api_a):
    post(api_a, world.home, "revolut_2026_09.csv")
    res = post(api_a, world.home, "revolut_2026_09.csv", extra=b"\n")
    assert res.status_code == 201
    batch = res.json()["batch"]
    assert (batch["rows_seen"], batch["rows_created"], batch["rows_skipped"]) == (6, 0, 6)
    assert (res.json()["created"], res.json()["duplicate"]) == (0, 6)
    assert res.json()["rows"] == []
    assert PendingBankRow.objects.count() == 6


def test_unknown_csv_is_400_mismatch_with_missing_columns(world, api_a):
    fid = format_for(world.a, "revolut_2026_09.csv").id
    res = post(api_a, world.home, "unknown.csv", format=fid)
    assert res.status_code == 400
    body = res.json()
    assert body["code"] == "bank_format_mismatch"
    assert "Completed Date" in body["data"]["missing"]
    assert not ImportBatch.objects.exists()


def test_upload_without_format_is_400_format_required(world, api_a):
    res = api_a.post(
        f"/api/groups/{world.home.id}/bank-imports/",
        {"file": csv_file("revolut_2026_09.csv")},
        format="multipart",
    )
    assert (res.status_code, res.json()["code"]) == (400, "format_required")
    assert not ImportBatch.objects.exists()


def test_upload_without_file_is_400(world, api_a):
    res = api_a.post(f"/api/groups/{world.home.id}/bank-imports/", {}, format="multipart")
    assert res.status_code == 400
    assert res.json()["code"] == "invalid_request"


def test_oversized_file_is_400_file_too_large(world, api_a, monkeypatch):
    monkeypatch.setattr(staging, "MAX_BYTES", 100)
    res = post(api_a, world.home, "revolut_2026_09.csv")
    assert res.status_code == 400
    assert res.json()["code"] == "file_too_large"
    assert not PendingBankRow.objects.exists()


def test_non_member_upload_is_404(world, api_c):
    res = post(api_c, world.home, "wise_2026_09.csv")
    assert res.status_code == 404
    assert not PendingBankRow.objects.exists()


def test_batch_get_returns_counts_and_my_rows(world, api_a):
    batch_id = post(api_a, world.home, "wise_2026_09.csv").json()["batch"]["id"]
    res = api_a.get(f"/api/groups/{world.home.id}/bank-imports/{batch_id}/")
    assert res.status_code == 200
    body = res.json()
    assert body["batch"]["rows_created"] == 4
    fid = format_for(world.a, "wise_2026_09.csv").id
    assert [r["external_id"] for r in body["rows"]] == [
        f"bkref:{fid}:CARD-1001",
        f"bkref:{fid}:TRANSFER-2001",
        f"bkref:{fid}:CARD-1002",
        f"bkref:{fid}:CONVERSION-3001",
    ]
    assert "ignored" not in body


def test_batch_of_another_uploader_is_404(world, api_a, api_b):
    batch_id = post(api_a, world.home, "wise_2026_09.csv").json()["batch"]["id"]
    res = api_b.get(f"/api/groups/{world.home.id}/bank-imports/{batch_id}/")
    assert res.status_code == 404


def test_empty_batch_counts_are_visible_to_any_member(world, api_a, api_b):
    post(api_a, world.home, "wise_2026_09.csv")
    empty_id = post(api_a, world.home, "wise_2026_09.csv", extra=b"\n").json()["batch"]["id"]
    res = api_b.get(f"/api/groups/{world.home.id}/bank-imports/{empty_id}/")
    assert res.status_code == 200
    assert res.json()["rows"] == []
    assert res.json()["batch"]["rows_skipped"] == 4


def test_batch_of_another_group_is_404(world, api_a):
    batch_id = post(api_a, world.rome, "wise_2026_09.csv").json()["batch"]["id"]
    res = api_a.get(f"/api/groups/{world.home.id}/bank-imports/{batch_id}/")
    assert res.status_code == 404


def test_splitwise_batch_is_not_a_bank_import(world, api_a):
    batch = ImportBatch.objects.create(group=world.home, source="splitwise")
    res = api_a.get(f"/api/groups/{world.home.id}/bank-imports/{batch.id}/")
    assert res.status_code == 404


# ---- 041 ----


def test_upload_accepts_from_date_and_reports_before_start(world, api_a):
    res = post(api_a, world.home, "revolut_2026_09.csv", from_date="2026-09-29")
    assert res.status_code == 201, res.content
    body = res.json()
    assert body["before_start"] == 3
    assert body["batch"]["rows_created"] == 3
    assert all(r["date"] >= "2026-09-29" for r in body["rows"])


def test_upload_without_from_date_reports_zero_before_start(world, api_a):
    assert post(api_a, world.home, "revolut_2026_09.csv").json()["before_start"] == 0


@pytest.mark.parametrize("bad", ["29/09/2026", "1899-12-31", "2026-02-30", "x"])
def test_upload_refuses_bad_from_date(world, api_a, bad):
    res = post(api_a, world.home, "revolut_2026_09.csv", from_date=bad)
    assert res.status_code == 400
    assert res.json()["code"] == "invalid_request"
    assert not ImportBatch.objects.exists()


def test_byte_identical_upload_is_409_with_the_first_upload_day(world, api_a, api_b):
    post(api_a, world.home, "revolut_2026_09.csv")
    res = post(api_b, world.home, "revolut_2026_09.csv")
    assert res.status_code == 409
    assert res.json()["code"] == "file_already_uploaded"
    assert "This file was already uploaded on " in res.json()["detail"]
    assert ImportBatch.objects.count() == 1


def test_review_list_shows_possibly_reimported_rows_in_the_possibly_added_chip(world, api_a):
    post(api_a, world.home, "revolut_review.csv")
    edited = (FIXTURES / "revolut_review.csv").read_text().replace("Esselunga", "ESSELUNGA SPA")
    res = api_a.post(
        f"/api/groups/{world.home.id}/bank-imports/",
        {
            "file": SimpleUploadedFile("edited.csv", edited.encode(), content_type="text/csv"),
            "format": format_for(world.a, "revolut_review.csv").id,
        },
        format="multipart",
    )
    assert res.status_code == 201, res.content
    assert res.json()["batch"]["rows_created"] == 1
    first = PendingBankRow.objects.get(description="Esselunga")
    body = api_a.get(f"/api/groups/{world.home.id}/bank-rows/?state=possibly_added").json()
    assert body["counts"]["possibly_added"] == 1
    [row] = body["rows"]
    assert row["description"] == "ESSELUNGA SPA"
    assert row["bulk_eligible"] is False
    assert row["possibly_reimported"]["row"] == first.id
    assert row["possibly_reimported"]["description"] == "Esselunga"
    assert row["possibly_reimported"]["status"] == "pending"
    assert len(row["possibly_reimported"]["uploaded_on"]) == 10
    others = api_a.get(f"/api/groups/{world.home.id}/bank-rows/").json()["rows"]
    assert [r["possibly_reimported"] for r in others if r["id"] == first.id] == [None]
