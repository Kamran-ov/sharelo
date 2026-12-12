"""Exchange rates and conversion into a group's currency.

Units: `ExchangeRate.rate_to_eur` is units of that currency per 1 EUR (USD 1.10 means EUR 1 =
USD 1.10). `rate(date, a, b)` is units of `b` per 1 `a`, derived through EUR. An expense's
`rate_used` has the same direction (group units per 1 original unit), so
`amount_cents = original_amount_cents * rate_used`, rounded half-even to a whole cent.

Rates are the only Decimals here; amounts go in and out as `int` cents.

The lookup rule exists once (`_Rows.eur_per_unit`), used by `rate`, `rate_resolver` and every
"is this day missing" check (049):
1. a currency replaced by the euro answers from `EURO_CONVERSION_RATES` on and after its date,
   with no query;
2. else the latest stored row no older than MAX_RATE_AGE_DAYS (weekends, holidays), except that
   a `manual` row answers only its own date;
3. else an in-memory manual overlay (an import preview's typed rates) on that exact date;
4. else `LedgerError("no_rate")`.
Stored precedence is ecb > secondary > manual (ADR 014).
"""

import bisect
import datetime
import logging
import xml.etree.ElementTree as ET
from collections.abc import Callable, Collection, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal

from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from ledger.errors import LedgerError
from ledger.models import ExchangeRate, Group, RateSource
from ledger.services import rate_sources
from ledger.services.rate_sources import ECB_CURRENCIES, DeadlinePassed

log = logging.getLogger(__name__)

MAX_RATE_AGE_DAYS = 7
RATE_QUANTUM = Decimal("0.00000001")
_ECB_BASE = "https://www.ecb.europa.eu/stats/eurofxref/"
MAX_SECONDARY_DAYS = 400
SECONDARY_WORKERS = 8

# Irrevocably fixed conversion rates of currencies replaced by the euro (Council Regulation (EC)
# No 2866/98 as amended at each adoption). Units per 1 EUR, valid on and after the date. Before
# its date such a currency is an ordinary ECB currency (BGN on 2025-12-31 uses the ECB row).
EURO_CONVERSION_RATES: dict[str, tuple[datetime.date, Decimal]] = {
    "SIT": (datetime.date(2007, 1, 1), Decimal("239.640")),  # Slovenia
    "CYP": (datetime.date(2008, 1, 1), Decimal("0.585274")),  # Cyprus
    "MTL": (datetime.date(2008, 1, 1), Decimal("0.429300")),  # Malta
    "SKK": (datetime.date(2009, 1, 1), Decimal("30.1260")),  # Slovakia
    "EEK": (datetime.date(2011, 1, 1), Decimal("15.6466")),  # Estonia
    "LVL": (datetime.date(2014, 1, 1), Decimal("0.702804")),  # Latvia
    "LTL": (datetime.date(2015, 1, 1), Decimal("3.45280")),  # Lithuania
    "HRK": (datetime.date(2023, 1, 1), Decimal("7.53450")),  # Croatia
    "BGN": (datetime.date(2026, 1, 1), Decimal("1.95583")),  # Bulgaria
}

# (currency, date) -> units per 1 EUR, typed by a person for days no source has.
ManualRates = Mapping[tuple[str, datetime.date], Decimal]


def quantize_rate(value: Decimal) -> Decimal:
    return value.quantize(RATE_QUANTUM, rounding=ROUND_HALF_EVEN)


def convert_with_rate(amount_cents: int, rate_value: Decimal) -> int:
    scaled = Decimal(amount_cents) * quantize_rate(rate_value)
    return int(scaled.quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


# The stored rate's type, named for modules that must not spell Decimal (importers.banks).
Rate = Decimal


def reproducing_rate(amount_cents: int, original_cents: int) -> Decimal | None:
    """A rate on the stored grid (RATE_QUANTUM) that turns `original_cents` into exactly
    `amount_cents` under `convert_with_rate`, nearest first; None when none exists (an original
    above ~10^8 minor units can fall between two grid rates). Used for a payment merged from
    several balances (061, ADR 020), whose amount is a sum, not one conversion."""
    if amount_cents <= 0 or original_cents <= 0:
        return None
    scale = int(1 / RATE_QUANTUM)
    nearest = (amount_cents * scale * 2 + original_cents) // (2 * original_cents)
    for step in (0, -1, 1, -2, 2):
        k = nearest + step
        if k <= 0:
            continue
        candidate = Decimal(k) * RATE_QUANTUM
        if convert_with_rate(original_cents, candidate) == amount_cents:
            return quantize_rate(candidate)
    return None


def fixed_rate(currency: str, date: datetime.date) -> Decimal | None:
    entry = EURO_CONVERSION_RATES.get(currency)
    if entry is None or date < entry[0]:
        return None
    return entry[1]


def _fixed_throughout(currency: str, date_from: datetime.date) -> bool:
    return fixed_rate(currency, date_from) is not None


class _Rows:
    """Stored rows of some currencies over one window, and the lookup rule over them."""

    def __init__(self, currencies: Collection[str], window_start, window_end) -> None:
        self.window_start, self.window_end = window_start, window_end
        self.dates: dict[str, list[datetime.date]] = {c: [] for c in currencies}
        self.rows: dict[str, list[tuple[Decimal, str]]] = {c: [] for c in currencies}
        if not currencies:
            return
        rows = (
            ExchangeRate.objects.filter(
                currency__in=currencies, date__gte=window_start, date__lte=window_end
            )
            .order_by("date")
            .values_list("currency", "date", "rate_to_eur", "source")
        )
        for currency, date, value, source in rows:
            self.dates[currency].append(date)
            self.rows[currency].append((value, source))

    def held(self, currency: str, date: datetime.date, sources: Collection[str]) -> bool:
        dates = self.dates.get(currency, [])
        i = bisect.bisect_left(dates, date)
        return i < len(dates) and dates[i] == date and self.rows[currency][i][1] in sources

    def source_for(self, currency: str, date: datetime.date) -> str | None:
        dates = self.dates[currency]
        i = bisect.bisect_right(dates, date) - 1
        oldest = date - datetime.timedelta(days=MAX_RATE_AGE_DAYS)
        while i >= 0 and dates[i] >= oldest:
            value, source = self.rows[currency][i]
            # A typed rate answers only its own day: it never carries into unrelated expenses.
            if source != RateSource.MANUAL or dates[i] == date:
                return source
            i -= 1
        return None

    def eur_per_unit(
        self, currency: str, date: datetime.date, manual: ManualRates | None = None
    ) -> Decimal:
        if currency == "EUR":
            return Decimal(1)
        fixed = fixed_rate(currency, date)
        if fixed is not None:
            return 1 / fixed
        dates = self.dates[currency]
        i = bisect.bisect_right(dates, date) - 1
        oldest = date - datetime.timedelta(days=MAX_RATE_AGE_DAYS)
        while i >= 0 and dates[i] >= oldest:
            value, source = self.rows[currency][i]
            if source != RateSource.MANUAL or dates[i] == date:
                return 1 / value
            i -= 1
        if manual and (currency, date) in manual:
            return 1 / manual[(currency, date)]
        raise LedgerError("no_rate", f"{currency} on {date}")


def _load(currencies: Iterable[str], date_from: datetime.date, date_to: datetime.date) -> _Rows:
    window_start = date_from - datetime.timedelta(days=MAX_RATE_AGE_DAYS)
    needed = {c for c in currencies if c != "EUR" and not _fixed_throughout(c, window_start)}
    return _Rows(needed, window_start, date_to)


def rate(
    date: datetime.date,
    from_currency: str,
    to_currency: str,
    manual: ManualRates | None = None,
) -> Decimal:
    if from_currency == to_currency:
        return Decimal(1)
    rows = _load((from_currency, to_currency), date, date)
    return quantize_rate(
        rows.eur_per_unit(from_currency, date, manual)
        / rows.eur_per_unit(to_currency, date, manual)
    )


def rate_source(date: datetime.date, currency: str) -> str:
    """Where `rate()` takes `currency` on `date` from: fixed, or the stored row's source."""
    if fixed_rate(currency, date) is not None:
        return "fixed"
    rows = _load((currency,), date, date)
    source = rows.source_for(currency, date)
    if source is None:
        raise LedgerError("no_rate", f"{currency} on {date}")
    return source


def convert(amount_cents: int, date: datetime.date, from_currency: str, to_currency: str) -> int:
    return convert_with_rate(amount_cents, rate(date, from_currency, to_currency))


def rate_resolver(
    from_currency: str,
    to_currency: str,
    date_from: datetime.date,
    date_to: datetime.date,
    manual: ManualRates | None = None,
) -> Callable[[datetime.date], Decimal]:
    """`rate()` for many dates in at most one query; same rule, same quantisation.

    A date outside [date_from, date_to] is a caller bug, not a missing rate, so the window
    is the contract: rows are loaded for [date_from - MAX_RATE_AGE_DAYS, date_to]. A currency
    fixed over the whole window is not queried at all.
    """
    if from_currency == to_currency:
        return lambda date: Decimal(1)
    rows = _load((from_currency, to_currency), date_from, date_to)

    def resolve(date: datetime.date) -> Decimal:
        return quantize_rate(
            rows.eur_per_unit(from_currency, date, manual)
            / rows.eur_per_unit(to_currency, date, manual)
        )

    return resolve


def range_converter(
    from_currency: str, to_currency: str, date_from: datetime.date, date_to: datetime.date
) -> Callable[[datetime.date, int], int]:
    """`convert()` for many (date, cents) pairs; rounds through `convert_with_rate` like it."""
    resolve = rate_resolver(from_currency, to_currency, date_from, date_to)
    return lambda date, cents: convert_with_rate(cents, resolve(date))


def missing_days(
    currency: str, days: Collection[datetime.date], manual: ManualRates | None = None
) -> list[datetime.date]:
    """The days of `days` the lookup cannot answer for `currency` (one query, none if fixed)."""
    if currency == "EUR" or not days:
        return []
    resolve = rate_resolver(currency, "EUR", min(days), max(days), manual)
    out = []
    for day in sorted(days):
        try:
            resolve(day)
        except LedgerError:
            out.append(day)
    return out


def resolve_foreign_amount(
    group: Group,
    date: datetime.date,
    original_amount_cents: int,
    original_currency: str,
    rate_used: Decimal | None = None,
) -> tuple[int, Decimal]:
    """Converted `amount_cents` and the stored rate. An explicit `rate_used` overrides lookup."""
    if original_currency == group.currency:
        return original_amount_cents, Decimal(1)
    used = quantize_rate(rate_used) if rate_used is not None else None
    if used is None:
        used = rate(date, original_currency, group.currency)
    return convert_with_rate(original_amount_cents, used), used


# ---- writing rates ----


def store_manual(rates: ManualRates) -> int:
    """Typed rates fill only days nothing holds (ON CONFLICT DO NOTHING); returns rows written."""
    if not rates:
        return 0
    return _insert(
        [(d, c, v, RateSource.MANUAL) for (c, d), v in sorted(rates.items())],
        "DO NOTHING",
        [],
    )


def _insert(rows: list[tuple], on_conflict: str, extra: list) -> int:
    table = ExchangeRate._meta.db_table
    params: list = []
    for date, currency, value, source in rows:
        params += [date, currency, quantize_rate(value), source]
    placeholders = ", ".join(["(%s, %s, %s, %s)"] * len(rows))
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {table} (date, currency, rate_to_eur, source) VALUES {placeholders} "  # noqa: S608 - table name from the model, values bound
            f"ON CONFLICT (date, currency) {on_conflict}",
            [*params, *extra],
        )
        return cursor.rowcount


def store_secondary(currency: str, values: Mapping[datetime.date, Decimal]) -> int:
    """Provider values fill gaps and replace a `manual` row, never an `ecb` one (ADR 014)."""
    if not values:
        return 0
    table = ExchangeRate._meta.db_table
    return _insert(
        [(d, currency, v, RateSource.SECONDARY) for d, v in sorted(values.items())],
        "DO UPDATE SET rate_to_eur = EXCLUDED.rate_to_eur, source = EXCLUDED.source "
        f"WHERE {table}.source = %s",
        [RateSource.MANUAL],
    )


def parse_ecb_xml(text: str) -> dict[datetime.date, dict[str, Decimal]]:
    out: dict[datetime.date, dict[str, Decimal]] = {}
    for day in ET.fromstring(text).iter():
        if not day.tag.endswith("Cube") or "time" not in day.attrib:
            continue
        date = datetime.date.fromisoformat(day.attrib["time"])
        out[date] = {
            c.attrib["currency"]: Decimal(c.attrib["rate"]) for c in day if "currency" in c.attrib
        }
    return out


def _ecb_url(since: datetime.date | None, today: datetime.date) -> str:
    if since is None:
        return _ECB_BASE + "eurofxref-daily.xml"
    if since >= today - datetime.timedelta(days=90):
        return _ECB_BASE + "eurofxref-hist-90d.xml"
    return _ECB_BASE + "eurofxref-hist.xml"


def _download(url: str, deadline: float | None = None) -> str:
    return rate_sources.download(url, deadline).decode("utf-8")


def _warn_about_ecb_list(parsed: Mapping[datetime.date, Mapping[str, Decimal]]) -> None:
    """The ECB list is pinned in code; a change shows up here at run time, not as a silent gap."""
    if not parsed:
        return
    newest = max(parsed)
    unknown = {c for c in parsed[newest] if c not in ECB_CURRENCIES}
    absent = {
        c for c in ECB_CURRENCIES if c not in parsed[newest] and fixed_rate(c, newest) is None
    }
    if unknown or absent:
        log.warning(
            "ECB currency list changed on %s: not in ECB_CURRENCIES %s; listed but absent %s",
            newest,
            sorted(unknown),
            sorted(absent),
        )


def fetch_ecb_rates(since: datetime.date | None = None, deadline: float | None = None) -> int:
    """Upsert ECB rates (all of them, or those on/after `since`); returns rows written. ECB rows
    replace any other source. Under a deadline a download that cannot finish writes nothing."""
    url = _ecb_url(since, datetime.date.today())
    text = _download(url, deadline) if deadline is not None else _download(url)
    parsed = parse_ecb_xml(text)
    _warn_about_ecb_list(parsed)
    rows = [
        ExchangeRate(date=d, currency=cur, rate_to_eur=value, source=RateSource.ECB)
        for d, rates in parsed.items()
        if since is None or d >= since
        for cur, value in rates.items()
    ]
    with transaction.atomic():
        ExchangeRate.objects.bulk_create(
            rows,
            update_conflicts=True,
            unique_fields=["date", "currency"],
            update_fields=["rate_to_eur", "source"],
        )
    return len(rows)


# ---- filling gaps ----


@dataclass
class EnsureResult:
    fetched_days: int = 0
    still_missing: list[datetime.date] = field(default_factory=list)
    failed: bool = False  # a download failed or the deadline ran out


def _days(date_from: datetime.date, date_to: datetime.date) -> list[datetime.date]:
    return [date_from + datetime.timedelta(days=i) for i in range((date_to - date_from).days + 1)]


def _unanswered(rows: _Rows, currency: str, scope: Iterable[datetime.date]) -> list[datetime.date]:
    out = []
    for day in scope:
        try:
            rows.eur_per_unit(currency, day)
        except LedgerError:
            out.append(day)
    return out


def _fetch_secondary(
    currency: str, wanted: list[datetime.date], deadline: float | None
) -> tuple[dict[datetime.date, Decimal], bool]:
    """Network only (no database in the threads)."""
    found: dict[datetime.date, Decimal] = {}
    failed = False

    def one(day: datetime.date) -> tuple[datetime.date, Decimal | None, bool]:
        try:
            values = rate_sources.fetch_secondary_day(day, deadline)
        except DeadlinePassed:
            return day, None, True
        return day, values.get(currency), not values

    with ThreadPoolExecutor(max_workers=SECONDARY_WORKERS) as pool:
        for day, value, bad in pool.map(one, wanted):
            failed = failed or bad
            if value is not None:
                found[day] = value
    return found, failed


def ensure_rates(
    currency: str,
    date_from: datetime.date,
    date_to: datetime.date,
    *,
    days: Collection[datetime.date] | None = None,
    deadline: float | None = None,
) -> EnsureResult:
    """Fetch what the lookup lacks for `currency` over the range (or only `days` inside it).

    ECB currencies: one ECB download from the first missing day. Others: one provider file per
    day without an `ecb`/`secondary` row on that exact date (a `manual` row is replaced). Never
    raises for the network; never call it inside a transaction (it downloads).
    """
    result = EnsureResult()
    if currency == "EUR":
        return result
    pool = _days(date_from, date_to) if days is None else sorted(days)
    scope = [d for d in pool if date_from <= d <= date_to and fixed_rate(currency, d) is None]
    if not scope:
        return result
    today = timezone.localdate()
    rows = _load((currency,), scope[0], scope[-1])
    if currency in ECB_CURRENCIES:
        fetchable = [d for d in _unanswered(rows, currency, scope) if d <= today]
        if fetchable:
            try:
                # From a week earlier: the row that carries to the first missing day (a weekend)
                # is older than that day, and `since` drops everything before it.
                since = fetchable[0] - datetime.timedelta(days=MAX_RATE_AGE_DAYS)
                fetch_ecb_rates(since=since, deadline=deadline)
            except DeadlinePassed:
                result.failed = True
            except Exception:
                log.exception("ECB rate fetch for %s failed", currency)
                result.failed = True
            rows = _load((currency,), scope[0], scope[-1])
    else:
        provider = (RateSource.ECB, RateSource.SECONDARY)
        wanted = [
            d
            for d in scope
            if d <= today
            and rate_sources.secondary_eligible(currency, d)
            and not rows.held(currency, d, provider)
        ]
        if len(wanted) > MAX_SECONDARY_DAYS:
            result.failed = True
            wanted = wanted[:MAX_SECONDARY_DAYS]
        if wanted:
            found, failed = _fetch_secondary(currency, wanted, deadline)
            result.failed = result.failed or failed
            if found:
                with transaction.atomic():
                    store_secondary(currency, found)
                result.fetched_days = len(found)
                rows = _load((currency,), scope[0], scope[-1])
    result.still_missing = _unanswered(rows, currency, scope)
    return result


def used_secondary_currencies() -> list[str]:
    """Non-EUR, non-ECB currencies of live groups and live expenses (rules use their group's)."""
    from ledger.models import Expense

    codes = set(Group.objects.values_list("currency", flat=True).distinct())
    codes |= set(
        Expense.objects.filter(~Q(original_currency=""))
        .values_list("original_currency", flat=True)
        .distinct()
    )
    return sorted(c for c in codes if c and c != "EUR" and c not in ECB_CURRENCIES)
