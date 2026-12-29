"""Finds payments that repeat, and follows the ones a person tracks (ticket 066, ADR 023).

Pure functions on rows: no query, no clock. Every rule is in `CADENCES` and the constants below;
amounts are integer cents of the ORIGINAL currency, so an exchange rate never looks like a price.

- `find` looks for runs: payments one interval apart, at one price or at a few consecutive ones.
- `follow` walks forward from an anchor and says which payments belong to it. A suggestion is shown
  from `follow` too, so tracking it cannot change its numbers.

Trap: the 3 % is between NEIGHBOURS. Against a first or lowest amount, a dollar price booked in
euros would drift out of it over a year and be reported as a price change.
"""

import calendar
import datetime
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field

from ledger.models import PaymentCadence


@dataclass(frozen=True)
class Cadence:
    day_tolerance: int
    needed: int  # payments at one price before it is believed
    percent: int  # neighbours this close are one price; 0 = the same to the cent
    fixed_needed: int  # equal-to-the-cent payments that make a price fixed
    overdue_days: int  # stopped when later than the expected date by more than this
    per_year: int
    min_gap: int  # half an interval: the least time between two payments of one series


CADENCES: dict[str, Cadence] = {
    PaymentCadence.WEEKLY.value: Cadence(2, 3, 0, 3, 3, 52, 4),
    PaymentCadence.MONTHLY.value: Cadence(4, 3, 3, 6, 15, 12, 15),
    PaymentCadence.YEARLY.value: Cadence(10, 2, 3, 2, 182, 1, 182),
}
# The usual day is the most common one of the newest payments, so a moved billing day is learned.
USUAL_DAY_PAYMENTS = 6


@dataclass(frozen=True)
class Payment:
    id: int
    date: datetime.date
    cents: int  # original currency
    currency: str
    key: str
    group_cents: int


@dataclass(frozen=True)
class Anchor:
    """Which payments are meant: the first one of the series, and how often it repeats."""

    id: int
    frequency: str
    first_date: datetime.date
    first_cents: int


@dataclass(frozen=True)
class PriceChange:
    old_cents: int
    new_cents: int
    since: datetime.date
    payment_id: int  # the first payment at the new price
    per_year_cents: int


@dataclass
class Series:
    frequency: str
    prices: list[list[Payment]] = field(default_factory=list)  # consecutive, oldest first

    @property
    def payments(self) -> list[Payment]:
        return [p for level in self.prices for p in level]

    @property
    def newest(self) -> Payment:
        return self.prices[-1][-1]

    def add(self, payment: Payment, same: bool) -> None:
        if same and self.prices:
            self.prices[-1].append(payment)
        else:
            self.prices.append([payment])


def _in_month(year: int, month: int, day: int) -> datetime.date:
    return datetime.date(year, month, min(day, calendar.monthrange(year, month)[1]))


def step(date: datetime.date, frequency: str, n: int) -> datetime.date:
    """`n` intervals later (earlier when negative); the day is clamped to the month's length."""
    if frequency == PaymentCadence.WEEKLY:
        return date + datetime.timedelta(days=7 * n)
    months = date.year * 12 + date.month - 1 + n * (12 if frequency == PaymentCadence.YEARLY else 1)
    return _in_month(months // 12, months % 12 + 1, date.day)


def on_schedule(older: datetime.date, newer: datetime.date, frequency: str, n: int = 1) -> bool:
    """`n` intervals apart, within the tolerance. Read from both ends, because clamping is not
    symmetric: 31 Mar minus a month is 28 Feb, 28 Feb plus a month is 28 Mar."""
    off = min(
        abs((newer - step(older, frequency, n)).days),
        abs((older - step(newer, frequency, -n)).days),
    )
    return off <= CADENCES[frequency].day_tolerance


def _near(a: int, b: int) -> bool:
    """At most one and a half times apart: a price change, not another purchase."""
    return 2 * max(a, b) <= 3 * min(a, b)


def same_price(level: Sequence[int], last: int, cents: int, frequency: str) -> bool:
    """Is `cents` the price of the payment before (`last`), given that price's amounts so far?"""
    rule = CADENCES[frequency]
    if cents == last:
        return True
    if 100 * max(cents, last) > (100 + rule.percent) * min(cents, last):
        return False
    fixed = len(level) >= rule.fixed_needed and len(set(level)) == 1
    return not (fixed and 100 * abs(cents - last) >= last)


# ---- find ----


def _run_back(start: int, pool: list[Payment], dates: list, frequency: str) -> list[Payment]:
    """From pool[start] back in time, one interval at a time; oldest first."""
    tolerance = CADENCES[frequency].day_tolerance
    run = [pool[start]]
    while True:
        last = run[-1]
        expected = step(last.date, frequency, -1)
        # A few days wider than the tolerance: `on_schedule` also reads from the other end.
        margin = datetime.timedelta(days=tolerance + 3)
        lo = bisect_left(dates, expected - margin)
        hi = min(bisect_right(dates, expected + margin), start)
        found = [
            p
            for p in pool[lo:hi]
            if p.date < last.date
            and _near(p.cents, last.cents)
            and (
                abs((p.date - expected).days) <= tolerance
                or on_schedule(p.date, last.date, frequency)
            )
        ]
        if not found:
            return run[::-1]
        run.append(
            min(
                found,
                key=lambda p: (
                    abs(p.cents - last.cents),
                    abs((p.date - expected).days),
                    p.id,
                ),
            )
        )


def _priced(run: Iterable[Payment], frequency: str) -> Series:
    series = Series(frequency)
    for p in run:
        level = [q.cents for q in series.prices[-1]] if series.prices else []
        series.add(p, bool(level) and same_price(level, level[-1], p.cents, frequency))
    return series


def _believable(run: list[Payment], frequency: str) -> list[Payment]:
    """The newest part of the run whose older prices were each paid often enough; [] if none."""
    needed = CADENCES[frequency].needed
    prices = _priced(run, frequency).prices
    kept = [prices[-1]]
    for level in reversed(prices[:-1]):
        if len(level) < needed:
            break
        kept.insert(0, level)
    if all(len(level) < needed for level in kept):
        return []
    return [p for level in kept for p in level]


def find(payments: Collection[Payment], today: datetime.date) -> list[tuple[str, Payment]]:
    """(frequency, first payment) of every current run in the payments of ONE shop and currency."""
    everything = sorted(payments, key=lambda p: (p.date, p.id))
    if len(everything) < 2:
        return []
    pool = list(everything)
    days = [p.date for p in everything]
    out: list[tuple[str, Payment]] = []
    for frequency, rule in CADENCES.items():
        end = len(pool) - 1
        dates = [p.date for p in pool]
        while end >= 0 and len(pool) >= rule.needed:
            newest = pool[end]
            if today > step(newest.date, frequency, 1) + datetime.timedelta(rule.overdue_days):
                break  # stopped, and so is everything older
            run = _believable(_run_back(end, pool, dates, frequency), frequency)
            if run:
                ids = {p.id for p in run}
                between = bisect_right(days, run[-1].date) - bisect_left(days, run[0].date)
                # A shop with more other purchases than the run has payments: look-alike receipts.
                if between - len(run) <= len(run):
                    out.append((frequency, run[0]))
                    pool = [p for p in pool if p.id not in ids]
                    dates = [p.date for p in pool]
                    end = len(pool) - 1  # a payment tried before may now start another run
                    continue
            end -= 1
    return out


# ---- follow ----


@dataclass
class _Walk:
    anchor: Anchor
    series: Series
    last_date: datetime.date
    last_cents: int

    def level(self) -> list[int]:
        return [p.cents for p in self.series.prices[-1]] if self.series.prices else []

    def same(self, cents: int) -> bool:
        return same_price(self.level(), self.last_cents, cents, self.anchor.frequency)

    def due(self, date: datetime.date) -> int | None:
        """Which interval after the last payment this date is, None when off schedule."""
        frequency = self.anchor.frequency
        days = {"weekly": 7, "monthly": 30, "yearly": 365}[frequency]
        guess = max(1, round((date - self.last_date).days / days))
        for n in (guess, guess + 1, guess - 1):
            if n >= 1 and on_schedule(self.last_date, date, frequency, n):
                return n
        return None

    def take(self, p: Payment) -> None:
        self.series.add(p, self.same(p.cents))
        self.last_date, self.last_cents = p.date, p.cents


def _belongs(walk: _Walk, p: Payment, ahead: Sequence[Payment]) -> bool:
    frequency = walk.anchor.frequency
    if p.date < walk.anchor.first_date:
        return False
    if (p.date - walk.last_date).days < CADENCES[frequency].min_gap:
        return False
    same = walk.same(p.cents)
    n = walk.due(p.date)
    if same and n is not None:
        return True
    if not same and (n is None or not _near(p.cents, walk.last_cents)):
        return False
    # Off schedule, or another price: only when the expected payment itself does not follow.
    horizon = step(walk.last_date, frequency, n or 1) + datetime.timedelta(
        days=CADENCES[frequency].day_tolerance + 3
    )
    for q in ahead:
        if q.date > horizon:
            break
        if walk.same(q.cents) and on_schedule(walk.last_date, q.date, frequency, n or 1):
            return False
    return True


def follow(payments: Collection[Payment], anchors: Collection[Anchor]) -> dict[int, Series]:
    """anchor id → its payments, for the payments of ONE shop and currency."""
    ordered = sorted(payments, key=lambda p: (p.date, p.id))
    walks = [
        # A virtual payment one interval before the first, so the first one is simply due.
        _Walk(a, Series(a.frequency), step(a.first_date, a.frequency, -1), a.first_cents)
        for a in sorted(anchors, key=lambda a: a.id)
    ]
    for i, p in enumerate(ordered):
        fits = [w for w in walks if _belongs(w, p, ordered[i + 1 :])]
        if fits:
            # Closest amount first, then the one waiting longest.
            best = min(fits, key=lambda w: (abs(w.last_cents - p.cents), w.last_date, w.anchor.id))
            best.take(p)
    return {w.anchor.id: w.series for w in walks}


# ---- what a series says ----


def usual_day(series: Series) -> tuple[int, int]:
    """(month, day) the payments usually fall on; the month matters for yearly only."""
    recent = series.payments[-USUAL_DAY_PAYMENTS:]
    if series.frequency == PaymentCadence.YEARLY:
        days = [(p.date.month, p.date.day) for p in recent]
    else:
        days = [(0, p.date.day) for p in recent]
    counts = Counter(days)
    top = max(counts.values())
    month, day = next(d for d in reversed(days) if counts[d] == top)
    return (month or series.newest.date.month), day


def next_date(series: Series) -> datetime.date:
    """The usual day nearest to the newest payment plus one interval."""
    target = step(series.newest.date, series.frequency, 1)
    if series.frequency == PaymentCadence.WEEKLY:
        return target
    month, day = usual_day(series)
    if series.frequency == PaymentCadence.YEARLY:
        near = [_in_month(target.year + n, month, day) for n in (-1, 0, 1)]
    else:
        first = target.replace(day=1)
        near = [
            _in_month(m.year, m.month, day)
            for m in (step(first, PaymentCadence.MONTHLY, n) for n in (-1, 0, 1))
        ]
    return min(near, key=lambda d: (abs((d - target).days), d))


def dates_until(series: Series, end: datetime.date) -> list[datetime.date]:
    """The expected dates after the newest payment up to `end` (080). The usual day is clamped to
    each month on its own, so 31 Jan, 28 Feb, 31 Mar never drifts."""
    first = next_date(series)
    _, day = usual_day(series)
    out = []
    date, n = first, 0
    while date <= end:
        out.append(date)
        n += 1
        if series.frequency == PaymentCadence.WEEKLY:
            date = step(first, series.frequency, n)
        else:
            month = step(first.replace(day=1), series.frequency, n)
            date = _in_month(month.year, month.month, day)
    return out


def stopped(series: Series, today: datetime.date) -> bool:
    overdue = CADENCES[series.frequency].overdue_days
    return today > next_date(series) + datetime.timedelta(days=overdue)


def price_change(series: Series, today: datetime.date) -> PriceChange | None:
    """The newest price against the one before, while it is less than 12 months old."""
    if len(series.prices) < 2:
        return None
    first = series.prices[-1][0]
    if first.date < step(today, PaymentCadence.YEARLY, -1):
        return None
    old, new = series.prices[-2][-1].cents, series.newest.cents
    if old == new:
        return None
    return PriceChange(
        old, new, first.date, first.id, (new - old) * CADENCES[series.frequency].per_year
    )


def same_day(series: Series, month: int | None, day: int) -> bool:
    """A rule's day against the usual one, within the tolerance and across the month's end.

    Measured in a fixed 31-day month (a leap year for yearly), not in the current month: a rule
    on the 31st would otherwise match the 26th in February only, and the total would change
    with the calendar.
    """
    tolerance = CADENCES[series.frequency].day_tolerance
    usual_month, usual = usual_day(series)
    if series.frequency == PaymentCadence.YEARLY:
        assert month is not None
        a, b = _in_month(2000, usual_month, usual), _in_month(2000, month, day)
        off, whole = abs((a - b).days), 366
    else:
        off, whole = abs(usual - day), 31
    return min(off, whole - off) <= tolerance


def covers(series: Series, frequency: str, month: int | None, day: int, cents: int) -> bool:
    """A rule typed by hand and this series are one subscription (the shop is compared already)."""
    return (
        frequency == series.frequency
        and same_day(series, month, day)
        and _near(cents, series.newest.group_cents)
    )
