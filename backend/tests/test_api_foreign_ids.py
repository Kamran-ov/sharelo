"""Ids inside a body or a query (067): an id of a group the caller is not in is refused, writes
nothing and shows nothing. The URL's own ids are test_api_access.py's.

`FIELDS` has a row for every field that can name a row of ours. The fields come from the OpenAPI
schema (each integer, and each map keyed by id), so a new one fails until it has a row here or a
reason in `NOT_AN_ID` / `ELSEWHERE`.
"""

import datetime
from collections.abc import Callable
from typing import Any

import pytest
from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator

from ledger.models import SubscriptionAnswer
from ledger.services import balances, categories, expenses, groups, recurring
from tests.bank_formats_kit import make_format, read, stage
from tests.conftest import World
from tests.shared_world import shared
from tests.shopping_kit import change

pytestmark = pytest.mark.django_db

MARK = "Zqxmark"
DAY = datetime.date(2026, 10, 1)


def monthly_until_today(count: int) -> list[datetime.date]:
    """The 5th of the last `count` months, the running one only once it has come."""
    today = timezone.localdate()
    last = today.year * 12 + today.month - 1 - (today.day < 5)
    return [datetime.date(m // 12, m % 12 + 1, 5) for m in range(last - count + 1, last + 1)]


class Side:
    """The same things in one group: once in Ann's Home, once in Cyd's, which Ann is not in."""

    def __init__(self, world, group, profile, name: str):
        self.group = group.id
        self.members = [m.id for m in group.members.order_by("id")]
        self.member = self.members[0]
        self.profile = profile.id
        self.parent = categories.create_category(group.id, f"{name} parent").id
        self.category = categories.create_category(group.id, f"{name} pets", self.parent).id
        self.spare = categories.create_category(group.id, f"{name} spare", self.parent).id
        payer = group.members.order_by("id").first()
        make = {
            "currency": "EUR",
            "date": DAY,
            "category": world.groceries,
            "payers": {self.members[0]: 1000},
            "splits": {self.members[0]: 500, self.members[1]: 500},
            "split_type": "equal",
        }
        self.expense = expenses.create_expense(
            group, description=f"{name} dinner", amount_cents=1000, **make
        ).id
        for day in monthly_until_today(4):  # so the newest one is a suggestion
            self.payment = expenses.create_expense(
                group,
                description=f"{name} films",
                amount_cents=1000,
                **{**make, "date": day},
            ).id
        self.rule = recurring.create_rule(
            group,
            description=f"{name} rent",
            amount_cents=1000,
            payer=payer,
            split_type="equal",
            split_params={},
            category=world.groceries,
            frequency="monthly",
            day_of_month=1,
            start_date=DAY,
        ).id
        self.tracked = SubscriptionAnswer.objects.create(
            group=group,
            merchant_key="gym",
            label=f"{name} gym",
            status="tracked",
            currency="EUR",
            frequency="monthly",
            first_date=DAY,
            first_cents=1199,
        ).id
        balances.record_settlement(
            group, group.members.order_by("id")[1], payer, 100, DAY, notes=name
        )
        self.format = make_format(profile, "revolut", name=f"{name} bank").id
        rows = stage(group, payer, "revolut_review.csv").batch.bank_rows.order_by("id")
        self.rows = list(rows.values_list("id", flat=True))
        # A hand-typed twin of the first row, so linking it is a valid call.
        first = rows.first()
        self.twin = expenses.create_expense(
            group,
            description=f"{name} twin",
            amount_cents=first.amount_cents,
            **{
                **make,
                "date": first.date,
                "currency": "EUR",
                "payers": {self.members[0]: first.amount_cents},
                "splits": {self.members[0]: first.amount_cents},
                "split_type": "personal",
            },
        ).id


@shared
def _start():
    world = World()
    groups.join_group_by_token(world.home.share_token, "Guy", None)  # Home has three, so does Cee
    cee = groups.create_group(world.c, f"{MARK} house", "EUR", as_main=True)
    groups.join_group_by_token(cee.share_token, f"{MARK} two", None)
    groups.join_group_by_token(cee.share_token, f"{MARK} three", None)
    ann = Side(world, world.home, world.a, "Own")
    return world, (ann, Side(world, cee, world.c, MARK))


@pytest.fixture
def world(_start):
    return _start[0]


@pytest.fixture
def sides(_start):
    return _start[1]


def _file(name="revolut_2026_09.csv"):
    return SimpleUploadedFile(name, read(name))


def _expense(own: Side, **over) -> dict:
    base = {
        "description": "Bread",
        "amount_cents": 900,
        "date": "2026-10-02",
        "category": own.category,
        "payer_member": own.member,
        "preset": "equal",
    }
    return {**base, **over}


def _explicit(own: Side, payer: int, sharer: int) -> dict:
    return {
        "description": "Bread",
        "amount_cents": 900,
        "date": "2026-10-02",
        "category": own.category,
        "payers": {str(payer): 900},
        "splits": {str(sharer): 900},
        "split_type": "exact",
    }


def _rule(own: Side, **over) -> dict:
    base = {
        "description": "Power",
        "amount_cents": 900,
        "payer": own.member,
        "split_type": "equal",
        "split_params": {},
        "category": own.category,
        "frequency": "monthly",
        "day_of_month": 3,
        "start_date": "2026-12-03",
    }
    return {**base, **over}


def _shop(own: Side, **over) -> dict:
    return {"match_text": "Bakery", "category": own.category, "preset": "equal", **over}


def _shares(ids: list[int]) -> dict:
    return {"shares": {str(i): 1 for i in ids}}


def _resolve(own: Side, **over) -> dict:
    return {"decision": "shared", "category": own.category, "preset": "equal", **over}


Build = Callable[[Side, Side], dict[str, Any]]
G = "groups/{group_id}/"
# (method, path, field) -> (the path's other ids, the body or query built from the caller's own
# side and from the side the id under test comes from).
FIELDS: dict[tuple[str, str, str], tuple[Callable[[Side], dict], Build]] = {}


def row(method: str, path: str, field: str, build: Build, **ids: Callable[[Side], int]) -> None:
    key = (method, path, field)
    assert key not in FIELDS, key
    FIELDS[key] = (lambda own: {k: f(own) for k, f in ids.items()}, build)


row("POST", "categories/", ".parent", lambda o, x: {"name": "Toys", "parent": x.parent})
row("GET", "categories/", "?group", lambda o, x: {"group": x.group})
for _method, _field in (("GET", "?into"), ("POST", ".into")):
    row(
        _method,
        "categories/{cid}/merge/",
        _field,
        lambda o, x: {"into": x.category, "expected_expenses": 0},
        cid=lambda o: o.spare,
    )
row("POST", f"{G}expenses/", ".category", lambda o, x: _expense(o, category=x.category))
row("POST", f"{G}expenses/", ".payer_member", lambda o, x: _expense(o, payer_member=x.member))
# 093. Row ids of a shopping list are made on the device: test_shopping_changes.py.
row(
    "POST",
    f"{G}shopping/changes/",
    ".member",
    lambda o, x: {"member": x.member, "changes": [change("add", "a", name="Milk")]},
)
row(
    "POST",
    f"{G}expenses/",
    ".params{}",
    lambda o, x: _expense(o, preset="shares", params=_shares(x.members)),
)
row("POST", f"{G}expenses/", ".payers{}", lambda o, x: _explicit(o, x.member, o.member))
row("POST", f"{G}expenses/", ".splits{}", lambda o, x: _explicit(o, o.member, x.member))
_eid = {"eid": lambda o: o.expense}
row("PATCH", f"{G}expenses/{{eid}}/", ".category", lambda o, x: {"category": x.category}, **_eid)
row(
    "PATCH",
    f"{G}expenses/{{eid}}/",
    ".payer_member",
    lambda o, x: {"payer_member": x.member, "preset": "equal"},
    **_eid,
)
row(
    "PATCH",
    f"{G}expenses/{{eid}}/",
    ".params{}",
    lambda o, x: {"payer_member": o.member, "preset": "shares", "params": _shares(x.members)},
    **_eid,
)
row(
    "PATCH",
    f"{G}expenses/{{eid}}/",
    ".payers{}",
    lambda o, x: _explicit(o, x.member, o.member),
    **_eid,
)
row(
    "PATCH",
    f"{G}expenses/{{eid}}/",
    ".splits{}",
    lambda o, x: _explicit(o, o.member, x.member),
    **_eid,
)
row("POST", f"{G}expenses/bulk/", ".ids[]", lambda o, x: {"ids": [x.expense], "action": "delete"})
row(
    "POST",
    f"{G}expenses/bulk/",
    ".category",
    lambda o, x: {"ids": [o.expense], "action": "set_category", "category": x.category},
)
row("PUT", f"{G}category-defaults/", "{}", lambda o, x: {str(x.category): {"preset": "equal"}})
row("POST", f"{G}budgets/", ".category", lambda o, x: {"category": x.category, "amount_cents": 5})
row("GET", f"{G}budgets/suggestion/", "?category", lambda o, x: {"category": x.category})
row(
    "POST",
    f"{G}settlements/",
    ".from_member",
    lambda o, x: {
        "from_member": x.members[1],
        "to_member": o.member,
        "amount_cents": 5,
        "date": "2026-10-02",
    },
)
row(
    "POST",
    f"{G}settlements/",
    ".to_member",
    lambda o, x: {
        "from_member": o.members[1],
        "to_member": x.member,
        "amount_cents": 5,
        "date": "2026-10-02",
    },
)
row("POST", f"{G}recurring/", ".payer", lambda o, x: _rule(o, payer=x.member))
row("POST", f"{G}recurring/", ".category", lambda o, x: _rule(o, category=x.category))
row(
    "POST",
    f"{G}recurring/",
    ".split_params{}",
    lambda o, x: _rule(o, split_type="shares", split_params=_shares(x.members)),
)
row(
    "POST",
    f"{G}recurring/",
    ".from_suggestion",
    lambda o, x: _rule(o, from_suggestion=x.payment),
)
row("POST", f"{G}recurring/", ".from_tracked", lambda o, x: _rule(o, from_tracked=x.tracked))
_rid = {"rid": lambda o: o.rule}
row("PATCH", f"{G}recurring/{{rid}}/", ".payer", lambda o, x: {"payer": x.member}, **_rid)
row("PATCH", f"{G}recurring/{{rid}}/", ".category", lambda o, x: {"category": x.category}, **_rid)
row(
    "PATCH",
    f"{G}recurring/{{rid}}/",
    ".split_params{}",
    lambda o, x: {"split_type": "shares", "split_params": _shares(x.members)},
    **_rid,
)
row(
    "POST",
    f"{G}subscriptions/",
    ".expense",
    lambda o, x: {"expense": x.payment, "action": "track"},
)
row("POST", f"{G}shop-rules/", ".category", lambda o, x: _shop(o, category=x.category))
row(
    "POST",
    f"{G}shop-rules/",
    ".params{}",
    lambda o, x: _shop(o, preset="shares", params=_shares(x.members)),
)
row("POST", "bank-formats/sniff", ".format", lambda o, x: {"file": _file(), "format": x.format})
row("POST", f"{G}bank-imports/", ".format", lambda o, x: {"file": _file(), "format": x.format})
_wid = {"row_id": lambda o: o.rows[0]}
row("POST", f"{G}bank-rows/{{row_id}}/link", ".expense", lambda o, x: {"expense": x.twin}, **_wid)
row(
    "POST",
    f"{G}bank-rows/{{row_id}}/resolve",
    ".category",
    lambda o, x: _resolve(o, category=x.category),
    **_wid,
)
row(
    "POST",
    f"{G}bank-rows/{{row_id}}/resolve",
    ".params{}",
    lambda o, x: _resolve(o, preset="shares", params=_shares(x.members)),
    **_wid,
)
row(
    "POST",
    f"{G}bank-rows/drafts",
    ".items[].row",
    lambda o, x: {"items": [{"row": x.rows[1], "include": True}]},
)
row(
    "POST",
    f"{G}bank-rows/drafts",
    ".items[].category",
    lambda o, x: {"items": [{"row": o.rows[1], "category": x.category}]},
)


def _chosen(row_id: int, **over) -> dict:
    return {"items": [{"row": row_id, "decision": "shared", "add_anyway": True, **over}]}


row(
    "POST",
    f"{G}bank-rows/resolve-chosen",
    ".items[].row",
    lambda o, x: _chosen(x.rows[1], category=o.category),
)
row(
    "POST",
    f"{G}bank-rows/resolve-chosen",
    ".items[].category",
    lambda o, x: _chosen(o.rows[1], category=x.category),
)
row(
    "POST",
    f"{G}bank-rows/resolve-chosen",
    ".items[].params{}",
    lambda o, x: _chosen(o.rows[1], preset="shares", params=_shares(x.members)),
)
for _name in ("category", "member", "payer", "share_of"):
    row(
        "GET",
        f"{G}expenses/",
        f"?{_name}",
        lambda o, x, n=_name: {n: x.category if n == "category" else x.member},
    )
row("GET", f"{G}analytics/", "?category", lambda o, x: {"category": x.parent})
row("GET", f"{G}analytics/", "?person", lambda o, x: {"person": x.member})
row("GET", f"{G}analytics/year/", "?person", lambda o, x: {"person": x.member, "year": 2026})
row("GET", f"{G}analytics/look-ahead/", "?person", lambda o, x: {"person": x.member})
row("GET", "home/analytics/look-ahead/", "?person", lambda o, x: {"person": x.profile})
row("GET", "home/analytics/", "?category", lambda o, x: {"category": x.parent})
row("GET", "home/analytics/", "?person", lambda o, x: {"person": x.profile})
row("GET", "home/analytics/year/", "?person", lambda o, x: {"person": x.profile, "year": 2026})
for _path, _attr in ((f"{G}analytics/people/", "member"), ("home/analytics/people/", "profile")):
    row("GET", _path, "?a", lambda o, x, a=_attr: {"a": getattr(x, a)})
    row("GET", _path, "?b", lambda o, x, a=_attr: {"b": getattr(x, a)})
    row("GET", _path, "?category", lambda o, x: {"category": x.parent})
for _name in ("category", "group", "member", "payer", "share_of"):
    row(
        "GET",
        "home/expenses/",
        f"?{_name}",
        lambda o, x, n=_name: {n: {"category": x.category, "group": x.group}.get(n, x.profile)},
    )
# 072: every export takes the ids of its page. As CSV, or the marker could hide inside the ZIP.
for _method, _path, _field in [k for k in FIELDS if k[0] == "GET"]:
    if _path.endswith(("expenses/", "analytics/people/", "analytics/year/")):
        _build = FIELDS[(_method, _path, _field)][1]
        row(
            _method,
            f"{_path}export/",
            _field,
            lambda o, x, b=_build: {**b(o, x), "file": "csv"},
        )

# Integers that count or measure something.
NOT_AN_ID = {
    "payments",
    "amount_cents",
    "amount_milli",
    "original_amount_cents",
    "min_amount",
    "max_amount",
    "day_of_month",
    "month",
    "year",
    "level",
    "page",
    "header_row",
    "expected_expenses",
    "our_paid",
    "has_receipt",
    "line",  # 095: its number in the reading of one photo
    "version",  # 095: of the text somebody agreed to
    # 096: how long it may take, how many things may be bought
    "minutes",
    "buy",
    "download",
}
# Fields whose foreign id has its own test, with the pair that works.
ELSEWHERE = {
    ("POST", f"{G}pay/{{mid}}/paid", ".after"): "test_pay.py: only a payment between the two",
    ("POST", f"{G}meals/{{uid}}/cooked", ".after"): "a count, not an id: test_meals_cooked.py",
    ("POST", f"{G}meals/rounds/", ".people"): "how many eat",
    (
        "POST",
        "account/delete",
        ".solo_group_ids[]",
    ): "test_account_delete.py: equals my own set",
    ("POST", f"{G}move-to-home", ".to_profile"): "test_api_balances.py and below",
    ("POST", "join/{token}/claim", ".member_id"): "test_api_claim.py: a member of another group",
    ("POST", f"{G}bank-rows/resolve-suggested", ".row_ids[]"): "below: refused per row",
    ("PATCH", f"{G}shop-rules/{{rule_id}}/", ".category"): "test_category_write_routes.py",
    ("PATCH", f"{G}shop-rules/{{rule_id}}/", ".params{}"): "the POST row: one function reads both",
    ("GET", "splitwise/people/", "?group"): "test_importers_splitwise_person_map.py",
    ("GET", "home/analytics/trip/{group_id}/", "?person"): "the Home rows: one lens function",
    **{
        ("POST", f"splitwise/{r}/", f): why
        for r in ("preview", "import")
        for f, why in {
            ".target.group_id": "test_api_splitwise_import.py: target group not mine",
            ".people{}": "test_importers_splitwise_person_map.py: profile_not_shared",
            ".splitwise_group_id": "Splitwise's own id, answered by Splitwise for that key",
        }.items()
    },
    ("POST", "splitwise/stats/", ".splitwise_group_id"): "Splitwise's own id",
}


def _walk(schema: dict, components: dict, prefix: str, seen: tuple[str, ...] = ()):
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[1]
        if name not in seen:
            yield from _walk(components[name], components, prefix, (*seen, name))
        return
    for key in ("allOf", "oneOf", "anyOf"):
        for part in schema.get(key, []):
            yield from _walk(part, components, prefix, seen)
    if schema.get("type") == "array":
        yield from _walk(schema["items"], components, prefix + "[]", seen)
    elif "properties" in schema:
        for name, part in schema["properties"].items():
            yield from _walk(part, components, f"{prefix}.{name}", seen)
    elif schema.get("type") == "integer":
        yield prefix
    elif schema.get("type") == "object":
        yield prefix + "{}"


def schema_fields() -> set[tuple[str, str, str]]:
    schema = SchemaGenerator().get_schema(request=None, public=True)
    parts = schema["components"]["schemas"]
    found = set()
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            fields = {
                f"?{p['name']}"
                for p in operation.get("parameters", [])
                if p["in"] == "query" and p["schema"].get("type") == "integer"
            }
            for body in operation.get("requestBody", {}).get("content", {}).values():
                fields |= set(_walk(body["schema"], parts, ""))
            found |= {(method.upper(), path.removeprefix("/api/"), f) for f in fields}
    return {(m, p, f) for m, p, f in found if f.strip("?.{}[]").split(".")[-1] not in NOT_AN_ID}


def test_every_id_field_of_the_schema_has_a_row():
    declared = set(FIELDS) | set(ELSEWHERE)
    assert set(FIELDS) & set(ELSEWHERE) == set()
    seen = schema_fields()
    assert seen - declared == set(), "id fields without a row, a reason or a NOT_AN_ID entry"
    assert declared - seen == set(), "rows with no such field"


def send(client, method: str, path: str, own: Side, ids: dict, payload: dict):
    url = "/api/" + path.format(group_id=own.group, **ids)
    kind = "multipart" if "file" in payload else "json"
    if method == "GET":
        return client.get(url, payload)
    return getattr(client, method.lower())(url, payload, format=kind)


def everything() -> dict[str, list]:
    """Every row of our three apps, so a refused call can be shown to have written nothing."""
    skip = {"EmailRequest"}
    return {
        m.__name__: list(getattr(m, "all_objects", m._default_manager).order_by("pk").values())
        for app in ("accounts", "ledger", "importers", "pantry")
        for m in apps.get_app_config(app).get_models()
        if m.__name__ not in skip
    }


CASES = sorted(FIELDS)
IDS = [f"{m} {p} {f}" for m, p, f in CASES]


@pytest.mark.parametrize("key", CASES, ids=IDS)
def test_an_id_of_another_group_is_refused_writes_nothing_and_shows_nothing(api_a, sides, key):
    own, foreign = sides
    ids, build = FIELDS[key]
    before = everything()
    r = send(api_a, key[0], key[1], own, ids(own), build(own, foreign))
    assert MARK.encode() not in r.content
    assert everything() == before
    if r.status_code == 200:
        # Two shapes answer 200: a filter that finds nothing, and a list decided row by row.
        body = {} if key[0] == "GET" else r.json()
        assert key[0] == "GET" or (body["refused"] and not body.get("saved", body.get("created")))
    else:
        assert r.status_code in (400, 403, 404, 409), r.content


@pytest.mark.parametrize("key", CASES, ids=IDS)
def test_the_same_call_with_an_own_id_works(api_a, sides, key):
    own, _ = sides
    ids, build = FIELDS[key]
    r = send(api_a, key[0], key[1], own, ids(own), build(own, own))
    assert r.status_code in (200, 201), r.content
    if r.status_code == 200 and key[0] != "GET":
        assert not r.json().get("refused")


def test_bulk_accept_refuses_a_row_of_another_group(api_a, sides):
    own, foreign = sides
    before = everything()
    r = api_a.post(
        f"/api/groups/{own.group}/bank-rows/resolve-suggested",
        {"row_ids": [foreign.rows[0]]},
        format="json",
    )
    assert [x["code"] for x in r.json()["refused"]] == ["not_found"]
    assert everything() == before


def test_move_to_home_says_the_same_for_a_real_and_an_unknown_account(world, api_a, sides):
    """Finding 16: the answer told which profile numbers exist."""
    answers = set()
    for profile in (world.c.id, 999999):
        r = api_a.post(
            f"/api/groups/{world.rome.id}/move-to-home",
            {"to_profile": profile, "amount_cents": 1, "date": "2026-10-01"},
            format="json",
        )
        answers.add((r.status_code, r.content))
    assert len(answers) == 1
    assert b"not_a_member" in answers.pop()[1]
