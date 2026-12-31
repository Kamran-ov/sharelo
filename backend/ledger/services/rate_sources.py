"""The only code that downloads exchange rates: the ECB files and the secondary provider (049).

Tests stub `_open` (one call per HTTP request) and `monotonic` (the deadline clock); no test
touches the network. Nothing here touches the database.

Secondary provider: the open `@fawazahmed0/currency-api` daily files, EUR base, values in units
per 1 EUR (the direction of `ExchangeRate.rate_to_eur`), daily including weekends, history from
2024-03-02. Primary host jsDelivr, fallback host Cloudflare Pages (ADR 014, docs/ops.md).
"""

import datetime
import json
import logging
import time
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation

from django.conf import settings

from sharelo.demo import schemas
from sharelo.user_agent import user_agent

log = logging.getLogger(__name__)

# The codes the ECB publishes today (pinned against tests/fixtures/ecb_daily_full.xml) plus BGN,
# which it published until 2025-12-31; from 2026 BGN is answered by the fixed table first.
ECB_CURRENCIES = frozenset(
    "USD JPY CZK DKK GBP HUF PLN RON SEK CHF ISK NOK TRY AUD BRL CAD CNY HKD IDR ILS INR KRW "
    "MXN MYR NZD PHP SGD THB ZAR BGN".split()
)
SECONDARY_FIRST_DAY = datetime.date(2024, 3, 2)
SECONDARY_URLS = (
    "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@{date}/v1/currencies/eur.min.json",
    "https://{date}.currency-api.pages.dev/v1/currencies/eur.min.json",
)
REQUEST_TIMEOUT_SECONDS = 10.0
_CHUNK_BYTES = 64 * 1024
# Decimal(18, 8): below 10^10 and at least one unit of the last place.
_MAX_RATE = Decimal(10) ** 10
_MIN_RATE = Decimal("0.00000001")

monotonic = time.monotonic


class DeadlinePassed(Exception):
    """The caller's deadline ran out; nothing from this download may be used."""


def remaining(deadline: float | None) -> float | None:
    """Seconds left before `deadline` (None = no deadline); raises once it has passed."""
    if deadline is None:
        return None
    left = deadline - monotonic()
    if left <= 0:
        raise DeadlinePassed
    return left


def _open(url: str, timeout: float, deadline: float | None) -> bytes:
    """GET `url`; the deadline bounds the WHOLE body, not each socket read (urllib's timeout
    applies per socket operation, so a trickling body would otherwise run past it)."""
    if settings.E2E:
        # Browser tests never reach a rate provider: a missing rate is the manual prompt.
        raise urllib.error.URLError(f"E2E: {url} not fetched")
    request = urllib.request.Request(url, headers={"User-Agent": user_agent()})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https hosts
        chunks = []
        while chunk := response.read(_CHUNK_BYTES):
            chunks.append(chunk)
            remaining(deadline)
        return b"".join(chunks)


def download(url: str, deadline: float | None = None) -> bytes:
    """One GET under the deadline: timeout min(10 s, time left). Raises DeadlinePassed, or the
    network error for the caller to log."""
    if schemas.current() is not None:
        raise urllib.error.URLError("a demo downloads nothing")
    left = remaining(deadline)
    timeout = REQUEST_TIMEOUT_SECONDS if left is None else min(REQUEST_TIMEOUT_SECONDS, left)
    body = _open(url, timeout, deadline)
    remaining(deadline)
    return body


def secondary_eligible(currency: str, date: datetime.date) -> bool:
    """Only for currencies the ECB does not publish; fixed days are excluded by the caller."""
    return currency != "EUR" and currency not in ECB_CURRENCIES and date >= SECONDARY_FIRST_DAY


def parse_secondary(body: bytes, date: datetime.date) -> dict[str, Decimal]:
    """Upper-case code → units per 1 EUR. Values are read as Decimal from the JSON text, never
    through a float; a body for another date, or a value out of Decimal(18,8), is dropped."""
    data = json.loads(body, parse_float=Decimal, parse_int=Decimal)
    if not isinstance(data, dict) or data.get("date") != date.isoformat():
        log.warning("secondary rates: body is not for %s", date)
        return {}
    values = data.get("eur")
    if not isinstance(values, dict):
        return {}
    out: dict[str, Decimal] = {}
    for code, value in values.items():
        if not (isinstance(code, str) and len(code) == 3 and code.isalpha() and code.isascii()):
            continue
        if not isinstance(value, Decimal) or not value.is_finite():
            continue
        try:
            quantized = value.quantize(_MIN_RATE)
        except InvalidOperation:
            continue
        if not (_MIN_RATE <= quantized < _MAX_RATE):
            log.warning("secondary rates: %s on %s out of range, dropped", code.upper(), date)
            continue
        out[code.upper()] = quantized
    return out


def fetch_secondary_day(date: datetime.date, deadline: float | None = None) -> dict[str, Decimal]:
    """All values of one day, primary host then the fallback; {} on 404 or a network error
    (logged, never raised). Raises DeadlinePassed when the deadline runs out."""
    for template in SECONDARY_URLS:
        url = template.format(date=date.isoformat())
        try:
            return parse_secondary(download(url, deadline), date)
        except DeadlinePassed:
            raise
        except (urllib.error.URLError, OSError, ValueError) as exc:
            log.warning("secondary rates: %s failed: %s", url, exc)
    return {}
