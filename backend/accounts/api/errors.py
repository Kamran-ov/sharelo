import logging

from django.db import DataError, IntegrityError, OperationalError
from django.http import JsonResponse
from rest_framework import exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler, set_rollback

from ledger.errors import LedgerError

STATUS = {
    "invalid_credentials": 401,
    "google_invalid": 401,
    "not_authenticated": 401,
    "not_found": 404,
    "push_disabled": 404,
    "registration_closed": 403,
    "profile_required": 403,
    "google_disabled": 503,
    # 075: sign-up by mail on a server that sends none.
    "email_disabled": 503,
    "throttled": 429,
    "email_send_failed": 502,
    "import_conflict": 409,
    "file_already_uploaded": 409,
    "conflict": 409,
    "budget_exists": 409,
    # 073: the device's id made an expense in another group.
    "client_id_used": 409,
    "duplicate_rule": 409,
    "member_already_claimed": 409,
    # Two tabs or two people deciding one bank row (040): the second never adds an expense.
    "row_already_resolved": 409,
    "expense_already_linked": 409,
    # One payment paid from several balances (061): decided through its first line; a group
    # that lost a part cannot merge; an expense already holds the payment's id.
    "payment_merged": 409,
    "payment_incomplete": 409,
    "payment_key_held": 409,
    # Found subscriptions (066): somebody answered it already; it is a rule; it is not dismissed.
    "suggestion_gone": 409,
    "already_a_rule": 409,
    "not_dismissed": 409,
    # Account delete (043): the groups changed after the confirm screen was shown.
    "delete_preview_stale": 409,
    # End access (067): nobody uses the name; the person took their place before you.
    "no_access_to_end": 409,
    "joined_earlier": 403,
    # Leaving and giving access back (076).
    "access_not_ended": 409,
    "last_account": 409,
    "open_balance": 409,
    "rule_needs_ended_member": 409,
    # A partner's personal budget that they let you see (071); a hidden one is 404.
    "not_your_budget": 403,
    # Household categories (058): a sibling with the same folded name; a merge whose count moved.
    "category_name_taken": 409,
    "merge_preview_stale": 409,
    # Splitwise API import (046). A wrong key is 400, not 401: our 401 means "sign in to Sharelo".
    "splitwise_group_not_found": 404,
    "splitwise_rate_limited": 429,
    "splitwise_unavailable": 502,
    # 048: Splitwise itself refused (403); an upstream refusal, not "not allowed in Sharelo".
    "splitwise_forbidden": 502,
    # "Did you pay?" (083): answered already, with another amount, taken back, or typed by hand.
    "payment_amount_differs": 409,
    "payment_undone": 409,
    "payment_recorded_meanwhile": 409,
    "reminded_recently": 409,
    # Receipts (070). 404: the row is there, its file is not.
    "receipt_file_missing": 404,
    "too_many_receipts": 409,
    "storage_full": 507,
    # Limits per account (084). 429 = tomorrow it works: the app keeps the expense and sends it
    # again (lib/outbox.ts). The others need somebody to do something.
    "limit_expenses": 429,
    "limit_shopping": 429,
    # 093: changes to a shopping list, sent after somebody else signed in on the device.
    "other_member": 409,
    "limit_groups": 409,
    "limit_members": 409,
    "limit_import_rows": 409,
    "limit_receipts": 409,
    "email_not_confirmed": 403,
    "account_blocked": 403,
    # Claude (095). `ai_busy` is Claude's answer or our own limit of calls at once.
    "ai_off": 403,
    "ai_consent_needed": 409,
    "ai_month_limit": 429,
    "ai_day_limit": 429,
    "ai_busy": 503,
    "ai_timeout": 504,
    "ai_failed": 502,
    "ai_answer_unusable": 502,
    "reading_running": 409,
    "pantry_off": 409,
    # Meals (096).
    "pantry_empty": 409,
    "round_running": 409,
    "too_many_rules": 409,
    "other_number": 409,
    # The demo (085).
    "demo_blocked": 403,
    "demo_closed": 404,
    "demo_ended": 410,
    "demo_full": 429,
}

log = logging.getLogger("sharelo.api.errors")

# Database errors that mean "two writers raced" (409, try again) or "the caller's value does not
# fit" (400). Every other IntegrityError/DataError is our bug and stays a loud 500 (ADR 008).
CONFLICT_SQLSTATES = {
    "23505",  # unique_violation
    "23P01",  # exclusion_violation
    "40P01",  # deadlock_detected
    "40001",  # serialization_failure
}
INPUT_SQLSTATES = {
    "22003",  # numeric_value_out_of_range
    "22001",  # string_data_right_truncation
    "22P02",  # invalid_text_representation
}


def error_body(code: str, detail: str, data: dict | None = None) -> dict:
    body: dict = {"code": code, "detail": detail}
    if data is not None:
        body["data"] = data
    return body


def csrf_failure(request, reason: str = "") -> JsonResponse:
    return JsonResponse(error_body("csrf_failed", "CSRF check failed."), status=403)


def api_not_found(request, *args, **kwargs) -> JsonResponse:
    """Any /api/ path no route matches (e.g. a non-numeric id): JSON like every other 404."""
    return JsonResponse(error_body("not_found", "no such API route"), status=404)


def _db_facts(exc: Exception) -> tuple[str | None, str | None]:
    """(sqlstate, constraint name) from the psycopg error behind a Django DB error; never values."""
    cause = exc.__cause__
    sqlstate = getattr(cause, "sqlstate", None)
    diag = getattr(cause, "diag", None)
    return sqlstate, getattr(diag, "constraint_name", None)


def _database_error(exc: Exception) -> Response | None:
    if not isinstance(exc, IntegrityError | DataError | OperationalError):
        return None
    sqlstate, constraint = _db_facts(exc)
    kind = type(exc).__name__
    if sqlstate in CONFLICT_SQLSTATES and isinstance(exc, IntegrityError | OperationalError):
        log.warning("conflict %s sqlstate=%s constraint=%s", kind, sqlstate, constraint)
        set_rollback()
        return Response(
            error_body("conflict", "Someone changed this at the same time; try again."), status=409
        )
    if sqlstate in INPUT_SQLSTATES and isinstance(exc, DataError):
        log.warning("invalid_parameter %s sqlstate=%s", kind, sqlstate)
        set_rollback()
        return Response(error_body("invalid_parameter", "A value is out of range."), status=400)
    if not isinstance(exc, OperationalError):
        # A CHECK / NOT NULL / foreign-key violation or another DataError is a bug in our code.
        log.error("database bug %s sqlstate=%s constraint=%s", kind, sqlstate, constraint)
    return None


def handler(exc, context):
    if isinstance(exc, LedgerError):
        status = exc.status or STATUS.get(exc.code, 400)
        return Response(error_body(exc.code, str(exc), exc.data), status=status)
    db = _database_error(exc)
    if db is not None:
        return db
    response = exception_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, exceptions.Throttled):
        code = "throttled"
    elif isinstance(exc, exceptions.NotAuthenticated | exceptions.AuthenticationFailed):
        code = "not_authenticated"
    elif isinstance(exc, exceptions.PermissionDenied):
        # SessionAuthentication raises PermissionDenied("CSRF Failed: ..."); other refusals
        # (010's permissions) must not read as CSRF errors.
        code = "csrf_failed" if str(exc.detail).startswith("CSRF Failed") else "forbidden"
    elif isinstance(exc, exceptions.NotFound):
        code = "not_found"
    else:
        code = "invalid_request"
    detail = response.data.get("detail") if isinstance(response.data, dict) else None
    response.data = error_body(code, str(detail) if detail else str(response.data))
    return response
