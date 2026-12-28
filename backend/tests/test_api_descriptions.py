"""069: what a description was last filed as, read from the group's expenses."""

import datetime
import json
from pathlib import Path

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from ledger.models import Category, CategoryPreference, Expense, MerchantMemory, Source
from ledger.services import merchants
from ledger.services.balances import net_balances
from ledger.services.descriptions import MAX_ROWS
from ledger.services.expenses import create_expense_from_preset, delete_expense
from ledger.services.splits import split_for_preset

DAY = datetime.date(2026, 10, 1)


def add(world, description, *, group=None, days=0, payer=None, cents=1250, preset="equal", **over):
    group = group or world.home
    params = over.pop("params", None)
    return create_expense_from_preset(
        group,
        preset=preset,
        payer_id=(payer or world.member(world.a, group)).id,
        params=params,
        description=description,
        currency="EUR",
        date=DAY + datetime.timedelta(days=days),
        category=over.pop("category", world.groceries),
        amount_cents=cents,
        **over,
    )


def read(api, group, text=None):
    res = api.get(f"/api/groups/{group.id}/descriptions/", {} if text is None else {"text": text})
    assert res.status_code == 200, res.content
    return res.json()


def test_the_newest_use_wins_whatever_its_source(world, api_a):
    dining = Category.objects.get(name="Dining out")
    for i, source in enumerate((Source.SPLITWISE, Source.BANK, Source.RECURRING, Source.MANUAL)):
        category = dining if i % 2 else world.groceries
        add(world, "Mercato", days=i, category=category, source=source, external_id=f"x{i}")
        [row] = read(api_a, world.home)
        assert (row["category"], row["last_date"]) == (category.id, f"2026-10-0{i + 1}")


def test_a_deleted_expense_gives_way_to_the_one_before(world, api_a):
    add(world, "Mercato", preset="personal")
    newest = add(world, "Mercato", days=1)
    assert read(api_a, world.home)[0]["split"]["preset"] == "equal"
    delete_expense(newest)
    assert read(api_a, world.home)[0]["split"]["preset"] == "personal"
    assert read(api_a, world.home, "Mercato")[0]["split"]["preset"] == "personal"


def test_another_groups_descriptions_never_appear(world, api_a):
    add(world, "Secret gift", group=world.rome)
    add(world, "Mercato")
    assert [r["description"] for r in read(api_a, world.home)] == ["Mercato"]
    assert read(api_a, world.home, "Secret gift") == []
    assert len(read(api_a, world.rome, "Secret gift")) == 1


def test_one_row_per_shop_key_newest_first(world, api_a):
    add(world, "Rent 2025")
    add(world, "Rent 2026", days=1)
    add(world, "Taxi", days=2)
    assert [r["description"] for r in read(api_a, world.home)] == ["Taxi", "Rent 2026"]


SPLITS = [
    ("equal", {}, 1251),
    ("equal", {}, 1),
    ("personal", {}, 1250),
    ("full_for_other", {}, 1250),
    ("percentage", (7000, 3000), 1250),
    ("percentage", (500, 9500), 20),
]


@pytest.mark.parametrize(("preset", "params", "cents"), SPLITS)
def test_the_split_read_back_gives_the_same_cents(world, api_a, preset, params, cents):
    ann, bea = world.member(world.a, world.home), world.member(world.b, world.home)
    if params:
        params = {"basis_points": {ann.id: params[0], bea.id: params[1]}}
    e = add(world, "Mercato", preset=preset, params=params, cents=cents)
    split = read(api_a, world.home)[0]["split"]
    assert split["preset"] == preset
    again = split_for_preset(split["preset"], cents, [ann.id, bea.id], ann.id, split["params"])
    stored = {s.member_id: s.owed_cents for s in e.splits.all()}
    assert {m: c for m, c in again.items() if c} == {m: c for m, c in stored.items() if c}
    if preset == "full_for_other":
        assert split["params"] == {"other_id": bea.id}


@pytest.mark.parametrize(
    ("preset", "key", "values", "cents"),
    [
        ("exact", "cents", (333, 917), 1250),
        ("percentage", "basis_points", (3300, 6700), 1250),  # not a step the form has
        ("percentage", "basis_points", (7000, 3000), 4),  # 65 % gives the same cents
        ("shares", "shares", (3, 4), 1250),
    ],
)
def test_a_split_only_cents_can_repeat_is_null(world, api_a, preset, key, values, cents):
    ids = [world.member(p, world.home).id for p in (world.a, world.b)]
    params = {key: dict(zip(ids, values, strict=True))}
    add(world, "Mercato", preset=preset, params=params, cents=cents)
    row = read(api_a, world.home)[0]
    assert row["split"] is None
    assert row["category"] == world.groceries.id


def test_shares_come_back_when_the_shop_memory_knows_them(world, api_a):
    ids = [world.member(p, world.home).id for p in (world.a, world.b)]
    params = {"shares": {str(ids[0]): 3, str(ids[1]): 4}}
    add(world, "Mercato", preset="shares", params=params)
    learn(world, "Mercato", preset="shares", params=params)
    assert read(api_a, world.home)[0]["split"] == {"preset": "shares", "params": params}


def test_a_member_who_joined_later_is_not_added_to_an_earlier_equal_split(world, api_a):
    from ledger.services.groups import join_group_by_token

    add(world, "Mercato")
    first_two = sorted(world.home.members.values_list("id", flat=True))
    join_group_by_token(world.home.share_token, "Dan", None)
    split = read(api_a, world.home)[0]["split"]
    assert split == {"preset": "shares", "params": {"shares": {str(m): 1 for m in first_two}}}


def test_equal_among_some_comes_back_as_shares_of_one(world, api_a):
    ann, bea, _ = sorted(world.rome.members.values_list("id", flat=True))
    params = {"shares": {str(ann): 1, str(bea): 1}}
    add(world, "Taxi", group=world.rome, preset="shares", params=params, cents=1251)
    assert read(api_a, world.rome)[0]["split"] == {"preset": "shares", "params": params}


def learn(world, text, **over):
    values = {"preset": "equal", "params": {}, "category": world.groceries, **over}
    values.setdefault("description", text)
    return merchants.learn(world.home, text=text, **values)


def test_text_reaches_past_the_list_then_the_bank_memory(world, api_a):
    add(world, "Old shop", days=-1)
    for i in range(MAX_ROWS):
        name = "shop" + "".join(chr(97 + int(d)) for d in str(i))
        add(world, name)
    rows = read(api_a, world.home)
    assert len(rows) == MAX_ROWS
    assert "Old shop" not in [r["description"] for r in rows]
    assert [r["description"] for r in read(api_a, world.home, "OLD SHOP 44")] == ["Old shop"]

    assert read(api_a, world.home, "Esselunga") == []
    learn(world, "ESSELUNGA SPA 4417 MILANO", description="Groceries run")
    [row] = read(api_a, world.home, "Esselunga")
    assert (row["description"], row["payer"], row["last_date"]) == ("Groceries run", None, None)
    assert row["split"] == {"preset": "equal", "params": {}}


@pytest.mark.parametrize("text", ["2026", "SRL", "Roma", "SumUp *"])
def test_a_text_that_strips_to_nothing_still_has_its_row(world, api_a, text):
    add(world, text)
    assert [r["description"] for r in read(api_a, world.home)] == [text]
    assert [r["description"] for r in read(api_a, world.home, text)] == [text]


def test_a_blank_description_has_no_row(world, api_a):
    add(world, "")
    add(world, "Mercato")
    assert [r["description"] for r in read(api_a, world.home)] == ["Mercato"]


@pytest.mark.parametrize("text", ["", "  ", "x" * 301, "a\x00b"])
def test_unreadable_text_is_refused_by_name(world, api_a, text):
    res = api_a.get(f"/api/groups/{world.home.id}/descriptions/", {"text": text})
    assert res.status_code == 400
    assert res.json()["code"] == "invalid_parameter"
    assert "text=" in res.json()["detail"]


def test_only_a_category_this_person_is_offered_is_named(world, api_a, api_b):
    food = world.groceries.parent
    own = Category.objects.create(name="Ours", parent=food, owner=world.home, is_default=False)
    foreign = Category.objects.create(
        name="Theirs", parent=food, owner=world.rome, is_default=False
    )
    archived = Category.objects.create(
        name="Old", parent=food, owner=world.home, is_default=False, archived_at=timezone.now()
    )
    hidden = Category.objects.get(name="Dining out")
    CategoryPreference.objects.create(group=world.home, category=hidden, hidden_at=timezone.now())
    cases = {"own": own, "foreign": foreign, "archived": archived, "hidden": hidden}
    for name, category in cases.items():
        add(world, name, category=category)
    got = {r["description"]: r["category"] for r in read(api_a, world.home)}
    assert got == {"own": own.id, "foreign": None, "archived": None, "hidden": None}


def test_several_payers_repeat_only_an_equal_split(world, api_a):
    from ledger.services.expenses import create_expense

    ann, bea = world.member(world.a, world.home).id, world.member(world.b, world.home).id
    common = {"currency": "EUR", "date": DAY, "category": world.groceries, "amount_cents": 1000}
    payers = {ann: 600, bea: 400}
    half = {ann: 500, bea: 500}
    create_expense(
        world.home, description="Fair", payers=payers, splits=half, split_type="equal", **common
    )
    create_expense(
        world.home,
        description="Odd",
        payers=payers,
        splits={ann: 1000},
        split_type="exact",
        **common,
    )
    got = {r["description"]: r["split"] for r in read(api_a, world.home)}
    assert got == {"Fair": {"preset": "equal", "params": {}}, "Odd": None}


def test_query_count_does_not_grow_with_the_list(world, api_a):
    def queries():
        with CaptureQueriesContext(
            connection,
        ) as seen:
            read(api_a, world.home)
        return len(seen)

    add(world, "one")
    few = queries()
    for name in ("two", "three", "four", "five", "six"):
        add(world, name)
    assert queries() == few


# ---- bank import keeps its own memory (030, 040) ----


def pending_row(world, text):
    from importers.banks.review import suggest_many
    from importers.models import PendingBankRow
    from ledger.models import ImportBatch

    batch = ImportBatch.objects.create(group=world.home, source=Source.BANK, label="t")
    row = PendingBankRow.objects.create(
        group=world.home,
        import_batch=batch,
        uploaded_by=world.member(world.a, world.home),
        source=Source.BANK,
        external_id=f"bk:t:{text}",
        date=DAY + datetime.timedelta(days=30),
        amount_cents=990,
        currency="EUR",
        description=text,
        raw={},
    )
    return suggest_many(world.home, [row])[row.id]


def test_typing_a_new_shop_creates_no_bank_memory(world, api_a):
    body = world.expense_body(world.home, world.a, description="Mercato")
    assert (
        api_a.post(f"/api/groups/{world.home.id}/expenses/", body, format="json").status_code == 201
    )
    assert read(api_a, world.home, "Mercato")[0]["split"]["preset"] == "equal"
    assert not MerchantMemory.all_objects.exists()
    hint = pending_row(world, "Mercato")
    assert (hint.basis, hint.bulk_eligible) == ("none", False)


def test_typing_a_known_shop_still_refreshes_its_bank_memory(world, api_a):
    learn(world, "Mercato", preset="personal")
    dining = Category.objects.get(name="Dining out")
    body = world.expense_body(world.home, world.a, description="mercato 7", category=dining.id)
    assert (
        api_a.post(f"/api/groups/{world.home.id}/expenses/", body, format="json").status_code == 201
    )
    memory = MerchantMemory.objects.get()
    assert (memory.description, memory.category, memory.preset) == ("mercato 7", dining, "personal")
    hint = pending_row(world, "Mercato")
    assert (hint.basis, hint.bulk_eligible) == ("history", True)


# ---- the buttons (the bodies are built by the form, see quickAdd.test.tsx) ----

FIXTURE = Path(__file__).parent / "fixtures" / "069_who_how_bodies.json"


def _rows(expense):
    return (
        {p.member_id: p.paid_cents for p in expense.payers.all()},
        {s.member_id: s.owed_cents for s in expense.splits.all()},
        expense.split_type,
    )


def _post_button(world, api, button, cents):
    ann, bea = world.member(world.a, world.home), world.member(world.b, world.home)
    text = json.dumps(json.loads(FIXTURE.read_text())["bodies"][button])
    text = text.replace('"$me"', str(ann.id)).replace('"$other"', str(bea.id))
    body = {
        **json.loads(text),
        "amount_cents": cents,
        "description": button,
        "date": "2026-10-01",
        "category": world.groceries.id,
    }
    res = api.post(f"/api/groups/{world.home.id}/expenses/", body, format="json")
    assert res.status_code == 201, res.content
    return Expense.objects.get(pk=res.json()["id"])


@pytest.mark.parametrize("cents", [1, 1250, 3333])
@pytest.mark.parametrize("button", ["only_me", "only_other"])
def test_only_me_gives_the_same_rows_as_the_personal_preset(world, api_a, button, cents):
    payer = world.member(world.a if button == "only_me" else world.b, world.home)
    typed = _post_button(world, api_a, button, cents)
    preset = add(world, "preset", payer=payer, preset="personal", cents=cents)
    assert _rows(typed) == _rows(preset) == ({payer.id: cents}, {payer.id: cents}, "personal")
    assert set(net_balances(world.home).values()) == {0}


@pytest.mark.parametrize(
    ("button", "net_of_me"), [("equal", 625), ("all_for_other", 1250), ("other_paid_equal", -625)]
)
def test_the_other_buttons_move_the_balance(world, api_a, button, net_of_me):
    _post_button(world, api_a, button, 1250)
    ann, bea = world.member(world.a, world.home), world.member(world.b, world.home)
    nets = net_balances(world.home)
    assert (nets[ann.id], nets[bea.id]) == (net_of_me, -net_of_me)
