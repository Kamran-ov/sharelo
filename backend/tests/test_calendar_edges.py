"""Analytics date arithmetic never leaves Python's calendar (038)."""

import datetime

import pytest

from ledger.errors import LedgerError
from ledger.services import analytics_report, insights

D = datetime.date


@pytest.mark.parametrize(
    ("date_from", "date_to", "mode"),
    [
        (D(1, 1, 1), D(1, 1, 31), "prev"),
        (D(1, 1, 1), D(1, 12, 31), "prev"),
        (D(1, 3, 1), D(1, 3, 31), "last_year"),
    ],
)
def test_compare_before_year_one_is_invalid_compare(date_from, date_to, mode):
    with pytest.raises(LedgerError) as err:
        insights.compare_range(date_from, date_to, mode)
    assert err.value.code == "invalid_compare"


def test_compare_prev_of_january_2026_is_december_2025():
    assert insights.compare_range(D(2026, 1, 1), D(2026, 1, 31), "prev") == (
        D(2025, 12, 1),
        D(2025, 12, 31),
    )
    assert insights.compare_range(D(1, 2, 1), D(1, 2, 28), "prev") == (D(1, 1, 1), D(1, 1, 31))


def test_range_near_year_9999_is_checked_without_overflow():
    analytics_report.check_range(D(9999, 12, 1), D(9999, 12, 31))
    analytics_report.check_range(D(9995, 1, 1), D(9999, 12, 31))  # under five years: allowed


def test_five_year_limit_unchanged():
    analytics_report.check_range(D(2021, 1, 2), D(2026, 1, 1))
    with pytest.raises(LedgerError) as err:
        analytics_report.check_range(D(2021, 1, 1), D(2026, 1, 1))
    assert err.value.code == "range_too_long"
    with pytest.raises(LedgerError):
        analytics_report.check_range(D(2020, 2, 29), D(2025, 2, 28))  # leap-day fallback kept
