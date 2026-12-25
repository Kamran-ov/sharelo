"""The one place a query-string value becomes a Python value (ticket 038).

Every parser raises `LedgerError(code, "<name>=<raw>: …")`, so a refusal always names the
parameter and never escapes as a 500. No ORM, no request objects: `params` is any mapping.
"""

import datetime
import re
from collections.abc import Mapping
from typing import TypeVar

from ledger.errors import LedgerError

# Postgres `integer`: every id and every `*_cents` column (models use IntegerField/AutoField).
INT_MAX = 2**31 - 1
INT_MIN = -(2**31)
# Dates outside these years are refused, so every ± day / year / five-year step stays inside
# Python's calendar (years 1–9999) and nothing earlier than any real history is accepted.
DATE_MIN = datetime.date(1900, 1, 1)
DATE_MAX = datetime.date(2999, 12, 31)

_INT = re.compile(r"-?[0-9]+")  # ASCII only: str.isdigit() is true for "²", int("²") is not
_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_MONTH = re.compile(r"([0-9]{4})-([0-9]{2})")

T = TypeVar("T")


def _refuse(code: str, name: str, raw: str, why: str) -> LedgerError:
    return LedgerError(code, f"{name}={raw!r}: {why}")


def parse_int(
    raw: str,
    name: str,
    *,
    min_value: int | None = None,
    max_value: int = INT_MAX,
    code: str = "invalid_parameter",
) -> int:
    if not _INT.fullmatch(raw):
        raise _refuse(code, name, raw, "expected an integer")
    value = int(raw)
    low = INT_MIN if min_value is None else min_value
    if not low <= value <= max_value:
        raise _refuse(code, name, raw, f"expected {low}..{max_value}")
    return value


def parse_date(raw: str, name: str, *, code: str = "invalid_date") -> datetime.date:
    match = _DATE.fullmatch(raw)
    if match is None:
        raise _refuse(code, name, raw, "expected YYYY-MM-DD")
    try:
        value = datetime.date(*(int(g) for g in match.groups()))
    except ValueError:
        raise _refuse(code, name, raw, "not a calendar date") from None
    if not DATE_MIN <= value <= DATE_MAX:
        raise _refuse(code, name, raw, f"expected {DATE_MIN.year}..{DATE_MAX.year}")
    return value


def parse_month(raw: str, name: str = "month", *, code: str = "invalid_month") -> datetime.date:
    """`YYYY-MM` → the 1st of that month."""
    match = _MONTH.fullmatch(raw)
    if match is None or not 1 <= int(match.group(2)) <= 12:
        raise _refuse(code, name, raw, "expected YYYY-MM")
    value = datetime.date(int(match.group(1)), int(match.group(2)), 1)
    if not DATE_MIN <= value <= DATE_MAX:
        raise _refuse(code, name, raw, f"expected {DATE_MIN.year}..{DATE_MAX.year}")
    return value


def int_param(
    params: Mapping[str, str],
    name: str,
    *,
    default: int | None = None,
    min_value: int | None = None,
    max_value: int = INT_MAX,
    code: str = "invalid_parameter",
) -> int | None:
    if name not in params:
        return default
    return parse_int(params[name], name, min_value=min_value, max_value=max_value, code=code)


def date_param(
    params: Mapping[str, str],
    name: str,
    *,
    default: datetime.date | None = None,
    code: str = "invalid_date",
) -> datetime.date | None:
    if name not in params:
        return default
    return parse_date(params[name], name, code=code)


def month_param(
    params: Mapping[str, str],
    name: str = "month",
    *,
    default: datetime.date | None = None,
    code: str = "invalid_month",
) -> datetime.date | None:
    if name not in params:
        return default
    return parse_month(params[name], name, code=code)


def choice_param(
    params: Mapping[str, str],
    name: str,
    choices: tuple[str, ...],
    *,
    default: str | None,
    code: str = "invalid_parameter",
) -> str | None:
    if name not in params:
        return default
    raw = params[name]
    if raw not in choices:
        raise _refuse(code, name, raw, f"one of {', '.join(choices)}")
    return raw


def text_param(
    params: Mapping[str, str], name: str, *, max_length: int, code: str = "invalid_parameter"
) -> str | None:
    """Free text: not blank, and without NUL, which Postgres text cannot hold."""
    if name not in params:
        return None
    raw = params[name]
    if not raw.strip() or len(raw) > max_length or "\x00" in raw:
        raise _refuse(code, name, raw[:40], f"expected 1 to {max_length} characters")
    return raw
