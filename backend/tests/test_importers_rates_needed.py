"""The imports fill their own rates and ask for what no source has (049): API route (046), CSV
route (035) and the `import_splitwise` command (019). Splitwise is a fake client, the rate
provider is `tests.rate_fakes.Provider`, the ECB is a stubbed `rates._download`."""

import datetime
import io
import json
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection

from importers.api import splitwise_api_views
from importers.splitwise import rates_needed
from importers.splitwise.client import SplitwiseClient
from ledger.errors import LedgerError
from ledger.models import ExchangeRate, Expense, Group, GroupLink, Member, RateSource
from ledger.services import rate_sources, rates
from tests.rate_fakes import Provider
from tests.splitwise_fakes import (
    ALICE,
    BEA,
    CARL,
    SW_GROUP_ID,
    FakeClient,
    MultiFakeClient,
    sw_expense,
    sw_user,
)

pytestmark = pytest.mark.django_db

KEY = "sw-test-key-7f3e9a1c55d2b8e4"
HANOI = 557
D = datetime.date


def hanoi(with_eur_row: bool = True) -> tuple[dict, list[dict]]:
    """Alice and Bea in Vietnam: VND rows on 04-10 and 04-12 (and a EUR row on 04-09)."""
    rows = [
        sw_expense(
            9102,
            "300000.00",
            [sw_user(BEA, "300000.00", "150000.00"), sw_user(ALICE, "0", "150000.00")],
            currency_code="VND",
            date="2026-04-10T10:00:00Z",
            description="Hotel",
        ),
        sw_expense(
            9103,
            "100000.00",
            [sw_user(ALICE, "100000.00", "50000.00"), sw_user(BEA, "0", "50000.00")],
            currency_code="VND",
            date="2026-04-12T10:00:00Z",
            description="Pho",
        ),
    ]
    alice = [{"currency_code": "VND", "amount": "-100000.00"}]
    bea = [{"currency_code": "VND", "amount": "100000.00"}]
    if with_eur_row:
        rows.insert(
            0,
            sw_expense(
                9101,
                "100.00",
                [sw_user(ALICE, "100.00", "50.00"), sw_user(BEA, "0", "50.00")],
                date="2026-04-09T10:00:00Z",
                description="Flights",
            ),
        )
        alice.append({"currency_code": "EUR", "amount": "50.00"})
        bea.append({"currency_code": "EUR", "amount": "-50.00"})
    group = {
        "id": HANOI,
        "name": "Hanoi",
        "members": [
            {"id": ALICE, "first_name": "Alice", "last_name": "Rossi", "balance": alice},
            {"id": BEA, "first_name": "Bea", "last_name": "Bianchi", "balance": bea},
        ],
    }
    return group, rows


@pytest.fixture
def sw(monkeypatch):
    holder = {"client": MultiFakeClient({HANOI: hanoi()})}

    def client_for(key: str):
        assert key == KEY
        return holder["client"]

    monkeypatch.setattr(splitwise_api_views, "client_for", client_for)
    return holder


def call(client, route: str, body: dict):
    return client.post(f"/api/splitwise/{route}/", body, format="json", HTTP_X_SPLITWISE_KEY=KEY)


def body(currency: str = "EUR", **extra) -> dict:
    return {
        "splitwise_group_id": HANOI,
        "target": {"new": {"name": "Hanoi", "currency": currency}},
        "people": {str(ALICE): "me", str(BEA): "new"},
        **extra,
    }


VND_DAYS = {"2026-04-10": {"VND": "30000"}, "2026-04-12": {"VND": "30000"}}
TYPED = [{"currency": "VND", "from": "2026-04-01", "to": "2026-04-30", "rate": "30000"}]


# ---- API route ----


def test_api_preview_refuses_rates_missing_listing_currency_and_dates(
    world, api_a, sw, monkeypatch
):
    provider = Provider(monkeypatch, {})  # the provider has nothing
    before = (Group.objects.count(), ExchangeRate.objects.count())
    res = call(api_a, "preview", body())
    assert res.status_code == 200, res.content
    pre = res.json()
    assert pre["refusal_code"] == "rates_missing"
    assert pre["can_import"] is False
    assert pre["rates_missing"] == [
        {"currency": "VND", "from": "2026-04-10", "to": "2026-04-12", "days": 2}
    ]
    assert "VND on 2 day(s) between 10 Apr 2026 and 12 Apr 2026" in pre["refusal"]
    assert provider.days() == ["2026-04-10", "2026-04-12"]  # the import tried its own gaps
    res = call(api_a, "import", body())
    assert res.status_code == 400
    assert res.json()["code"] == "rates_missing"
    assert res.json()["data"]["missing"] == pre["rates_missing"]
    assert (Group.objects.count(), ExchangeRate.objects.count()) == before


def test_api_import_with_manual_rate_stores_manual_rows_and_imports(world, api_a, sw, monkeypatch):
    Provider(monkeypatch, {})
    ExchangeRate.objects.create(  # an unrelated day keeps its own row
        date=D(2026, 4, 20), currency="VND", rate_to_eur=Decimal("29000"), source="secondary"
    )
    pre = call(api_a, "preview", body(manual_rates=TYPED)).json()
    assert pre["refusal_code"] is None and pre["can_import"] is True
    assert pre["rates_missing"] == []
    assert not ExchangeRate.objects.filter(source="manual").exists()  # preview writes nothing
    res = call(api_a, "import", body(manual_rates=TYPED))
    assert res.status_code == 201, res.content
    manual = ExchangeRate.objects.filter(source="manual").order_by("date")
    assert [(r.currency, r.date, r.rate_to_eur) for r in manual] == [
        ("VND", D(2026, 4, 10), Decimal("30000")),
        ("VND", D(2026, 4, 12), Decimal("30000")),
    ]
    hotel = Expense.objects.get(external_id="9102")
    assert (hotel.amount_cents, hotel.rate_used) == (1000, Decimal("0.00003333"))
    assert ExchangeRate.objects.get(date=D(2026, 4, 20)).source == "secondary"


def test_api_preview_fills_vnd_from_the_secondary_source_and_imports(world, api_a, sw, monkeypatch):
    Provider(monkeypatch, VND_DAYS)
    pre = call(api_a, "preview", body()).json()
    assert pre["refusal_code"] is None, pre["refusal"]
    assert call(api_a, "import", body()).status_code == 201
    stored = ExchangeRate.objects.filter(currency="VND").values_list("date", "source")
    assert sorted(stored) == [(D(2026, 4, 10), "secondary"), (D(2026, 4, 12), "secondary")]


def test_refused_import_leaves_no_manual_rate_rows(world, api_a, sw, monkeypatch):
    Provider(monkeypatch, {})
    group, rows = hanoi()
    group["members"][0]["balance"][1]["amount"] = "49.00"  # Splitwise disagrees: balance_mismatch
    group["members"][1]["balance"][1]["amount"] = "-49.00"
    sw["client"] = MultiFakeClient({HANOI: (group, rows)})
    res = call(api_a, "import", body(manual_rates=TYPED))
    assert res.status_code == 400 and res.json()["code"] == "balance_mismatch"
    assert not ExchangeRate.objects.exists()


def test_manual_rate_does_not_replace_a_day_that_has_a_rate(world, api_a, sw, monkeypatch):
    Provider(monkeypatch, {"2026-04-12": {"VND": "25000"}})  # only the later day is published
    res = call(api_a, "import", body(manual_rates=TYPED))  # typed range covers both days
    assert res.status_code == 201, res.content
    assert Expense.objects.get(external_id="9102").rate_used == Decimal("0.00003333")  # typed
    assert Expense.objects.get(external_id="9103").rate_used == Decimal("0.00004")  # 1/25000
    assert ExchangeRate.objects.get(date=D(2026, 4, 10)).source == "manual"
    assert ExchangeRate.objects.get(date=D(2026, 4, 12)).source == "secondary"


@pytest.mark.parametrize(
    "entry",
    [
        {"currency": "VND", "from": "2026-04-01", "to": "2026-04-30", "rate": "0"},
        {"currency": "VND", "from": "2026-04-01", "to": "2026-04-30", "rate": "-1"},
        {"currency": "VND", "from": "2026-04-01", "to": "2026-04-30", "rate": "1.123456789"},
        {"currency": "VND", "from": "2026-04-01", "to": "2026-04-30", "rate": "1e3"},
        {"currency": "VND", "from": "2026-04-01", "to": "2026-04-30", "rate": 30000},
        {"currency": "EUR", "from": "2026-04-01", "to": "2026-04-30", "rate": "1"},
        {"currency": "vnd", "from": "2026-04-01", "to": "2026-04-30", "rate": "1"},
        {"currency": "VND", "from": "2026-04-30", "to": "2026-04-01", "rate": "1"},
        {"currency": "VND", "from": "2026-04-01", "rate": "1"},
        {"currency": "VND", "from": "1800-01-01", "to": "2026-04-30", "rate": "1"},
    ],
)
def test_invalid_manual_rate_is_400(world, api_a, sw, monkeypatch, entry):
    Provider(monkeypatch, {})
    res = call(api_a, "preview", body(manual_rates=[entry]))
    assert res.status_code == 400, res.content
    assert res.json()["code"] == "invalid_manual_rate"
    assert "manual_rates[0]" in res.json()["detail"]


def test_valid_manual_rate_is_200(world, api_a, sw, monkeypatch):
    Provider(monkeypatch, {})
    good = [{"currency": "VND", "from": "2026-04-10", "to": "2026-04-12", "rate": "30788.57"}]
    res = call(api_a, "preview", body(manual_rates=good))
    assert res.status_code == 200 and res.json()["can_import"] is True


def test_api_import_does_no_network_inside_its_transaction(world, api_a, sw, monkeypatch):
    provider = Provider(monkeypatch, VND_DAYS)
    seen = []
    real = provider.open

    def open_(url, timeout, deadline):
        seen.append(connection.in_atomic_block)
        return real(url, timeout, deadline)

    monkeypatch.setattr(rate_sources, "_open", open_)
    assert call(api_a, "import", body()).status_code == 201
    assert seen and not any(seen)


def test_request_paths_pass_a_deadline_and_commands_do_not(world, api_a, sw, monkeypatch):
    deadlines = []
    monkeypatch.setattr(rate_sources, "monotonic", lambda: 500.0)
    monkeypatch.setattr(
        rates_needed.rates,
        "ensure_rates",
        lambda cur, a, b, *, days=None, deadline=None: (
            deadlines.append(deadline) or rates.EnsureResult()
        ),
    )
    call(api_a, "preview", body())
    call(api_a, "import", body())
    assert deadlines and set(deadlines) == {500.0 + rates_needed.REQUEST_RATES_BUDGET_SECONDS}
    deadlines.clear()
    monkeypatch.setattr(SplitwiseClient, "from_env", classmethod(lambda cls: FakeClient()))
    casa = Group.objects.create(name="Casa", currency="EUR")
    a, b, c = (Member.objects.create(group=casa, display_name=n) for n in ("A", "B", "C"))
    maps = [f"--map={ALICE}={a.pk}", f"--map={BEA}={b.pk}", f"--map={CARL}={c.pk}"]
    try:
        call_command(
            "import_splitwise",
            f"--group={SW_GROUP_ID}",
            f"--into={casa.pk}",
            *maps,
            "--dry-run",
            stdout=io.StringIO(),
        )
    except Exception:  # noqa: BLE001 - only the deadline it passed matters here
        pass
    assert deadlines == [None]


# ---- a VND group: rates for Home ----


def test_import_into_a_vnd_group_fills_vnd_for_every_row_date(world, api_a, sw, monkeypatch):
    sw["client"] = MultiFakeClient({HANOI: hanoi(with_eur_row=False)})
    provider = Provider(monkeypatch, VND_DAYS)
    pre = call(api_a, "preview", body("VND")).json()
    assert pre["refusal_code"] is None, pre["refusal"]
    assert provider.days() == ["2026-04-10", "2026-04-12"]  # no row converts, Home needs them
    assert pre["home_rates_missing"] == []


def test_home_analytics_over_an_imported_vnd_trip_returns_figures(world, api_a, sw, monkeypatch):
    sw["client"] = MultiFakeClient({HANOI: hanoi(with_eur_row=False)})
    Provider(monkeypatch, VND_DAYS)
    out = call(api_a, "import", body("VND"))
    assert out.status_code == 201, out.content
    trip = Group.objects.get(pk=out.json()["group_id"])
    assert GroupLink.objects.filter(sub_group=trip, active=True).exists()
    res = api_a.get(
        "/api/home/analytics/",
        {"by": "category", "trips": "spread", "from": "2026-04-01", "to": "2026-04-30"},
    )
    assert res.status_code == 200, res.content
    # Ann's owed shares: 150,000.00 VND and 50,000.00 VND at 30,000 per EUR = 5.00 + 1.67.
    assert sum(r["cents"] for r in res.json()["rows"]) == 667


def test_vnd_group_rates_still_missing_are_reported_but_do_not_block_import(
    world, api_a, sw, monkeypatch
):
    sw["client"] = MultiFakeClient({HANOI: hanoi(with_eur_row=False)})
    Provider(monkeypatch, {"2026-04-10": {"VND": "30000"}})
    pre = call(api_a, "preview", body("VND")).json()
    assert pre["can_import"] is True and pre["refusal_code"] is None
    # 04-12 carries from 04-10 (two days): only a day beyond the carry is reported.
    assert pre["home_rates_missing"] == []
    Provider(monkeypatch, {})
    ExchangeRate.objects.all().delete()
    pre = call(api_a, "preview", body("VND")).json()
    assert pre["can_import"] is True
    assert pre["home_rates_missing"] == [
        {"currency": "VND", "from": "2026-04-10", "to": "2026-04-12", "days": 2}
    ]
    assert call(api_a, "import", body("VND")).status_code == 201


# ---- CSV route ----

CSV = (
    b"Date,Description,Category,Cost,Currency,Ann,Bea\n"
    b"\n"
    b"2026-04-09,Groceries,Groceries,50.00,EUR,25.00,-25.00\n"
    b"2026-04-10,Pho,Dining out,300000.00,VND,-150000.00,150000.00\n"
    b"\n"
    b"2026-04-30,Total balance, , ,EUR,25.00,-25.00\n"
    b"2026-04-30,Total balance, , ,VND,-150000.00,150000.00\n"
)


def csv_post(client, world, action: str, **extra):
    data = {
        "file": SimpleUploadedFile("trip.csv", CSV, content_type="text/csv"),
        "people": json.dumps(
            {
                "Ann": world.member(world.a, world.home).id,
                "Bea": world.member(world.b, world.home).id,
            }
        ),
        **extra,
    }
    return client.post(
        f"/api/groups/{world.home.id}/splitwise-csv/{action}", data, format="multipart"
    )


def test_csv_preview_refuses_rates_missing_and_import_with_manual_rate_succeeds(
    world, api_a, monkeypatch
):
    provider = Provider(monkeypatch, {})
    pre = csv_post(api_a, world, "preview").json()
    assert pre["refusal_code"] == "rates_missing" and pre["can_import"] is False
    assert pre["rates_missing"] == [
        {"currency": "VND", "from": "2026-04-10", "to": "2026-04-10", "days": 1}
    ]
    assert provider.days() == ["2026-04-10"]
    res = csv_post(api_a, world, "import")
    assert res.status_code == 400 and res.json()["code"] == "rates_missing"
    typed = json.dumps(TYPED)
    pre = csv_post(api_a, world, "preview", manual_rates=typed).json()
    assert pre["can_import"] is True, pre["refusal"]
    res = csv_post(api_a, world, "import", manual_rates=typed)
    assert res.status_code == 201, res.content
    stored = ExchangeRate.objects.get(currency="VND")
    assert (stored.date, stored.source) == (D(2026, 4, 10), "manual")
    pho = Expense.objects.get(group=world.home, description="Pho")
    assert (pho.amount_cents, pho.original_currency) == (1000, "VND")


def test_csv_manual_rates_must_be_a_json_list(world, api_a, monkeypatch):
    Provider(monkeypatch, {})
    res = csv_post(api_a, world, "preview", manual_rates='{"VND": 1}')
    assert res.status_code == 400 and res.json()["code"] == "invalid_manual_rate"


# ---- 019 command ----


def test_import_splitwise_command_fills_rates_before_mapping(monkeypatch):
    seen = []
    snippet = (
        "<gesmes:Envelope xmlns:gesmes='http://www.gesmes.org/xml/2002-08-01' "
        "xmlns='http://www.ecb.int/vocabulary/2002-08-01/eurofxref'><Cube>"
        "<Cube time='2021-08-10'><Cube currency='USD' rate='1.25'/></Cube></Cube>"
        "</gesmes:Envelope>"
    )
    monkeypatch.setattr(rates, "_download", lambda url, deadline=None: seen.append(url) or snippet)
    monkeypatch.setattr(SplitwiseClient, "from_env", classmethod(lambda cls: FakeClient()))
    casa = Group.objects.create(name="Casa", currency="EUR")
    a, b, c = (Member.objects.create(group=casa, display_name=n) for n in ("Alice", "Bea", "Carl"))
    out = io.StringIO()
    call_command(
        "import_splitwise",
        f"--group={SW_GROUP_ID}",
        f"--into={casa.pk}",
        f"--map={ALICE}={a.pk}",
        f"--map={BEA}={b.pk}",
        f"--map={CARL}={c.pk}",
        stdout=out,
    )
    assert len(seen) == 1 and "no_rate" not in out.getvalue()
    hotel = Expense.objects.get(group=casa, external_id="8")
    assert (hotel.amount_cents, hotel.rate_used) == (800, Decimal("0.8"))
    assert ExchangeRate.objects.get(currency="USD").source == RateSource.ECB


def test_ensure_all_survives_a_provider_that_raises():
    needed = rates_needed.needed_days([("VND", D(2026, 4, 10))], "EUR")
    rates_needed.ensure_all(needed, None)  # the autouse refusal: logged, never raised
    with pytest.raises(LedgerError):
        rates.rate(D(2026, 4, 10), "VND", "EUR")
