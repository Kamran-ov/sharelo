import json
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from importers.splitwise.csv import parse_csv
from importers.splitwise.csv_mapper import is_zero_net
from ledger.models import Expense, ImportBatch, Settlement
from ledger.services.balances import net_balances

pytestmark = pytest.mark.django_db

FIXTURES = Path(__file__).parent / "fixtures" / "splitwise_csv"


def home_csv(**replace: str) -> bytes:
    """home.csv with Alex -> Ann and Sam -> Bea, the World's Home members."""
    text = (FIXTURES / "home.csv").read_text().replace("Alex", "Ann").replace("Sam", "Bea")
    for old, new in replace.items():
        text = text.replace(old, new)
    return text.encode()


def skip_personal(payload: bytes) -> str:
    """Skip every row someone paid for themselves (045; home.csv's Haircut): these tests guard
    035's properties, which that row does not affect."""
    return json.dumps({str(r.line): "skip" for r in parse_csv(payload).rows if is_zero_net(r)})


def post(client, group, action: str, payload: bytes, people=None, **extra):
    body = {"file": SimpleUploadedFile("home.csv", payload, content_type="text/csv"), **extra}
    if people is not None:
        body["people"] = json.dumps(people)
        body.setdefault("personal", skip_personal(payload))
    return client.post(f"/api/groups/{group.id}/splitwise-csv/{action}", body, format="multipart")


def people_of(world) -> dict:
    return {
        "Ann": world.member(world.a, world.home).id,
        "Bea": world.member(world.b, world.home).id,
    }


def test_preview_without_people_returns_summary_and_exact_name_suggestions(world, api_a):
    res = post(api_a, world.home, "preview", home_csv())
    assert res.status_code == 200, res.content
    body = res.json()
    assert body["file"] == {
        "rows": 6,
        "date_from": "2026-01-03",
        "date_to": "2026-01-15",
        "currencies": ["EUR"],
        "decimal": ".",
        "date_format": "YYYY-MM-DD",
        "date_ambiguous": False,
        "people": [
            {
                "name": "Ann",
                "has_amounts": True,
                "suggested_member_id": world.member(world.a, world.home).id,
                "suggested_profile_id": None,
                "suggested_new": False,
                "remembered": False,
            },
            {
                "name": "Bea",
                "has_amounts": True,
                "suggested_member_id": world.member(world.b, world.home).id,
                "suggested_profile_id": None,
                "suggested_new": False,
                "remembered": False,
            },
        ],
    }
    assert body["mapped"] is False and body["can_import"] is False
    assert body["rows"] == [] and body["balances"] == []


def test_preview_with_people_returns_rows_counts_balances(world, api_a):
    res = post(api_a, world.home, "preview", home_csv(), people_of(world))
    body = res.json()
    assert res.status_code == 200, body
    assert body["can_import"] is True and body["refusal"] is None
    assert body["counts"] == {
        "expenses": 4,
        "payments": 1,
        "skipped": {"existing": 0, "zero_cost": 0, "no_effect": 0, "personal_skipped": 1},
        "personal": {"total": 1, "by_marker": 0, "by_hand": 0, "skipped": 1, "unresolved": 0},
        "adjusted": 0,
        "foreign": 0,
        "unknown_categories": 0,
    }
    assert [
        (b["name"], b["file_cents"], b["ours_cents"], b["status"]) for b in body["balances"]
    ] == [
        ("Ann", -35625, -35625, "ok"),
        ("Bea", 35625, 35625, "ok"),
    ]
    first, payment, haircut = body["rows"][0], body["rows"][3], body["rows"][5]
    assert first == {
        "line": 3,
        "kind": "expense",
        "status": "new",
        "date": "2026-01-03",
        "description": "Groceries",
        "category": "Groceries",
        "amount_cents": 5000,
        "currency": "EUR",
        "original_amount_cents": None,
        "original_currency": None,
        "payers": [{"name": "Ann", "cents": 5000}],
        "splits": [{"name": "Ann", "cents": 2500}, {"name": "Bea", "cents": 2500}],
        "flags": [],
    }
    assert (payment["kind"], payment["payers"], payment["splits"]) == (
        "payment",
        [{"name": "Ann", "cents": 10000}],
        [{"name": "Bea", "cents": 10000}],
    )
    assert (haircut["kind"], haircut["status"], haircut["flags"]) == (
        "skipped",
        "personal_skipped",
        ["personal"],
    )


def test_guest_refused_profile_member_allowed(world, api_a):
    guest = world.guest_client()
    res = post(guest, world.rome, "preview", home_csv())
    assert res.status_code == 401
    assert post(api_a, world.rome, "preview", home_csv()).status_code == 200


def test_non_member_gets_404(world, api_c):
    assert post(api_c, world.home, "preview", home_csv()).status_code == 404
    assert post(api_c, world.home, "import", home_csv(), people_of(world)).status_code == 404


def test_import_returns_201_with_counts_and_batch(world, api_a):
    res = post(api_a, world.home, "import", home_csv(), people_of(world))
    assert res.status_code == 201, res.content
    body = res.json()
    batch = ImportBatch.objects.get(pk=body["batch_id"])
    assert body == {
        "batch_id": batch.pk,
        "created_expenses": 4,
        "created_payments": 1,
        "skipped": 1,
        "adjusted": 0,
        "created_personal": 0,
        "members_created": [],
        "accounts_added": [],
    }
    assert batch.label == "splitwise csv home.csv"
    ann = world.member(world.a, world.home).id
    assert net_balances(world.home)[ann] == -35625


def test_import_adds_new_person_and_reports_it(world, api_a):
    payload = home_csv(Bea="Dora")
    people = {"Ann": world.member(world.a, world.home).id, "Dora": "new"}
    body = post(api_a, world.home, "import", payload, people).json()
    assert [m["display_name"] for m in body["members_created"]] == ["Dora"]


def test_import_refused_with_balance_mismatch_naming_person(world, api_a):
    post(api_a, world.home, "import", home_csv(), people_of(world))
    dinner = Expense.objects.get(group=world.home, description="Dinner")
    payer = dinner.payers.get()
    payer.paid_cents += 100
    payer.save()
    split = dinner.splits.get(member_id=people_of(world)["Bea"])
    split.owed_cents += 100
    split.save()
    preview = post(api_a, world.home, "preview", home_csv(), people_of(world)).json()
    assert preview["can_import"] is False and preview["refusal_code"] == "balance_mismatch"
    res = post(api_a, world.home, "import", home_csv(), people_of(world))
    assert res.status_code == 400
    assert res.json()["code"] == "balance_mismatch"
    assert "Ann" in res.json()["detail"]


def test_reupload_returns_201_created_zero(world, api_a):
    post(api_a, world.home, "import", home_csv(), people_of(world))
    res = post(api_a, world.home, "import", home_csv(), people_of(world))
    assert res.status_code == 201
    assert (res.json()["created_expenses"], res.json()["created_payments"]) == (0, 0)
    assert Settlement.objects.filter(group=world.home).count() == 1


def test_name_taken_preview_and_import(world, api_a):
    people = {"Ann": world.member(world.a, world.home).id, "Bea": "new"}
    preview = post(api_a, world.home, "preview", home_csv(), people).json()
    assert (preview["can_import"], preview["refusal_code"]) == (False, "name_taken")
    res = post(api_a, world.home, "import", home_csv(), people)
    assert (res.status_code, res.json()["code"]) == (400, "name_taken")


def test_bad_requests_refused(world, api_a):
    url = f"/api/groups/{world.home.id}/splitwise-csv/preview"
    assert api_a.post(url, {}, format="multipart").json()["code"] == "invalid_request"
    bad = {"file": SimpleUploadedFile("h.csv", home_csv()), "people": "[1]"}
    assert api_a.post(url, bad, format="multipart").json()["code"] == "invalid_request"
    bad = {"file": SimpleUploadedFile("h.csv", home_csv()), "date_order": "ymd"}
    assert api_a.post(url, bad, format="multipart").json()["code"] == "invalid_request"
    res = post(api_a, world.home, "preview", b"Date,Cost\n")
    assert (res.status_code, res.json()["code"]) == (400, "splitwise_csv_format")
    res = post(api_a, world.home, "import", home_csv())
    assert (res.status_code, res.json()["code"]) == (400, "unmapped_person")


def test_import_conflict_is_409(world, api_a, monkeypatch):
    from importers.splitwise import csv_import
    from ledger.errors import LedgerError

    def conflict(*args, **kwargs):
        raise LedgerError("import_conflict", "another import of this file is running")

    monkeypatch.setattr(csv_import, "import_file", conflict)
    res = post(api_a, world.home, "import", home_csv(), people_of(world))
    assert (res.status_code, res.json()["code"]) == (409, "import_conflict")


def full_csv() -> bytes:
    """A full export with invented rows (045) with Sam -> Ann and Alex -> Bea, the World's Home members."""
    text = (FIXTURES / "full_export.csv").read_text()
    return text.replace("Sam", "Ann").replace("Alex", "Bea").encode()


MARKERS = json.dumps(
    {"Ann": {"text": "Ann-", "at": "start"}, "Bea": {"text": "bea-", "at": "start"}}
)


def test_preview_lists_personal_rows_and_counts(world, api_a):
    res = post(api_a, world.home, "preview", full_csv(), people_of(world), personal="{}")
    body = res.json()
    assert res.status_code == 200, body
    assert body["refusal_code"] == "personal_rows_unresolved" and body["can_import"] is False
    assert body["counts"]["expenses"] == 66 and body["counts"]["payments"] == 1
    assert body["counts"]["unknown_categories"] == 0
    assert body["counts"]["personal"] == {
        "total": 3,
        "by_marker": 0,
        "by_hand": 0,
        "skipped": 0,
        "unresolved": 3,
    }
    assert body["personal_rows"][0] == {
        "line": 3,
        "date": "2026-02-03",
        "description": "Ann- flight x-y",
        "stored_description": "Ann- flight x-y",
        "amount_cents": 4130,
        "currency": "EUR",
        "category": "Plane",
        "assigned_to": None,
        "how": None,
        "skipped": False,
        "ambiguous": [],
    }
    first = body["rows"][0]
    assert (first["line"], first["kind"], first["status"], first["flags"]) == (
        3,
        "skipped",
        "unassigned",
        ["personal"],
    )

    res = post(
        api_a, world.home, "preview", full_csv(), people_of(world), personal="{}", markers=MARKERS
    )
    body = res.json()
    assert body["can_import"] is True, body["refusal"]
    assert body["counts"]["personal"]["by_marker"] == 3
    assert [
        (p["assigned_to"], p["how"], p["stored_description"]) for p in body["personal_rows"]
    ] == [
        ("Ann", "marker", "flight x-y"),
        ("Bea", "marker", "pottery"),
        ("Bea", "marker", "coffee"),
    ]
    assert body["rows"][0]["payers"] == [{"name": "Ann", "cents": 4130}]
    assert body["rows"][0]["flags"] == ["personal"]


def test_import_reports_created_personal(world, api_a):
    res = post(
        api_a, world.home, "import", full_csv(), people_of(world), personal="{}", markers=MARKERS
    )
    assert res.status_code == 201, res.content
    body = res.json()
    assert (body["created_expenses"], body["created_payments"], body["created_personal"]) == (
        66,
        1,
        3,
    )
    assert body["skipped"] == 0
    assert Expense.objects.filter(group=world.home, description="coffee").count() == 1


def test_personal_and_markers_must_be_json_objects(world, api_a):
    for field in ("personal", "markers"):
        for bad in ("[1]", "nope", '"skip"'):
            res = post(api_a, world.home, "preview", full_csv(), people_of(world), **{field: bad})
            assert res.status_code == 400, (field, bad)
            assert res.json()["code"] == "invalid_request"
    res = post(api_a, world.home, "import", full_csv(), people_of(world), personal='{"50": 3}')
    assert (res.status_code, res.json()["code"]) == (400, "invalid_request")
    assert not Expense.objects.filter(group=world.home, description__contains="coffee").exists()
