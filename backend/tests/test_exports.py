"""Ticket 072: the files behind "Export" say exactly what the page says."""

import datetime
import io
import threading
from decimal import Decimal

import pytest
from django.db import connection, transaction
from openpyxl import load_workbook
from rest_framework.test import APIClient

from ledger.api import views
from ledger.models import (
    Category,
    Expense,
    ExpensePayer,
    ExpenseSplit,
    Group,
    Member,
    Settlement,
    SplitType,
)
from ledger.services import balances, categories, exports, search
from ledger.services.expenses import create_expense_from_preset
from ledger.services.groups import add_placeholder_member, create_group, join_group_by_token
from sharelo.spreadsheet import Column, Sheet, Table, digits, safe_cell, to_csv, to_xlsx
from tests.export_world import (
    ExportWorld,
    as_dicts,
    cents,
    raw_cells,
    read_csv,
    read_xlsx,
    sheet_xml,
    stored,
)
from tests.people_world import add, nov
from tests.year_world import TODAY, YearWorld

HOME = "/api/home/expenses/"


@pytest.fixture
def w(db, monkeypatch):
    monkeypatch.setattr(views, "today", lambda: nov(28))
    return ExportWorld()


def client(profile) -> APIClient:
    c = APIClient()
    c.force_login(profile.user)
    return c


def life(w) -> str:
    return f"/api/groups/{w.life.id}/expenses/"


def export(c, url: str, status: int = 200, **params):
    r = c.get(f"{url}export/", params)
    assert r.status_code == status, r.content[:300]
    return r.content if status == 200 else r.json()


def csv_rows(c, url: str, **params) -> list[dict]:
    semicolon = params.get("separator") == "semicolon"
    data = export(c, url, file="csv", **params)
    return as_dicts(read_csv(data, ";" if semicolon else ","))


def listed(c, url: str, **params) -> tuple[list[dict], dict]:
    """Every page of the list route."""
    rows, page = [], 1
    while True:
        r = c.get(url, {**params, "page": page})
        assert r.status_code == 200, r.content[:300]
        body = r.json()
        rows += body["results"]
        if len(rows) >= body["count"]:
            return rows, body["summary"]
        page += 1


# ---- KEY 2: shares ----


def _check_shares(rows: list[dict], expenses: list[Expense], header_of) -> None:
    """Each share stands under its own person, and the row adds up to the amount."""
    assert len(rows) == len(expenses)
    for row, e in zip(rows, expenses, strict=True):
        shares = stored(e)
        for member, owed in shares.items():
            assert cents(row[header_of(member)]) == owed, (e.description, member.display_name)
        filled = {k for k, v in row.items() if k in PEOPLE and v != ""}
        assert filled == {header_of(m) for m, owed in shares.items() if owed}
        assert sum(cents(row[k]) for k in filled) == cents(row["Amount"]) == e.amount_cents


PEOPLE = {"Ann", "Bea", "Gus", "Dan", "Timothy (Oslo)", "Zoe (Oslo)", "Solo Sam"}


def test_member_shares_add_up_to_the_amount_on_every_row(w):
    """KEY 2: all split types, thirds, two payers, a foreign original, a guest, a former member;
    then Home over three groups, a solo group, and a CSV with payments."""
    c = client(w.a)
    in_life = list(Expense.objects.filter(group=w.life).order_by("-date", "-id"))
    assert {e.split_type for e in in_life} == set(SplitType.values)

    def own_name(m: Member) -> str:
        return m.display_name

    _check_shares(csv_rows(c, life(w)), in_life, own_name)
    book = read_xlsx(export(c, life(w)))
    _check_shares(as_dicts(book["Expenses"]), in_life, own_name)

    def home_name(m: Member) -> str:
        if m.profile_id == w.t.id:
            return "Timothy (Oslo)"
        if m.profile_id is None and m.group_id == w.oslo.id:
            return f"{m.display_name} (Oslo)"
        if m.profile_id is None:
            return f"{m.display_name} (Life)"
        return {w.a.id: "Ann", w.b.id: "Bea"}[m.profile_id]

    PEOPLE.update({"Gus (Life)", "Dan (Life)"})
    everywhere = list(Expense.objects.order_by("-date", "-id"))
    _check_shares(csv_rows(c, HOME), everywhere, home_name)

    solo = create_group(w.a, "Mine", "EUR")
    Member.objects.filter(group=solo).update(display_name="Solo Sam")
    me = Member.objects.get(group=solo)
    add(solo, {me: 1234}, {me: 1234}, w.taxi, nov(3), "personal")
    rows = csv_rows(c, f"/api/groups/{solo.id}/expenses/")
    _check_shares(rows, list(Expense.objects.filter(group=solo)), own_name)

    with_payments = csv_rows(c, life(w), payments=1)
    assert [r["Type"] for r in with_payments] == ["expense"] * len(in_life) + ["payment"] * 2
    for row in with_payments:
        shares = sum(cents(row[p]) for p in ("Ann", "Bea", "Gus", "Dan"))
        assert shares == cents(row["Amount"]), row


# ---- KEY 3: formulas ----

FORMULAS = ["=1+1", "+39 02", "-5", "@SUM(A1)", "\t=1", "  =1"]


@pytest.mark.parametrize("text", FORMULAS)
def test_a_formula_text_is_text_and_unchanged_in_excel(w, text):
    """KEY 3: description, notes, member, group and category names."""
    c = client(w.a)
    Expense.objects.filter(pk=w.for_bea.pk).update(description=text, notes=text)
    Member.objects.filter(pk=w.gus.pk).update(display_name=text)
    Group.objects.filter(pk=w.kyoto.pk).update(name=text)
    Category.objects.filter(pk=w.tims.pk).update(name=text)

    data = export(c, HOME)
    assert "<f>" not in sheet_xml(data) and "<f " not in sheet_xml(data)
    ws = load_workbook(io.BytesIO(data))["Expenses"]
    marked = [cell for row in ws.iter_rows() for cell in row if cell.value == text]
    # Description and notes; the group's name on its four rows; the category; Gus as the payer.
    assert len(marked) == 2 + 4 + 1 + 1
    assert all(cell.data_type == "s" and cell.quotePrefix for cell in marked)
    # Gus in the header, with his group: the formula sign is still first.
    header = next(cell for cell in ws[1] if cell.value == f"{text} (Life)")
    assert header.data_type == "s" and header.quotePrefix
    shop = next(cell for row in ws.iter_rows() for cell in row if cell.value == "Market")
    assert not shop.quotePrefix

    rows = read_csv(export(c, HOME, file="csv"))
    flat = [cell for row in rows for cell in row]
    assert text not in flat
    assert flat.count(safe_cell(text)) == 8 and safe_cell(text) == "'" + text


def test_a_negative_amount_is_a_number_not_a_marked_text():
    table = Table("T", [Column("Difference", "cents")], [[-1230]])
    assert raw_cells(to_xlsx([Sheet("T", [table])]))[1] == [("n", "-12.30")]
    assert read_csv(to_csv([table], "comma"))[1] == ["-12.30"]
    assert read_csv(to_csv([table], "semicolon"), ";")[1] == ["-12,30"]


# ---- the list and the file ----

GROUP_FILTERS = [
    {},
    {"from": "2026-11-04"},
    {"to": "2026-11-05"},
    {"category": "{food}"},
    {"member": "{gus}"},
    {"q": "rent"},
    {"payer": "{ann}"},
    {"min_amount": 901},
    {"max_amount": 1000},
    {"source": "recurring"},
    {"split_type": "equal,shares"},
    {"share_of": "{bea}"},
    {"kind": "personal"},
    {"has_receipt": 1},
    {"merchant": "market"},
    {"from": "2026-11-02", "category": "{food}", "share_of": "{gus}", "max_amount": 2000},
]
HOME_FILTERS = [
    {},
    {"from": "2026-11-10", "to": "2026-11-13"},
    {"category": "{food}"},
    {"payer": "{a}"},
    {"share_of": "{b}"},
    {"group": "{kyoto}"},
    {"our_paid": 1},
    {"min_amount": 10, "max_amount": 1000},
    {"q": "rent"},
    {"kind": "shared"},
]


def _named(w, params: dict) -> dict:
    ids = {
        "{food}": w.food.id,
        "{gus}": w.gus.id,
        "{ann}": w.ann.id,
        "{bea}": w.bea.id,
        "{a}": w.a.id,
        "{b}": w.b.id,
        "{kyoto}": w.kyoto.id,
    }
    return {k: ids.get(v, v) for k, v in params.items()}


def _same(c, url: str, home: bool, **params) -> int:
    rows, summary = listed(c, url, **params)
    sheets = read_xlsx(export(c, url, **params))
    table = as_dicts(sheets["Expenses"])
    column = "Amount in EUR" if home else "Amount"
    field = "home_amount_cents" if home else "amount_cents"
    assert [(r["Date"], r["Description"], cents(r["Amount"]), cents(r[column])) for r in table] == [
        (r["date"], r["description"], r["amount_cents"], r[field]) for r in rows
    ], params
    assert len(table) == summary["count"]
    assert sum(cents(r[column]) for r in table) == summary["total_cents"]
    result = as_dicts(sheets["Totals"][1:3])[0]
    assert (int(result["Expenses"]), cents(result["Total"]), cents(result["Our share"])) == (
        summary["count"],
        summary["total_cents"],
        summary["our_share_cents"],
    )
    texts = csv_rows(c, url, **params)
    assert [(r["Date"], cents(r["Amount"])) for r in texts] == [
        (r["Date"], cents(r["Amount"])) for r in table
    ]
    return len(rows)


def test_export_equals_the_list_for_every_filter(w):
    c = client(w.a)
    counts = [_same(c, life(w), False, **_named(w, f)) for f in GROUP_FILTERS]
    assert counts[0] == 9 and all(
        0 < n < 9
        for f, n in zip(GROUP_FILTERS[1:], counts[1:], strict=True)
        if "has_receipt" not in f
    )
    counts = [_same(c, HOME, True, **_named(w, f)) for f in HOME_FILTERS]
    assert counts[0] == 14 and all(0 < n < 14 for n in counts[1:])


def test_export_equals_the_list_for_every_sort(w):
    c = client(w.a)
    for sort in search.SORTS:
        _same(c, life(w), False, sort=sort)
    for sort in search.HOME_SORTS:
        _same(c, HOME, True, sort=sort)


def test_more_than_one_page_is_exported(w):
    for i in range(70):
        create_expense_from_preset(
            w.life,
            preset="equal",
            payer_id=w.ann.id,
            description=f"Row {i}",
            currency="EUR",
            date=nov(1 + i % 28),
            category=w.taxi,
            amount_cents=100 + i,
        )
    assert _same(client(w.a), life(w), False, q="row", sort="amount") == 70
    assert _same(client(w.a), HOME, True, q="row", sort="-amount") == 70


def test_the_export_takes_every_filter_the_list_takes(w):
    """A filter added to a list later must reach its export."""
    from drf_spectacular.generators import SchemaGenerator

    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]

    def names(path: str) -> set[str]:
        return {p["name"] for p in paths[path]["get"].get("parameters", ())}

    own = {"file", "separator"}
    for path, extra in (
        ("/api/groups/{group_id}/expenses/", {"payments"}),
        ("/api/home/expenses/", {"payments"}),
        ("/api/groups/{group_id}/analytics/people/", {"over_from", "over_to"}),
        ("/api/home/analytics/people/", {"over_from", "over_to"}),
        ("/api/groups/{group_id}/analytics/year/", set()),
        ("/api/home/analytics/year/", set()),
    ):
        assert names(f"{path}export/") - own - extra == names(path) - {"page"}, path


# ---- Excel ----


def test_number_cells_hold_the_exact_digits():
    amounts = [5, 123456789, -1230, 0, 100]
    rates = [Decimal("0.00012345"), Decimal("1.95583000"), Decimal("16500.12345678")]
    book = to_xlsx(
        [
            Sheet("Money", [Table("Money", [Column("A", "cents")], [[a] for a in amounts])]),
            Sheet("Rates", [Table("Rates", [Column("R", "rate")], [[r] for r in rates])]),
        ]
    )
    assert raw_cells(book, 1)[1:] == [
        [("n", "0.05")],
        [("n", "1234567.89")],
        [("n", "-12.30")],
        [("n", "0.00")],
        [("n", "1.00")],
    ]
    assert raw_cells(book, 2)[1:] == [
        [("n", str(r))] for r in ("0.00012345", "1.95583000", "16500.12345678")
    ]


def test_no_number_in_a_real_file_has_an_exponent_or_a_tail(w):
    data = export(client(w.a), HOME)
    numbers = [t for row in raw_cells(data)[1:] for kind, t in row if kind == "n" and t]
    assert len(numbers) > 50
    assert all(len(t.partition(".")[2]) in (0, 2, 8) and "E" not in t.upper() for t in numbers)
    rate = as_dicts(read_xlsx(export(client(w.a), life(w)))["Expenses"])[
        [e.id for e in Expense.objects.filter(group=w.life).order_by("-date", "-id")].index(
            w.foreign.id
        )
    ]
    assert Decimal(rate["Rate"]) == w.foreign.rate_used
    assert (rate["Original amount"], rate["Original currency"]) == ("10.00", "USD")


def test_the_excel_file_has_dates_a_fixed_header_and_three_sheets(w):
    book = load_workbook(io.BytesIO(export(client(w.a), life(w))))
    assert book.sheetnames == ["Expenses", "Totals", "Payments"]
    ws = book["Expenses"]
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref == "A1:Q10"
    assert ws["A2"].is_date and ws["A2"].value == datetime.datetime(2026, 11, 15)
    assert ws["E2"].value == 9.99 and ws["E2"].number_format == "#,##0.00"
    assert [c.value for c in ws[1]] == [
        "Date",
        "Description",
        "Category",
        "Sub-category",
        "Amount",
        "Currency",
        "Original amount",
        "Original currency",
        "Rate",
        "Paid by",
        "Split",
        "Ann",
        "Bea",
        "Gus",
        "Dan",
        "Notes",
        "Source",
    ][: ws.max_column]
    two = next(
        r
        for r in as_dicts(read_xlsx(export(client(w.a), life(w)))["Expenses"])
        if r["Amount"] == "25.00"
    )
    assert two["Paid by"] == "Ann 20.00 + Bea 5.00" and two["Split"] == "Equal"


def _block(sheet: list[list[str]], title: str) -> list[dict]:
    """One titled table of a sheet that holds several."""
    at = next(i for i, row in enumerate(sheet) if row and row[0] == title)
    end = next((i for i in range(at + 1, len(sheet)) if not any(sheet[i])), len(sheet))
    width = sum(1 for h in sheet[at + 1] if h)
    return as_dicts([row[:width] for row in sheet[at + 1 : end]])


def test_the_totals_add_up(w):
    totals = read_xlsx(export(client(w.a), life(w)))["Totals"]
    total = cents(_block(totals, "Result")[0]["Total"])
    amounts = Expense.objects.filter(group=w.life).values_list("amount_cents", flat=True)
    assert total == sum(amounts) > 0
    for title in ("Per category", "Per sub-category"):
        assert sum(cents(r["Amount"]) for r in _block(totals, title)) == total
    people = _block(totals, "Per person")
    assert sum(cents(r["Share"]) for r in people) == sum(cents(r["Paid"]) for r in people) == total
    rows = balances.member_summaries(w.life)
    assert {r["Person"]: (cents(r["Paid"]), cents(r["Share"])) for r in people} == {
        m.display_name: (rows[m.id]["paid"], rows[m.id]["owed_share"]) for m in w.life.members.all()
    }


def test_home_totals_are_in_home_currency_and_people_per_currency(w):
    c = client(w.a)
    totals = read_xlsx(export(c, HOME))["Totals"]
    _, summary = listed(c, HOME)
    assert sum(cents(r["Amount"]) for r in _block(totals, "Per category")) == summary["total_cents"]
    people = _block(totals, "Per person")
    for currency in ("EUR", "JPY"):
        rows = [r for r in people if r["Currency"] == currency]
        spent = sum(
            Expense.objects.filter(currency=currency).values_list("amount_cents", flat=True)
        )
        assert sum(cents(r["Share"]) for r in rows) == spent
        assert sum(cents(r["Paid"]) for r in rows) == spent
    tim = next(r for r in people if r["Person"] == "Timothy (Oslo)" and r["Currency"] == "JPY")
    assert (cents(tim["Paid"]), cents(tim["Share"])) == (4800 + 3200, 1600 + 3200)


# ---- CSV ----


@pytest.mark.parametrize(
    ("separator", "sign", "mark"), [("comma", ",", "."), ("semicolon", ";", ",")]
)
def test_a_csv_survives_odd_text_and_has_the_right_decimal_mark(w, separator, sign, mark):
    odd = 'Café "Продукты"; a, b\nsecond line'
    Expense.objects.filter(pk=w.foreign.pk).update(description=odd)
    data = export(client(w.a), life(w), file="csv", separator=separator, q="café")
    assert data.startswith(b"\xef\xbb\xbf") and data.endswith(b"\r\n")
    (row,) = as_dicts(read_csv(data, sign))
    assert row["Description"] == odd
    assert (row["Amount"], row["Original amount"]) == (f"9{mark}09", f"10{mark}00")
    assert Decimal(row["Rate"].replace(mark, ".")) == w.foreign.rate_used
    assert row["Date"] == "2026-11-13"


# ---- payments ----


def test_payments_are_optional_follow_the_expenses_and_only_the_dates(w):
    c = client(w.a)
    plain = csv_rows(c, life(w))
    assert "Type" not in plain[0] and not [h for h in plain[0] if h.startswith("Paid:")]

    everything = csv_rows(c, life(w), payments=1, sort="amount")
    payments = [r for r in everything if r["Type"] == "payment"]
    assert everything[-2:] == payments
    assert [(r["Date"], r["Description"], r["Notes"]) for r in payments] == [
        ("2026-11-25", "Gus paid Bea", ""),
        ("2026-11-20", "Bea paid Ann", "half of it"),
    ]
    some = csv_rows(c, life(w), payments=1, q="rent", to="2026-11-20")
    assert [r["Description"] for r in some] == ["Rent", "Bea paid Ann"]
    sheet = read_xlsx(export(c, life(w), q="rent", to="2026-11-20"))["Payments"]
    assert [r["From"] for r in as_dicts(sheet)] == ["Bea"]

    balances.delete_settlement(w.life, Settlement.objects.get(from_member=w.gus).id)
    assert len([r for r in csv_rows(c, life(w), payments=1) if r["Type"] == "payment"]) == 1


def test_a_solo_group_has_no_payments(w):
    solo = create_group(w.a, "Mine", "EUR")
    url = f"/api/groups/{solo.id}/expenses/"
    c = client(w.a)
    assert list(read_xlsx(export(c, url))) == ["Expenses", "Totals"]
    assert len(read_csv(export(c, url, file="csv", payments=1))) == 1


@pytest.mark.parametrize(("separator", "sign"), [("comma", ","), ("semicolon", ";")])
def test_paid_minus_share_is_the_balance(w, separator, sign):
    """Summed from the file as a person would in Excel; one row has two payers."""
    rows = csv_rows(client(w.a), life(w), payments=1, separator=separator)
    assert [r for r in rows if r["Paid by"] == "Ann 20.00 + Bea 5.00"]
    for r in rows:
        paid = sum(cents(v) for k, v in r.items() if k.startswith("Paid: "))
        assert paid == cents(r["Amount"])
    nets = balances.net_balances(w.life)
    assert any(nets.values())
    for m in w.life.members.all():
        paid = sum(cents(r[f"Paid: {m.display_name}"]) for r in rows)
        share = sum(cents(r[m.display_name]) for r in rows)
        assert paid - share == nets[m.id], m.display_name


def test_a_home_csv_with_payments_adds_up_per_row_and_leaves_them_unconverted(w):
    rows = csv_rows(client(w.a), HOME, payments=1)
    payments = [r for r in rows if r["Type"] == "payment"]
    assert {(r["Group"], r["Currency"]) for r in payments} == {("Life", "EUR"), ("Kyoto", "JPY")}
    assert {r["Amount in EUR"] for r in payments} == {""}
    for r in rows:
        paid = sum(cents(v) for k, v in r.items() if k.startswith("Paid: "))
        assert paid == cents(r["Amount"]), r


# ---- names ----


def test_every_category_has_its_name(w):
    """Another household's, an archived and a hidden one: the names of the list's own tree."""
    c = client(w.a)
    mine = categories.create_category(w.a.main_group_id, "Old hobby")
    add(w.kyoto, {w.k_ann: 100}, {w.k_ann: 100}, mine, nov(11), "personal")
    categories.update_category(w.a.main_group_id, mine, {"archived": True})
    categories.update_category(w.a.main_group_id, w.dining, {"hidden": True})
    names = {}
    for node in categories.tree(w.a.main_group_id, w.kyoto):
        names[node.id] = (node.name, "")
        names.update({k.id: (node.name, k.name) for k in node.children})
    url = f"/api/groups/{w.kyoto.id}/expenses/"
    rows, _ = listed(c, url)
    assert {w.tims.id, mine.id, w.dining.id} <= {r["category"] for r in rows}
    exported = [(r["Category"], r["Sub-category"]) for r in csv_rows(c, url)]
    assert exported == [names[r["category"]] for r in rows]
    # Home's list tree does not know the trip's foreign category; the file names it.
    assert "Tim's hobby" in {r["Category"] for r in csv_rows(c, HOME)}


def test_one_person_is_one_column_under_a_defined_name(w):
    header = read_csv(export(client(w.a), HOME, file="csv"))[0]
    people = header[header.index("Split") + 1 : header.index("Notes")]
    # Ann is "Annie" in Kyoto; Tim is "Tim" there and "Timothy" in the newer Oslo.
    assert people == ["Ann", "Bea", "Gus (Life)", "Timothy (Oslo)", "Dan (Life)", "Zoe (Oslo)"]
    only = read_csv(export(client(w.a), HOME, file="csv", group=w.kyoto.id))[0]
    assert only[only.index("Split") + 1 : only.index("Notes")] == ["Ann", "Bea", "Tim (Kyoto)"]


# ---- edges ----


def test_odd_names_and_texts_still_give_a_file_that_opens(w):
    c = client(w.a)
    Group.objects.filter(pk=w.life.pk).update(name="Дом 家")
    Expense.objects.filter(pk=w.for_bea.pk).update(description="a\x0bb\x1fc", notes="n" * 40_000)
    r = c.get(f"{life(w)}export/")
    assert r["Content-Disposition"] == 'attachment; filename="sharelo-expenses-2026-11-28.xlsx"'
    row = next(x for x in as_dicts(read_xlsx(r.content)["Expenses"]) if x["Description"] == "abc")
    assert row["Notes"] == "n" * 32_767


def test_the_file_is_named_after_the_group(w):
    Group.objects.filter(pk=w.life.pk).update(name='Città & "Co"/2026')
    r = client(w.a).get(f"{life(w)}export/", {"file": "csv"})
    assert r["Content-Disposition"] == 'attachment; filename="sharelo-citta-co-2026-2026-11-28.csv"'
    assert r["Content-Type"] == "text/csv; charset=utf-8" and r["Cache-Control"] == "no-store"


def test_too_many_rows_are_refused_and_one_fewer_is_not(w, monkeypatch):
    c = client(w.a)
    monkeypatch.setattr(exports, "MAX_ROWS", 8)
    body = export(c, life(w), 400)
    assert body["code"] == "export_too_large" and "shorter period" in body["detail"]
    assert export(c, HOME, 400)["code"] == "export_too_large"
    monkeypatch.setattr(exports, "MAX_ROWS", 9)
    assert len(as_dicts(read_xlsx(export(c, life(w)))["Expenses"])) == 9


@pytest.mark.parametrize("bad", [{"file": "pdf"}, {"separator": "tab"}, {"payments": "yes"}])
def test_a_bad_choice_is_refused_and_a_good_one_is_not(w, bad):
    c = client(w.a)
    assert export(c, life(w), 400, **bad)["code"] == "invalid_parameter"
    good = {"file": "csv", "separator": "semicolon", "payments": "1"}
    export(c, life(w), **{k: good[k] for k in bad})


def test_an_empty_list_is_a_file_with_a_header(w):
    c = client(w.a)
    rows = read_csv(export(c, life(w), file="csv", q="nothing-like-this"))
    assert len(rows) == 1 and rows[0][:2] == ["Date", "Description"]
    book = read_xlsx(export(c, HOME, q="nothing-like-this"))
    assert len(book["Expenses"]) == 1


def test_a_guest_of_the_group_may_export_it(w):
    guest = APIClient()
    session = guest.session
    session["guest_member_ids"] = [w.gus.id]
    session.save()
    assert len(csv_rows(guest, life(w))) == 9
    assert guest.get(f"{HOME}export/").status_code == 401


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_an_edit_during_the_export_is_not_half_in_the_file(world, api_a, monkeypatch):
    """Another connection changes the amount after the expenses were read, before the splits."""
    e = create_expense_from_preset(
        world.home,
        preset="equal",
        payer_id=world.member(world.a, world.home).id,
        description="Dinner",
        currency="EUR",
        date=datetime.date(2026, 10, 1),
        category=world.groceries,
        amount_cents=1000,
    )
    real, edited = exports._rows_of, []

    def edit() -> None:
        with transaction.atomic():
            Expense.objects.filter(pk=e.pk).update(amount_cents=9000, original_amount_cents=9000)
            ExpensePayer.objects.filter(expense=e).update(paid_cents=9000)
            ExpenseSplit.objects.filter(expense=e).update(owed_cents=4500)
        connection.close()

    def rows_of(qs):
        def splits_later(row_set):
            thread = threading.Thread(target=edit)
            thread.start()
            thread.join(20)
            edited.append(not thread.is_alive())
            return row_set

        class Late(type(real(qs))):
            def _prefetch_related_objects(self):
                splits_later(self)
                super()._prefetch_related_objects()

        out = real(qs)
        out.__class__ = Late
        return out

    monkeypatch.setattr(exports, "_rows_of", rows_of)
    url = f"/api/groups/{world.home.id}/expenses/"
    (row,) = csv_rows(api_a, url)
    assert edited == [True]
    assert (row["Amount"], row["Ann"], row["Bea"]) == ("10.00", "5.00", "5.00")
    monkeypatch.setattr(exports, "_rows_of", real)
    assert csv_rows(api_a, url)[0]["Amount"] == "90.00"
    assert ExpenseSplit.objects.filter(expense=e).count() == 2


# ---- Compare people ----

NOV = {"from": "2026-11-01", "to": "2026-11-30"}


@pytest.mark.parametrize("scope", ["group", "home"])
@pytest.mark.parametrize(
    "extra", [{}, {"kind": "personal"}, {"kind": "shared"}, {"category": "{food}"}]
)
def test_the_compare_file_holds_the_numbers_of_the_page(w, scope, extra):
    c = client(w.a)
    url = (
        f"/api/groups/{w.life.id}/analytics/people/"
        if scope == "group"
        else "/api/home/analytics/people/"
    )
    extra = _named(w, extra)
    without = {k: v for k, v in extra.items() if k != "category"}
    page = c.get(url, {**NOV, **without}).json()
    shown = c.get(url, {**NOV, **extra}).json()
    wide = {"from": "2026-08-01", "to": "2026-11-30"}
    chart = c.get(url, {**wide, **without}).json()
    asked = {**NOV, **extra, "over_from": wide["from"], "over_to": wide["to"]}
    book = read_xlsx(export(c, url, **asked))

    assert list(book) == ["People", "Categories", "Over time"]
    parts = {"personal": ["Personal"], "shared": ["Shared"]}.get(
        extra.get("kind"), ["Spent", "Shared", "Personal"]
    )
    assert as_dicts(book["People"]) == [
        {
            "Person": p["label"],
            **{f"{h} (EUR)": digits(p[f"{h.lower()}_cents"]) for h in [*parts, "Paid"]},
        }
        for p in page["people"]
    ]
    label = {p["person"]: f"{p['label']} (EUR)" for p in page["people"]}
    rows = as_dicts(book["Categories"])
    assert rows
    for row, cat in zip(rows, shown["categories"], strict=True):
        assert row["Category"] == cat["label"] and cents(row["Total (EUR)"]) == cat["cents"]
        assert {h: cents(row[h]) for h in label.values()} == {
            label[p["person"]]: p["cents"] for p in cat["people"]
        }
        assert cents(row["Ann − Bea (EUR)"]) == cat["diff_cents"]
    times = as_dicts(book["Over time"])
    found = {r["key"]: r for r in chart["over_time"]["rows"]}
    if scope == "group":  # its expenses span 15 days, so the page shows every day of them
        assert [t["Day"] for t in times] == list(found) and len(times) == 15
    else:
        assert [t["Month"] for t in times] == ["2026-08", "2026-09", "2026-10", "2026-11"]
        assert list(found) == ["2026-11"]
    for time in times:
        key = time.pop("Day" if scope == "group" else "Month")
        people = found[key]["people"] if key in found else []
        wanted = dict.fromkeys(label.values(), 0) | {label[p["person"]]: p["cents"] for p in people}
        assert {h: cents(v) for h, v in time.items()} == wanted, key
    # CSV: the same tables under their titles.
    texts = read_csv(export(c, url, file="csv", **asked))
    assert [r[0] for r in texts if len(r) == 1][:1] == ["People"]
    assert [r for r in texts if r and r[0].startswith("2026-")] == [
        r for r in book["Over time"][1:]
    ]


# ---- Year in review ----


@pytest.fixture
def y(db, monkeypatch):
    monkeypatch.setattr(views, "today", lambda: TODAY)
    return YearWorld()


@pytest.mark.parametrize("scope", ["group", "home"])
def test_the_year_file_holds_the_numbers_of_the_page(y, scope):
    c = client(y.a)
    url = (
        f"/api/groups/{y.life.id}/analytics/year/"
        if scope == "group"
        else "/api/home/analytics/year/"
    )
    page = c.get(url, {"year": 2026}).json()
    book = {k: as_dicts(v) for k, v in read_xlsx(export(c, url, year=2026)).items()}
    (year,) = book["Year"]
    assert cents(year["Total (EUR)"]) == page["total_cents"]
    assert cents(year["2025 until 2025-12-24 (EUR)"]) == page["compare"]["total_cents"]
    assert cents(year["Difference (EUR)"]) == page["compare"]["diff_cents"]
    assert cents(year["Average per month (EUR)"]) == page["per_month_cents"]
    assert cents(year["Recurring (EUR)"]) == page["fixed_cents"]

    def pairs(sheet: str, name: str, amount: str = "Amount (EUR)"):
        return [(r[name], cents(r[amount])) for r in book[sheet]]

    def wanted(key: str, field: str = "cents"):
        return [(r["label"], r[field]) for r in page[key]]

    assert pairs("Months", "Month") == [(m["key"], m["cents"]) for m in page["months"]]
    assert pairs("Categories", "Category") == wanted("categories")
    assert sum(c for _, c in pairs("Categories", "Category")) == page["total_cents"]
    changes = [*wanted("grew", "diff_cents"), *wanted("shrank", "diff_cents")]
    assert changes and pairs("Changes", "Category", "Difference (EUR)") == changes
    assert pairs("People", "Person", "Spent (EUR)") == wanted("people", "spent_cents")
    assert pairs("Biggest expenses", "Description") == wanted("top_expenses")
    assert set(pairs("Shops", "Shop")) == {*wanted("shops_by_money"), *wanted("shops_by_visits")}
    if scope == "home":
        assert pairs("Trips", "Trip") == wanted("trips")
    else:
        assert "Trips" not in book


def test_a_year_that_cannot_be_compared_has_no_figure_of_the_year_before(y):
    c = client(y.a)
    url = f"/api/groups/{y.life.id}/analytics/year/"
    page = c.get(url, {"year": 2025}).json()
    assert page["compare"] is None and page["no_compare"]["reason"] == "starts_later"
    text = export(c, url, year=2025, file="csv").decode("utf-8-sig")
    assert "2024" not in text and "Difference" not in text and "Changes" not in text
    assert "2025-01" in text
    r = c.get(f"{url}export/", {"year": 2025})
    assert 'sharelo-life-year-2025-2026-12-24.xlsx"' in r["Content-Disposition"]


# ---- size ----


@pytest.mark.serial
@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["xlsx", "csv"])
def test_ten_thousand_rows_in_time(world, api_a, kind, django_assert_max_num_queries):
    """Serial: a time limit beside other xdist workers would measure them."""
    import time

    for n in range(3):
        add_placeholder_member(world.home, f"P{n}", world.member(world.a, world.home))
    ids = list(world.home.members.order_by("id").values_list("id", flat=True))
    made = Expense.objects.bulk_create(
        Expense(
            group=world.home,
            description=f"Row {i}",
            amount_cents=1000,
            currency="EUR",
            original_amount_cents=1000,
            original_currency="EUR",
            date=datetime.date(2020, 1, 1) + datetime.timedelta(days=i % 2000),
            category=world.groceries,
            split_type="equal",
        )
        for i in range(10_000)
    )
    ExpensePayer.objects.bulk_create(
        ExpensePayer(expense=e, member_id=ids[0], paid_cents=1000) for e in made
    )
    ExpenseSplit.objects.bulk_create(
        ExpenseSplit(expense=e, member_id=m, owed_cents=200) for e in made for m in ids
    )
    start = time.monotonic()
    with django_assert_max_num_queries(30):
        data = export(api_a, f"/api/groups/{world.home.id}/expenses/", file=kind)
    seconds = time.monotonic() - start
    print(f"{kind}: {seconds:.1f} s, {len(data) // 1024} KB")
    assert seconds < 60
    rows = read_csv(data) if kind == "csv" else raw_cells(data)
    assert len(rows) == 10_001


def test_guest_names_join_by_link(w):
    """The fixture's friend really is one account with two names."""
    assert w.o_tim.profile_id == w.k_tim.profile_id and w.o_tim.display_name != w.k_tim.display_name
    assert join_group_by_token(w.oslo.share_token, "Yan").group_id == w.oslo.id
