"""Which rates a Splitwise import needs, filling them, and the typed-rate fallback (049).

Shared by the API (046) and CSV (035) routes and the 019 command. The lookup rule itself lives
only in `ledger.services.rates`; `missing` asks it through `rates.missing_days`.
"""

import datetime
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from ledger.errors import LedgerError
from ledger.services import rate_sources, rates

# Seconds of rate downloading one preview or import request may spend for all currencies
# together; what is not fetched by then is asked for, never a timed-out request (ADR 014).
REQUEST_RATES_BUDGET_SECONDS = 30
MANUAL_ENTRIES_MAX = 50
_RATE_TEXT = re.compile(r"[0-9]{1,10}(\.[0-9]{1,8})?")
_MIN_DATE, _MAX_DATE = datetime.date(1900, 1, 1), datetime.date(2999, 12, 31)


@dataclass
class Needed:
    # Rates the import converts with: rows in another currency (and the group currency on those
    # days when it is not EUR). Missing ones block the import.
    for_import: dict[str, set[datetime.date]] = field(default_factory=dict)
    # A non-EUR, non-fixed group currency on EVERY row date: Home analytics converts each cell of
    # a linked trip by date. Fetched, reported, never prompted.
    for_home: dict[str, set[datetime.date]] = field(default_factory=dict)

    def all(self) -> dict[str, set[datetime.date]]:
        out: dict[str, set[datetime.date]] = {}
        for part in (self.for_import, self.for_home):
            for currency, days in part.items():
                out.setdefault(currency, set()).update(days)
        return out


@dataclass(frozen=True)
class MissingRates:
    currency: str
    days: list[datetime.date]

    def data(self) -> dict[str, Any]:
        return {
            "currency": self.currency,
            "from": self.days[0].isoformat(),
            "to": self.days[-1].isoformat(),
            "days": len(self.days),
        }


@dataclass(frozen=True)
class ManualEntry:
    currency: str
    date_from: datetime.date
    date_to: datetime.date
    rate: Decimal  # units of `currency` per 1 EUR, the stored direction


def needed_days(pairs: Iterable[tuple[str, datetime.date]], group_currency: str) -> Needed:
    needed = Needed()
    home = group_currency != "EUR"
    for currency, day in pairs:
        if home and rates.fixed_rate(group_currency, day) is None:
            needed.for_home.setdefault(group_currency, set()).add(day)
        if currency == group_currency:
            continue
        if currency != "EUR":
            needed.for_import.setdefault(currency, set()).add(day)
        if group_currency != "EUR":
            needed.for_import.setdefault(group_currency, set()).add(day)
    return needed


def request_deadline() -> float:
    return rate_sources.monotonic() + REQUEST_RATES_BUDGET_SECONDS


def ensure_all(needed: Needed, deadline: float | None) -> None:
    """Network; call with no transaction open. One deadline for every currency."""
    for currency, days in sorted(needed.all().items()):
        if days:
            rates.ensure_rates(currency, min(days), max(days), days=days, deadline=deadline)


def missing(
    days_by_currency: Mapping[str, set[datetime.date]],
    manual: rates.ManualRates | None = None,
) -> list[MissingRates]:
    out = []
    for currency, days in sorted(days_by_currency.items()):
        lacking = rates.missing_days(currency, days, manual)
        if lacking:
            out.append(MissingRates(currency, lacking))
    return out


def message(lacking: list[MissingRates]) -> str:
    parts = [
        f"{m.currency} on {len(m.days)} day(s) between {_day(m.days[0])} and {_day(m.days[-1])}"
        for m in lacking
    ]
    return "No exchange rate for " + "; ".join(parts) + ". Enter one rate for those days."


def _day(d: datetime.date) -> str:
    return f"{d.day} {d.strftime('%b')} {d.year}"


def parse_manual_rates(raw: Any) -> list[ManualEntry]:
    """`manual_rates` of a preview/import body; 400 `invalid_manual_rate` naming the entry."""
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MANUAL_ENTRIES_MAX:
        raise LedgerError(
            "invalid_manual_rate", f"manual_rates is a list of at most {MANUAL_ENTRIES_MAX}"
        )
    return [_entry(i, item) for i, item in enumerate(raw)]


def _entry(i: int, item: Any) -> ManualEntry:
    def bad(why: str) -> LedgerError:
        return LedgerError("invalid_manual_rate", f"manual_rates[{i}]: {why}")

    if not isinstance(item, dict) or set(item) != {"currency", "from", "to", "rate"}:
        raise bad("needs exactly currency, from, to and rate")
    currency = item["currency"]
    if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
        raise bad("currency is a three-letter code")
    if currency == "EUR":
        raise bad("EUR needs no rate")
    try:
        date_from = datetime.date.fromisoformat(item["from"])
        date_to = datetime.date.fromisoformat(item["to"])
    except (TypeError, ValueError) as exc:
        raise bad("from and to are YYYY-MM-DD dates") from exc
    if not (_MIN_DATE <= date_from <= date_to <= _MAX_DATE):
        raise bad("from is on or before to, both between 1900 and 2999")
    text = item["rate"]
    if not isinstance(text, str) or not _RATE_TEXT.fullmatch(text):
        raise bad("rate is a decimal string with at most 8 decimals")
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise bad("rate is a decimal string with at most 8 decimals") from exc
    if value <= 0:
        raise bad("rate is above zero")
    return ManualEntry(currency, date_from, date_to, value)


def overlay(needed: Needed, entries: list[ManualEntry]) -> dict[tuple[str, datetime.date], Decimal]:
    """Typed rates on the needed days inside each entry's range only. The lookup consults this
    only where the table has no answer, so a day that has a rate keeps it."""
    out: dict[tuple[str, datetime.date], Decimal] = {}
    wanted = needed.all()
    for entry in entries:
        for day in wanted.get(entry.currency, ()):
            if entry.date_from <= day <= entry.date_to:
                out[(entry.currency, day)] = entry.rate
    return out


def store_typed(manual: Mapping[tuple[str, datetime.date], Decimal]) -> int:
    """Inside the import's transaction: one `manual` row per typed day the table cannot answer,
    so a refused import stores none and a later lookup sees the value the import used."""
    lacking: dict[str, set[datetime.date]] = {}
    for currency, day in manual:
        lacking.setdefault(currency, set()).add(day)
    keep = {(m.currency, d): manual[(m.currency, d)] for m in missing(lacking) for d in m.days}
    return rates.store_manual(keep)
