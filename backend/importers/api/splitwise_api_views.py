"""Splitwise API import page (046). The key arrives in the `X-Splitwise-Key` header on POST
only, builds one client for this request and is dropped with it (ADR 013): it is never in a
URL, body, session, log line or response."""

import dataclasses
from typing import Any

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response

from accounts.api.csrf import CsrfProtectedAPIView
from importers.api import serializers as sz
from importers.splitwise import api_import, person_map
from importers.splitwise.client import SplitwiseClient, client_for
from importers.splitwise.mapper import (
    MappedExpense,
    MappedSettlement,
    Skipped,
    parse_cents,
    rome_date,
)
from ledger.api.access import require_profile
from ledger.errors import LedgerError
from ledger.models import Group
from sharelo.params import int_param

KEY_HEADER = "X-Splitwise-Key"
SW_ID_MAX = 2**63 - 1

KEY_PARAMETER = OpenApiParameter(
    KEY_HEADER,
    str,
    location=OpenApiParameter.HEADER,
    required=True,
    description="Your Splitwise API key; used for this request only, never stored",
)


def _client(request) -> SplitwiseClient:
    key = request.headers.get(KEY_HEADER, "")
    if not key.strip():
        raise LedgerError("missing_api_key", "Paste your Splitwise API key first")
    return client_for(key)


def _body(request) -> dict[str, Any]:
    if not isinstance(request.data, dict):
        raise LedgerError("invalid_request", "send a JSON object")
    return request.data


def _sw_group_id(body: dict[str, Any]) -> int:
    value = body.get("splitwise_group_id")
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= SW_ID_MAX:
        raise LedgerError("invalid_request", "splitwise_group_id must be a Splitwise group id")
    return value


def _accept(body: dict[str, Any]) -> bool:
    value = body.get("accept_other_route", False)
    if not isinstance(value, bool):
        raise LedgerError("invalid_request", "accept_other_route must be true or false")
    return value


class SplitwiseGroupsView(CsrfProtectedAPIView):
    @extend_schema(
        parameters=[KEY_PARAMETER],
        request=None,
        responses={200: sz.SplitwiseGroupListSerializer},
    )
    def post(self, request):
        profile = require_profile(request)
        body = api_import.list_groups(_client(request), profile)
        return Response(sz.SplitwiseGroupListSerializer(body).data)


class SplitwiseStatsView(CsrfProtectedAPIView):
    @extend_schema(
        parameters=[KEY_PARAMETER],
        request=sz.SplitwiseStatsRequestSerializer,
        responses={200: sz.SplitwiseStatsSerializer},
    )
    def post(self, request):
        require_profile(request)
        sw_id = _sw_group_id(_body(request))
        body = api_import.group_stats(_client(request), sw_id)
        return Response(sz.SplitwiseStatsSerializer(body).data)


def _row_body(row, names: dict[int, str], labels: dict[int, str], currency: str) -> dict:
    if isinstance(row, MappedSettlement):
        return {
            "sw_id": row.sw_id,
            "kind": "payment",
            "date": row.date,
            "description": "Payment",
            "category": "",
            "unknown_category": None,
            "amount_cents": row.amount_cents,
            "currency": currency,
            "original_amount_cents": None,
            "original_currency": None,
            "paid_by": [names.get(row.from_member_id, "?")],
            "paid_to": names.get(row.to_member_id, "?"),
        }
    assert isinstance(row, MappedExpense)
    return {
        "sw_id": row.sw_id,
        "kind": "expense",
        "date": row.date,
        "description": row.description,
        "category": labels.get(row.category_id, ""),
        "unknown_category": row.unknown_category,
        "amount_cents": row.amount_cents,
        "currency": currency,
        "original_amount_cents": row.original_amount_cents,
        "original_currency": row.original_currency,
        "paid_by": [names.get(m, "?") for m in sorted(row.payers)],
        "paid_to": None,
    }


def _named(shares: dict[int, int], names: dict[int, str]) -> list[dict]:
    return [{"name": names.get(m, "?"), "cents": c} for m, c in sorted(shares.items())]


def _skipped_row(row: Skipped, raw: dict[str, Any]) -> dict:
    """A row the import leaves out (deleted, zero cost, already imported): shown as Splitwise
    has it, in its own currency."""
    try:
        day: Any = rome_date(str(raw.get("date") or ""))[0]
    except (LedgerError, ValueError, TypeError):
        day = None
    try:
        cents = parse_cents(raw.get("cost", "0"))
    except LedgerError:
        cents = 0
    return {
        "ref": str(row.sw_id),
        "date": day,
        "description": str(raw.get("description") or ""),
        "category": "",
        "amount_cents": cents,
        "currency": str(raw.get("currency_code") or ""),
        "original_amount_cents": None,
        "original_currency": None,
        "converted": False,
        "status": "skipped",
        "skip_reason": row.reason,
        "payers": [],
        "shares": [],
    }


def _table_row(row, names: dict[int, str], labels: dict[int, str], pre) -> dict:
    """One desktop table row (053), from the same mapped rows the import writes."""
    currency = pre.target.currency
    if isinstance(row, Skipped):
        return _skipped_row(row, pre.raw_by_sw_id.get(row.sw_id, {}))
    body = _row_body(row, names, labels, currency)
    if isinstance(row, MappedSettlement):
        payers = _named({row.from_member_id: row.amount_cents}, names)
        shares = _named({row.to_member_id: row.amount_cents}, names)
        status = "payment"
    else:
        payers, shares = _named(row.payers, names), _named(row.splits, names)
        status = "personal" if row.split_type == "personal" else "shared"
    return {
        "ref": str(row.sw_id),
        "date": row.date,
        "description": body["description"],
        "category": body["category"],
        "amount_cents": row.amount_cents,
        "currency": currency,
        "original_amount_cents": body["original_amount_cents"],
        "original_currency": body["original_currency"],
        "converted": row.sw_currency != currency,
        "status": status,
        "skip_reason": None,
        "payers": payers,
        "shares": shares,
    }


def _explain_body(e: api_import.Explanation | None) -> dict | None:
    if e is None:
        return None
    return {
        "shown_diff_cents": e.shown_diff_cents,
        "in_currency_cents": e.in_currency_cents,
        "rates_cents": e.rates_cents,
        "unexplained_cents": e.unexplained_cents,
        "rows": [dataclasses.asdict(r) for r in e.rows],
    }


def preview_body(pre: api_import.Preview) -> dict:
    result = pre.result
    to_create = pre.to_create
    names = pre.resolved.names
    currency = pre.target.currency
    skipped = result.skipped if result is not None else {}
    expenses = [r for r in to_create if isinstance(r, MappedExpense)]
    rows = sorted(to_create, key=lambda r: (r.date, r.sw_id))[: api_import.PREVIEW_ROWS]
    every = result.rows if result is not None else []
    labels = api_import.category_labels() if every else {}
    unknown = sorted({r.unknown_category for r in expenses if r.unknown_category})
    data = pre.refusal_data or {}
    return {
        "splitwise_group_name": pre.sw_group_name,
        "target": {
            "group_id": pre.target.group.pk if pre.target.group is not None else None,
            "name": pre.target.name,
            "currency": currency,
        },
        "counts": {
            "expenses": sum(1 for r in expenses if r.split_type != "personal"),
            "personal": sum(1 for r in expenses if r.split_type == "personal"),
            "payments": sum(1 for r in to_create if isinstance(r, MappedSettlement)),
            "foreign": sum(1 for r in to_create if r.sw_currency != currency),
            "deleted_skipped": skipped.get("deleted", 0),
            "zero_cost_skipped": skipped.get("zero_cost", 0),
            "existing": skipped.get("existing", 0),
            "unknown_categories": sum(1 for r in expenses if r.unknown_category),
            "adjusted": sum(1 for r in to_create if r.adjustments),
        },
        "unknown_category_names": unknown,
        "rows": [_row_body(r, names, labels, currency) for r in rows],
        "table": [_table_row(r, names, labels, pre) for r in every],
        "balances": [
            {
                "name": b.name,
                "currency": b.currency,
                "splitwise_cents": b.splitwise_cents,
                "ours_cents": b.ours_cents,
                "ours_currency": currency,
                "status": b.status,
                "explain": _explain_body(pre.explanations.get((b.currency, b.member_id))),
            }
            for b in pre.balances
        ],
        "errors": [
            {"sw_id": sw_id, "code": code, "detail": detail}
            for sw_id, code, detail in pre.errors[:20]
        ],
        "other_route_present": pre.other_route_present,
        "can_import": pre.can_import,
        "nothing_new": pre.nothing_new,
        "refusal_code": pre.refusal_code,
        "refusal": pre.refusal,
        "imported_into": data.get("imported_into"),
        "rates_missing": [m.data() for m in pre.rates_missing],
        "home_rates_missing": [m.data() for m in pre.home_rates_missing],
    }


class SplitwisePreviewView(CsrfProtectedAPIView):
    @extend_schema(
        parameters=[KEY_PARAMETER],
        request=sz.SplitwiseImportRequestSerializer,
        responses={200: sz.SplitwiseApiPreviewSerializer},
    )
    def post(self, request):
        profile = require_profile(request)
        body = _body(request)
        sw_id = _sw_group_id(body)
        accept = _accept(body)
        pre = api_import.preview(
            _client(request),
            profile,
            sw_id,
            body.get("target"),
            body.get("people"),
            accept_other_route=accept,
            manual_raw=body.get("manual_rates"),
        )
        return Response(sz.SplitwiseApiPreviewSerializer(preview_body(pre)).data)


class SplitwiseImportView(CsrfProtectedAPIView):
    @extend_schema(
        parameters=[KEY_PARAMETER],
        request=sz.SplitwiseImportRequestSerializer,
        responses={201: sz.SplitwiseApiImportResultSerializer},
    )
    def post(self, request):
        profile = require_profile(request)
        body = _body(request)
        sw_id = _sw_group_id(body)
        accept = _accept(body)
        outcome = api_import.import_group(
            _client(request),
            profile,
            sw_id,
            body.get("target"),
            body.get("people"),
            accept_other_route=accept,
            manual_raw=body.get("manual_rates"),
        )
        result = {
            "group_id": outcome.group.pk,
            "group_name": outcome.group.name,
            "batch_id": outcome.batch.pk,
            "created_expenses": outcome.created_expenses,
            "created_payments": outcome.created_payments,
            "skipped": outcome.skipped,
            "adjusted": outcome.adjusted,
            "members_created": [
                {"id": m.pk, "display_name": m.display_name} for m in outcome.members_created
            ],
            "accounts_added": [
                {"id": m.pk, "display_name": m.display_name} for m in outcome.accounts_added
            ],
        }
        return Response(sz.SplitwiseApiImportResultSerializer(result).data, status=201)


class SplitwisePeopleView(CsrfProtectedAPIView):
    """050: the accounts an import may add, and my remembered matches resolved against `group`
    (omitted = a new group). No Splitwise key: nothing here reaches Splitwise."""

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "group", int, description="the target group (one of yours); omit for a new group"
            )
        ],
        responses={200: sz.SplitwisePeopleSerializer},
    )
    def get(self, request):
        profile = require_profile(request)
        group_id = int_param(request.query_params, "group", min_value=1)
        group = None
        if group_id is not None:
            # The same answer as GroupScopedView: a group you are not in does not exist for you.
            group = Group.objects.filter(pk=group_id, members__profile=profile).first()
            if group is None:
                raise LedgerError("not_found")
        keys = person_map.id_keys_of(profile)
        suggested = person_map.suggest(profile, group, keys)
        remembered = [
            {
                "splitwise_user_id": int(key.removeprefix("id:")),
                "member_id": s.member_id,
                "profile_id": s.profile_id,
                "new": s.new,
            }
            for key, s in sorted(suggested.items(), key=lambda kv: int(kv[0].removeprefix("id:")))
        ]
        body = {"accounts": person_map.accounts(profile), "remembered": remembered}
        return Response(sz.SplitwisePeopleSerializer(body).data)
