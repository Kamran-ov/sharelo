"""No route answers 500 to a bad query value or a malformed id (ticket 038).

`PARAM_ROUTES` lists every /api/ route × method with the query parameters it reads and one
valid request. The sweep sends blank, garbage and partial values for each parameter and bad ids
for each path id. Three completeness tests keep the table honest: every resolver route must be
listed, every parameter drf-spectacular declares must be listed, and every parameter a view
actually reads during its valid request must be listed.
"""

import datetime
from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.urls import get_resolver
from drf_spectacular.generators import SchemaGenerator
from rest_framework.request import Request

from importers.banks import own_names
from ledger.models import ExchangeRate
from ledger.services import categories
from tests.bank_formats_kit import format_for, stage_upload
from tests.conftest import World
from tests.shared_world import shared
from tests.test_api_access import FIXTURES, _routes, make_rome_ids

pytestmark = pytest.mark.django_db

BAD_VALUES = (
    "",
    " ",
    "abc",
    "%",
    "-1",
    "2026",
    "2026-13",
    "2026-02-30",
    "²",
    "1e3",
    "99999999999999999999",
    "0001-01-01",
    "9999-12-31",
)
BAD_IDS = ("0", "99999999999999999999", "not-a-number", "-1", "%25")

LENS = ("person", "measure", "kind")
ANALYTICS = ("from", "to", "by", "level", "compare", "category", "recurring", *LENS)
PEOPLE = ("from", "to", "kind", "category", "a", "b")
LIST = (
    "from",
    "to",
    "category",
    "member",
    "merchant",
    "page",
    "q",
    "payer",
    "min_amount",
    "max_amount",
    "source",
    "split_type",
    "sort",
    "share_of",
    "kind",
    "has_receipt",
)

# 072: an export takes its page's parameters, never `page`, and which file it should be.
FILE = ("file", "separator")
EXPORT = (*(p for p in LIST if p != "page"), *FILE, "payments")
OVER = ("over_from", "over_to")

Body = Any  # None, or a factory taking the World


def _rule_body(w):
    return {"description": "x"}


# (template, method, query params read, group for the valid call, valid query, body, status)
# {g} is the group named in column 4 ("rome" or "home"); other letters as in test_api_access.
PARAM_ROUTES: list[tuple[str, str, tuple[str, ...], str, dict, Body, int]] = [
    ("schema/", "GET", ("format", "lang"), "rome", {}, None, 200),
    ("docs/", "GET", (), "rome", {}, None, 404),
    ("auth/register", "POST", (), "rome", {}, lambda w: {}, 400),
    ("auth/sign-up", "POST", (), "rome", {}, lambda w: {}, 400),
    ("auth/sign-up/confirm", "POST", (), "rome", {}, lambda w: {}, 400),
    ("auth/login", "POST", (), "rome", {}, lambda w: {}, 400),
    ("auth/logout", "POST", (), "rome", {}, None, 200),
    ("auth/google", "POST", (), "rome", {}, lambda w: {}, 400),
    ("auth/password-reset", "POST", (), "rome", {}, lambda w: {}, 400),
    ("auth/password-reset/confirm", "POST", (), "rome", {}, lambda w: {}, 400),
    ("auth/verify-email/send", "POST", (), "rome", {}, None, 200),
    ("auth/verify-email/confirm", "POST", (), "rome", {}, lambda w: {}, 400),
    ("auth/email-change/confirm", "POST", (), "rome", {}, lambda w: {}, 400),
    ("account/email", "POST", (), "rome", {}, lambda w: {}, 400),
    ("account/password", "POST", (), "rome", {}, lambda w: {}, 400),
    ("account/export", "GET", (), "rome", {}, None, 200),
    ("account/payment-details", "GET", (), "rome", {}, None, 200),
    ("account/payment-details", "PATCH", (), "rome", {}, lambda w: {}, 400),
    ("account/own-names/", "GET", (), "rome", {}, None, 200),
    ("account/own-names/", "POST", (), "rome", {}, lambda w: {"text": "Ann B"}, 201),
    ("account/own-names/{n}/", "DELETE", (), "rome", {}, None, 204),
    ("account/delete", "GET", (), "rome", {}, None, 200),
    ("account/delete", "POST", (), "rome", {}, lambda w: {}, 400),
    ("me", "GET", (), "rome", {}, None, 200),
    ("about/", "GET", (), "rome", {}, None, 200),
    ("demo/start", "POST", (), "rome", {}, None, 404),  # 085: only as /demo/api/demo/start
    ("notifications", "GET", (), "rome", {}, None, 200),
    ("notifications", "PATCH", (), "rome", {}, lambda w: {"notify_weekly": True}, 200),
    ("push/subscriptions", "POST", (), "rome", {}, lambda w: {}, 400),
    ("ai/consent", "POST", (), "rome", {}, lambda w: {}, 400),
    ("ai/consent", "DELETE", (), "rome", {}, None, 204),
    ("push/subscriptions", "DELETE", (), "rome", {}, lambda w: {}, 400),
    ("groups/", "GET", (), "rome", {}, None, 200),
    ("groups/", "POST", (), "rome", {}, lambda w: {"name": "Oslo", "currency": "EUR"}, 201),
    ("join/{t}/", "GET", (), "rome", {}, None, 200),
    ("join/{t}/", "POST", (), "rome", {}, lambda w: {}, 400),
    ("join/{t}/claim", "POST", (), "rome", {}, lambda w: {}, 400),
    ("categories/", "GET", ("group",), "rome", {}, None, 200),
    # 058: {c} is A's own childless "Pets" (fixture `ids`).
    ("categories/", "POST", (), "rome", {}, lambda w: {"name": "Garden"}, 201),
    ("categories/{c}/", "PATCH", (), "rome", {}, lambda w: {"name": "Pets & co"}, 200),
    ("categories/{c}/merge/", "GET", ("into",), "rome", {"into": "2"}, None, 200),
    (
        "categories/{c}/merge/",
        "POST",
        (),
        "rome",
        {},
        lambda w: {"into": w.groceries.id, "expected_expenses": 0},
        200,
    ),
    ("home/analytics/", "GET", (*ANALYTICS, "trips"), "rome", {"by": "month"}, None, 200),
    ("home/analytics/look-ahead/", "GET", LENS, "rome", {}, None, 200),
    ("home/analytics/people/", "GET", PEOPLE, "rome", {}, None, 200),
    ("home/analytics/year/", "GET", ("year", "person"), "rome", {}, None, 200),
    (
        "home/expenses/",
        "GET",
        (*LIST, "group", "our_paid"),
        "rome",
        {"q": "taxi", "page": "1"},
        None,
        200,
    ),
    ("home/expenses/export/", "GET", (*EXPORT, "group", "our_paid"), "rome", {}, None, 200),
    ("home/analytics/people/export/", "GET", (*PEOPLE, *OVER, *FILE), "rome", {}, None, 200),
    ("home/analytics/year/export/", "GET", ("year", "person", *FILE), "rome", {}, None, 200),
    ("groups/{g}/expenses/export/", "GET", EXPORT, "rome", {"file": "csv"}, None, 200),
    ("groups/{g}/analytics/people/export/", "GET", (*PEOPLE, *OVER, *FILE), "rome", {}, None, 200),
    ("groups/{g}/analytics/year/export/", "GET", ("year", "person", *FILE), "rome", {}, None, 400),
    (
        "home/analytics/trip/{g}/",
        "GET",
        ("from", "to", "by", "level", *LENS),
        "rome",
        {},
        None,
        200,
    ),
    ("groups/{g}/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/", "PATCH", (), "rome", {}, lambda w: {"kind": "trip"}, 200),
    ("groups/{g}/hide", "POST", (), "rome", {}, lambda w: {"hidden": False}, 200),
    ("groups/{g}/link", "POST", (), "rome", {}, lambda w: {"active": False}, 200),
    ("groups/{g}/make-main", "POST", (), "rome", {}, None, 200),
    ("groups/{g}/share-link", "POST", (), "rome", {}, None, 200),
    ("groups/{g}/members/{p}/end-access", "POST", (), "rome", {}, None, 200),
    # 409: Bea's access was not ended.
    ("groups/{g}/members/{p}/restore-access", "POST", (), "rome", {}, None, 409),
    ("groups/{g}/leave", "POST", (), "rome", {}, lambda w: {"accept_open_balance": True}, 200),
    ("groups/{g}/members/", "POST", (), "rome", {}, lambda w: {"display_name": "Janet"}, 201),
    ("groups/{g}/category-defaults/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/category-defaults/", "PUT", (), "rome", {}, lambda w: {}, 200),
    (
        "groups/{g}/expenses/",
        "GET",
        LIST,
        "rome",
        {"from": "2026-10-01", "to": "2026-10-31", "min_amount": "100", "source": "manual"},
        None,
        200,
    ),
    (
        "groups/{g}/expenses/",
        "POST",
        (),
        "home",
        {},
        lambda w: w.expense_body(w.home, w.a),
        201,
    ),
    ("groups/{g}/expenses/bulk/", "POST", (), "rome", {}, lambda w: {}, 400),
    ("groups/{g}/expenses/{e}/", "PATCH", (), "rome", {}, lambda w: {"description": "x"}, 200),
    ("groups/{g}/expenses/{e}/", "DELETE", (), "rome", {}, None, 204),
    ("groups/{g}/expenses/by-client-id/{k}/", "DELETE", (), "rome", {}, None, 204),
    ("groups/{g}/expenses/{e}/receipts/", "POST", (), "rome", {}, lambda w: {}, 415),
    ("groups/{g}/expenses/{e}/receipts/{x}/", "GET", ("size", "download"), "rome", {}, None, 200),
    ("groups/{g}/expenses/{e}/receipts/{x}/", "DELETE", (), "rome", {}, None, 204),
    (
        "groups/{g}/rate/",
        "GET",
        ("currency", "date"),
        "rome",
        {"currency": "USD", "date": "2026-10-01"},
        None,
        200,
    ),
    ("groups/{g}/balances/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/summary/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/analytics/look-ahead/", "GET", LENS, "rome", {}, None, 200),
    ("groups/{g}/recurring/upcoming/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/analytics/people/", "GET", PEOPLE, "rome", {}, None, 200),
    # 400 year_review_too_short: this world's groups span a few days.
    ("groups/{g}/analytics/year/", "GET", ("year", "person"), "rome", {}, None, 400),
    ("groups/{g}/analytics/", "GET", ANALYTICS, "rome", {"by": "member"}, None, 200),
    ("groups/{g}/budgets/", "GET", (), "home", {}, None, 200),
    ("groups/{g}/budgets/", "POST", (), "home", {}, lambda w: {}, 400),
    # One or the other (071); a valid year is in test_api_budgets.
    ("groups/{g}/budgets/status/", "GET", ("month", "year"), "home", {}, None, 200),
    (
        "groups/{g}/budgets/suggestion/",
        "GET",
        ("category", "person", "period"),
        "home",
        {"category": "1", "person": "me", "period": "yearly"},
        None,
        200,
    ),
    ("groups/{g}/budgets/{u}/", "PATCH", (), "home", {}, lambda w: {"amount_cents": 1}, 200),
    ("groups/{g}/budgets/{u}/", "DELETE", (), "home", {}, None, 204),
    ("groups/{g}/trip/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/trip/summary/", "GET", (), "rome", {}, None, 200),
    ("trips/compare/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/trip/", "PATCH", (), "rome", {}, lambda w: {"start_date": "2026-10-01"}, 200),
    ("groups/{g}/trip/budgets/", "POST", (), "rome", {}, lambda w: {}, 400),
    ("groups/{g}/trip/budgets/{v}/", "PATCH", (), "rome", {}, lambda w: {"amount_cents": 1}, 200),
    ("groups/{g}/trip/budgets/{v}/", "DELETE", (), "rome", {}, None, 204),
    ("groups/{g}/pantry/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/expenses/{e}/receipts/{x}/read", "POST", (), "rome", {}, None, 409),
    ("groups/{g}/pantry/readings/", "POST", (), "rome", {}, lambda w: {}, 409),
    (
        "groups/{g}/pantry/readings/{y}/confirm",
        "POST",
        (),
        "rome",
        {},
        lambda w: {"put": []},
        200,
    ),
    ("groups/{g}/meals/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/meals/rounds/", "POST", (), "rome", {}, lambda w: {}, 409),
    ("groups/{g}/meals/rules/", "POST", (), "rome", {}, lambda w: {}, 409),
    ("groups/{g}/meals/plan/", "POST", (), "rome", {}, lambda w: {}, 409),
    ("groups/{g}/meals/plan/{y}/", "DELETE", (), "rome", {}, None, 409),
    ("groups/{g}/meals/{y}/", "PATCH", (), "rome", {}, lambda w: {}, 409),
    ("groups/{g}/meals/{y}/cooked", "POST", (), "rome", {}, lambda w: {}, 409),
    ("groups/{g}/shopping/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/shopping/suggestions/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/shopping/changes/", "POST", (), "rome", {}, lambda w: {}, 400),
    ("groups/{g}/settlements/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/settlements/", "POST", (), "rome", {}, lambda w: {}, 400),
    ("groups/{g}/settlements/{s}/", "DELETE", (), "rome", {}, None, 204),
    ("groups/{g}/move-to-home", "POST", (), "rome", {}, lambda w: {}, 400),
    ("groups/{g}/pay/{p}/", "GET", (), "rome", {}, None, 400),
    ("groups/{g}/pay/{p}/paid", "POST", (), "rome", {}, lambda w: {}, 400),
    ("groups/{g}/members/{p}/remind", "POST", (), "rome", {}, None, 200),
    ("groups/{g}/recurring/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/recurring/", "POST", (), "rome", {}, lambda w: {}, 400),
    ("groups/{g}/recurring/status/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/subscriptions/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/subscriptions/", "POST", (), "rome", {}, lambda w: {}, 400),
    ("groups/{g}/subscriptions/{d}/", "DELETE", (), "rome", {}, None, 204),
    ("groups/{g}/subscriptions/{a}/dismiss", "POST", (), "rome", {}, None, 200),
    ("groups/{g}/recurring/{r}/", "PATCH", (), "rome", {}, _rule_body, 200),
    ("groups/{g}/recurring/{r}/", "DELETE", (), "rome", {}, None, 204),
    ("groups/{g}/recurring/{r}/pause", "POST", (), "rome", {}, None, 200),
    ("groups/{g}/recurring/{r}/resume", "POST", (), "rome", {}, None, 200),
    ("groups/{g}/recurring/{r}/skip", "POST", (), "rome", {}, None, 200),
    ("groups/{g}/bank-imports/", "POST", (), "rome", {}, lambda w: {}, 415),
    ("groups/{g}/bank-imports/{b}/", "GET", (), "rome", {}, None, 200),
    # 060: the person's own bank formats, at app level; {f} is a format of A.
    ("bank-formats/", "GET", (), "rome", {}, None, 200),
    ("bank-formats/", "POST", (), "rome", {}, lambda w: {}, 415),
    ("bank-formats/sniff", "POST", (), "rome", {}, lambda w: {}, 415),
    ("bank-formats/preview", "POST", (), "rome", {}, lambda w: {}, 415),
    ("bank-formats/{f}/", "PATCH", (), "rome", {}, lambda w: {"name": "Bank"}, 200),
    ("bank-formats/{f}/", "DELETE", (), "rome", {}, None, 204),
    ("bank-formats/{f}/remap", "POST", (), "rome", {}, lambda w: {}, 415),
    ("groups/{g}/bank-rows/{w}/link-targets", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/bank-rows/", "GET", ("state",), "rome", {"state": "done"}, None, 200),
    (
        "groups/{g}/bank-rows/resolve-suggested",
        "POST",
        (),
        "rome",
        {},
        lambda w: {"all": True},
        200,
    ),
    (
        "groups/{g}/bank-rows/resolve-chosen",
        "POST",
        (),
        "rome",
        {},
        lambda w: {},
        400,
    ),
    (
        "groups/{g}/bank-rows/{w}/resolve",
        "POST",
        (),
        "rome",
        {},
        lambda w: {"decision": "skip"},
        200,
    ),
    ("groups/{g}/bank-rows/drafts", "POST", (), "rome", {}, lambda w: {}, 400),
    ("groups/{g}/bank-rows/{w}/undo", "POST", (), "rome", {}, None, 400),
    ("groups/{g}/bank-rows/{w}/link", "POST", (), "rome", {}, lambda w: {}, 400),
    # 061: the fixture row is not part of a payment, so both actions refuse invalid_request.
    ("groups/{g}/bank-rows/{w}/split", "POST", (), "rome", {}, None, 400),
    ("groups/{g}/bank-rows/{w}/merge", "POST", (), "rome", {}, None, 400),
    ("groups/{g}/shop-rules/", "GET", (), "rome", {}, None, 200),
    ("groups/{g}/shop-rules/", "POST", (), "rome", {}, lambda w: {}, 400),
    ("groups/{g}/shop-rules/{h}/", "PATCH", (), "rome", {}, lambda w: {"match_text": "Coop"}, 200),
    ("groups/{g}/shop-rules/{h}/", "DELETE", (), "rome", {}, None, 204),
    ("groups/{g}/descriptions/", "GET", ("text",), "rome", {"text": "Coop 4417"}, None, 200),
    ("groups/{g}/merchants/", "GET", ("text",), "rome", {"text": "Coop 4417"}, None, 200),
    ("groups/{g}/merchants/{m}/", "DELETE", (), "rome", {}, None, 204),
    ("groups/{g}/merchants/{m}/make-rule", "POST", (), "rome", {}, None, 201),
    ("groups/{g}/splitwise-csv/preview", "POST", (), "rome", {}, lambda w: {}, 415),
    ("groups/{g}/splitwise-csv/import", "POST", (), "rome", {}, lambda w: {}, 415),
    # Splitwise API import (046): no key header in the sweep, so the valid request stops at
    # 400 missing_api_key, past every parser and the profile check.
    ("splitwise/groups/", "POST", (), "rome", {}, lambda w: {}, 400),
    ("splitwise/stats/", "POST", (), "rome", {}, lambda w: {}, 400),
    ("splitwise/preview/", "POST", (), "rome", {}, lambda w: {}, 400),
    ("splitwise/import/", "POST", (), "rome", {}, lambda w: {}, 400),
    # 050: no key, a plain read; `group` omitted = a new group.
    ("splitwise/people/", "GET", ("group",), "rome", {}, None, 200),
]
ROW_IDS = [f"{m} {t}" for t, m, *_ in PARAM_ROUTES]

QUERY_CASES = [
    (t, m, p, g, q) for t, m, params, g, q, *_ in PARAM_ROUTES if m == "GET" for p in params
]
QUERY_IDS = [f"{m} {t} {p}" for t, m, p, *_ in QUERY_CASES]
# Read by DRF itself on every request (URL_FORMAT_OVERRIDE), not by any view.
FRAMEWORK_PARAMS = {"format"}

ID_LETTERS = ("g", "e", "r", "s", "b", "w", "h", "u", "v", "m", "f", "n", "p")
ID_CASES = [
    (t, m, letter, g, body)
    for t, m, _, g, _, body, _ in PARAM_ROUTES
    for letter in ID_LETTERS
    if "{" + letter + "}" in t
]
ID_IDS = [f"{m} {t} {letter}" for t, m, letter, *_ in ID_CASES]

# DRF serializer errors name the serializer field, which for the list's dates is not the
# query name (`from` is read as `date_from`, ticket 032).
DETAIL_NAMES = {"from": ("from", "date_from"), "to": ("to", "date_to")}

# Combinations that once overflowed Python's calendar (probe on 794b2be).
EDGE_RANGES = [
    {"from": "0001-01-01", "to": "0001-01-31", "compare": "prev"},
    {"from": "0001-01-01", "to": "0001-12-31", "compare": "prev"},
    {"from": "9999-12-01", "to": "9999-12-31", "compare": "last_year"},
    {"from": "9999-12-01", "to": "9999-12-31"},
    {"from": "9995-01-01", "to": "9999-12-31"},
]
ANALYTICS_BY = (
    "category",
    "member",
    "month",
    "member_category",
    "year",
    "trip",
    "fixed_flexible",
    "subscriptions",
    "top_merchants",
    "top_expenses",
)


@shared
def _start():
    world = World()
    rome_ids = make_rome_ids(world)
    ExchangeRate.objects.create(date=datetime.date(2026, 10, 1), currency="USD", rate_to_eur="1.1")
    # A bank row A uploaded: rows are the uploader's to decide, so A's valid call needs its own.
    mine = stage_upload(
        world.rome,
        world.member(world.a, world.rome),
        SimpleUploadedFile("w.csv", (FIXTURES / "wise_2026_10.csv").read_bytes()),
    ).batch
    row = mine.bank_rows.order_by("id").first().id
    pets = categories.create_category(world.a.main_group_id, "Pets")
    fmt = format_for(world.a, "wise_2026_10.csv").id
    return world, {
        **rome_ids,
        "w": row,
        "t": world.rome.share_token,
        "home": world.home.id,
        "c": pets.id,
        "f": fmt,
        "n": own_names.add_name(world.a, "Ann A").id,
    }


@pytest.fixture
def world(_start):
    return _start[0]


@pytest.fixture
def ids(_start):
    return _start[1]


def _path(ids: dict, template: str, group: str, **over) -> str:
    values = {**ids, "g": ids["g"] if group == "rome" else ids["home"], **over}
    return "/api/" + template.format(**values)


def _row(template: str, method: str):
    return next(r for r in PARAM_ROUTES if r[0] == template and r[1] == method)


@pytest.mark.parametrize(
    ("template", "method", "param", "group", "query"), QUERY_CASES, ids=QUERY_IDS
)
def test_bad_query_value_is_4xx_never_500(world, api_a, ids, template, method, param, group, query):
    """The row's valid query with one parameter replaced, so only that value is wrong."""
    api_a.raise_request_exception = False
    wrong = []
    for value in BAD_VALUES:
        res = api_a.get(_path(ids, template, group), {**query, param: value})
        if res.status_code not in (200, 400, 404):
            wrong.append((value, res.status_code))
        elif res.status_code == 400:
            body = res.json()
            names = DETAIL_NAMES.get(param, (param,))
            if not body.get("code") or not any(n in body.get("detail", "") for n in names):
                wrong.append((value, body))
    assert wrong == [], f"{param} on {template}"


@pytest.mark.parametrize("path", ["groups/{g}/analytics/", "home/analytics/"])
@pytest.mark.parametrize("by", ANALYTICS_BY)
def test_calendar_edge_ranges_are_4xx_never_500(world, api_a, ids, path, by):
    api_a.raise_request_exception = False
    statuses = [
        api_a.get(_path(ids, path, "rome"), {**edge, "by": by}).status_code for edge in EDGE_RANGES
    ]
    assert all(s in (200, 400) for s in statuses), statuses


@pytest.mark.parametrize(("template", "method", "letter", "group", "body"), ID_CASES, ids=ID_IDS)
def test_bad_path_id_is_json_404(world, api_a, ids, template, method, letter, group, body):
    api_a.raise_request_exception = False
    payload = body(world) if body else None
    wrong = []
    for bad in BAD_IDS:
        path = _path(ids, template, group, **{letter: bad})
        if letter == "g":
            path = "/api/" + template.format(**{**ids, "g": bad})
        res = getattr(api_a, method.lower())(path, payload, format="json")
        is_json = res.get("Content-Type", "").startswith("application/json")
        if res.status_code != 404 or not is_json or res.json().get("code") != "not_found":
            wrong.append((bad, res.status_code, res.get("Content-Type")))
    assert wrong == []


@pytest.fixture
def read_params(monkeypatch):
    """Every query-parameter name a view looks at, whether or not the request sent it."""
    seen: set[str] = set()

    class Recording(QueryDict):
        def __getitem__(self, key):
            seen.add(key)
            return super().__getitem__(key)

        def __contains__(self, key):
            seen.add(key)
            return super().__contains__(key)

        def get(self, key, default=None):
            seen.add(key)
            return super().get(key, default)

        def getlist(self, key, default=None):
            seen.add(key)
            return super().getlist(key, default)

    def query_params(self):
        recorded = Recording(mutable=True)
        recorded.update(self._request.GET)
        recorded._mutable = False
        return recorded

    monkeypatch.setattr(Request, "query_params", property(query_params))
    return seen


@pytest.mark.parametrize(
    ("template", "method", "params", "group", "query", "body", "status"),
    PARAM_ROUTES,
    ids=ROW_IDS,
)
def test_valid_request_still_succeeds(
    world, api_a, ids, read_params, template, method, params, group, query, body, status
):
    payload = body(world) if body else None
    path = _path(ids, template, group)
    if query:
        path += "?" + "&".join(f"{k}={v}" for k, v in query.items())
    res = getattr(api_a, method.lower())(path, payload, format="json")
    assert res.status_code == status, res.content[:300]
    unlisted = read_params - set(params) - FRAMEWORK_PARAMS
    assert unlisted == set(), f"{method} {template} reads query params missing from its row"


def _templates() -> set[tuple[str, str]]:
    seen = set()
    for route, callback in _routes(get_resolver().url_patterns):
        if not route.startswith("api/") or not hasattr(callback, "cls"):
            continue
        template = route.removeprefix("api/")
        for name, letter in (
            ("<int:group_id>", "{g}"),
            ("<str:token>", "{t}"),
            ("<int:eid>", "{e}"),
            ("<uuid:public_id>", "{x}"),
            ("<uuid:uid>", "{y}"),
            ("<uuid:client_id>", "{k}"),
            ("<int:rid>", "{r}"),
            ("<int:aid>", "{a}"),
            ("<int:did>", "{d}"),
            ("<int:sid>", "{s}"),
            ("<int:batch_id>", "{b}"),
            ("<int:row_id>", "{w}"),
            ("<int:rule_id>", "{h}"),
            ("<int:bid>", "{u}"),
            ("<int:tid>", "{v}"),
            ("<int:merchant_id>", "{m}"),
            ("<int:format_id>", "{f}"),
            ("<int:name_id>", "{n}"),
            ("<int:cid>", "{c}"),
            ("<int:mid>", "{p}"),
        ):
            template = template.replace(name, letter)
        for method in ("get", "post", "put", "patch", "delete"):
            if hasattr(callback.cls, method):
                seen.add((template, method.upper()))
    return seen


def test_param_table_covers_every_api_route():
    declared = {(t, m) for t, m, *_ in PARAM_ROUTES}
    seen = _templates()
    assert seen - declared == set(), "routes missing from PARAM_ROUTES"
    assert declared - seen == set(), "PARAM_ROUTES rows with no route"
    assert len(declared) == len(PARAM_ROUTES), "a route is listed twice"


def test_param_table_lists_every_schema_query_parameter():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    letters = {
        "{group_id}": "{g}",
        "{token}": "{t}",
        "{eid}": "{e}",
        "{public_id}": "{x}",
        "{client_id}": "{k}",
        "{rid}": "{r}",
        "{sid}": "{s}",
        "{batch_id}": "{b}",
        "{row_id}": "{w}",
        "{rule_id}": "{h}",
        "{bid}": "{u}",
        "{merchant_id}": "{m}",
        "{format_id}": "{f}",
        "{name_id}": "{n}",
        "{cid}": "{c}",
        "{mid}": "{p}",
    }
    declared = {(t, m): set(p) for t, m, p, *_ in PARAM_ROUTES}
    missing = {}
    for path, operations in schema["paths"].items():
        template = path.removeprefix("/api/")
        for old, new in letters.items():
            template = template.replace(old, new)
        for method, operation in operations.items():
            names = {p["name"] for p in operation.get("parameters", []) if p["in"] == "query"}
            extra = names - declared.get((template, method.upper()), set())
            if extra:
                missing[f"{method.upper()} {template}"] = sorted(extra)
    assert missing == {}, "schema query parameters missing from PARAM_ROUTES"


def test_unknown_api_path_is_json_404(api_a):
    res = api_a.get("/api/no-such-thing/")
    assert res.status_code == 404
    assert res.json()["code"] == "not_found"
