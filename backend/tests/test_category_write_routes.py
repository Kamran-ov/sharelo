"""Every API write that takes a category refuses another household's (058 §3).

The guard reads the committed OpenAPI schema: any request-body property whose name contains
"categor" (walked recursively, so `items[].category` counts), and any route whose path
contains "categor" (bodies keyed by category id, like the category-defaults PUT map), must be
listed in CATEGORY_WRITES. Each listed route then sends another household's category, which is
refused with nothing written, and the same body with an own category, which succeeds.
"""

import datetime
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.forms.models import model_to_dict

from importers.banks import shop_rules
from importers.models import BankRowDraft, PendingBankRow, ShopRule
from ledger.models import (
    Budget,
    Category,
    CategoryDefault,
    CategoryPreference,
    ExchangeRate,
    Expense,
    RecurringRule,
)
from ledger.services import categories, expenses, groups, recurring
from tests.bank_formats_kit import stage_upload

pytestmark = pytest.mark.django_db

SCHEMA = Path(__file__).resolve().parents[2] / "frontend" / "src" / "api" / "schema.json"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "banks"


class Scene:
    def __init__(self, world):
        self.w = world
        c_home = groups.create_group(world.c, "C home", "EUR", as_main=True)
        garden = categories.create_category(c_home.id, "Garden")
        self.foreign = categories.create_category(c_home.id, "Seeds", garden.id)
        pets = categories.create_category(world.home.id, "Pets")
        self.pets = pets
        self.own = categories.create_category(world.home.id, "Vet", pets.id)
        a_home = world.member(world.a, world.home)
        self.expense = expenses.create_expense(
            world.home,
            description="Dinner",
            amount_cents=1000,
            currency="EUR",
            date=datetime.date(2026, 10, 1),
            category=world.groceries,
            payers={a_home.id: 1000},
            splits={a_home.id: 500, world.member(world.b, world.home).id: 500},
            split_type="equal",
        )
        self.rule = recurring.create_rule(
            world.home,
            description="Rent",
            amount_cents=900,
            payer=a_home,
            split_type="equal",
            split_params={},
            category=world.groceries,
            frequency="monthly",
            day_of_month=1,
            start_date=datetime.date(2026, 10, 1),
        )
        self.shop_rule = shop_rules.save_rule(
            world.home, a_home, match_text="Esselunga", category=world.groceries, preset="equal"
        )
        batch = stage_upload(
            world.rome,
            world.member(world.a, world.rome),
            SimpleUploadedFile("w.csv", (FIXTURES / "wise_2026_10.csv").read_bytes()),
        ).batch
        self.bank_row = batch.bank_rows.order_by("id").first()
        if self.bank_row.currency != "EUR":  # resolving converts at that day's rate
            ExchangeRate.objects.create(
                date=self.bank_row.date, currency=self.bank_row.currency, rate_to_eur="1.1"
            )


@dataclass
class Write:
    method: str
    path: Callable[[Scene], str]
    body: Callable[[Scene, int], Any]  # the body with this category id
    refused: tuple[int, str] = (400, "category_not_available")
    ok: int = 200
    own: Callable[[Scene], int] | None = None  # the own category for the passing case


def _home(s: Scene, tail: str) -> str:
    return f"/api/groups/{s.w.home.id}/{tail}"


CATEGORY_WRITES: dict[tuple[str, str], Write] = {
    ("POST", "/api/groups/{group_id}/expenses/"): Write(
        "POST",
        lambda s: _home(s, "expenses/"),
        lambda s, c: s.w.expense_body(s.w.home, s.w.a, category=c),
        ok=201,
    ),
    ("PATCH", "/api/groups/{group_id}/expenses/{eid}/"): Write(
        "PATCH", lambda s: _home(s, f"expenses/{s.expense.id}/"), lambda s, c: {"category": c}
    ),
    ("POST", "/api/groups/{group_id}/expenses/bulk/"): Write(
        "POST",
        lambda s: _home(s, "expenses/bulk/"),
        lambda s, c: {"ids": [s.expense.id], "action": "set_category", "category": c},
    ),
    ("POST", "/api/groups/{group_id}/recurring/"): Write(
        "POST",
        lambda s: _home(s, "recurring/"),
        lambda s, c: {
            "description": "Vet plan",
            "amount_cents": 900,
            "payer": s.w.member(s.w.a, s.w.home).id,
            "split_type": "equal",
            "split_params": {},
            "category": c,
            "frequency": "monthly",
            "day_of_month": 1,
            "start_date": "2026-10-01",
        },
        ok=201,
    ),
    ("PATCH", "/api/groups/{group_id}/recurring/{rid}/"): Write(
        "PATCH", lambda s: _home(s, f"recurring/{s.rule.id}/"), lambda s, c: {"category": c}
    ),
    ("POST", "/api/groups/{group_id}/budgets/"): Write(
        "POST",
        lambda s: _home(s, "budgets/"),
        lambda s, c: {"category": c, "amount_cents": 5000},
        ok=201,
    ),
    ("POST", "/api/groups/{group_id}/shop-rules/"): Write(
        "POST",
        lambda s: _home(s, "shop-rules/"),
        lambda s, c: {"match_text": "Zooplus", "category": c, "preset": "half"},
        ok=201,
    ),
    ("PATCH", "/api/groups/{group_id}/shop-rules/{rule_id}/"): Write(
        "PATCH", lambda s: _home(s, f"shop-rules/{s.shop_rule.id}/"), lambda s, c: {"category": c}
    ),
    ("POST", "/api/groups/{group_id}/bank-rows/{row_id}/resolve"): Write(
        "POST",
        lambda s: f"/api/groups/{s.w.rome.id}/bank-rows/{s.bank_row.id}/resolve",
        lambda s, c: {"decision": "personal", "category": c},
    ),
    ("POST", "/api/groups/{group_id}/bank-rows/resolve-chosen"): Write(
        "POST",
        lambda s: f"/api/groups/{s.w.rome.id}/bank-rows/resolve-chosen",
        lambda s, c: {"items": [{"row": s.bank_row.id, "decision": "personal", "category": c}]},
    ),
    ("POST", "/api/groups/{group_id}/bank-rows/drafts"): Write(
        "POST",
        lambda s: f"/api/groups/{s.w.rome.id}/bank-rows/drafts",
        lambda s, c: {"items": [{"row": s.bank_row.id, "category": c}]},
    ),
    # Keyed by category id (039): the foreign id is the KEY of the map.
    ("PUT", "/api/groups/{group_id}/category-defaults/"): Write(
        "PUT", lambda s: _home(s, "category-defaults/"), lambda s, c: {str(c): {"preset": "half"}}
    ),
    # The category routes themselves: another household's category is not even found.
    ("POST", "/api/categories/"): Write(
        "POST",
        lambda s: "/api/categories/",
        lambda s, c: {"name": "Sprouts", "parent": c},
        ok=201,
        own=lambda s: s.pets.id,
    ),
    ("PATCH", "/api/categories/{cid}/"): Write(
        "PATCH",
        lambda s: "/api/categories/{c}/",
        lambda s, c: {"name": "Renamed"},
        refused=(404, "not_found"),
    ),
    ("POST", "/api/categories/{cid}/merge/"): Write(
        "POST",
        lambda s: f"/api/categories/{s.own.id}/merge/",
        lambda s, c: {"into": c, "expected_expenses": 0},
        refused=(404, "not_found"),
        own=lambda s: s.w.groceries.id,
    ),
}


def _walk(node: dict, comps: dict, depth: int = 0) -> set[str]:
    while "$ref" in node:
        node = comps[node["$ref"].split("/")[-1]]
    found: set[str] = set()
    if depth > 10:
        return found
    for key in ("allOf", "oneOf", "anyOf"):
        for part in node.get(key, []):
            found |= _walk(part, comps, depth + 1)
    for name, prop in (node.get("properties") or {}).items():
        if "categor" in name:
            found.add(name)
        found |= _walk(prop, comps, depth + 1)
    if isinstance(node.get("items"), dict):
        found |= _walk(node["items"], comps, depth + 1)
    if isinstance(node.get("additionalProperties"), dict):
        found |= _walk(node["additionalProperties"], comps, depth + 1)
    return found


def schema_category_writes() -> set[tuple[str, str]]:
    schema = json.loads(SCHEMA.read_text())
    comps = schema["components"]["schemas"]
    out = set()
    for path, ops in schema["paths"].items():
        for method, op in ops.items():
            body = op.get("requestBody")
            if not body:
                continue
            props = set()
            for content in body["content"].values():
                props |= _walk(content["schema"], comps)
            if props or "categor" in path:
                out.add((method.upper(), path))
    return out


def test_every_schema_write_with_a_category_is_listed():
    found = schema_category_writes()
    assert found - set(CATEGORY_WRITES) == set(), "category writes missing from CATEGORY_WRITES"
    assert set(CATEGORY_WRITES) - found == set(), "CATEGORY_WRITES rows the schema lacks"


def test_guard_sees_nested_and_keyed_category_bodies():
    found = schema_category_writes()
    assert ("POST", "/api/groups/{group_id}/bank-rows/resolve-chosen") in found  # items[].category
    assert ("PUT", "/api/groups/{group_id}/category-defaults/") in found  # keyed map


def _snapshot() -> dict:
    out = {}
    for model in (
        Expense,
        RecurringRule,
        ShopRule,
        Budget,
        CategoryDefault,
        Category,
        CategoryPreference,
        PendingBankRow,
        BankRowDraft,
    ):
        manager = getattr(model, "all_objects", model.objects)
        out[model.__name__] = sorted(
            (
                tuple(sorted((k, str(v)) for k, v in model_to_dict(r).items()))
                for r in manager.all()
            ),
        )
    return out


ROUTES = sorted(CATEGORY_WRITES)


def _path(s: Scene, write: Write, own: bool) -> str:
    path = write.path(s)
    return path.replace("{c}", str(s.own.id if own else s.foreign.id))


@pytest.mark.parametrize("route", ROUTES, ids=[f"{m} {p}" for m, p in ROUTES])
def test_another_households_category_is_refused_and_nothing_written(world, api_a, route):
    s = Scene(world)
    write = CATEGORY_WRITES[route]
    before = _snapshot()
    res = getattr(api_a, write.method.lower())(
        _path(s, write, own=False), write.body(s, s.foreign.id), format="json"
    )
    assert (res.status_code, res.json().get("code")) == write.refused, res.content
    assert _snapshot() == before


@pytest.mark.parametrize("route", ROUTES, ids=[f"{m} {p}" for m, p in ROUTES])
def test_the_same_write_with_an_own_category_succeeds(world, api_a, route):
    s = Scene(world)
    write = CATEGORY_WRITES[route]
    own = write.own(s) if write.own else s.own.id
    res = getattr(api_a, write.method.lower())(
        _path(s, write, own=True), write.body(s, own), format="json"
    )
    assert res.status_code == write.ok, res.content
