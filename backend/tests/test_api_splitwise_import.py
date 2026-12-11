"""Splitwise API import page (046): routes `splitwise/{groups,stats,preview,import}/`.

Splitwise is the `MultiFakeClient` (recorded fixtures of 019 plus a second group); the views'
`client_for` is patched to hand it out only for the right key, like Splitwise would."""

import datetime
from decimal import Decimal

import pytest

from importers.api import splitwise_api_views
from importers.splitwise import importer
from importers.splitwise.mapper import MappedExpense
from ledger.errors import LedgerError
from ledger.models import (
    ExchangeRate,
    Expense,
    Group,
    GroupLink,
    ImportBatch,
    Member,
    Settlement,
)
from ledger.services import expenses as expenses_service
from ledger.services.balances import net_balances
from tests.splitwise_fakes import (
    ALICE,
    BEA,
    CARL,
    SW_GROUP_ID,
    TRIP_ID,
    MultiFakeClient,
    load,
)

pytestmark = pytest.mark.django_db

KEY = "sw-test-key-7f3e9a1c55d2b8e4"


@pytest.fixture
def usd_rate():
    ExchangeRate.objects.create(
        date=datetime.date(2021, 8, 10), currency="USD", rate_to_eur=Decimal("1.25")
    )


@pytest.fixture
def sw(monkeypatch):
    holder = {"client": MultiFakeClient(), "keys": []}

    def client_for(key: str):
        holder["keys"].append(key)
        if key != KEY:
            raise LedgerError("splitwise_key_invalid", "Splitwise did not accept this API key")
        return holder["client"]

    monkeypatch.setattr(splitwise_api_views, "client_for", client_for)
    return holder


def call(client, route: str, body: dict | None = None, key: str | None = KEY):
    headers = {} if key is None else {"HTTP_X_SPLITWISE_KEY": key}
    return client.post(f"/api/splitwise/{route}/", body or {}, format="json", **headers)


CASA_PEOPLE = {str(ALICE): "me", str(BEA): "new", str(CARL): "new"}


def casa_new(**extra) -> dict:
    return {
        "splitwise_group_id": SW_GROUP_ID,
        "target": {"new": {"name": "Casa", "currency": "EUR"}},
        "people": CASA_PEOPLE,
        **extra,
    }


def counts() -> dict[str, int]:
    return {
        "groups": Group.objects.count(),
        "members": Member.objects.count(),
        "batches": ImportBatch.objects.count(),
        "expenses": Expense.all_objects.count(),
        "settlements": Settlement.all_objects.count(),
        "links": GroupLink.objects.count(),
    }


def sw_eur_balances() -> dict[str, int]:
    out = {}
    for m in load("group.json")["group"]["members"]:
        for b in m["balance"]:
            if b["currency_code"] == "EUR":
                out[m["first_name"]] = importer.parse_signed_cents(b["amount"])
    return out


# ---- KEY pair ----


def test_wrong_payer_mapping_fails_balance_check_and_import_is_refused(
    world, api_a, sw, usd_rate, monkeypatch
):
    """KEY (046): a mapping that hands each expense's payment to the wrong member makes the
    planned balances differ from Splitwise's, so the preview disables Import and the import
    itself refuses, writing nothing — not even the new group.

    What this does NOT guard: a user who swaps two people in Match people cannot be caught by
    any balance check, because each Splitwise person's balance is compared with the member they
    were mapped to; both sides move together."""
    real = importer.map_expense

    def wrong_payer(raw, **kw):
        row = real(raw, **kw)
        if isinstance(row, MappedExpense) and len(row.splits) > 1:
            payer = min(row.payers)
            other = next(m for m in sorted(row.splits) if m != payer)
            row.payers = {other: row.amount_cents}
        return row

    monkeypatch.setattr(importer, "map_expense", wrong_payer)
    before = counts()

    res = call(api_a, "preview", casa_new())
    assert res.status_code == 200, res.content
    body = res.json()
    assert body["can_import"] is False
    assert body["refusal_code"] == "balance_mismatch"
    assert [b for b in body["balances"] if b["status"] == "diff"]

    res = call(api_a, "import", casa_new())
    assert res.status_code == 400, res.content
    assert res.json()["code"] == "balance_mismatch"
    assert counts() == before


def test_matching_balances_enable_import_and_import_writes_them(world, api_a, sw, usd_rate):
    res = call(api_a, "preview", casa_new())
    body = res.json()
    assert res.status_code == 200, body
    assert body["can_import"] is True and body["refusal_code"] is None
    eur = [b for b in body["balances"] if b["currency"] == "EUR"]
    usd = [b for b in body["balances"] if b["currency"] == "USD"]
    assert {b["status"] for b in eur} <= {"ok", "ok_adjusted"} and len(eur) == 3
    assert {b["status"] for b in usd} == {"not_compared"}

    res = call(api_a, "import", casa_new())
    assert res.status_code == 201, res.content
    out = res.json()
    group = Group.objects.get(pk=out["group_id"])
    names = dict(Member.objects.filter(group=group).values_list("id", "display_name"))
    nets = {names[m]: c for m, c in net_balances(group).items()}
    # Our EUR nets = Splitwise's EUR balance + the one cent moved on Rent (sw id 5) + the USD
    # row converted at our rate (Splitwise keeps that one apart, in USD).
    planned = {b["name"]: b["ours_cents"] for b in eur}
    usd_nets = {b["name"]: b["ours_cents"] for b in usd}
    assert {n: nets.get(n, 0) for n in planned} == {
        n: planned[n] + usd_nets.get(n, 0) for n in planned
    }
    for b in eur:
        assert b["ours_cents"] - b["splitwise_cents"] in (-1, 0, 1)
    assert out["created_expenses"] + out["created_payments"] == (
        body["counts"]["expenses"] + body["counts"]["personal"] + body["counts"]["payments"]
    )


# ---- connect / list / stats ----


def test_fetch_groups_lists_every_group_except_non_group_expenses(world, api_a, sw):
    res = call(api_a, "groups")
    assert res.status_code == 200, res.content
    body = res.json()
    assert body["me"] == {"id": ALICE, "name": "Alice Rossi"}
    assert [g["id"] for g in body["groups"]] == [SW_GROUP_ID, TRIP_ID]
    casa = body["groups"][0]
    assert casa["name"] == "Casa"
    assert [m["name"] for m in casa["members"]] == ["Alice Rossi", "Bea Bianchi", "Carl Verdi"]
    assert casa["imported_into"] == [] and casa["imported_elsewhere"] is False


def test_imported_into_names_only_the_callers_groups(world, api_a, sw):
    ImportBatch.objects.create(
        group=world.home, source="splitwise", label="x", splitwise_group_id=SW_GROUP_ID
    )
    casa = call(api_a, "groups").json()["groups"][0]
    assert casa["imported_into"] == [{"group_id": world.home.id, "name": "Home"}]
    assert casa["imported_elsewhere"] is False


def test_imported_elsewhere_reveals_no_group_name(world, api_c, sw):
    ImportBatch.objects.create(
        group=world.home, source="splitwise", label="x", splitwise_group_id=SW_GROUP_ID
    )
    res = call(api_c, "groups")
    casa = res.json()["groups"][0]
    assert casa["imported_into"] == [] and casa["imported_elsewhere"] is True
    assert b"Home" not in res.content


def test_group_stats_count_live_rows_and_date_range(world, api_a, sw):
    res = call(api_a, "stats", {"splitwise_group_id": SW_GROUP_ID})
    assert res.status_code == 200, res.content
    body = res.json()
    assert (body["expenses"], body["payments"], body["deleted"]) == (8, 1, 1)
    assert (body["first_date"], body["last_date"]) == ("2021-07-01", "2021-08-10")
    assert body["currencies"] == {"EUR": 8, "USD": 1}
    people = {p["sw_user_id"]: p for p in body["people"]}
    assert people[ALICE]["is_me"] is True and people[BEA]["is_me"] is False
    assert all(p["has_amounts"] for p in people.values())


def test_suggested_currency_is_the_most_used(world, api_a, sw):
    group, expenses = sw["client"].groups[TRIP_ID]
    for e in expenses:
        e["currency_code"] = "GBP"
    sw["client"].user["default_currency"] = "EUR"
    body = call(api_a, "stats", {"splitwise_group_id": TRIP_ID}).json()
    assert body["suggested_currency"] == "GBP"
    assert (
        call(api_a, "stats", {"splitwise_group_id": SW_GROUP_ID}).json()["suggested_currency"]
        == "EUR"
    )


# ---- importing ----


def trip_new(**extra) -> dict:
    return {
        "splitwise_group_id": TRIP_ID,
        "target": {"new": {"name": "Lisbon", "currency": "EUR"}},
        "people": {str(ALICE): "me", str(BEA): "new"},
        **extra,
    }


def test_importing_two_groups_creates_two_groups_linked_to_home(world, api_a, sw, usd_rate):
    first = call(api_a, "import", casa_new())
    second = call(api_a, "import", trip_new())
    assert first.status_code == 201 and second.status_code == 201, second.content
    for out in (first.json(), second.json()):
        group = Group.objects.get(pk=out["group_id"])
        link = GroupLink.objects.get(profile=world.a, sub_group=group)
        assert link.main_group_id == world.home.id and link.active is True
        assert ImportBatch.objects.get(pk=out["batch_id"]).splitwise_group_id in (
            SW_GROUP_ID,
            TRIP_ID,
        )
    lisbon = Group.objects.get(pk=second.json()["group_id"])
    names = dict(Member.objects.filter(group=lisbon).values_list("id", "display_name"))
    assert {names[m]: c for m, c in net_balances(lisbon).items()} == {
        "Ann": 4000,
        "Bea Bianchi": -4000,
    }


def test_new_group_is_not_linked_when_it_is_home_itself(world, api_a, sw):
    body = trip_new(target={"group_id": world.home.id}, people={str(ALICE): "me", str(BEA): 0})
    body["people"][str(BEA)] = world.member(world.b, world.home).id
    links = GroupLink.objects.count()
    res = call(api_a, "import", body)
    assert res.status_code == 201, res.content
    assert res.json()["group_id"] == world.home.id
    assert GroupLink.objects.count() == links


def test_reimport_creates_nothing(world, api_a, sw):
    body = trip_new()
    first = call(api_a, "import", body).json()
    again = trip_new(target={"group_id": first["group_id"]})
    again["people"] = {
        str(ALICE): "me",
        str(BEA): Member.objects.get(group_id=first["group_id"], display_name="Bea Bianchi").id,
    }
    pre = call(api_a, "preview", again).json()
    assert pre["can_import"] is True and pre["nothing_new"] is True
    assert pre["counts"]["existing"] == 2
    res = call(api_a, "import", again)
    assert res.status_code == 201, res.content
    out = res.json()
    assert out["created_expenses"] == 0 and out["created_payments"] == 0
    assert ImportBatch.objects.get(pk=out["batch_id"]).rows_created == 0
    assert Expense.objects.filter(group_id=first["group_id"]).count() == 2


def test_preview_writes_nothing(world, api_a, sw, usd_rate):
    before = counts()
    assert call(api_a, "preview", casa_new()).status_code == 200
    assert counts() == before


def test_lost_answer_on_new_target_refusal_names_the_group_imported_into(world, api_a, sw):
    first = call(api_a, "import", trip_new()).json()
    # The answer was lost; the page previews the same "new" choice again.
    pre = call(api_a, "preview", trip_new()).json()
    assert pre["refusal_code"] == "rows_in_other_group" and pre["can_import"] is False
    assert pre["imported_into"] == {"group_id": first["group_id"], "name": "Lisbon"}
    assert "Already imported into Lisbon" in pre["refusal"]


def test_preview_into_the_group_imported_into_shows_nothing_new(world, api_a, sw):
    first = call(api_a, "import", trip_new()).json()
    bea = Member.objects.get(group_id=first["group_id"], display_name="Bea Bianchi")
    pre = call(
        api_a,
        "preview",
        trip_new(
            target={"group_id": first["group_id"]},
            people={str(ALICE): "me", str(BEA): bea.id},
        ),
    ).json()
    assert pre["nothing_new"] is True and pre["refusal_code"] is None


def test_rows_in_someone_elses_group_reveal_no_name(world, api_a, api_c, sw):
    call(api_a, "import", trip_new(target={"new": {"name": "Secret trip", "currency": "EUR"}}))
    res = call(api_c, "preview", trip_new())
    body = res.json()
    assert body["refusal_code"] == "rows_in_other_group"
    assert body["imported_into"] is None
    assert b"Secret trip" not in res.content


def test_rows_held_by_another_group_refuse_import(world, api_a, sw):
    call(api_a, "import", trip_new())
    before = counts()
    res = call(api_a, "import", trip_new())
    assert res.status_code == 400 and res.json()["code"] == "rows_in_other_group"
    assert res.json()["data"]["imported_into"]["name"] == "Lisbon"
    assert counts() == before


# ---- people ----


def test_unmapped_person_with_amounts_is_refused(world, api_a, sw):
    body = trip_new(people={str(ALICE): "me", str(BEA): "ignore"})
    pre = call(api_a, "preview", body).json()
    assert pre["refusal_code"] == "unmapped_person" and "Bea Bianchi" in pre["refusal"]
    assert call(api_a, "import", body).status_code == 400


def test_person_without_amounts_may_be_ignored(world, api_a, sw):
    group, expenses = sw["client"].groups[TRIP_ID]
    group["members"].append({"id": CARL, "first_name": "Carl", "last_name": "Verdi", "balance": []})
    body = trip_new(people={str(ALICE): "me", str(BEA): "new", str(CARL): "ignore"})
    assert call(api_a, "preview", body).json()["can_import"] is True


def test_two_people_to_one_member_refused(world, api_a, sw):
    pre = call(api_a, "preview", trip_new(people={str(ALICE): "me", str(BEA): "me"})).json()
    assert pre["refusal_code"] == "map_not_one_to_one"


def test_member_of_another_group_refused(world, api_a, sw):
    rome_bea = world.member(world.b, world.rome).id
    body = trip_new(
        target={"group_id": world.home.id}, people={str(ALICE): "me", str(BEA): rome_bea}
    )
    assert call(api_a, "preview", body).json()["refusal_code"] == "member_not_in_group"


def test_existing_member_target_accepted(world, api_a, sw):
    home_bea = world.member(world.b, world.home).id
    body = trip_new(
        target={"group_id": world.home.id}, people={str(ALICE): "me", str(BEA): home_bea}
    )
    assert call(api_a, "preview", body).json()["can_import"] is True


def test_new_person_name_taken_refused(world, api_a, sw):
    expenses_service  # noqa: B018  (imported for symmetry with the other import tests)
    Member.objects.create(group=world.home, display_name="Bea Bianchi")
    body = trip_new(target={"group_id": world.home.id})
    assert call(api_a, "preview", body).json()["refusal_code"] == "name_taken"


def test_new_person_is_created_as_placeholder(world, api_a, sw):
    out = call(api_a, "import", trip_new()).json()
    assert out["members_created"][0]["display_name"] == "Bea Bianchi"
    bea = Member.objects.get(pk=out["members_created"][0]["id"])
    assert bea.profile is None and bea.guest_claimed_at is None


# ---- target ----


def test_target_group_not_mine_is_404(world, api_c, sw):
    res = call(api_c, "preview", trip_new(target={"group_id": world.home.id}))
    assert res.status_code == 404 and res.json()["code"] == "not_found"


def test_target_group_mine_is_accepted(world, api_b, sw):
    body = trip_new(
        target={"group_id": world.home.id},
        people={str(ALICE): world.member(world.a, world.home).id, str(BEA): "me"},
    )
    assert call(api_b, "preview", body).json()["can_import"] is True


def test_guest_gets_401(world, sw):
    res = call(world.guest_client(), "preview", trip_new())
    assert res.status_code == 401
    assert sw["keys"] == []


# ---- currency ----


def test_target_currency_without_splitwise_balances_is_refused(world, api_a, sw):
    # Rates exist, so every row converts: only the balance comparison can refuse.
    ExchangeRate.objects.create(
        date=datetime.date(2022, 4, 29), currency="USD", rate_to_eur=Decimal("1.10")
    )
    body = trip_new(target={"new": {"name": "Lisbon", "currency": "USD"}})
    pre = call(api_a, "preview", body).json()
    assert pre["refusal_code"] == "balance_not_comparable" and pre["can_import"] is False
    assert "EUR" in pre["refusal"]
    before = counts()
    res = call(api_a, "import", body)
    assert res.status_code == 400 and res.json()["code"] == "balance_not_comparable"
    assert counts() == before


def test_target_currency_matching_splitwise_balances_is_accepted(world, api_a, sw):
    assert call(api_a, "preview", trip_new()).json()["can_import"] is True


def test_all_zero_splitwise_balances_are_comparable_in_any_currency(world, api_a, sw):
    group, expenses = sw["client"].groups[TRIP_ID]
    for m in group["members"]:
        m["balance"] = [{"currency_code": "EUR", "amount": "0.0"}]
    # A settled group: the payment brings both nets to zero, in Splitwise and here.
    expenses.append(
        {
            **expenses[0],
            "id": 9003,
            "payment": True,
            "cost": "40.00",
            "description": "Payment",
            "users": [
                {"user_id": BEA, "user": {"id": BEA}, "paid_share": "40.00", "owed_share": "0"},
                {"user_id": ALICE, "user": {"id": ALICE}, "paid_share": "0", "owed_share": "40.00"},
            ],
        }
    )
    for e in expenses:
        e["currency_code"] = "GBP"
    pre = call(api_a, "preview", trip_new(target={"new": {"name": "L", "currency": "GBP"}})).json()
    assert pre["can_import"] is True, pre["refusal"]


def test_foreign_rows_keep_original_amount_and_rate_used(world, api_a, sw, usd_rate):
    out = call(api_a, "import", casa_new()).json()
    hotel = Expense.objects.get(group_id=out["group_id"], external_id="8")
    assert (hotel.amount_cents, hotel.original_amount_cents, hotel.original_currency) == (
        800,
        1000,
        "USD",
    )
    assert hotel.rate_used == Decimal("0.8")  # USD -> EUR at 1 EUR = 1.25 USD


def test_missing_rate_refuses_with_rates_missing(world, api_a, sw):
    # 049 re-aimed this test (was `..._with_no_rate`, code `bad_splitwise_rows`): the property
    # "a row without a rate refuses the import" is unchanged; the refusal now names the
    # currency and days so the page can ask for a rate.
    pre = call(api_a, "preview", casa_new()).json()
    assert pre["refusal_code"] == "rates_missing"
    assert pre["can_import"] is False
    assert [m["currency"] for m in pre["rates_missing"]] == ["USD"]
    res = call(api_a, "import", casa_new())
    assert res.status_code == 400
    assert res.json()["code"] == "rates_missing"


# ---- CSV <-> API ----


def _csv_row(group, member, category) -> None:
    expenses_service.create_expense(
        group,
        description="From CSV",
        amount_cents=100,
        currency="EUR",
        date=datetime.date(2026, 1, 1),
        category=category,
        payers={member.pk: 100},
        splits={member.pk: 100},
        split_type="personal",
        source="splitwise",
        external_id="swcsv:EUR:" + "0" * 64,
    )


def _into_home(world) -> dict:
    return trip_new(
        target={"group_id": world.home.id},
        people={str(ALICE): "me", str(BEA): world.member(world.b, world.home).id},
    )


def test_api_import_into_csv_imported_group_needs_confirmation(world, api_a, sw):
    _csv_row(world.home, world.member(world.a, world.home), world.groceries)
    pre = call(api_a, "preview", _into_home(world)).json()
    assert pre["other_route_present"] is True
    assert pre["refusal_code"] == "csv_import_present" and pre["can_import"] is False
    res = call(api_a, "import", _into_home(world))
    assert res.status_code == 400 and res.json()["code"] == "csv_import_present"


def test_api_import_into_csv_imported_group_with_confirmation_imports(world, api_a, sw):
    _csv_row(world.home, world.member(world.a, world.home), world.groceries)
    body = _into_home(world) | {"accept_other_route": True}
    assert call(api_a, "preview", body).json()["can_import"] is True
    res = call(api_a, "import", body)
    assert res.status_code == 201, res.content
    assert res.json()["created_expenses"] == 2


# ---- request validation ----


def test_missing_key_header_is_400(world, api_a, sw):
    for key in (None, "", "   "):
        res = call(api_a, "groups", key=key)
        assert res.status_code == 400 and res.json()["code"] == "missing_api_key"


@pytest.mark.parametrize(
    "body",
    [
        {"splitwise_group_id": "556"},
        {"splitwise_group_id": True},
        {"splitwise_group_id": 0},
        {"splitwise_group_id": 2**63},
        {"splitwise_group_id": TRIP_ID, "target": {"group_id": 1, "new": {}}},
        {"splitwise_group_id": TRIP_ID, "target": {"new": {"name": "", "currency": "EUR"}}},
        {"splitwise_group_id": TRIP_ID, "target": {"new": {"name": "x", "currency": "eur"}}},
        {"splitwise_group_id": TRIP_ID, "target": {"group_id": "1"}},
        {
            "splitwise_group_id": TRIP_ID,
            "target": {"new": {"name": "x", "currency": "EUR"}},
            "people": {"abc": "me"},
        },
        {
            "splitwise_group_id": TRIP_ID,
            "target": {"new": {"name": "x", "currency": "EUR"}},
            "people": {str(ALICE): "boss"},
        },
        {
            "splitwise_group_id": TRIP_ID,
            "target": {"new": {"name": "x", "currency": "EUR"}},
            "people": {"424242": "new"},
        },
        {
            "splitwise_group_id": TRIP_ID,
            "target": {"new": {"name": "x", "currency": "EUR"}},
            "accept_other_route": "yes",
        },
    ],
)
def test_malformed_body_is_400_invalid_request(world, api_a, sw, body):
    res = call(api_a, "preview", body)
    assert res.status_code == 400, res.content
    assert res.json()["code"] == "invalid_request"


def test_preview_counts_unknown_categories_and_flags_foreign_rows(world, api_a, sw, usd_rate):
    """Ticket scope step 3 (result review point 4): unknown categories are counted and named,
    and a row in another currency carries its original amount and currency."""
    body = call(api_a, "preview", casa_new()).json()
    assert body["counts"]["unknown_categories"] == 1
    assert body["unknown_category_names"] == ["Crypto"]
    assert body["counts"]["foreign"] == 1
    hotel = next(r for r in body["rows"] if r["sw_id"] == 8)
    assert (hotel["original_amount_cents"], hotel["original_currency"]) == (1000, "USD")
    assert (hotel["amount_cents"], hotel["currency"]) == (800, "EUR")
    crypto = next(r for r in body["rows"] if r["sw_id"] == 9)
    assert crypto["unknown_category"] == "Crypto"
    assert crypto["category"] == "Uncategorized › General"
    eur = next(r for r in body["rows"] if r["sw_id"] == 1)
    assert eur["original_currency"] is None and eur["unknown_category"] is None


# ---- 056: the group's kind ----


def test_splitwise_api_import_sets_kind_from_span(world, api_a, sw):
    """The Lisbon fixture runs 1 to 2 May 2022: the new group is a trip."""
    res = call(api_a, "import", trip_new())
    assert res.status_code == 201, res.content
    assert Group.objects.get(pk=res.json()["group_id"]).kind == "trip"


def test_splitwise_api_import_into_used_group_keeps_its_kind(world, api_a, sw):
    me = world.member(world.a, world.rome)
    expenses_service.create_expense(
        world.rome,
        description="Manual",
        amount_cents=1000,
        currency="EUR",
        date=datetime.date(2022, 5, 3),
        category=world.groceries,
        payers={me.pk: 1000},
        splits={me.pk: 1000},
        split_type="personal",
    )
    body = trip_new(target={"group_id": world.rome.id})
    body["people"][str(BEA)] = world.member(world.b, world.rome).id
    res = call(api_a, "import", body)
    assert res.status_code == 201, res.content
    assert Expense.objects.filter(group=world.rome).count() > 1
    assert Group.objects.get(pk=world.rome.pk).kind == "other"
