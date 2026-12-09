"""Ticket 053: the Splitwise previews' `table` — every row, with status and per-person shares."""

from collections import Counter

import pytest

from ledger.models import Expense, Group, Member
from tests.test_api_splitwise_csv import MARKERS, people_of, post, real_csv
from tests.test_api_splitwise_import import call, casa_new, sw, usd_rate  # noqa: F401

pytestmark = pytest.mark.django_db


def csv_preview(world, api_a) -> dict:
    res = post(
        api_a, world.home, "preview", real_csv(), people_of(world), personal="{}", markers=MARKERS
    )
    body = res.json()
    assert res.status_code == 200 and body["can_import"] is True, body
    return body


def test_csv_table_has_every_row_with_status_and_shares(world, api_a):
    body = csv_preview(world, api_a)
    table = body["table"]
    assert len(table) == body["file"]["rows"] > 20
    status = Counter(r["status"] for r in table)
    assert status["shared"] == body["counts"]["expenses"]
    assert status["payment"] == body["counts"]["payments"]
    assert status["personal"] == body["counts"]["personal"]["by_marker"]
    for row in table:
        if row["status"] in ("shared", "personal"):
            assert sum(s["cents"] for s in row["shares"]) == row["amount_cents"]
            assert sum(p["cents"] for p in row["payers"]) == row["amount_cents"]
        if row["status"] == "skipped":
            assert row["skip_reason"]
        else:
            assert row["skip_reason"] is None
    names = {s["name"] for r in table for s in r["shares"]}
    assert names <= {"Ann", "Bea"}


def test_api_table_has_every_row_with_status_and_shares(world, api_a, sw, usd_rate):  # noqa: F811
    body = call(api_a, "preview", casa_new()).json()
    assert body["can_import"] is True, body
    table = body["table"]
    status = Counter(r["status"] for r in table)
    assert status["shared"] == body["counts"]["expenses"]
    assert status["personal"] == body["counts"]["personal"]
    assert status["payment"] == body["counts"]["payments"]
    skipped = Counter(r["skip_reason"] for r in table if r["status"] == "skipped")
    assert skipped["deleted"] == body["counts"]["deleted_skipped"]
    assert skipped["zero_cost"] == body["counts"]["zero_cost_skipped"]
    assert sum(r["converted"] for r in table) == body["counts"]["foreign"]
    for row in table:
        if row["status"] in ("shared", "personal"):
            assert sum(s["cents"] for s in row["shares"]) == row["amount_cents"]
        if row["status"] == "skipped":
            assert row["date"] is not None and row["currency"]


def test_table_shares_equal_what_the_import_writes(world, api_a, sw, usd_rate):  # noqa: F811
    table = call(api_a, "preview", casa_new()).json()["table"]
    res = call(api_a, "import", casa_new())
    assert res.status_code == 201, res.content
    group = Group.objects.get(pk=res.json()["group_id"])
    names = dict(Member.objects.filter(group=group).values_list("id", "display_name"))
    written = {
        e.external_id: e
        for e in Expense.objects.filter(group=group).prefetch_related("splits", "payers")
    }
    compared = 0
    for row in table:
        if row["status"] not in ("shared", "personal"):
            continue
        expense = written[row["ref"]]
        stored = sorted((names[s.member_id], s.owed_cents) for s in expense.splits.all())
        assert sorted((s["name"], s["cents"]) for s in row["shares"]) == stored
        assert row["amount_cents"] == expense.amount_cents
        compared += 1
    assert compared == len(written)


def test_csv_table_shares_equal_what_the_import_writes(world, api_a):
    table = csv_preview(world, api_a)["table"]
    res = post(
        api_a, world.home, "import", real_csv(), people_of(world), personal="{}", markers=MARKERS
    )
    assert res.status_code == 201, res.content
    names = dict(Member.objects.filter(group=world.home).values_list("id", "display_name"))
    new = [r for r in table if r["status"] in ("shared", "personal")]
    stored = Counter(
        (
            e.date.isoformat(),
            e.amount_cents,
            tuple(sorted((names[s.member_id], s.owed_cents) for s in e.splits.all())),
        )
        for e in Expense.objects.filter(group=world.home).prefetch_related("splits")
    )
    shown = Counter(
        (r["date"], r["amount_cents"], tuple(sorted((s["name"], s["cents"]) for s in r["shares"])))
        for r in new
    )
    assert shown == stored


def test_preview_rows_still_the_first_20(world, api_a, sw, usd_rate):  # noqa: F811
    body = csv_preview(world, api_a)
    assert len(body["rows"]) == 20 < len(body["table"])
    api = call(api_a, "preview", casa_new()).json()
    assert len(api["rows"]) <= 20
