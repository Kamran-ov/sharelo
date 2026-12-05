"""Rates beyond the ECB (049): fixed euro conversion rates, the secondary provider, precedence,
manual rows, `ensure_rates` and its deadline. The network is stubbed at `rate_sources._open`
(the secondary files) and `rates._download` (the ECB files); see `Provider` below."""

import datetime
from decimal import Decimal
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from ledger.errors import LedgerError
from ledger.models import ExchangeRate, Expense, Group, RateSource
from ledger.services import rate_sources, rates
from ledger.services.expenses import create_expense_from_preset
from tests.rate_fakes import Clock, Provider

pytestmark = pytest.mark.django_db

FIXTURES = Path(__file__).parent / "fixtures"
REAL_OPEN = rate_sources._open  # captured at import, before the autouse network refusal
D = datetime.date
APR10 = D(2026, 4, 10)


def row(currency: str, date: datetime.date, value: str, source: str) -> ExchangeRate:
    return ExchangeRate.objects.create(
        date=date, currency=currency, rate_to_eur=Decimal(value), source=source
    )


@pytest.fixture
def ecb(monkeypatch):
    calls: list[str] = []

    def download(url, deadline=None):
        calls.append(url)
        return (FIXTURES / "ecb_hist_snippet.xml").read_text()

    monkeypatch.setattr(rates, "_download", download)
    return calls


# ---- KEY pair: fixed euro conversion rates ----


def test_bgn_after_euro_adoption_converts_at_the_fixed_rate_without_a_lookup(
    django_assert_num_queries,
):
    """KEY (049): Bulgaria adopted the euro on 2026-01-01 and the ECB stopped publishing BGN.
    With no BGN row at all, a 2026 BGN amount converts at exactly 1.95583 and never asks the
    table; removing the fixed-rate rule makes this `no_rate`."""
    assert not ExchangeRate.objects.filter(currency="BGN").exists()
    day = D(2026, 1, 15)
    with django_assert_num_queries(0):
        assert rates.rate(day, "EUR", "BGN") == Decimal("1.95583000")
        assert rates.rate(day, "BGN", "EUR") == Decimal("0.51129188")
        assert rates.convert(10000, day, "BGN", "EUR") == 5113
        resolve = rates.rate_resolver("BGN", "EUR", day, D(2026, 3, 31))
        assert resolve(D(2026, 3, 31)) == Decimal("0.51129188")


def test_bgn_before_euro_adoption_uses_the_ecb_row():
    row("BGN", D(2025, 12, 31), "1.9558", RateSource.ECB)
    assert rates.rate(D(2025, 12, 31), "BGN", "EUR") == rates.quantize_rate(1 / Decimal("1.9558"))
    assert rates.rate(D(2025, 12, 31), "BGN", "EUR") != Decimal("0.51129188")
    with pytest.raises(LedgerError) as exc:
        rates.rate(D(2025, 12, 1), "BGN", "EUR")
    assert exc.value.code == "no_rate"


def test_rate_resolver_answers_fixed_days_without_loading_that_currency(
    django_assert_num_queries,
):
    with django_assert_num_queries(0):
        rates.rate_resolver("BGN", "EUR", D(2026, 2, 1), D(2026, 2, 28))(D(2026, 2, 10))
    row("BGN", D(2025, 12, 31), "1.9558", RateSource.ECB)
    with django_assert_num_queries(1):
        resolve = rates.rate_resolver("BGN", "EUR", D(2025, 12, 31), D(2026, 1, 5))
        assert resolve(D(2025, 12, 31)) == rates.quantize_rate(1 / Decimal("1.9558"))
        assert resolve(D(2026, 1, 1)) == Decimal("0.51129188")


def test_every_fixed_rate_is_a_published_conversion_rate():
    assert {c: (d.isoformat(), str(v)) for c, (d, v) in rates.EURO_CONVERSION_RATES.items()} == {
        "SIT": ("2007-01-01", "239.640"),
        "CYP": ("2008-01-01", "0.585274"),
        "MTL": ("2008-01-01", "0.429300"),
        "SKK": ("2009-01-01", "30.1260"),
        "EEK": ("2011-01-01", "15.6466"),
        "LVL": ("2014-01-01", "0.702804"),
        "LTL": ("2015-01-01", "3.45280"),
        "HRK": ("2023-01-01", "7.53450"),
        "BGN": ("2026-01-01", "1.95583"),
    }


def test_hrk_trip_in_2023_converts_without_a_rate_row(world):
    expense = create_expense_from_preset(
        world.rome,
        preset="equal",
        payer_id=world.member(world.a, world.rome).id,
        description="Ferry",
        currency="EUR",
        date=D(2023, 6, 1),
        category=world.groceries,
        original_amount_cents=75345,
        original_currency="HRK",
    )
    assert (expense.amount_cents, expense.rate_used) == (10000, Decimal("0.13272281"))


# ---- the secondary provider and precedence ----


def test_vnd_converts_after_ensure_rates_with_the_secondary_source_stubbed(monkeypatch):
    provider = Provider(monkeypatch, {"2026-04-10": {"VND": "30788.571177", "USD": "1.1"}})
    result = rates.ensure_rates("VND", APR10, APR10)
    assert (result.fetched_days, result.still_missing) == (1, [])
    stored = ExchangeRate.objects.get(currency="VND", date=APR10)
    assert (stored.rate_to_eur, stored.source) == (Decimal("30788.57117700"), "secondary")
    assert rates.convert(3078857, APR10, "VND", "EUR") == 100
    assert not ExchangeRate.objects.filter(currency="USD").exists()  # only what was asked
    assert provider.urls == [
        "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@2026-04-10/v1/currencies/eur.min.json"
    ]


def test_ecb_currencies_never_use_the_secondary_source_even_when_it_has_a_value(monkeypatch, ecb):
    provider = Provider(monkeypatch, {"2026-03-03": {"USD": "9.99", "VND": "30000"}})
    result = rates.ensure_rates("USD", D(2026, 3, 3), D(2026, 3, 3))
    assert provider.urls == []
    assert len(ecb) == 1
    assert not ExchangeRate.objects.filter(currency="USD", source="secondary").exists()
    # 03-03 itself is not published in the snippet; Monday's ECB row carries to it.
    assert result.still_missing == []
    assert rates.rate(D(2026, 3, 3), "USD", "EUR") == rates.quantize_rate(1 / Decimal("1.1000"))
    # The legitimate use of the provider: a currency the ECB does not publish.
    rates.ensure_rates("VND", D(2026, 3, 3), D(2026, 3, 3))
    assert provider.days() == ["2026-03-03"]


def test_ecb_upsert_overwrites_secondary_and_manual_rows(monkeypatch):
    row("USD", D(2026, 3, 2), "2.0", RateSource.MANUAL)
    row("JPY", D(2026, 3, 2), "1.0", RateSource.SECONDARY)
    text = (FIXTURES / "ecb_daily.xml").read_text()
    monkeypatch.setattr(rates, "_download", lambda url, deadline=None: text)
    rates.fetch_ecb_rates()
    usd = ExchangeRate.objects.get(currency="USD", date=D(2026, 3, 2))
    jpy = ExchangeRate.objects.get(currency="JPY", date=D(2026, 3, 2))
    assert (usd.rate_to_eur, usd.source) == (Decimal("1.1"), "ecb")
    assert (jpy.rate_to_eur, jpy.source) == (Decimal("160"), "ecb")


def test_secondary_replaces_a_manual_row_and_a_manual_insert_never_replaces_secondary(
    monkeypatch,
):
    row("VND", APR10, "3078.857", RateSource.MANUAL)  # a typo, typed while the provider was down
    provider = Provider(monkeypatch, {"2026-04-10": {"VND": "30788.57"}})
    result = rates.ensure_rates("VND", APR10, APR10)
    assert provider.days() == ["2026-04-10"]  # a manual-only day is missing for the provider
    assert result.fetched_days == 1
    stored = ExchangeRate.objects.get(currency="VND", date=APR10)
    assert (stored.rate_to_eur, stored.source) == (Decimal("30788.57"), "secondary")
    # The lookup answers with the provider value now, not only the stored row.
    assert rates.rate(APR10, "EUR", "VND") == Decimal("30788.57000000")
    assert rates.rate_source(APR10, "VND") == "secondary"
    # A manual insert on that day writes nothing; another provider write is a no-op too.
    assert rates.store_manual({("VND", APR10): Decimal("1")}) == 0
    assert rates.store_secondary("VND", {APR10: Decimal("30788.57")}) == 0
    assert ExchangeRate.objects.get(currency="VND", date=APR10).source == "secondary"
    # And the provider is not asked again for a day it already gave.
    rates.ensure_rates("VND", APR10, APR10)
    assert len(provider.urls) == 1


def test_secondary_never_overwrites_an_ecb_row():
    row("VND", APR10, "1.0", RateSource.ECB)
    assert rates.store_secondary("VND", {APR10: Decimal("30788.57")}) == 0
    assert ExchangeRate.objects.get(currency="VND", date=APR10).rate_to_eur == Decimal("1")


def test_secondary_body_for_another_date_is_ignored(monkeypatch):
    def open_(url, timeout, deadline):
        return b'{"date":"2026-04-09","eur":{"vnd":30000}}'

    monkeypatch.setattr(rate_sources, "_open", open_)
    result = rates.ensure_rates("VND", APR10, APR10)
    assert result.still_missing == [APR10]
    assert not ExchangeRate.objects.exists()


def test_secondary_value_out_of_range_is_dropped():
    body = b'{"date":"2026-04-10","eur":{"vnd":30788.5,"big":12345678901,"neg":-1,"tiny":1e-12}}'
    assert rate_sources.parse_secondary(body, APR10) == {"VND": Decimal("30788.50000000")}


def test_secondary_values_are_parsed_without_floats():
    body = b'{"date":"2026-04-10","eur":{"vnd":30788.571177,"irr":1541668.11036692}}'
    parsed = rate_sources.parse_secondary(body, APR10)
    assert parsed["VND"] == Decimal("30788.57117700")
    assert parsed["IRR"] == Decimal("1541668.11036692")
    assert str(parsed["IRR"]) == "1541668.11036692"


def test_secondary_falls_back_to_the_second_host(monkeypatch):
    provider = Provider(monkeypatch, {"2026-04-10": {"VND": "30788"}}, down_hosts=("jsdelivr",))
    assert rates.ensure_rates("VND", APR10, APR10).still_missing == []
    assert (
        provider.urls[1] == "https://2026-04-10.currency-api.pages.dev/v1/currencies/eur.min.json"
    )


def test_secondary_network_failure_leaves_the_day_missing_and_does_not_raise(monkeypatch):
    Provider(monkeypatch, {"2026-04-10": {"VND": "1"}}, down_hosts=("jsdelivr", "pages.dev"))
    result = rates.ensure_rates("VND", APR10, APR10)
    assert (result.still_missing, result.failed) == ([APR10], True)


def test_days_before_the_secondary_history_are_not_requested(monkeypatch):
    provider = Provider(monkeypatch, {"2024-03-01": {"VND": "1"}, "2024-03-02": {"VND": "2"}})
    rates.ensure_rates("VND", D(2024, 3, 1), D(2024, 3, 2))
    assert provider.days() == ["2024-03-02"]


def test_secondary_fetch_is_capped_per_call(monkeypatch):
    monkeypatch.setattr(rates, "MAX_SECONDARY_DAYS", 4)
    start = D(2026, 4, 1)
    days = [start + datetime.timedelta(days=i) for i in range(9)]
    provider = Provider(monkeypatch, {d.isoformat(): {"VND": "30000"} for d in days})
    result = rates.ensure_rates("VND", days[0], days[-1], days=[d for d in days[::2]])
    assert len(provider.urls) == 4  # 5 asked (every second day), capped at 4
    assert result.failed is True
    assert result.still_missing == []  # the 7-day carry from a fetched day covers day 9


# ---- ensure_rates fetches only what is missing (counted) ----


def test_ensure_rates_fetches_only_missing_secondary_days(monkeypatch, django_assert_num_queries):
    days = [D(2026, 4, 6 + i) for i in range(5)]
    for d in days[:3]:
        row("VND", d, "30000", RateSource.SECONDARY)
    provider = Provider(monkeypatch, {d.isoformat(): {"VND": "30001"} for d in days})
    rates.ensure_rates("VND", days[0], days[-1], days=days)
    assert provider.days() == ["2026-04-09", "2026-04-10"]
    with django_assert_num_queries(1):
        result = rates.ensure_rates("VND", days[0], days[-1], days=days)
    assert len(provider.urls) == 2 and result.still_missing == []


def test_ensure_rates_ecb_fetches_once_from_the_first_missing_day(monkeypatch):
    seen = []
    monkeypatch.setattr(
        rates, "fetch_ecb_rates", lambda since=None, deadline=None: seen.append(since) or 0
    )
    row("USD", D(2026, 2, 27), "1.08", RateSource.ECB)  # Friday
    # Saturday and Sunday carry from Friday: nothing is missing, nothing downloaded.
    assert rates.ensure_rates("USD", D(2026, 2, 27), D(2026, 3, 1)).still_missing == []
    assert seen == []
    # Two weeks later is beyond the carry: one download from the first missing day.
    result = rates.ensure_rates("USD", D(2026, 3, 1), D(2026, 3, 12))
    assert seen == [D(2026, 2, 28)]  # a week before the first missing day
    assert result.still_missing[0] == D(2026, 3, 7)


def test_ensure_rates_does_nothing_for_eur_and_fixed_days(monkeypatch, django_assert_num_queries):
    provider = Provider(monkeypatch, {})
    with django_assert_num_queries(0):
        rates.ensure_rates("EUR", D(2026, 4, 1), D(2026, 4, 30))
        rates.ensure_rates("BGN", D(2026, 1, 1), D(2026, 4, 30))
        rates.ensure_rates("HRK", D(2023, 1, 1), D(2023, 4, 30))
    assert provider.urls == []


def test_future_days_are_never_requested(monkeypatch):
    provider = Provider(monkeypatch, {})
    rates.ensure_rates("VND", D(2999, 1, 1), D(2999, 1, 2))
    assert provider.urls == []


# ---- the deadline ----


def test_ensure_rates_stops_at_its_deadline_and_reports_the_rest_missing(monkeypatch):
    """049 REVISE 2: one request costs 2 s on the injected clock; with 5 s left only three
    requests start (the third finishes past the deadline and is not used), the rest are
    reported missing instead of hanging the request."""
    clock = Clock()
    monkeypatch.setattr(rate_sources, "monotonic", clock)
    monkeypatch.setattr(rates, "SECONDARY_WORKERS", 1)
    days = [D(2026, 4, 1) + datetime.timedelta(days=10 * i) for i in range(10)]
    provider = Provider(
        monkeypatch, {d.isoformat(): {"VND": "30000"} for d in days}, clock=clock, cost=2.0
    )
    result = rates.ensure_rates("VND", days[0], days[-1], days=days, deadline=clock.now + 5)
    assert len(provider.urls) == 3
    assert provider.timeouts == [5.0, 3.0, 1.0]  # min(10 s, time left)
    assert ExchangeRate.objects.filter(currency="VND").count() == 2
    assert result.still_missing == days[2:]
    assert result.failed is True


def test_ensure_rates_without_a_deadline_fetches_every_missing_day(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(rate_sources, "monotonic", clock)
    days = [D(2026, 4, 1) + datetime.timedelta(days=10 * i) for i in range(10)]
    provider = Provider(
        monkeypatch, {d.isoformat(): {"VND": "30000"} for d in days}, clock=clock, cost=2.0
    )
    assert rates.ensure_rates("VND", days[0], days[-1], days=days).still_missing == []
    assert len(provider.urls) == 10
    assert set(provider.timeouts) == {rate_sources.REQUEST_TIMEOUT_SECONDS}


class _TrickleResponse:
    """An ECB body that arrives one chunk per second: each socket read is quick, the whole
    download is not."""

    def __init__(self, body: bytes, clock: Clock):
        self.chunks = [body[i : i + 100] for i in range(0, len(body), 100)]
        self.clock = clock

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, size):
        self.clock.now += 1
        return self.chunks.pop(0) if self.chunks else b""


def test_ecb_download_trickling_past_the_deadline_writes_nothing(monkeypatch):
    """The deadline bounds the WHOLE body, not each socket read (plan ACCEPT note)."""
    clock = Clock()
    monkeypatch.setattr(rate_sources, "monotonic", clock)
    monkeypatch.setattr(rate_sources, "_open", REAL_OPEN)
    body = (FIXTURES / "ecb_hist_snippet.xml").read_bytes()
    assert len(body) > 1000  # more than ten chunks
    monkeypatch.setattr(
        rate_sources.urllib.request, "urlopen", lambda req, timeout: _TrickleResponse(body, clock)
    )
    result = rates.ensure_rates("USD", D(2026, 3, 2), D(2026, 3, 2), deadline=clock.now + 5)
    assert result.failed is True and result.still_missing == [D(2026, 3, 2)]
    assert not ExchangeRate.objects.exists()
    # Without a deadline the same trickle completes and is written.
    monkeypatch.setattr(
        rate_sources.urllib.request, "urlopen", lambda req, timeout: _TrickleResponse(body, clock)
    )
    assert rates.ensure_rates("USD", D(2026, 3, 2), D(2026, 3, 2)).still_missing == []


def test_real_open_sends_the_sharelo_user_agent(monkeypatch):
    monkeypatch.setattr(rate_sources, "_open", REAL_OPEN)
    seen = {}

    def urlopen(request, timeout):
        seen["ua"] = request.get_header("User-agent")
        return _TrickleResponse(b'{"date":"2026-04-10","eur":{"vnd":1}}', Clock())

    monkeypatch.setattr(rate_sources.urllib.request, "urlopen", urlopen)
    assert rate_sources.fetch_secondary_day(APR10) == {"VND": Decimal("1.00000000")}
    assert seen["ua"].startswith("Sharelo/")


# ---- manual rows ----


def test_manual_rate_applies_only_to_its_own_day():
    row("VND", APR10, "30000", RateSource.MANUAL)
    assert rates.rate(APR10, "EUR", "VND") == Decimal("30000.00000000")
    for later in (APR10 + datetime.timedelta(days=1), APR10 + datetime.timedelta(days=3)):
        with pytest.raises(LedgerError) as exc:
            rates.rate(later, "EUR", "VND")
        assert exc.value.code == "no_rate"
    assert rates.missing_days("VND", {APR10, APR10 + datetime.timedelta(days=1)}) == [
        APR10 + datetime.timedelta(days=1)
    ]


def test_secondary_rate_carries_forward_up_to_seven_days():
    row("VND", APR10, "30000", RateSource.SECONDARY)
    assert rates.rate(APR10 + datetime.timedelta(days=7), "EUR", "VND") == Decimal("30000.00000000")
    with pytest.raises(LedgerError):
        rates.rate(APR10 + datetime.timedelta(days=8), "EUR", "VND")


def test_a_manual_row_does_not_hide_an_older_carried_rate():
    row("VND", APR10, "30000", RateSource.SECONDARY)
    row("VND", APR10 + datetime.timedelta(days=1), "1", RateSource.MANUAL)
    assert rates.rate(APR10 + datetime.timedelta(days=2), "EUR", "VND") == Decimal("30000.00000000")


def test_manual_overlay_answers_only_days_the_table_lacks():
    row("VND", APR10, "30000", RateSource.SECONDARY)
    typed = {("VND", APR10): Decimal("1"), ("VND", D(2026, 5, 1)): Decimal("31000")}
    assert rates.rate(APR10, "EUR", "VND", typed) == Decimal("30000.00000000")
    assert rates.rate(D(2026, 5, 1), "EUR", "VND", typed) == Decimal("31000.00000000")


# ---- ECB list, rate source, command, daily job ----


def test_ecb_currency_list_matches_the_ecb_daily_file():
    """Catches an edit to the constant or the fixture only; a real ECB change is the WARNING
    below at run time."""
    published = rates.parse_ecb_xml((FIXTURES / "ecb_daily_full.xml").read_text())
    (codes,) = [set(v) for v in published.values()]
    assert codes == set(rate_sources.ECB_CURRENCIES) - {"BGN"}


def test_fetch_ecb_rates_warns_about_currencies_outside_the_list(monkeypatch, caplog):
    text = (FIXTURES / "ecb_daily_full.xml").read_text()
    monkeypatch.setattr(rates, "_download", lambda url, deadline=None: text)
    rates.fetch_ecb_rates()
    assert "ECB currency list changed" not in caplog.text
    changed = text.replace("currency='ZAR'", "currency='XYZ'")
    monkeypatch.setattr(rates, "_download", lambda url, deadline=None: changed)
    rates.fetch_ecb_rates()
    assert "not in ECB_CURRENCIES ['XYZ']; listed but absent ['ZAR']" in caplog.text


def test_rate_preview_reports_its_source(world, api_a):
    row("USD", D(2026, 3, 2), "1.1", RateSource.ECB)
    row("VND", APR10, "30000", RateSource.SECONDARY)
    row("THB", APR10, "38", RateSource.MANUAL)
    url = f"/api/groups/{world.home.id}/rate/"
    got = {
        cur: api_a.get(url, {"currency": cur, "date": day}).json()["source"]
        for cur, day in [
            ("USD", "2026-03-02"),
            ("VND", "2026-04-10"),
            ("THB", "2026-04-10"),
            ("BGN", "2026-01-15"),
        ]
    }
    assert got == {"USD": "ecb", "VND": "secondary", "THB": "manual", "BGN": "fixed"}


def test_fetch_rates_currency_range_fills_secondary_days(monkeypatch):
    provider = Provider(monkeypatch, {"2026-04-03": {"VND": "30000"}, "2026-04-04": {"VND": "1"}})
    out = StringIO()
    call_command(
        "fetch_rates",
        "--currency",
        "vnd",
        "--since",
        "2026-04-03",
        "--until",
        "2026-04-05",
        stdout=out,
    )
    assert out.getvalue().strip() == "2 days fetched, 0 still missing"
    assert provider.days() == ["2026-04-03", "2026-04-04", "2026-04-05"]
    out = StringIO()
    call_command(
        "fetch_rates",
        "--currency",
        "VND",
        "--since",
        "2026-04-03",
        "--until",
        "2026-04-04",
        stdout=out,
    )
    assert out.getvalue().strip() == "0 days fetched, 0 still missing"


def test_fetch_rates_until_without_currency_is_an_error():
    with pytest.raises(CommandError, match="--until needs --currency"):
        call_command("fetch_rates", "--until", "2026-04-05")
    with pytest.raises(CommandError, match="--currency needs --since"):
        call_command("fetch_rates", "--currency", "VND")


def test_run_daily_refreshes_non_ecb_currencies_in_use(world, monkeypatch):
    monkeypatch.setattr("ledger.management.commands.run_daily.fetch_ecb_rates", lambda: 0)
    vn = Group.objects.create(name="Hanoi", currency="VND")
    member = vn.members.create(display_name="Ann")
    Expense.objects.create(
        group=vn,
        description="Pho",
        amount_cents=100,
        currency="VND",
        original_amount_cents=100,
        original_currency="PHP",
        rate_used=Decimal("1"),
        date=D(2026, 4, 1),
        category=world.groceries,
        split_type="personal",
    )
    assert member and rates.used_secondary_currencies() == ["VND"]  # PHP is an ECB currency
    provider = Provider(monkeypatch, {})  # the provider is down: VND stays missing
    out, err = StringIO(), StringIO()
    call_command("run_daily", "--today=2026-08-02", stdout=out, stderr=err)
    assert provider.days()[0] == "2026-07-26" and provider.days()[-1] == "2026-08-02"
    assert "secondary rate fetch failed for VND" in err.getvalue()
    assert "expenses created: 0" in out.getvalue()  # the job still ran to the end
