import json

import pytest
from rest_framework.test import APIClient

from accounts.services.auth import register
from ledger.models import Member, Receipt
from ledger.services import expenses, groups, receipts
from tests.export_kit import export_data, export_text, unzip
from tests.receipts_kit import PDF, photo, upload
from tests.shared_world import shared
from tests.test_account_delete import DAY, DeleteWorld

pytestmark = [pytest.mark.django_db, pytest.mark.calendar_matrix]  # 044 class 20


@shared
def w():
    world = DeleteWorld()
    # A group Ann is not in, with an expense of its own.
    world.d = register("dan@example.com", "correct-horse-battery-staple", "Dan")
    world.other = groups.create_group(world.d, "Dan only", "EUR")
    groups.join_group_by_token(world.other.share_token, "Bea", world.b)
    return world


def download(profile):
    c = APIClient()
    c.force_login(profile.user)
    r = c.get("/api/account/export")
    assert r.status_code == 200
    raw = export_text(r)
    return r, raw, json.loads(raw)


def test_export_contains_only_groups_i_belong_to(w):
    _, _, data = download(w.a)
    assert sorted(g["name"] for g in data["groups"]) == ["Diary", "Flat", "Home", "Rome"]
    assert data["format"] == "sharelo-export/2"
    assert data["profile"]["email"] == "ann@example.com"


def test_export_contains_no_other_users_email(w):
    _, raw, _ = download(w.a)
    text = raw.decode()
    for other in ("bea@example.com", "cyd@example.com", "dan@example.com"):
        assert other not in text
    assert text.count("ann@example.com") == 1


def test_export_includes_only_expenses_and_settlements_that_involve_me(w):
    rome = w.rome
    r_bea, r_cyd = DeleteWorld.m(rome, w.b), DeleteWorld.m(rome, w.c)
    not_mine = expenses.create_expense(
        rome,
        description="Bea and Cyd only",
        amount_cents=800,
        currency="EUR",
        date=DAY,
        category=w.groceries,
        payers={r_bea.id: 800},
        splits={r_bea.id: 400, r_cyd.id: 400},
        split_type="equal",
    )
    _, _, data = download(w.a)
    group = next(g for g in data["groups"] if g["name"] == "Rome")
    ids = {e["id"] for e in group["expenses"]}
    assert not_mine.id not in ids
    me = group["my_member_id"]
    for e in group["expenses"]:
        assert me in {p["member_id"] for p in e["payers"]} | {s["member_id"] for s in e["splits"]}
    # Bea paid the 3000 dinner; Ann is only a split member there and it is still included.
    assert any(
        me not in {p["member_id"] for p in e["payers"]} and e["amount_cents"] == 3000
        for e in group["expenses"]
    )
    for s in group["settlements"]:
        assert me in (s["from_member_id"], s["to_member_id"])
    assert [r["description"] for r in group["recurring_rules"]] == ["Netflix"]


def test_export_members_are_display_names_only(w):
    _, _, data = download(w.a)
    flat = next(g for g in data["groups"] if g["name"] == "Flat")
    assert flat["members"] == [
        {"id": m.id, "display_name": m.display_name}
        for m in Member.objects.filter(group=w.flat).order_by("id")
    ]


def test_export_money_is_integer_cents(w):
    _, _, data = download(w.a)

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key.endswith("_cents"):
                    assert type(value) is int, key
                if key == "rate_used":
                    assert value is None or isinstance(value, str)
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    rome = next(g for g in data["groups"] if g["name"] == "Rome")
    foreign = [e for e in rome["expenses"] if e["original_currency"] == "USD"]
    assert [(e["original_amount_cents"], e["rate_used"]) for e in foreign] == [(1200, "0.83333333")]
    home = next(g for g in data["groups"] if g["name"] == "Home")
    assert home["budgets"][0]["limits"][0]["amount_cents"] == 40000


def test_export_is_an_attachment_named_by_rome_date(w, settings):
    from django.utils import timezone

    r, _, _ = download(w.a)
    assert r["Content-Type"] == "application/zip"
    expected = f'attachment; filename="sharelo-export-{timezone.localdate().isoformat()}.zip"'
    assert r["Content-Disposition"] == expected


def test_export_needs_a_signed_in_profile(w):
    r = APIClient().get("/api/account/export")
    assert (r.status_code, r.json()["code"]) == (401, "not_authenticated")


def test_export_queries_are_bounded_per_group(w, django_assert_max_num_queries):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    def count(profile):
        c = APIClient()
        c.force_login(profile.user)
        with CaptureQueriesContext(connection) as ctx:
            b"".join(c.get("/api/account/export").streaming_content)
        return len(ctx.captured_queries)

    one = register("one@example.com", "correct-horse-battery-staple", "One")
    groups.create_group(one, "G1", "EUR")
    three = register("three@example.com", "correct-horse-battery-staple", "Three")
    for name in ("G1", "G2", "G3"):
        groups.create_group(three, name, "EUR")
    per_group = (count(three) - count(one)) / 2
    assert per_group <= 14  # 094 and 095 added a table each, 096 three
    # Many expenses in one group do not add queries.
    before = count(w.a)
    r_ann = DeleteWorld.m(w.rome, w.a)
    for _ in range(5):
        expenses.create_expense(
            w.rome,
            description="More",
            amount_cents=100,
            currency="EUR",
            date=DAY,
            category=w.groceries,
            payers={r_ann.id: 100},
            splits={r_ann.id: 100},
            split_type="equal",
        )
    assert count(w.a) == before


def _rule(w, payer, split_type, params):
    from ledger.services import recurring

    return recurring.create_rule(
        w.rome,
        description=f"{split_type} rule",
        amount_cents=900,
        payer=payer,
        split_type=split_type,
        split_params=params,
        category=w.groceries,
        frequency="monthly",
        day_of_month=1,
        start_date=DAY,
    )


def test_export_includes_an_equal_rule_i_do_not_pay(w):
    _rule(w, DeleteWorld.m(w.rome, w.b), "equal", {})
    _, _, data = download(w.a)
    rome = next(g for g in data["groups"] if g["name"] == "Rome")
    assert "equal rule" in [r["description"] for r in rome["recurring_rules"]]


def test_export_leaves_out_a_shares_rule_that_excludes_me(w):
    bea, cyd = DeleteWorld.m(w.rome, w.b), DeleteWorld.m(w.rome, w.c)
    _rule(w, bea, "shares", {"shares": {str(bea.id): 1, str(cyd.id): 2}})
    _, _, data = download(w.a)
    rome = next(g for g in data["groups"] if g["name"] == "Rome")
    assert "shares rule" not in [r["description"] for r in rome["recurring_rules"]]


def test_export_lists_my_bank_formats_and_nobody_elses(w):
    """060: a bank format is the person's own; the export carries its settings only."""
    from tests.bank_formats_kit import make_format

    mine = make_format(w.a, "wise", name="Wise EUR")
    make_format(w.b, "wise", name="Bea's Wise")
    _, _, body = download(w.a)
    formats = body["profile"]["bank_formats"]
    # Revolut (the staged fixture) and Intesa come from DeleteWorld.
    assert [f["name"] for f in formats] == ["Revolut", "Intesa", "Wise EUR"]
    assert formats[2]["id"] == mine.id
    assert formats[2]["mapping"]["amount"]["mode"] == "direction"


def test_export_holds_the_receipts_of_the_expenses_that_involve_me(w):
    ann, bea = APIClient(), APIClient()
    ann.force_login(w.a.user)
    bea.force_login(w.b.user)
    r_bea = DeleteWorld.m(w.rome, w.b)
    kwargs = {"currency": "EUR", "date": DAY, "category": w.groceries, "split_type": "personal"}
    not_mine = expenses.create_expense(
        w.rome,
        description="Bea only",
        amount_cents=800,
        payers={r_bea.id: 800},
        splits={r_bea.id: 800},
        **kwargs,
    )
    assert upload(bea, w.rome.id, not_mine.id, photo()).status_code == 201
    mine = next(g for g in download(w.a)[2]["groups"] if g["name"] == "Rome")["expenses"][0]["id"]
    for raw in (photo(), PDF, photo(90, 60)):
        assert upload(ann, w.rome.id, mine, raw).status_code == 201
    rows = list(Receipt.objects.filter(expense_id=mine).order_by("id"))
    lost, gone = rows[2], upload(ann, w.rome.id, mine, photo()).json()["id"]
    receipts.path_of(lost).unlink()
    ann.delete(f"/api/groups/{w.rome.id}/expenses/{mine}/receipts/{gone}/")

    r = ann.get("/api/account/export")
    files = unzip(r)
    names = [f"receipts/{mine}-1.jpg", f"receipts/{mine}-2.pdf"]
    assert sorted(files) == sorted(["sharelo-export.json", *names])
    assert [files[n] for n in names] == [receipts.path_of(row).read_bytes() for row in rows[:2]]
    data = export_data(ann.get("/api/account/export"))
    by_id = {e["id"]: e for g in data["groups"] for e in g["expenses"]}
    assert by_id[mine]["receipts"] == [
        {"kind": "photo", "file": names[0]},
        {"kind": "pdf", "file": names[1]},
        {"kind": "photo", "file": None},  # its file is lost; the rest is still worth having
    ]
    assert not_mine.id not in by_id
    assert all(e["receipts"] == [] for i, e in by_id.items() if i != mine)
