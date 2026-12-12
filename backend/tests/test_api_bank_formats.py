"""042/060: the bank-format routes (the person's own, app level since 060) and the upload's
`format` / error `data`."""

import json
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from importers.banks import staging
from importers.models import BankFormat
from tests.test_importers_bank_formats import INTESA, mapping

# 061 added two preview counts; these files never hold repeated bank row ids.
NO_PARTS = {"identical": 0, "payment_groups": 0}

FIXTURES = Path(__file__).parent / "fixtures" / "banks"

pytestmark = pytest.mark.django_db


def csv(data: bytes, name: str = "statement.csv") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, data, content_type="text/csv")


def read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def base(world=None) -> str:
    return "/api/bank-formats/"


def create(client, world, data=None, raw=INTESA, name="Intesa Sanpaolo"):
    return client.post(
        base(world),
        {
            "file": csv(data or read("intesa_dare_avere.csv")),
            "name": name,
            "mapping": json.dumps(raw),
        },
        format="multipart",
    )


def upload(client, world, data, fid, group=None):
    return client.post(
        f"/api/groups/{(group or world.home).id}/bank-imports/",
        {"file": csv(data), "format": fid},
        format="multipart",
    )


def test_sniff_returns_guesses_in_the_files_spelling_and_the_first_lines(world, api_a):
    res = api_a.post(
        base(world) + "sniff", {"file": csv(read("intesa_dare_avere.csv"))}, format="multipart"
    )
    assert res.status_code == 200, res.content
    body = res.json()
    assert (body["encoding"], body["delimiter"], body["header_row"]) == ("utf-8", ";", 4)
    assert (body["file_type"], body["sheets"], body["sheet"]) == ("csv", [], None)
    first = body["columns"][0]
    assert (first["name"], first["key"]) == ("Data contabile", "data contabile")
    assert "01/10/2026" in first["values"]
    assert body["guesses"]["date_column"] == "Data contabile"
    assert body["guesses"]["debit_column"] == "Dare"
    assert body["guesses"]["description_columns"] == ["Descrizione", "Causale"]
    assert body["guesses"]["thousands"] == "."
    assert body["lines"][0] == {
        "line": 1,
        "cells": ["Conto corrente", "IT60X0542811101000000123456", "", "", "", ""],
    }
    assert not BankFormat.all_objects.exists()


def test_preview_returns_rows_counts_totals_and_cell_errors(world, api_a):
    wrong = mapping(INTESA, decimal=".", thousands=None)
    res = api_a.post(
        base(world) + "preview",
        {"file": csv(read("intesa_dare_avere.csv")), "mapping": json.dumps(wrong)},
        format="multipart",
    )
    assert res.status_code == 200, res.content
    body = res.json()
    assert body["clean"] is False
    errors = [e for r in body["rows"] for e in r["errors"]]
    assert errors[0]["column"] == "Dare/Avere"
    assert errors[0]["code"] == "amount_invalid"

    res = api_a.post(
        base(world) + "preview",
        {"file": csv(read("intesa_dare_avere.csv")), "mapping": json.dumps(INTESA)},
        format="multipart",
    )
    body = res.json()
    assert body["clean"] is True
    assert body["counts"] == {
        "out": 5,
        "in": 0,
        "skipped": 1,
        "ignored": 1,
        "errors": 0,
        **NO_PARTS,
    }
    assert body["skipped"] == {"money_in": 1}
    # "" = the group's currency: no currency column, and a preview has no group.
    assert body["totals"] == [{"currency": "", "cents": 213226}]
    assert body["rows"][0] == {
        "line": 5,
        "kind": "out",
        "skip_reason": "",
        "same_as": None,
        "payment_part": None,
        "payment_parts": None,
        "date": "2026-10-01",
        "amount_cents": 4530,
        "currency": None,  # no currency column: the group's, decided at import
        "description": "ESSELUNGA MILANO · Pagamento POS",
        "merchant": "",
        "hints": [],
        "errors": [],
    }
    assert not BankFormat.all_objects.exists()


def test_create_refuses_an_unclean_mapping_and_saves_the_fixed_one(world, api_a):
    res = create(api_a, world, raw=mapping(INTESA, decimal=".", thousands=None))
    assert res.status_code == 400
    assert res.json()["code"] == "mapping_preview_errors"
    assert "data" not in res.json()
    assert not BankFormat.all_objects.exists()

    res = create(api_a, world)
    assert res.status_code == 201, res.content
    body = res.json()
    assert body["name"] == "Intesa Sanpaolo"
    assert (body["file_type"], body["column_count"], body["imports_count"]) == ("csv", 6, 0)
    assert body["mapping"]["amount"] == {"mode": "debit_credit", "debit": "Dare", "credit": "Avere"}
    assert body["last_used_at"] is None


def test_same_headers_twice_is_allowed_since_060(world, api_a, api_b):
    """042 refused a second live format with one header set (recognition needed it unique);
    060 picks the format explicitly, so "Wise EUR" and "Wise GBP" may share a header."""
    assert create(api_a, world).status_code == 201
    res = create(api_a, world, data=read("intesa_blank_side.csv"), name="Again")
    assert res.status_code == 201
    assert create(api_b, world).status_code == 201


def test_mapping_that_is_not_json_is_400(world, api_a):
    res = api_a.post(
        base(world) + "preview",
        {"file": csv(read("intesa_dare_avere.csv")), "mapping": "{nope"},
        format="multipart",
    )
    assert res.status_code == 400
    assert res.json()["code"] == "mapping_invalid"


def test_upload_with_the_format_names_it(world, api_a):
    fid = create(api_a, world).json()["id"]
    res = upload(api_a, world, read("intesa_dare_avere.csv"), fid)
    assert res.status_code == 201, res.content
    body = res.json()
    assert body["format"] == {"id": fid, "name": "Intesa Sanpaolo"}
    assert body["batch"]["rows_created"] == 5
    assert body["batch"]["source"] == "bank"


def test_renamed_header_upload_carries_the_format_in_data(world, api_a):
    fid = create(api_a, world).json()["id"]
    renamed = read("intesa_dare_avere.csv").replace(b";Dare;", b";Addebito;")
    res = upload(api_a, world, renamed, fid)
    assert res.status_code == 400
    body = res.json()
    assert body["code"] == "bank_format_mismatch"
    assert body["data"]["format"] == {"id": fid, "name": "Intesa Sanpaolo"}
    assert body["data"]["missing"] == ["Dare"]


def test_format_parse_failure_carries_the_format_in_data(world, api_a):
    fid = create(
        api_a, world, data=read("intesa_small.csv"), raw=mapping(INTESA, thousands=None)
    ).json()["id"]
    res = upload(api_a, world, read("intesa_dare_avere.csv"), fid)
    assert res.status_code == 400
    assert res.json()["code"] == "bad_bank_row"
    assert res.json()["data"] == {"format": {"id": fid, "name": "Intesa Sanpaolo"}}


def test_remap_keeps_the_id_and_the_next_upload_reads(world, api_a):
    fid = create(api_a, world).json()["id"]
    renamed = read("intesa_dare_avere.csv").replace(b";Dare;", b";Addebito;")
    raw = mapping(INTESA, amount={"mode": "debit_credit", "debit": "Addebito", "credit": "Avere"})
    res = api_a.post(
        base(world) + f"{fid}/remap",
        {"file": csv(renamed), "mapping": json.dumps(raw), "name": "Intesa"},
        format="multipart",
    )
    assert res.status_code == 200, res.content
    assert (res.json()["id"], res.json()["name"]) == (fid, "Intesa")
    assert upload(api_a, world, renamed, fid).json()["format"] == {"id": fid, "name": "Intesa"}


def test_list_rename_and_delete(world, api_a, api_b):
    fid = create(api_a, world).json()["id"]
    listed = api_a.get(base(world)).json()
    assert [f["id"] for f in listed] == [fid]
    assert listed[0]["columns"][0] == "Data contabile"
    assert listed[0]["column_keys"][0] == "data contabile"
    assert api_b.get(base(world)).json() == []  # 060: never anyone else's

    res = api_a.patch(base(world) + f"{fid}/", {"name": " "}, format="json")
    assert res.status_code == 400 and res.json()["code"] == "invalid_name"
    res = api_a.patch(base(world) + f"{fid}/", {"name": "Intesa"}, format="json")
    assert res.status_code == 200 and res.json()["name"] == "Intesa"

    assert api_a.delete(base(world) + f"{fid}/").status_code == 204
    assert api_a.get(base(world)).json() == []
    assert BankFormat.all_objects.get(pk=fid).deleted_at is not None
    res = upload(api_a, world, read("intesa_dare_avere.csv"), fid)
    assert res.status_code == 404


def test_my_format_works_in_every_group_i_am_in(world, api_a):
    fid = create(api_a, world).json()["id"]
    res = upload(api_a, world, read("intesa_dare_avere.csv"), fid, group=world.rome)
    assert res.status_code == 201, res.content


def test_anonymous_cannot_reach_the_routes(world):
    from rest_framework.test import APIClient

    anon = APIClient()
    assert anon.get(base(world)).status_code == 401
    res = anon.post(
        base(world) + "sniff", {"file": csv(read("intesa_dare_avere.csv"))}, format="multipart"
    )
    assert res.status_code == 401


def test_header_row_outside_the_file_is_400(world, api_a):
    res = api_a.post(
        base(world) + "sniff",
        {"file": csv(read("intesa_dare_avere.csv")), "header_row": 49},
        format="multipart",
    )
    assert res.status_code == 400
    assert res.json()["code"] == "header_row_invalid"


@pytest.mark.parametrize("route", ["sniff", "preview", "", "remap"])
def test_every_multipart_route_refuses_a_file_over_two_mib(world, api_a, route):
    """Round 1 point 4: the same limit and code as POST bank-imports/."""
    fid = create(api_a, world).json()["id"] if route == "remap" else None
    url = base(world) + (f"{fid}/remap" if route == "remap" else route)
    big = b"x" * (staging.MAX_BYTES + 1)
    res = api_a.post(
        url,
        {"file": csv(big), "mapping": json.dumps(INTESA), "name": "X"},
        format="multipart",
    )
    assert res.status_code == 400
    assert res.json()["code"] == "file_too_large"


def test_a_file_at_the_limit_is_read(world, api_a):
    data = read("intesa_dare_avere.csv")
    padded = data + b"\r\n" * ((staging.MAX_BYTES - len(data)) // 2)
    padded += b" " * (staging.MAX_BYTES - len(padded))
    assert len(padded) == staging.MAX_BYTES
    res = api_a.post(base(world) + "sniff", {"file": csv(padded)}, format="multipart")
    assert res.status_code == 200, res.content
    assert res.json()["header_row"] == 4
