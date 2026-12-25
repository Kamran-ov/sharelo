"""Ticket 066: which payments are found as recurring, and which belong to a tracked one.

Pure: no database. Amounts are cents, dates literal; TODAY is 28 November 2026.
"""

import datetime
import random

import pytest

from ledger.services import recurring_finder as finder
from ledger.services.recurring_finder import Anchor, Payment

D = datetime.date
TODAY = D(2026, 11, 28)


class Shop:
    """Payments of one shop in one currency, ids in the order they are added."""

    def __init__(self, start: int = 1):
        self.rows: list[Payment] = []
        self.next = start

    def add(self, date: datetime.date, cents: int) -> "Shop":
        self.rows.append(Payment(self.next, date, cents, "EUR", "shop", cents))
        self.next += 1
        return self

    def monthly(self, cents, first: datetime.date, day: int | None = None) -> "Shop":
        """One payment a month for each of `cents`, the day clamped from the 1st month's own."""
        for n, c in enumerate(cents):
            month = finder.step(first.replace(day=1), "monthly", n)
            self.add(finder._in_month(month.year, month.month, day or first.day), c)
        return self


def found(rows, today=TODAY):
    """What a person would see: (frequency, newest cents, last date, next date, payments)."""
    out = []
    for n, (frequency, first) in enumerate(finder.find(rows, today)):
        series = finder.follow(rows, [Anchor(n, frequency, first.date, first.cents)])[n]
        newest = series.newest
        out.append(
            (frequency, newest.cents, newest.date, finder.next_date(series), len(series.payments))
        )
    return out


def follow(rows, frequency, first=None):
    first = first or rows[0]
    return finder.follow(rows, [Anchor(1, frequency, first.date, first.cents)])[1]


# ---- KEY 1 (the database pair is tests/test_tracked.py) ----


def test_only_regular_payments_are_found():
    monthly = Shop().monthly([1199] * 6, D(2026, 6, 5)).rows
    weekly = Shop()
    for n in range(6):
        weekly.add(D(2026, 10, 22) + datetime.timedelta(days=7 * n), 2500)
    yearly = Shop().add(D(2024, 9, 3), 8900).add(D(2025, 9, 3), 8900).add(D(2026, 9, 2), 8900).rows
    dates = Shop()  # one price, irregular days
    for day in (D(2026, 7, 2), D(2026, 7, 29), D(2026, 9, 18), D(2026, 10, 3), D(2026, 11, 20)):
        dates.add(day, 1500)
    nearly = Shop().add(D(2026, 9, 1), 1800).add(D(2026, 10, 7), 1800).add(D(2026, 11, 1), 1800)
    amounts = Shop().monthly([5000, 7100, 4400, 6300, 5800], D(2026, 7, 10)).rows
    quarterly = Shop()
    for day in (D(2025, 11, 15), D(2026, 2, 15), D(2026, 5, 15), D(2026, 8, 15), D(2026, 11, 15)):
        quarterly.add(day, 3000)
    once = Shop().add(D(2026, 11, 3), 49900).rows

    assert found(monthly) == [("monthly", 1199, D(2026, 11, 5), D(2026, 12, 5), 6)]
    assert found(weekly.rows) == [("weekly", 2500, D(2026, 11, 26), D(2026, 12, 3), 6)]
    assert found(yearly) == [("yearly", 8900, D(2026, 9, 2), D(2027, 9, 3), 3)]
    for irregular in (dates.rows, nearly.rows, amounts, quarterly.rows, once):
        assert found(irregular) == []


# ---- KEY 2 ----


def groceries(newest=()) -> list[Payment]:
    """A year of Saturday shopping, 30 to 110 euros; `newest` replaces chosen amounts."""
    rng = random.Random(66)
    amounts = [rng.randrange(3000, 11000) for _ in range(52)]
    for index, cents in newest:
        amounts[index] = cents
    shop = Shop()
    for n, cents in enumerate(amounts):
        shop.add(D(2025, 12, 6) + datetime.timedelta(days=7 * n), cents)
    return shop.rows


def test_weekly_groceries_with_varying_amounts_are_not_found():
    assert found(groceries()) == []


def test_look_alike_receipts_a_month_apart_are_not_found():
    # The newest three receipts about a month apart are within 3 %, twelve other visits between.
    rows = groceries([(-1, 5230), (-5, 5200), (-9, 5170)])
    assert finder._run_back(51, rows, [p.date for p in rows], "monthly")[-3:] == [
        rows[43],
        rows[47],
        rows[51],
    ]
    assert found(rows) == []


def test_a_weekly_payment_of_one_price_is_found():
    rows = groceries([(n, 4200) for n in range(52)])
    assert found(rows) == [("weekly", 4200, D(2026, 11, 28), D(2026, 12, 5), 52)]


# ---- tolerances, each at its edge ----


@pytest.mark.parametrize(
    ("frequency", "dates"),
    [
        ("weekly", (D(2026, 11, 11), D(2026, 11, 18), D(2026, 11, 27))),
        ("monthly", (D(2026, 9, 5), D(2026, 10, 5), D(2026, 11, 9))),
        ("yearly", (D(2025, 11, 5), D(2026, 11, 15))),
    ],
)
def test_the_day_tolerance_ends_where_the_plan_says(frequency, dates):
    shop = Shop()
    for day in dates:
        shop.add(day, 1000)
    assert [f[0] for f in found(shop.rows)] == [frequency]
    late = Shop()
    for day in (*dates[:-1], dates[-1] + datetime.timedelta(days=1)):
        late.add(day, 1000)
    assert found(late.rows) == []


def test_three_payments_are_needed_and_two_for_yearly():
    assert found(Shop().monthly([1000] * 2, D(2026, 10, 5)).rows) == []
    assert len(found(Shop().monthly([1000] * 3, D(2026, 9, 5)).rows)) == 1
    assert found(Shop().add(D(2026, 9, 3), 1000).rows) == []
    assert len(found(Shop().add(D(2025, 9, 3), 1000).add(D(2026, 9, 3), 1000).rows)) == 1


def test_neighbours_within_three_percent_are_one_price():
    assert len(found(Shop().monthly([10000, 10300, 10000], D(2026, 9, 5)).rows)) == 1
    assert found(Shop().monthly([10000, 10301, 10000], D(2026, 9, 5)).rows) == []


def test_a_new_price_is_at_most_one_and_a_half_times_away():
    near = found(Shop().monthly([1000] * 4 + [1500], D(2026, 7, 5)).rows)
    assert near == [("monthly", 1500, D(2026, 11, 5), D(2026, 12, 5), 5)]
    far = found(Shop().monthly([1000] * 4 + [1501], D(2026, 7, 5)).rows, D(2026, 11, 15))
    assert far == [("monthly", 1000, D(2026, 10, 5), D(2026, 11, 5), 4)]


def test_a_payment_on_the_31st_survives_short_months():
    rows = Shop().monthly([900] * 5, D(2026, 1, 31), day=31).rows
    assert [p.date.day for p in rows] == [31, 28, 31, 30, 31]
    assert found(rows, D(2026, 6, 10)) == [("monthly", 900, D(2026, 5, 31), D(2026, 6, 30), 5)]


def test_a_yearly_payment_on_29_february():
    rows = Shop().add(D(2024, 2, 29), 900).add(D(2025, 2, 28), 900).add(D(2026, 2, 28), 900).rows
    assert found(rows, D(2026, 3, 10)) == [("yearly", 900, D(2026, 2, 28), D(2027, 2, 28), 3)]


def test_a_skipped_month_ends_the_run():
    rows = Shop().monthly([900] * 6, D(2026, 4, 5)).rows
    del rows[3]  # July missing: only August and September are left in one run
    assert found(rows, D(2026, 9, 20)) == []
    rows = Shop().monthly([900] * 7, D(2026, 4, 5)).rows
    del rows[3]
    assert len(found(rows, D(2026, 10, 20))) == 1


def test_a_payment_that_stopped_is_not_found():
    rows = Shop().monthly([900] * 6, D(2026, 4, 5)).rows  # last 5 September, due 5 October
    assert len(found(rows, D(2026, 10, 20))) == 1
    assert found(rows, D(2026, 10, 21)) == []


def test_two_subscriptions_in_one_shop_are_two():
    shop = Shop().monthly([299] * 6, D(2026, 6, 5)).monthly([1099] * 6, D(2026, 6, 20))
    assert sorted(found(shop.rows)) == [
        ("monthly", 299, D(2026, 11, 5), D(2026, 12, 5), 6),
        ("monthly", 1099, D(2026, 11, 20), D(2026, 12, 20), 6),
    ]


def test_two_equal_payments_on_one_day_are_two():
    shop = Shop().monthly([999] * 4, D(2026, 8, 5)).monthly([999] * 4, D(2026, 8, 5))
    pairs = finder.find(shop.rows, TODAY)
    anchors = [Anchor(n, f, p.date, p.cents) for n, (f, p) in enumerate(pairs)]
    followed = finder.follow(shop.rows, anchors)
    assert [len(s.payments) for s in followed.values()] == [4, 4]
    assert len({p.id for s in followed.values() for p in s.payments}) == 8


def test_a_few_other_purchases_do_not_hide_a_subscription_but_many_do():
    def with_others(n):
        shop = Shop().monthly([499] * 4, D(2026, 8, 5))
        for i in range(n):
            shop.add(D(2026, 8, 10) + datetime.timedelta(days=11 * i), 2000 + 977 * i)
        return shop.rows

    assert [f[1] for f in found(with_others(4))] == [499]
    assert found(with_others(5)) == []


# ---- prices ----


def drifting(steps) -> list[Payment]:
    cents = [10870]
    for s in steps:
        cents.append(cents[-1] + s)
    return Shop().monthly(cents, D(2025, 4, 5)).rows


def test_slow_drift_in_booked_euros_is_one_price():
    rows = drifting([60, 80, 70, 90, 50, 75, 85, 60, 95, 70, 65, 80, 90, 55, 70, 85, 60, 75, 80])
    amounts = [p.cents for p in rows]
    assert len(rows) == 20
    assert all(100 * abs(b - a) < a for a, b in zip(amounts, amounts[1:], strict=False))
    assert 100 * amounts[-1] > 103 * amounts[0]
    assert found(rows) == [("monthly", amounts[-1], D(2026, 11, 5), D(2026, 12, 5), 20)]
    series = follow(rows, "monthly")
    assert len(series.prices) == 1
    assert finder.price_change(series, TODAY) is None


def test_one_step_of_15_percent_in_a_drifting_series_is_a_change():
    steps = [60, 80, 70, 90, 50, 75, 85, 60, 95, 70, 65, 80, 90, 55, 70, 1815, 60, 75, 80]
    rows = drifting(steps)
    series = follow(rows, "monthly")
    change = finder.price_change(series, TODAY)
    assert change is not None
    assert (change.payment_id, change.since) == (rows[16].id, D(2026, 8, 5))
    assert (change.old_cents, change.new_cents) == (rows[15].cents, rows[-1].cents)


def test_two_percent_on_a_fixed_price_is_a_change_and_one_cent_is_not():
    rent = follow(Shop().monthly([95000] * 6 + [96900], D(2026, 5, 1)).rows, "monthly")
    change = finder.price_change(rent, TODAY)
    assert change is not None and (change.old_cents, change.new_cents) == (95000, 96900)
    # Five equal payments are not a fixed price yet: 2 % may still be an exchange rate.
    early = follow(Shop().monthly([95000] * 5 + [96900], D(2026, 6, 1)).rows, "monthly")
    assert finder.price_change(early, TODAY) is None
    # 1.79 in euros for a dollar price stands still for months, then moves by a cent.
    small = follow(Shop().monthly([179] * 6 + [180], D(2026, 5, 1)).rows, "monthly")
    assert finder.price_change(small, TODAY) is None


def test_price_change_reads_1199_to_1399_and_24_a_year():
    rows = Shop().monthly([1199] * 5 + [1399], D(2026, 6, 5)).rows
    change = finder.price_change(follow(rows, "monthly"), TODAY)
    assert change == finder.PriceChange(1199, 1399, D(2026, 11, 5), rows[-1].id, 2400)


def test_a_lower_price_is_negative():
    rows = Shop().monthly([1399] * 5 + [1199], D(2026, 6, 5)).rows
    change = finder.price_change(follow(rows, "monthly"), TODAY)
    assert change is not None and change.per_year_cents == -2400


def test_a_price_change_is_shown_for_twelve_months():
    rows = Shop().monthly([1199] * 3 + [1399] * 13, D(2025, 8, 28)).rows
    series = follow(rows, "monthly")
    assert series.prices[1][0].date == D(2025, 11, 28)
    assert finder.price_change(series, D(2026, 11, 28)) is not None
    assert finder.price_change(series, D(2026, 11, 29)) is None


def test_one_other_purchase_at_the_shop_is_not_a_price_change():
    # On the expected day itself, but the usual payment is there two days later.
    shop = Shop().monthly([1199] * 5, D(2026, 6, 5))
    shop.add(D(2026, 11, 5), 1499).add(D(2026, 11, 7), 1199)
    series = follow(shop.rows, "monthly")
    assert series.newest.date == D(2026, 11, 7)
    assert len(series.prices) == 1
    # Mid-month: off the schedule, so not this subscription at all.
    other = Shop().monthly([1199] * 6, D(2026, 6, 5)).add(D(2026, 11, 22), 1499)
    assert follow(other.rows, "monthly").newest.cents == 1199


def test_a_tracked_payment_goes_on_after_a_break():
    rows = Shop().monthly([1199] * 9, D(2026, 3, 5)).rows
    del rows[5:7]
    series = follow(rows, "monthly")
    assert series.newest.date == D(2026, 11, 5)
    assert not finder.stopped(series, TODAY)


def test_a_moved_billing_day_at_the_same_price_is_followed():
    shop = Shop().monthly([1199] * 5, D(2026, 6, 5)).add(D(2026, 11, 22), 1199)
    assert follow(shop.rows, "monthly").newest.date == D(2026, 11, 22)


# ---- stopped ----


@pytest.mark.parametrize(
    ("frequency", "rows", "last_day"),
    [
        (
            "weekly",
            Shop().add(D(2026, 11, 6), 900).add(D(2026, 11, 13), 900).rows,
            D(2026, 11, 23),
        ),
        ("monthly", Shop().monthly([900] * 3, D(2026, 8, 5)).rows, D(2026, 11, 20)),
        (
            "yearly",
            Shop().add(D(2024, 3, 1), 900).add(D(2025, 3, 1), 900).rows,
            D(2026, 8, 30),
        ),
    ],
)
def test_stopped_starts_the_day_after_half_an_interval(frequency, rows, last_day):
    series = follow(rows, frequency)
    assert not finder.stopped(series, last_day)
    assert finder.stopped(series, last_day + datetime.timedelta(days=1))


def test_the_next_date_follows_the_usual_day_not_a_weekend_shift():
    shop = Shop().monthly([900] * 4, D(2026, 7, 1)).add(D(2026, 11, 3), 900)
    assert finder.next_date(follow(shop.rows, "monthly")) == D(2026, 12, 1)
    early = Shop().monthly([900] * 4, D(2026, 7, 1)).add(D(2026, 10, 31), 900)
    assert finder.next_date(follow(early.rows, "monthly")) == D(2026, 12, 1)


# ---- a typed rule against a series ----


def cover(series, day, cents=900, frequency="monthly", month=None):
    return finder.covers(series, frequency, month, day, cents)


def test_a_rule_covers_within_the_day_tolerance_and_across_the_months_end():
    on_5 = follow(Shop().monthly([900] * 5, D(2026, 7, 5)).rows, "monthly")
    assert [d for d in range(1, 32) if cover(on_5, d)] == list(range(1, 10))
    on_30 = follow(Shop().monthly([900] * 5, D(2026, 7, 30)).rows, "monthly")
    assert [d for d in range(1, 32) if cover(on_30, d)] == [1, 2, 3, *range(26, 32)]


@pytest.mark.parametrize(("usual", "covered"), [(28, True), (29, True), (30, True), (26, False)])
def test_a_rule_on_the_31st_matches_the_same_days_in_every_month(usual, covered):
    """Clamped to 28 February the 31st would match the 26th in February only, and the total
    would change with the calendar."""
    for first in (D(2025, 12, 1), D(2026, 5, 1)):  # newest payment in February / in July
        rows = Shop().monthly([900] * 3, first, day=usual).rows
        assert cover(follow(rows, "monthly"), 31) is covered


def test_a_yearly_rule_covers_ten_days_around_new_year():
    rows = Shop().add(D(2024, 12, 28), 900).add(D(2025, 12, 28), 900).rows
    series = follow(rows, "yearly")
    assert cover(series, 7, frequency="yearly", month=1)
    assert not cover(series, 8, frequency="yearly", month=1)


def test_a_rule_of_another_price_or_frequency_does_not_cover():
    series = follow(Shop().monthly([900] * 5, D(2026, 7, 5)).rows, "monthly")
    assert cover(series, 5, cents=600) and cover(series, 5, cents=1350)
    assert not cover(series, 5, cents=599) and not cover(series, 5, cents=1351)
    assert not cover(series, 5, frequency="yearly", month=7)


def test_finding_in_a_long_history_compares_only_near_dates(monkeypatch):
    """5,000 receipts in one shop, the worst case. Counted, not timed: seconds depend on the
    machine and on coverage. The time limits are in e2e/foundPayments.ts:checkSpeed."""
    rng = random.Random(1)
    shop = Shop()
    for n in range(5000):
        day = D(2021, 12, 1) + datetime.timedelta(days=n * 1823 // 5000)
        shop.add(day, rng.randrange(99, 9999))
    compared = 0
    real = finder._near

    def counting(a, b):
        nonlocal compared
        compared += 1
        return real(a, b)

    monkeypatch.setattr(finder, "_near", counting)
    finder.find(shop.rows, TODAY)
    # 702,844; without the date window in `_run_back` it is 32 million.
    assert 0 < compared < 1_000_000
