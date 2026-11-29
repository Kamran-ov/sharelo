"""`sharelo/params.py`: every query value is parsed in one place and refused by name (038)."""

import datetime

import pytest

from ledger.errors import LedgerError
from sharelo import params


def refused(fn, *args, **kwargs) -> LedgerError:
    with pytest.raises(LedgerError) as err:
        fn(*args, **kwargs)
    return err.value


@pytest.mark.parametrize("raw", ["²", "١٢", "1e3", " 1", "", "1.0", "--1", "0x10"])
def test_int_param_refuses_non_ascii_digits_and_non_integers(raw):
    err = refused(params.int_param, {"page": raw}, "page")
    assert err.code == "invalid_parameter"


@pytest.mark.parametrize("raw", [str(params.INT_MAX + 1), str(params.INT_MIN - 1), "9" * 20])
def test_int_param_refuses_out_of_integer_range(raw):
    assert refused(params.int_param, {"page": raw}, "page").code == "invalid_parameter"


def test_int_param_accepts_bounds_and_defaults():
    assert params.int_param({"n": str(params.INT_MAX)}, "n") == params.INT_MAX
    assert params.int_param({"n": str(params.INT_MIN)}, "n") == params.INT_MIN
    assert params.int_param({"n": "-7"}, "n") == -7
    assert params.int_param({}, "n", default=3) == 3


def test_int_param_min_value_and_code():
    err = refused(params.int_param, {"category": "-1"}, "category", min_value=0, code="x")
    assert err.code == "x"
    assert params.int_param({"category": "0"}, "category", min_value=0) == 0


@pytest.mark.parametrize(
    "raw", ["0001-01-01", "9999-12-31", "1899-12-31", "3000-01-01", "2026", "2026-02-30", ""]
)
def test_date_param_refuses_outside_1900_2999_and_partial(raw):
    assert refused(params.date_param, {"from": raw}, "from").code == "invalid_date"


def test_date_param_accepts_iso_dates_at_the_bounds():
    assert params.date_param({"from": "1900-01-01"}, "from") == datetime.date(1900, 1, 1)
    assert params.date_param({"to": "2999-12-31"}, "to") == datetime.date(2999, 12, 31)
    assert params.date_param({}, "to", default=datetime.date(2026, 1, 1)) == datetime.date(
        2026, 1, 1
    )


@pytest.mark.parametrize("raw", ["2026", "2026-13", "2026-1", "2026-11-01", "", "²026-11"])
def test_month_param_refuses_partial(raw):
    assert refused(params.month_param, {"month": raw}).code == "invalid_month"


def test_month_param_accepts_yyyy_mm():
    assert params.month_param({"month": "2026-11"}) == datetime.date(2026, 11, 1)


def test_choice_param_refuses_unknown_and_accepts_listed():
    err = refused(params.choice_param, {"level": "3"}, "level", ("1", "2"), default="1")
    assert err.code == "invalid_parameter"
    assert params.choice_param({"level": "2"}, "level", ("1", "2"), default="1") == "2"
    assert params.choice_param({}, "level", ("1", "2"), default="1") == "1"


@pytest.mark.parametrize(
    ("fn", "args"),
    [
        (params.int_param, ({"min_amount": "abc"}, "min_amount")),
        (params.date_param, ({"from": "abc"}, "from")),
        (params.month_param, ({"month": "abc"},)),
        (params.choice_param, ({"by": "abc"}, "by", ("a",))),
    ],
)
def test_refusal_detail_names_the_parameter(fn, args):
    kwargs = {"default": None} if fn is params.choice_param else {}
    err = refused(fn, *args, **kwargs)
    name = args[1] if len(args) > 1 else "month"
    assert f"{name}='abc'" in str(err)
