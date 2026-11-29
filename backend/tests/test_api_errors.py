"""The API error handler's database backstops (ticket 038, ADR 008).

Only a race (unique / exclusion violation, deadlock, serialization failure) is a 409 and only a
caller's value that does not fit (out of range, too long, not a number) is a 400. Every other
IntegrityError / DataError is a bug in our code and stays a 500, logged at ERROR.
"""

import datetime
import logging

import pytest
from django.db import DataError, IntegrityError, OperationalError, connection
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from ledger.errors import LedgerError
from ledger.models import ExchangeRate, GroupLink

pytestmark = pytest.mark.django_db

LOGGER = "sharelo.api.errors"
DAY = datetime.date(2026, 10, 1)


def run(action, user=None):
    """Call a throwaway DRF view whose GET does `action()`; DRF's real handler runs."""

    class View(APIView):
        authentication_classes = []
        permission_classes = []

        def get(self, request):
            action()

    request = APIRequestFactory().get("/api/x")
    if user is not None:
        force_authenticate(request, user)
    return View.as_view()(request)


def duplicate_rate():
    ExchangeRate.objects.create(date=DAY, currency="USD", rate_to_eur="1.1")
    ExchangeRate.objects.create(date=DAY, currency="USD", rate_to_eur="1.2")


def test_unique_violation_is_409_conflict_and_logs_only_constraint_name(caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    res = run(duplicate_rate)
    assert res.status_code == 409
    assert res.data["code"] == "conflict"
    logged = " ".join(r.getMessage() for r in caplog.records if r.name == LOGGER)
    assert "constraint=uniq_rate_date_currency" in logged
    assert "sqlstate=23505" in logged
    assert "1.2" not in logged and "USD" not in logged  # never the values


def test_check_violation_stays_500_and_logs_error(world, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)

    def link_to_itself():
        GroupLink.objects.create(profile=world.a, sub_group=world.home, main_group=world.home)

    with pytest.raises(IntegrityError):
        run(link_to_itself)
    errors = [r for r in caplog.records if r.name == LOGGER and r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert "constraint=link_sub_not_main" in errors[0].getMessage()
    assert "sqlstate=23514" in errors[0].getMessage()


def test_not_null_violation_stays_500(caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)

    def no_rate():
        ExchangeRate.objects.create(date=DAY, currency="USD", rate_to_eur=None)

    with pytest.raises(IntegrityError):
        run(no_rate)
    assert any(r.levelno == logging.ERROR and "23502" in r.getMessage() for r in caplog.records)


def sql(statement: str):
    def action():
        with connection.cursor() as cursor:
            cursor.execute(statement)

    return action


def test_numeric_out_of_range_data_error_is_400_invalid_parameter(caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    res = run(sql("SELECT 2147483648::integer"))
    assert res.status_code == 400
    assert res.data["code"] == "invalid_parameter"
    assert any("sqlstate=22003" in r.getMessage() for r in caplog.records)


def test_other_data_error_stays_500_and_logs_error(caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    with pytest.raises(DataError):
        run(sql("SELECT 1 / 0"))  # 22012 division_by_zero: our SQL, not the caller's value
    assert any(r.levelno == logging.ERROR and "22012" in r.getMessage() for r in caplog.records)


class FakeCause(Exception):
    def __init__(self, sqlstate: str):
        super().__init__(sqlstate)
        self.sqlstate = sqlstate
        self.diag = None


def raising(exc_class, sqlstate: str):
    def action():
        raise exc_class("db") from FakeCause(sqlstate)

    return action


@pytest.mark.parametrize("sqlstate", ["40P01", "40001"])
def test_deadlock_or_serialization_sqlstate_is_409_conflict(sqlstate):
    res = run(raising(OperationalError, sqlstate))
    assert (res.status_code, res.data["code"]) == (409, "conflict")


def test_operational_error_other_than_deadlock_stays_500():
    with pytest.raises(OperationalError):
        run(raising(OperationalError, "08006"))  # connection failure: never "try again"


def test_exclusion_violation_is_409_conflict():
    res = run(raising(IntegrityError, "23P01"))
    assert (res.status_code, res.data["code"]) == (409, "conflict")


def test_ledger_error_status_is_unchanged():
    def refuse():
        raise LedgerError("not_found")

    assert run(refuse).status_code == 404

    def bad():
        raise LedgerError("invalid_amount")

    assert run(bad).status_code == 400


@pytest.mark.parametrize("code", ["budget_exists", "duplicate_rule", "member_already_claimed"])
def test_conflict_refusals_are_409_with_their_code(code):
    def refuse():
        raise LedgerError(code)

    res = run(refuse)
    assert (res.status_code, res.data["code"]) == (409, code)


def test_unknown_api_path_is_json_404(client):
    res = client.get("/api/groups/1/expenses/not-a-number/")
    assert res.status_code == 404
    assert res.json()["code"] == "not_found"


def test_known_numeric_missing_id_is_still_json_404(api_a, world):
    res = api_a.patch(f"/api/groups/{world.home.id}/expenses/999999/", {}, format="json")
    assert (res.status_code, res.json()["code"]) == (404, "not_found")


def test_foreign_amount_that_overflows_only_after_conversion_is_400(world, api_a, caplog):
    """In int32 range as sent, 17 000× larger once converted into IDR: it reaches SQL as 22003
    (Python ints never overflow), so the backstop answers 400 and nothing is written."""
    from ledger.models import Expense
    from ledger.services import groups

    caplog.set_level(logging.WARNING, logger=LOGGER)
    bali = groups.create_group(world.a, "Bali", "IDR")
    groups.join_group_by_token(bali.share_token, "Bea", world.b)
    ExchangeRate.objects.create(date=DAY, currency="IDR", rate_to_eur="17000")
    body = world.expense_body(
        bali,
        world.a,
        preset="half",
        date=DAY.isoformat(),
        original_currency="EUR",
        original_amount_cents=200_000_000,
    )
    body.pop("amount_cents")
    res = api_a.post(f"/api/groups/{bali.id}/expenses/", body, format="json")
    assert (res.status_code, res.json()["code"]) == (400, "invalid_parameter"), res.content
    assert any("sqlstate=22003" in r.getMessage() for r in caplog.records)
    assert not Expense.objects.filter(group=bali).exists()


def test_foreign_amount_that_fits_after_conversion_is_created(world, api_a):
    from ledger.services import groups

    bali = groups.create_group(world.a, "Bali", "IDR")
    groups.join_group_by_token(bali.share_token, "Bea", world.b)
    ExchangeRate.objects.create(date=DAY, currency="IDR", rate_to_eur="17000")
    body = world.expense_body(
        bali,
        world.a,
        preset="half",
        date=DAY.isoformat(),
        original_currency="EUR",
        original_amount_cents=1000,
    )
    body.pop("amount_cents")
    res = api_a.post(f"/api/groups/{bali.id}/expenses/", body, format="json")
    assert res.status_code == 201, res.content
    assert res.json()["amount_cents"] == 17_000_000


TOO_BIG = 10**20


@pytest.mark.parametrize("route", ["expenses", "settlements", "budgets", "recurring"])
def test_oversized_amount_in_body_is_400_naming_the_field(world, api_a, route):
    a, b = world.member(world.a, world.home), world.member(world.b, world.home)
    bodies = {
        "expenses": world.expense_body(world.home, world.a, amount_cents=TOO_BIG),
        "settlements": {
            "from_member": a.id,
            "to_member": b.id,
            "amount_cents": TOO_BIG,
            "date": "2026-10-01",
        },
        "budgets": {"category": world.groceries.id, "amount_cents": TOO_BIG},
        "recurring": {
            "description": "Rent",
            "amount_cents": TOO_BIG,
            "category": world.groceries.id,
            "payer_member": a.id,
            "preset": "half",
            "frequency": "monthly",
            "day_of_month": 1,
            "start_date": "2026-10-01",
        },
    }
    res = api_a.post(f"/api/groups/{world.home.id}/{route}/", bodies[route], format="json")
    assert res.status_code == 400, res.content
    assert "amount_cents" in res.json()["detail"]


def test_max_int_amount_is_accepted_where_the_service_allows_it(world, api_a):
    from sharelo.params import INT_MAX

    body = {"category": world.groceries.id, "amount_cents": INT_MAX}
    res = api_a.post(f"/api/groups/{world.home.id}/budgets/", body, format="json")
    assert res.status_code == 201, res.content


def _rule_body(world, **over):
    body = {
        "description": "Rent",
        "amount_cents": 1000,
        "category": world.groceries.id,
        "payer": world.member(world.a, world.home).id,
        "split_type": "equal",
        "frequency": "monthly",
        "day_of_month": 1,
        "start_date": "2026-10-01",
    }
    body.update(over)
    return body


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("start_date", "9999-12-31"),
        ("start_date", "0001-01-01"),
        ("end_date", "9999-12-31"),
        ("end_date", "0001-01-01"),
    ],
)
def test_rule_date_outside_1900_2999_is_400_naming_the_field(world, api_a, field, value):
    api_a.raise_request_exception = False
    url = f"/api/groups/{world.home.id}/recurring/"
    res = api_a.post(url, _rule_body(world, **{field: value}), format="json")
    assert res.status_code == 400, res.content
    assert field in res.json()["detail"]
    created = api_a.post(url, _rule_body(world), format="json")
    assert created.status_code == 201, created.content
    patched = api_a.patch(f"{url}{created.json()['id']}/", {field: value}, format="json")
    assert patched.status_code == 400, patched.content
    assert field in patched.json()["detail"]


def test_rule_dates_at_the_1900_2999_bounds_are_accepted(world, api_a):
    url = f"/api/groups/{world.home.id}/recurring/"
    body = _rule_body(world, start_date="1900-01-01", end_date="2999-12-31")
    res = api_a.post(url, body, format="json")
    assert res.status_code == 201, res.content
