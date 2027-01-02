"""Partial-update census (ticket 039).

For every route that changes a stored object, each writable field is sent alone to an object
holding a non-default value in every column. A 200 may change only that field and the fields
derived from it; a listed refusal changes nothing and has a companion body that succeeds. Every
200 answers with the object exactly as the matching GET returns it.

Three completeness guards keep the table honest: every PATCH/PUT route must be in `CENSUS` and
every POST in `CENSUS` or `NOT_UPDATES`; every writable field of a route's request serializer
must have a row; every hand-built response body must match its declared schema, nested objects
and array items included.
"""

from __future__ import annotations

import datetime
import io
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import pytest
from django.forms.models import model_to_dict
from django.urls import get_resolver
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework import serializers as drf

from accounts.api import serializers as account_sz
from accounts.models import PaymentDetails
from importers.api import serializers as importer_sz
from importers.banks import formats, shop_rules
from importers.models import BankFormat, ShopRule
from ledger.api import serializers as sz
from ledger.models import (
    Budget,
    BudgetLimit,
    Category,
    CategoryDefault,
    CategoryPreference,
    ExchangeRate,
    Expense,
    Group,
    GroupLink,
    RecurringRule,
    TripBudget,
)
from ledger.services import budgets, categories, expenses, groups, receipts, recurring, trips
from pantry.api import meal_serializers as meal_sz
from pantry.models import Meal, MealRound
from tests.conftest import World
from tests.pay_kit import DETAILS, PASSWORD, give_details
from tests.receipts_kit import PDF
from tests.shared_world import shared
from tests.test_api_access import _routes

pytestmark = pytest.mark.django_db

DAY = datetime.date(2026, 10, 5)
NEXT = datetime.date(2026, 10, 6)
TODAY = datetime.date(2026, 10, 18)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr("ledger.api.views.today", lambda: TODAY)


# ---- the objects under edit ------------------------------------------------------------------


class Ctx:
    """The World plus every object the census edits, each with a non-default value per column."""

    def __init__(self, world):
        self.w = world
        rome = world.rome
        self.a = world.member(world.a, rome)
        self.b = world.member(world.b, rome)
        self.gus = world.gus
        self.dining = Category.objects.get(name="Dining out")
        for day, usd in ((DAY, "1.25"), (NEXT, "2")):
            ExchangeRate.objects.create(date=day, currency="USD", rate_to_eur=Decimal(usd))
        ExchangeRate.objects.create(date=DAY, currency="GBP", rate_to_eur=Decimal("0.8"))
        everyone = (self.a.id, self.b.id, self.gus.id)
        self.home_expense = expenses.create_expense(
            rome,
            description="Bread",
            amount_cents=900,
            currency="EUR",
            date=DAY,
            category=world.groceries,
            payers={self.a.id: 900},
            splits={m: 300 for m in everyone},
            split_type="equal",
            notes="keep me",
            per_day=False,
        )
        self.foreign_expense = expenses.create_expense(
            rome,
            description="Taxi NYC",
            amount_cents=990,
            currency="EUR",
            original_amount_cents=1100,
            original_currency="USD",
            rate_used=Decimal("0.9"),  # an override: the day's ECB rate is 0.8
            date=DAY,
            category=world.groceries,
            payers={self.a.id: 990},
            splits={m: 330 for m in everyone},
            split_type="equal",
            notes="keep me",
            per_day=False,
        )
        self.rule = recurring.create_rule(
            rome,
            description="Rent",
            amount_cents=900,
            payer=self.a,
            split_type="shares",
            split_params={"shares": {str(m): 1 for m in everyone}},
            category=world.groceries,
            frequency="yearly",
            day_of_month=3,
            month=11,
            start_date=datetime.date(2026, 10, 1),
            end_date=datetime.date(2028, 1, 1),
        )
        self.paused_rule = recurring.create_rule(
            rome,
            description="Gym",
            amount_cents=900,
            payer=self.a,
            split_type="equal",
            split_params={},
            category=world.groceries,
            frequency="monthly",
            day_of_month=7,
            start_date=datetime.date(2026, 10, 1),
            end_date=datetime.date(2028, 1, 1),
        )
        recurring.pause_rule(self.paused_rule)
        self.shop_rule = shop_rules.save_rule(
            rome,
            self.a,
            match_text="Esselunga",
            category=world.groceries,
            preset="percentage",
            params={"basis_points": {self.a.id: 6000, self.b.id: 4000}},
        )
        self.budget = budgets.create_budget(world.home, world.groceries, 40000, world.a, TODAY)
        self.my_budget = budgets.create_budget(
            world.home, world.groceries, 41000, world.a, TODAY, personal=True, carry_over=True
        )
        self.trip = groups.create_group(world.a, "Oslo", "EUR")
        groups.join_group_by_token(self.trip.share_token, "Bea", world.b)
        groups.set_kind(self.trip, "trip")
        trips.set_dates(self.trip, {"start_date": DAY, "end_date": TODAY})
        self.trip_budget = trips.create_budget(self.trip, 40000, world.a, personal=False)
        self.my_trip_budget = trips.create_budget(
            self.trip, 41000, world.a, personal=True, visible_to_others=True
        )
        from tests.test_api_bank_formats import read
        from tests.test_importers_bank_formats import INTESA

        self.bank_format = formats.create_format(
            world.a, "Intesa", read("intesa_dare_avere.csv"), INTESA
        )
        Group.objects.filter(pk=rome.pk).update(pantry_on=True)  # 096
        asked = MealRound.objects.create(
            group=rome, uid=uuid.uuid4(), people=2, meal="dinner", buy=0
        )
        self.meal = Meal.objects.create(
            group=rome,
            uid=uuid.uuid4(),
            round=asked,
            title="Soup",
            minutes=5,
            people=2,
            ingredients=[],
            steps=["Cook."],
            favourite_at=timezone.now(),
            times_cooked=1,
        )
        # 058: A's own category, and a default one A's household may hide.
        self.own_category = categories.create_category(
            world.a.main_group_id, "Pets", icon="paw", color="cat-2"
        )
        profile = world.a
        profile.notify_expenses = False
        profile.notify_payments = False
        profile.notify_weekly = True
        profile.notify_budgets = False
        profile.notify_prices = False
        profile.notify_reminders = False
        profile.save()
        give_details(profile)
        CategoryDefault.objects.create(
            group=world.home, category=world.groceries, split_type="personal", split_params={}
        )
        CategoryDefault.objects.create(
            group=rome,
            category=world.groceries,
            split_type="full_for_other",
            split_params={"other_id": self.b.id},
        )


def _expense_snapshot(e: Expense) -> dict:
    e = Expense.all_objects.get(pk=e.pk)
    out = model_to_dict(e, exclude=["id"])
    out["payers"] = sorted((p.member_id, p.paid_cents) for p in e.payers.all())
    out["splits"] = sorted((s.member_id, s.owed_cents) for s in e.splits.all())
    return out


def _row_snapshot(model, pk) -> dict:
    return model_to_dict(
        model.all_objects.get(pk=pk) if hasattr(model, "all_objects") else model.objects.get(pk=pk),
        exclude=["id"],
    )


def _budget_obj(c: Ctx, target: str) -> Budget:
    return c.my_budget if target == "mine" else c.budget


def _trip_budget(c: Ctx, target: str) -> TripBudget:
    return c.my_trip_budget if target == "mine" else c.trip_budget


def _budget_snapshot(c: Ctx, target: str) -> dict:
    budget = _budget_obj(c, target)
    out = model_to_dict(Budget.all_objects.get(pk=budget.pk), exclude=["id"])
    # One entry per column, so a change of one cannot hide a change of the other (071).
    rows = BudgetLimit.objects.filter(budget=budget)
    for name in ("amount_cents", "carry_over"):
        out[f"limits.{name}"] = sorted((str(x.valid_from), getattr(x, name)) for x in rows)
    return out


def _prefs_snapshot(c: Ctx) -> dict:
    p = type(c.w.a).objects.get(pk=c.w.a.pk)
    return {
        f: getattr(p, f)
        for f in (
            "notify_expenses",
            "notify_payments",
            "notify_weekly",
            "notify_budgets",
            "notify_prices",
            "notify_reminders",
        )
    }


def _defaults_snapshot(c: Ctx) -> dict:
    return {
        (d.group_id, d.category_id): (d.split_type, d.split_params)
        for d in CategoryDefault.objects.all()
    }


def _link_snapshot(c: Ctx) -> dict:
    link = GroupLink.objects.get(profile=c.w.a, sub_group=c.w.rome)
    return model_to_dict(link, exclude=["id"])


def _list_row(client, path: str, pk: int, key: str | None = None) -> dict:
    body = client.get(path).json()
    rows = body[key] if key else body
    return next(r for r in rows if r["id"] == pk)


# ---- the census table ------------------------------------------------------------------------


@dataclass
class Row:
    fields: tuple[str, ...]  # the writable field(s) this row sends; () for a body-less action
    body: Callable[[Ctx], Any]
    derived: frozenset[str] = frozenset()
    status: int = 200
    code: str | None = None
    companion: Callable[[Ctx], Any] | None = None  # a refusal's legitimate body
    companion_derived: frozenset[str] = frozenset()
    target: str = ""  # which object of the entry (expense: "home" or "foreign")
    note: str = ""  # tells two rows for the same field apart in the test id

    @property
    def name(self) -> str:
        return "+".join(self.fields) or "(no body)"


@dataclass
class Entry:
    template: str
    method: str
    serializer: type[drf.Serializer] | None
    path: Callable[[Ctx, str], str]
    snapshot: Callable[[Ctx, str], dict]
    get_row: Callable[[Any, Ctx, str], dict]
    rows: list[Row]
    echoed: tuple[str, ...] = ()  # writable fields the response carries under the same name
    extra_fields: tuple[str, ...] = ()  # census field names that are not serializer fields
    exclude: tuple[str, ...] = ("updated_at",)
    rows_by_name: dict = field(init=False)

    def __post_init__(self):
        self.rows_by_name = {r.name: r for r in self.rows}


def F(*names):
    return frozenset(names)


def _expense_obj(c: Ctx, target: str) -> Expense:
    return c.foreign_expense if target == "foreign" else c.home_expense


def _expense_path(c: Ctx, target: str) -> str:
    return f"/api/groups/{c.w.rome.id}/expenses/{_expense_obj(c, target).id}/"


def _expense_get(client, c: Ctx, target: str) -> dict:
    return _list_row(
        client, f"/api/groups/{c.w.rome.id}/expenses/", _expense_obj(c, target).id, "results"
    )


def _rule_obj(c: Ctx, target: str) -> RecurringRule:
    return c.paused_rule if target == "paused" else c.rule


def _rule_get(client, c: Ctx, target: str) -> dict:
    return _list_row(client, f"/api/groups/{c.w.rome.id}/recurring/", _rule_obj(c, target).id)


def _rule_snapshot(c: Ctx, target: str) -> dict:
    return _row_snapshot(RecurringRule, _rule_obj(c, target).pk)


SPLIT_ROWS = F("payers", "splits")

EXPENSE = Entry(
    "groups/{g}/expenses/{e}/",
    "PATCH",
    sz.ExpenseWriteSerializer,
    _expense_path,
    lambda c, t: _expense_snapshot(_expense_obj(c, t)),
    _expense_get,
    [
        Row(("description",), lambda c: {"description": "Rolls"}, F("merchant_key")),
        Row(
            ("amount_cents",),
            lambda c: {"amount_cents": 1200},
            SPLIT_ROWS | F("original_amount_cents"),
        ),
        Row(("date",), lambda c: {"date": str(NEXT)}),
        Row(("category",), lambda c: {"category": c.dining.id}),
        Row(("notes",), lambda c: {"notes": "changed"}),
        Row(("per_day",), lambda c: {"per_day": None}),
        Row(("payer_member",), lambda c: {"payer_member": c.b.id}, F("payers")),
        Row(
            ("preset",),
            lambda c: {"preset": "full_for_other"},
            status=400,
            code="invalid_params",
            companion=lambda c: {"preset": "full_for_other", "params": {"other_id": c.b.id}},
            companion_derived=F("split_type", "splits"),
        ),
        Row(
            ("params",),
            lambda c: {"params": {"other_id": c.b.id}},
            status=400,
            code="invalid_request",
            companion=lambda c: {"preset": "full_for_other", "params": {"other_id": c.b.id}},
            companion_derived=F("split_type", "splits"),
        ),
        Row(
            ("payers", "splits", "split_type"),
            lambda c: {
                "payers": {str(c.b.id): 900},
                "splits": {str(c.a.id): 400, str(c.b.id): 500},
                "split_type": "exact",
            },
            F("payers", "splits", "split_type"),
        ),
        Row(
            ("original_amount_cents",),
            lambda c: {"original_amount_cents": 2200},
            SPLIT_ROWS | F("amount_cents"),
            target="foreign",
        ),
        Row(
            ("original_currency",),
            lambda c: {"original_currency": "GBP"},
            SPLIT_ROWS | F("amount_cents", "rate_used"),
            target="foreign",
        ),
        Row(
            ("rate_used",),
            lambda c: {"rate_used": "0.95000000"},
            SPLIT_ROWS | F("amount_cents"),
            target="foreign",
        ),
    ],
    echoed=(
        "description",
        "amount_cents",
        "date",
        "category",
        "notes",
        "per_day",
        "original_currency",
        "original_amount_cents",
        "rate_used",
        "payers",
        "splits",
        "split_type",
    ),
)
# Fields whose meaning changes on a foreign expense get a second row there.
FOREIGN_EXTRA = [
    Row(
        ("amount_cents",),
        lambda c: {"amount_cents": 1200},
        status=400,
        code="rate_mismatch",
        companion=lambda c: {"amount_cents": 1980, "original_amount_cents": 2200},
        companion_derived=SPLIT_ROWS | F("amount_cents", "original_amount_cents"),
        target="foreign",
    ),
    Row(
        ("date",),
        lambda c: {"date": str(NEXT)},
        SPLIT_ROWS | F("amount_cents", "rate_used"),
        target="foreign",
    ),
    Row(("notes",), lambda c: {"notes": "changed"}, target="foreign"),
]

RULE_PATH = lambda c, t: f"/api/groups/{c.w.rome.id}/recurring/{_rule_obj(c, t).id}/"  # noqa: E731
SCHEDULE = F("next_date")

RULE = Entry(
    "groups/{g}/recurring/{r}/",
    "PATCH",
    sz.RuleWriteSerializer,
    RULE_PATH,
    _rule_snapshot,
    _rule_get,
    [
        Row(("description",), lambda c: {"description": "Rent 2"}),
        Row(("amount_cents",), lambda c: {"amount_cents": 1500}),
        Row(("payer",), lambda c: {"payer": c.b.id}),
        Row(
            ("split_type",),
            lambda c: {"split_type": "exact"},
            status=400,
            code="invalid_params",
            companion=lambda c: {
                "split_type": "exact",
                "split_params": {"cents": {str(c.a.id): 400, str(c.b.id): 500}},
            },
            companion_derived=F("split_type", "split_params"),
        ),
        Row(
            ("split_params",),
            lambda c: {"split_params": {"shares": {str(c.a.id): 2, str(c.b.id): 1}}},
        ),
        Row(("category",), lambda c: {"category": c.dining.id}),
        Row(
            ("frequency",),
            lambda c: {"frequency": "monthly"},
            status=400,
            code="invalid_month",
            companion=lambda c: {"frequency": "monthly", "month": None},
            companion_derived=F("frequency", "month") | SCHEDULE,
        ),
        Row(("day_of_month",), lambda c: {"day_of_month": 9}, SCHEDULE),
        Row(("month",), lambda c: {"month": 12}, SCHEDULE),
        Row(("start_date",), lambda c: {"start_date": "2026-10-02"}, SCHEDULE),
        Row(("end_date",), lambda c: {"end_date": "2029-01-01"}),
    ],
    echoed=(
        "description",
        "amount_cents",
        "payer",
        "split_type",
        "split_params",
        "category",
        "frequency",
        "day_of_month",
        "month",
        "start_date",
        "end_date",
    ),
)


def _rule_action(action: str, target: str, derived: frozenset[str]) -> Entry:
    return Entry(
        f"groups/{{g}}/recurring/{{r}}/{action}",
        "POST",
        None,
        lambda c, t: RULE_PATH(c, t) + action,
        _rule_snapshot,
        _rule_get,
        [Row((), lambda c: None, derived, target=target)],
    )


BUDGET = Entry(
    "groups/{g}/budgets/{u}/",
    "PATCH",
    sz.BudgetUpdateSerializer,
    lambda c, t: f"/api/groups/{c.w.home.id}/budgets/{_budget_obj(c, t).id}/",
    _budget_snapshot,
    lambda client, c, t: _list_row(
        client, f"/api/groups/{c.w.home.id}/budgets/", _budget_obj(c, t).id
    ),
    [
        Row(("amount_cents",), lambda c: {"amount_cents": 50000}, F("limits.amount_cents")),
        # The other way round too: carry over is on here and an amount must not switch it off.
        Row(
            ("amount_cents",),
            lambda c: {"amount_cents": 50000},
            F("limits.amount_cents"),
            target="mine",
            note="carried",
        ),
        Row(("carry_over",), lambda c: {"carry_over": True}, F("limits.carry_over")),
        Row(("visible_to_others",), lambda c: {"visible_to_others": True}, target="mine"),
        Row(
            ("visible_to_others",),
            lambda c: {"visible_to_others": True},
            status=400,
            code="not_personal",
            companion=lambda c: {"amount_cents": 50000},
            companion_derived=F("limits.amount_cents"),
            note="whole group",
        ),
    ],
    echoed=("amount_cents", "carry_over", "visible_to_others"),
)

TRIP = Entry(
    "groups/{g}/trip/",
    "PATCH",
    sz.TripDatesSerializer,
    lambda c, t: f"/api/groups/{c.trip.id}/trip/",
    lambda c, t: model_to_dict(Group.objects.get(pk=c.trip.pk), exclude=["id"]),
    lambda client, c, t: client.get(f"/api/groups/{c.trip.id}/trip/").json(),
    [
        Row(("start_date",), lambda c: {"start_date": "2026-10-02"}),
        Row(("end_date",), lambda c: {"end_date": None}),
        Row(
            ("start_date",),
            lambda c: {"start_date": None},
            status=400,
            code="trip_needs_start",
            companion=lambda c: {"start_date": None, "end_date": None},
            companion_derived=F("trip_start", "trip_end"),
            note="the end stays",
        ),
    ],
    echoed=("start_date", "end_date"),
)

TRIP_BUDGET = Entry(
    "groups/{g}/trip/budgets/{v}/",
    "PATCH",
    sz.TripBudgetUpdateSerializer,
    lambda c, t: f"/api/groups/{c.trip.id}/trip/budgets/{_trip_budget(c, t).id}/",
    lambda c, t: _row_snapshot(TripBudget, _trip_budget(c, t).pk),
    lambda client, c, t: client.get(f"/api/groups/{c.trip.id}/trip/").json(),
    [
        Row(("amount_cents",), lambda c: {"amount_cents": 50000}),
        Row(("amount_cents",), lambda c: {"amount_cents": 50000}, target="mine", note="shared"),
        Row(("visible_to_others",), lambda c: {"visible_to_others": False}, target="mine"),
        Row(
            ("visible_to_others",),
            lambda c: {"visible_to_others": True},
            status=400,
            code="not_personal",
            companion=lambda c: {"amount_cents": 50000},
            companion_derived=F("amount_cents"),
            note="whole group",
        ),
    ],
)

SHOP_RULE = Entry(
    "groups/{g}/shop-rules/{h}/",
    "PATCH",
    importer_sz.ShopRuleWriteSerializer,
    lambda c, t: f"/api/groups/{c.w.rome.id}/shop-rules/{c.shop_rule.id}/",
    lambda c, t: _row_snapshot(ShopRule, c.shop_rule.pk),
    lambda client, c, t: _list_row(
        client, f"/api/groups/{c.w.rome.id}/shop-rules/", c.shop_rule.id
    ),
    [
        Row(("match_text",), lambda c: {"match_text": "Coop"}),
        Row(("category",), lambda c: {"category": c.dining.id}),
        Row(
            ("preset",),
            lambda c: {"preset": "full_for_other"},
            status=400,
            code="invalid_params",
            companion=lambda c: {"preset": "full_for_other", "params": {"other_id": c.b.id}},
            companion_derived=F("preset", "params"),
            note="stored params do not fit",
        ),
        # `preset` alone keeps the stored params (patch_rule): `equal` takes any params, so the
        # stored percentage basis points stay as they were and only `preset` changes.
        Row(("preset",), lambda c: {"preset": "equal"}, note="stored params kept"),
        Row(
            ("params",),
            lambda c: {"params": {"basis_points": {str(c.a.id): 7000, str(c.b.id): 3000}}},
        ),
    ],
    echoed=("match_text", "category", "preset", "params"),
)

NOTIFICATIONS = Entry(
    "notifications",
    "PATCH",
    account_sz.NotificationPrefsSerializer,
    lambda c, t: "/api/notifications",
    lambda c, t: _prefs_snapshot(c),
    lambda client, c, t: client.get("/api/notifications").json(),
    [
        Row(("expenses",), lambda c: {"expenses": True}),
        Row(("payments",), lambda c: {"payments": True}),
        Row(("weekly",), lambda c: {"weekly": False}),
        Row(("budgets",), lambda c: {"budgets": True}),
        Row(("prices",), lambda c: {"prices": True}),
        Row(("reminders",), lambda c: {"reminders": True}),
    ],
    echoed=("expenses", "payments", "weekly", "budgets", "prices", "reminders"),
)
_PREF_COLUMN = {
    n: f"notify_{n}" for n in ("expenses", "payments", "weekly", "budgets", "prices", "reminders")
}

PAYMENT_DETAILS = Entry(
    "account/payment-details",
    "PATCH",
    account_sz.PaymentDetailsChangeSerializer,
    lambda c, t: "/api/account/payment-details",
    lambda c, t: {
        k: v
        for k, v in model_to_dict(PaymentDetails.objects.get(profile=c.w.a)).items()
        if k in DETAILS
    },
    lambda client, c, t: client.get("/api/account/payment-details").json(),
    [
        Row((f,), lambda c, f=f, v=v: {f: v, "password": PASSWORD})
        for f, v in {
            "revolut": "ann7",
            "wise": "ann8",
            "paypal": "ann9",
            "iban": "DE89370400440532013000",
            "iban_holder": "Ann Jansen",
        }.items()
    ]
    + [
        # The confirmation is no detail: sent alone it changes nothing.
        Row(
            ("password", "id_token"),
            lambda c: {"password": PASSWORD},
            status=400,
            code="invalid_request",
            companion=lambda c: {"wise": "ann8", "password": PASSWORD},
            companion_derived=F("wise"),
        ),
    ],
    echoed=tuple(DETAILS),
)

# PUT replaces the group's whole set by contract: the census checks that only this group's
# defaults change and that they become exactly the body.
DEFAULTS = Entry(
    "groups/{g}/category-defaults/",
    "PUT",
    sz.CategoryDefaultSerializer,
    lambda c, t: f"/api/groups/{c.w.rome.id}/category-defaults/",
    lambda c, t: _defaults_snapshot(c),
    lambda client, c, t: client.get(f"/api/groups/{c.w.rome.id}/category-defaults/").json(),
    [
        Row(("preset",), lambda c: {str(c.dining.id): {"preset": "personal"}}),
        Row(
            ("preset", "params"),
            lambda c: {
                str(c.dining.id): {"preset": "full_for_other", "params": {"other_id": c.b.id}}
            },
        ),
    ],
)

LINK = Entry(
    "groups/{g}/link",
    "POST",
    sz.LinkSerializer,
    lambda c, t: f"/api/groups/{c.w.rome.id}/link",
    lambda c, t: _link_snapshot(c),
    lambda client, c, t: {
        "link_active": next(g for g in client.get("/api/groups/").json() if g["id"] == c.w.rome.id)[
            "link_active"
        ]
    },
    [Row(("active",), lambda c: {"active": False})],
    exclude=(),
)


def _intesa() -> dict:
    from tests.test_importers_bank_formats import INTESA

    return dict(INTESA)


BANK_FORMAT = Entry(
    "bank-formats/{f}/",
    "PATCH",
    importer_sz.BankFormatPatchSerializer,
    lambda c, t: f"/api/bank-formats/{c.bank_format.id}/",
    lambda c, t: _row_snapshot(BankFormat, c.bank_format.pk),
    lambda client, c, t: _list_row(client, "/api/bank-formats/", c.bank_format.id),
    [
        Row(("name",), lambda c: {"name": "Intesa Sanpaolo"}),
        # 060: settings against the stored columns, no file.
        Row(("mapping",), lambda c: {"mapping": {**_intesa(), "money_in": True}}),
        Row(
            ("mapping",),
            lambda c: {"mapping": {**_intesa(), "merchant_column": "Shop"}},
            status=400,
            code="mapping_column_missing",
            companion=lambda c: {"mapping": {**_intesa(), "merchant_column": "Data valuta"}},
            note="a column the format does not have",
        ),
        Row(
            ("name",),
            lambda c: {"name": " "},
            status=400,
            code="invalid_name",
            companion=lambda c: {"name": "Fineco"},
            note="blank",
        ),
    ],
    echoed=("name",),
)

# 056: the group's type; 093: the switch for Pantry & meals.
GROUP = Entry(
    "groups/{g}/",
    "PATCH",
    sz.GroupPatchSerializer,
    lambda c, t: f"/api/groups/{c.w.rome.id}/",
    lambda c, t: model_to_dict(Group.objects.get(pk=c.w.rome.pk), exclude=["id"]),
    lambda client, c, t: client.get(f"/api/groups/{c.w.rome.id}/").json(),
    [
        Row(("kind",), lambda c: {"kind": "trip"}),
        Row(("pantry_on",), lambda c: {"pantry_on": True}),
    ],
    echoed=("kind", "pantry_on"),
    exclude=(),
)


def _category_obj(c: Ctx, target: str) -> Category:
    return c.w.groceries if target == "default" else c.own_category


def _category_snapshot(c: Ctx, target: str) -> dict:
    cat = Category.objects.get(pk=_category_obj(c, target).pk)
    out = model_to_dict(cat, exclude=["id"])
    out["hidden"] = CategoryPreference.objects.filter(
        group_id=c.w.a.main_group_id, category=cat, hidden_at__isnull=False
    ).exists()
    return out


def _category_get(client, c: Ctx, target: str) -> dict:
    wanted = _category_obj(c, target).id
    for root in client.get("/api/categories/").json():
        for node in [root, *root["children"]]:
            if node["id"] == wanted:
                return node
    raise AssertionError(f"category {wanted} not in the tree")


CATEGORY = Entry(
    "categories/{c}/",
    "PATCH",
    sz.CategoryPatchSerializer,
    lambda c, t: f"/api/categories/{_category_obj(c, t).id}/",
    _category_snapshot,
    _category_get,
    [
        Row(("name",), lambda c: {"name": "Pets & co"}),
        Row(("icon",), lambda c: {"icon": "gift"}),
        Row(("color",), lambda c: {"color": "cat-5"}),
        Row(("archived",), lambda c: {"archived": True}, derived=F("archived_at")),
        Row(("hidden",), lambda c: {"hidden": True}, target="default"),
        Row(
            ("name",),
            lambda c: {"name": "Food"},
            status=400,
            code="category_not_own",
            companion=lambda c: {"hidden": True},
            companion_derived=F("hidden"),
            target="default",
            note="a default is never renamed",
        ),
    ],
    echoed=("name", "icon", "color", "archived", "hidden"),
    exclude=(),
)

MEAL = Entry(
    "groups/{g}/meals/{y}/",
    "PATCH",
    meal_sz.MealMarksSerializer,
    lambda c, t: f"/api/groups/{c.w.rome.id}/meals/{c.meal.uid}/",
    lambda c, t: _row_snapshot(Meal, c.meal.pk),
    lambda client, c, t: client.get(f"/api/groups/{c.w.rome.id}/meals/").json(),
    [
        Row(("favourite",), lambda c: {"favourite": False}, F("favourite_at")),
        Row(("not_this",), lambda c: {"not_this": True}, F("not_this_at")),
    ],
)

CENSUS: list[Entry] = [
    EXPENSE,
    RULE,
    _rule_action("pause", "", F("paused")),
    _rule_action("resume", "paused", F("paused") | SCHEDULE),
    _rule_action("skip", "", SCHEDULE),
    BUDGET,
    TRIP,
    TRIP_BUDGET,
    SHOP_RULE,
    BANK_FORMAT,
    NOTIFICATIONS,
    PAYMENT_DETAILS,
    DEFAULTS,
    LINK,
    GROUP,
    CATEGORY,
    MEAL,
]

# Every other POST, with why a partial-update census does not apply.
NOT_UPDATES: dict[str, str] = {
    "groups/{g}/pay/{p}/paid": "creates a settlement, once per `after`",
    "groups/{g}/members/{p}/remind": "sends a push; stores only when",
    "auth/register": "creates an account",
    "demo/start": "makes a demo or opens the running one; takes no body",
    "auth/sign-up": "sends mail; stores only a rate-limit row",
    "auth/sign-up/confirm": "creates an account",
    "auth/login": "starts a session; stores nothing sent",
    "auth/logout": "ends a session",
    "auth/google": "starts a session; creates an account at most",
    "auth/password-reset": "sends mail; stores only a rate-limit row",
    "auth/password-reset/confirm": "replaces the password, the one field sent",
    "auth/verify-email/send": "sends mail",
    "auth/verify-email/confirm": "sets one timestamp from a signed token",
    "auth/email-change/confirm": "applies the email carried in a signed token, nothing sent",
    "account/email": "sends mail; stores only a rate-limit row",
    "account/password": "replaces the password after checking the current one",
    "account/delete": "deletes the account; nothing is updated from the body",
    "ai/consent": "agrees to one version of a text: a new row, nothing is changed",
    "push/subscriptions": "upserts a device by endpoint; every column comes from the body",
    "groups/": "creates a group",
    "categories/": "creates a household category (058)",
    "categories/{c}/merge/": "moves rows from one category to another; `expected_expenses` is "
    "a confirmation, nothing of the body is stored",
    "join/{t}/": "creates a member",
    "join/{t}/claim": "claims a member: one guarded UPDATE of the claim columns",
    "groups/{g}/members/": "creates a placeholder member",
    "groups/{g}/expenses/": "creates an expense",
    "groups/{g}/expenses/{e}/receipts/": "stores a new file; the same upload_id changes nothing",
    "groups/{g}/budgets/": "creates a budget",
    "groups/{g}/trip/budgets/": "creates a trip budget",
    "groups/{g}/shopping/changes/": "a list of named changes, each with all its values; what "
    "each one writes: test_shopping_changes.py, test_pantry_changes.py",
    "groups/{g}/expenses/{e}/receipts/{x}/read": "an action without a body: reads a photo once",
    "groups/{g}/pantry/readings/": "reads a photo, which is not stored",
    "groups/{g}/pantry/readings/{y}/confirm": "an action, done once: brings the checked lines "
    "home; what each one writes: test_receipt_confirm.py",
    "groups/{g}/meals/rounds/": "asks a question: a new row, nothing is changed",
    "groups/{g}/meals/rules/": "sets one word, every column comes from the body",
    "groups/{g}/meals/plan/": "plans a meal, or moves it, by its own id",
    "groups/{g}/meals/{y}/cooked": "an action, done once: test_meals_cooked.py",
    "groups/{g}/settlements/": "creates a settlement",
    "groups/{g}/move-to-home": "creates a twin settlement pair",
    "groups/{g}/share-link": "an action without a body: a new share token",
    "groups/{g}/members/{p}/end-access": "an action without a body: ends one person's access",
    "groups/{g}/members/{p}/restore-access": "an action without a body: undoes the end (076)",
    "groups/{g}/leave": "an action: ends the caller's own access; the flag only confirms (076)",
    "groups/{g}/make-main": "an action without a body: moves the caller's main group and links",
    "groups/{g}/hide": "a per-person toggle (056): sets or clears the caller's own hidden_at, "
    "never a field of the group",
    "groups/{g}/recurring/": "creates a rule",
    "groups/{g}/subscriptions/": "answers a suggestion (066): creates an answer",
    "groups/{g}/subscriptions/{a}/dismiss": "an action without a body (066): stops tracking",
    "groups/{g}/bank-imports/": "stages rows from a file",
    "bank-formats/": "creates a format from a file",
    "bank-formats/sniff": "read-only guesses from a file",
    "bank-formats/preview": "read-only preview of a mapping over a file",
    # Multipart: the whole mapping is re-validated against a file and replaced together with
    # the header set; `name` and `mapping` alone are the PATCH above.
    "bank-formats/{f}/remap": "replaces the whole mapping from a file",
    "groups/{g}/bank-rows/{w}/resolve": "an action: creates an expense or skips the row",
    "groups/{g}/bank-rows/{w}/undo": "an action: reverts a decision",
    "groups/{g}/bank-rows/{w}/link": "an action: marks the row as a hand-typed expense",
    "groups/{g}/bank-rows/{w}/split": "an action: shows a payment's parts one by one (061)",
    "groups/{g}/bank-rows/{w}/merge": "an action: undoes a split (061)",
    "groups/{g}/bank-rows/resolve-suggested": "an action: decides many rows at once",
    # 064: rows + changed fields, many at once, like expenses/bulk/: the response names rows, not
    # one GET row. "Each field alone" is tests/test_bank_drafts.py, over the item serializer.
    "groups/{g}/bank-rows/drafts": "bulk save; covered by test_a_field_alone_changes_only_itself",
    "account/own-names/": "creates a name",
    "groups/{g}/bank-rows/resolve-chosen": "an action: decides many rows with the person's choices",
    # 053: the body is ids + action (+ category), not an expense's fields, so the census cannot
    # send "each writable field alone"; only `category` can change, guarded by
    # tests/test_expense_bulk.py::test_bulk_set_category_changes_only_category.
    "groups/{g}/expenses/bulk/": (
        "bulk action; covered by test_bulk_set_category_changes_only_category"
    ),
    "groups/{g}/shop-rules/": "creates a rule",
    "groups/{g}/merchants/{m}/make-rule": "creates a shop rule from a memory",
    "groups/{g}/splitwise-csv/preview": "read-only preview",
    "groups/{g}/splitwise-csv/import": "creates imported rows",
    "splitwise/groups/": "read-only: lists Splitwise groups (POST because it carries the key)",
    "splitwise/stats/": "read-only: one Splitwise group's counts (POST because of the key)",
    "splitwise/preview/": "read-only preview",
    "splitwise/import/": "creates a group and imported rows",
}

ID_LETTERS = (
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
    ("<int:cid>", "{c}"),
    ("<int:mid>", "{p}"),
)


def _api_routes() -> set[tuple[str, str]]:
    seen = set()
    for route, callback in _routes(get_resolver().url_patterns):
        if not route.startswith("api/") or not hasattr(callback, "cls"):
            continue
        template = route.removeprefix("api/")
        for name, letter in ID_LETTERS:
            template = template.replace(name, letter)
        for method in ("post", "put", "patch"):
            if hasattr(callback.cls, method):
                seen.add((template, method.upper()))
    return seen


def _cases():
    out = []
    for entry in CENSUS:
        rows = entry.rows + (FOREIGN_EXTRA if entry is EXPENSE else [])
        for row in rows:
            out.append(
                pytest.param(
                    entry,
                    row,
                    id=f"{entry.method} {entry.template} "
                    f"{row.name}{' @' + row.target if row.target else ''}"
                    f"{' (' + row.note + ')' if row.note else ''}",
                )
            )
    return out


CASES = _cases()
REFUSALS = [p for p in CASES if p.values[1].status != 200]


def _changed(before: dict, after: dict, exclude: tuple[str, ...]) -> set[str]:
    return {
        k
        for k in before.keys() | after.keys()
        if k not in exclude and before.get(k) != after.get(k)
    }


def _send(client, entry: Entry, c: Ctx, target: str, body):
    path = entry.path(c, target)
    return getattr(client, entry.method.lower())(path, body, format="json")


# The stored columns a writable field names, where they differ from the field's own name.
COLUMNS = {
    "payer_member": {"payers"},
    "preset": {"split_type", "splits"},
    "params": {"split_type", "splits"},
    "start_date": {"trip_start"},
    "end_date": {"trip_end"},
    **{
        n: {f"notify_{n}"}
        for n in ("expenses", "payments", "weekly", "budgets", "prices", "reminders")
    },
}


def _expected_columns(entry: Entry, row: Row) -> set[str]:
    if entry is LINK:
        return {"active"}
    out: set[str] = set()
    for f in row.fields:
        out |= COLUMNS.get(f, {f}) if entry in (EXPENSE, NOTIFICATIONS, TRIP) else {f}
    return out


def _check_success(client, entry: Entry, row: Row, c: Ctx, body, derived, label: str):
    before = entry.snapshot(c, row.target)
    response = _send(client, entry, c, row.target, body)
    assert response.status_code == 200, f"{label}: {response.status_code} {response.content!r}"
    after = entry.snapshot(c, row.target)
    changed = _changed(before, after, entry.exclude)
    if entry is DEFAULTS:
        rome = c.w.rome.id
        assert {k for k in changed if k[0] != rome} == set(), f"{label}: another group's defaults"
        assert {k[1] for k in after if k[0] == rome} == {int(k) for k in body}, label
    else:
        allowed = _expected_columns(entry, row) | derived
        assert changed <= allowed, (
            f"{label}: changed {sorted(changed - allowed)} not in {sorted(allowed)}"
        )
    got = entry.get_row(client, c, row.target)
    assert response.json() == got, f"{label}: response differs from GET: {response.json()} != {got}"
    missing = [f for f in entry.echoed if f not in response.json()]
    assert not missing, f"{label}: response lacks {missing}"
    return response, before, after


@shared
def _start():
    return Ctx(World())


@pytest.fixture
def ctx(_start):
    return _start


@pytest.fixture
def world(_start):
    return _start.w


@pytest.mark.parametrize(("entry", "row"), CASES)
def test_each_field_alone_changes_only_itself(entry: Entry, row: Row, ctx, api_a):
    label = f"{entry.method} {entry.template} {row.name}"
    if row.status != 200:
        before = entry.snapshot(ctx, row.target)
        response = _send(api_a, entry, ctx, row.target, row.body(ctx))
        assert response.status_code == row.status, (
            f"{label}: {response.status_code} {response.content!r}"
        )
        assert response.json()["code"] == row.code, f"{label}: {response.json()}"
        assert entry.snapshot(ctx, row.target) == before, f"{label}: a refusal wrote"
        return
    body = row.body(ctx)
    _, before, after = _check_success(api_a, entry, row, ctx, body, row.derived, label)
    if entry is NOTIFICATIONS:
        assert after[_PREF_COLUMN[row.fields[0]]] == body[row.fields[0]], label
    elif entry in (EXPENSE, RULE, SHOP_RULE) and len(row.fields) == 1 and row.fields[0] in after:
        name = row.fields[0]
        sent = body[name]
        stored = after[name]
        assert str(stored) == str(sent) or stored == sent, f"{label}: stored {stored!r} != {sent!r}"


@pytest.mark.parametrize(("entry", "row"), REFUSALS)
def test_listed_refusal_succeeds_with_its_companion(entry: Entry, row: Row, ctx, api_a):
    label = f"{entry.method} {entry.template} {row.name} (companion)"
    assert row.companion is not None, f"{label}: a refusal needs a legitimate body"
    _check_success(api_a, entry, row, ctx, row.companion(ctx), row.companion_derived, label)


def test_census_covers_every_update_route():
    routes = _api_routes()
    census = {(e.template, e.method) for e in CENSUS}
    missing = []
    for template, method in sorted(routes):
        if (template, method) in census:
            continue
        if method == "POST" and template in NOT_UPDATES:
            continue
        missing.append(f"{method} {template}")
    assert missing == [], f"update routes without a census entry or NOT_UPDATES reason: {missing}"


def test_census_table_has_no_stale_rows():
    routes = _api_routes()
    stale = [f"{e.method} {e.template}" for e in CENSUS if (e.template, e.method) not in routes]
    stale += [f"POST {t}" for t in NOT_UPDATES if (t, "POST") not in routes]
    assert stale == [], f"census rows with no route: {stale}"
    assert len({(e.template, e.method) for e in CENSUS}) == len(CENSUS), "an entry is listed twice"


def _writable(serializer: type[drf.Serializer]) -> set[str]:
    return {name for name, f in serializer().fields.items() if not f.read_only}


@pytest.mark.parametrize(
    "entry", [e for e in CENSUS if e.serializer], ids=lambda e: f"{e.method} {e.template}"
)
def test_census_lists_every_writable_field(entry: Entry):
    writable = _writable(entry.serializer)
    covered = {f for r in entry.rows for f in r.fields}
    unlisted = [f"{entry.method} {entry.template} {f}" for f in sorted(writable - covered)]
    bogus = [f"{entry.method} {entry.template} {f}" for f in sorted(covered - writable)]
    assert unlisted == [], f"writable fields without a census row: {unlisted}"
    assert bogus == [], f"census rows naming no writable field: {bogus}"


def test_body_less_actions_take_no_fields():
    for entry in CENSUS:
        if entry.serializer is None:
            assert all(r.fields == () for r in entry.rows), entry.template


# ---- response shapes -------------------------------------------------------------------------

SCHEMA_PATHS = {
    "g": "{group_id}",
    "e": "{eid}",
    "r": "{rid}",
    "u": "{bid}",
    "v": "{tid}",
    "h": "{rule_id}",
    "f": "{format_id}",
    "c": "{cid}",
    "y": "{uid}",
}


@pytest.fixture(scope="module")
def schema():
    return SchemaGenerator().get_schema(request=None, public=True)


def _resolve(node: dict, schema: dict) -> dict:
    while "$ref" in node:
        node = schema["components"]["schemas"][node["$ref"].split("/")[-1]]
    return node


def _walk(value: Any, node: dict, schema: dict, path: str, problems: list, arrays: dict):
    node = _resolve(node, schema)
    if "allOf" in node:
        merged: dict = {"properties": {}, "required": []}
        for part in node["allOf"]:
            part = _resolve(part, schema)
            merged["properties"].update(part.get("properties", {}))
            merged["required"] += part.get("required", [])
            for k in ("type", "items", "additionalProperties"):
                if k in part:
                    merged[k] = part[k]
        node = {**{k: v for k, v in node.items() if k != "allOf"}, **merged}
    if "oneOf" in node or "anyOf" in node:
        options = node.get("oneOf") or node.get("anyOf")
        for option in options:
            trial: list = []
            _walk(value, option, schema, path, trial, {})
            if not trial:
                _walk(value, option, schema, path, problems, arrays)
                return
        problems.append(f"{path} matches no declared option")
        return
    if value is None:
        if not node.get("nullable") and node.get("type") not in (None, "null"):
            problems.append(f"{path} is null but not nullable")
        return
    declared = node.get("type")
    if declared == "array" and not isinstance(value, list):
        problems.append(f"{path} is {type(value).__name__}, declared array")
        return
    if declared == "object" and not isinstance(value, dict):
        problems.append(f"{path} is {type(value).__name__}, declared object")
        return
    if not {"type", "properties", "additionalProperties", "items"} & node.keys():
        return  # declared as any JSON value (a JSONField such as split params)
    if isinstance(value, list):
        arrays.setdefault(path + "[]", 0)
        arrays[path + "[]"] += len(value)
        item = node.get("items", {})
        for v in value:
            _walk(v, item, schema, path + "[]", problems, arrays)
        return
    if isinstance(value, dict):
        props = node.get("properties")
        extra = node.get("additionalProperties")
        if props is None and extra in (None, True, {}):
            return  # a free-form JSON object (split params): nothing declared to compare
        if props is None and extra is not None:
            for v in value.values():
                _walk(
                    v,
                    extra if isinstance(extra, dict) else {},
                    schema,
                    f"{path}{{}}",
                    problems,
                    arrays,
                )
            return
        props = props or {}
        for name in node.get("required", []):
            if name not in value:
                problems.append(f"{path}.{name} missing".lstrip("."))
        for name, v in value.items():
            if name not in props:
                if not extra:
                    problems.append(f"{path}.{name} undeclared".lstrip("."))
                continue
            _walk(v, props[name], schema, f"{path}.{name}".lstrip("."), problems, arrays)


def check_shape(
    body: Any, schema: dict, path: str, method: str, status: str = "200", arrays: dict | None = None
) -> list[str]:
    op = schema["paths"][path][method]["responses"][status]["content"]["application/json"]
    problems: list[str] = []
    _walk(body, op["schema"], schema, "", problems, {} if arrays is None else arrays)
    return [f"{path.removeprefix('/api/')} {p}" for p in problems]


# Arrays that are legitimately empty in the shape fixture, with why.
ALLOWED_EMPTY = {
    "/api/me guest_memberships[]": "a signed-in profile holds no guest members",
    "/api/me guest_refused[]": "filled only right after a sign-in that met a taken guest",
}


@pytest.fixture
def shapes(world, ctx, api_a):
    """Every hand-built GET body, from data that makes each nested list non-empty."""
    w = world
    rome, home = w.rome, w.home
    receipts.add_receipt(rome, ctx.foreign_expense.id, io.BytesIO(PDF), len(PDF), uuid.uuid4())
    # A rule the app paused because its payer's access ended (076).
    zed = groups.join_group_by_token(rome.share_token, "Zed", None)
    recurring.create_rule(
        rome,
        description="Rent",
        amount_cents=1000,
        payer=zed,
        split_type="equal",
        split_params={},
        category=w.groceries,
        frequency="monthly",
        day_of_month=1,
        start_date=DAY,
    )
    groups.end_access(rome, ctx.a, zed.id)
    # A Rome debt between two profiles, then part of it moved to Home: a twin pair.
    groups.move_debt_to_home(rome, w.b, w.a, 100, DAY)
    expenses.create_expense(
        home,
        description="Milk",
        amount_cents=600,
        currency="EUR",
        date=TODAY,
        category=w.groceries,
        payers={w.member(w.a, home).id: 600},
        splits={w.member(w.a, home).id: 300, w.member(w.b, home).id: 300},
        split_type="equal",
    )
    # Two months back, so September is a full month for the budget suggestion (071).
    expenses.create_expense_from_preset(
        home,
        preset="personal",
        payer_id=w.member(w.a, home).id,
        description="Bread",
        amount_cents=300,
        currency="EUR",
        date=datetime.date(2026, 8, 3),
        category=w.groceries,
    )
    # Paid in advance, so the trip card has a row there (081).
    expenses.create_expense_from_preset(
        ctx.trip,
        preset="personal",
        payer_id=w.member(w.a, ctx.trip).id,
        description="Flight",
        amount_cents=300,
        currency="EUR",
        date=datetime.date(2026, 8, 3),
        category=w.groceries,
    )
    month = (TODAY.replace(day=1).isoformat(), TODAY.isoformat())
    gets = [
        ("/api/groups/{group_id}/trip/", f"/api/groups/{ctx.trip.id}/trip/"),
        ("/api/groups/{group_id}/trip/summary/", f"/api/groups/{ctx.trip.id}/trip/summary/"),
        ("/api/trips/compare/", "/api/trips/compare/"),
        ("/api/groups/{group_id}/balances/", f"/api/groups/{rome.id}/balances/"),
        ("/api/groups/{group_id}/settlements/", f"/api/groups/{rome.id}/settlements/"),
        ("/api/groups/{group_id}/summary/", f"/api/groups/{rome.id}/summary/"),
        (
            "/api/groups/{group_id}/analytics/",
            f"/api/groups/{rome.id}/analytics/?by=member&from=2026-10-01&to=2026-10-31",
        ),
        ("/api/home/analytics/", f"/api/home/analytics/?by=month&from={month[0]}&to={month[1]}"),
        (
            "/api/home/analytics/trip/{group_id}/",
            f"/api/home/analytics/trip/{rome.id}/?from=2026-10-01&to=2026-10-31",
        ),
        (
            "/api/groups/{group_id}/budgets/status/",
            f"/api/groups/{home.id}/budgets/status/?month=2026-10",
        ),
        ("/api/groups/{group_id}/budgets/", f"/api/groups/{home.id}/budgets/"),
        (
            "/api/groups/{group_id}/budgets/suggestion/",
            f"/api/groups/{home.id}/budgets/suggestion/?category={w.groceries.id}",
        ),
        ("/api/groups/{group_id}/expenses/", f"/api/groups/{rome.id}/expenses/"),
        ("/api/groups/{group_id}/recurring/", f"/api/groups/{rome.id}/recurring/"),
        ("/api/groups/{group_id}/shop-rules/", f"/api/groups/{rome.id}/shop-rules/"),
        ("/api/groups/{group_id}/category-defaults/", f"/api/groups/{rome.id}/category-defaults/"),
        ("/api/notifications", "/api/notifications"),
        ("/api/me", "/api/me"),
        ("/api/groups/", "/api/groups/"),
        ("/api/groups/{group_id}/", f"/api/groups/{rome.id}/"),
    ]
    out = []
    for key, url in gets:
        response = api_a.get(url)
        assert response.status_code == 200, (url, response.content)
        out.append((key, url, response.json()))
    return out


def test_hand_built_bodies_match_declared_shape(shapes, schema):
    problems: list[str] = []
    arrays: dict[str, int] = {}
    for key, _url, body in shapes:
        walked: dict[str, int] = {}
        problems += check_shape(body, schema, key, "get", arrays=walked)
        arrays.update({f"{key} {k}": n for k, n in walked.items()})
    assert problems == [], problems
    empty = sorted(k for k, n in arrays.items() if n == 0 and k not in ALLOWED_EMPTY)
    assert empty == [], f"arrays the fixture left empty (the check would pass vacuously): {empty}"


@pytest.mark.parametrize(("entry", "row"), [p for p in CASES if p.values[1].status == 200])
def test_save_response_matches_declared_shape(entry: Entry, row: Row, ctx, api_a, schema):
    response = _send(api_a, entry, ctx, row.target, row.body(ctx))
    assert response.status_code == 200, response.content
    path = "/api/" + entry.template
    for letter, name in SCHEMA_PATHS.items():
        path = path.replace("{" + letter + "}", name)
    problems = check_shape(response.json(), schema, path, entry.method.lower())
    assert problems == [], problems


@pytest.mark.parametrize("entry", CENSUS, ids=lambda e: f"{e.method} {e.template}")
def test_save_response_equals_the_stored_row(entry: Entry, ctx, api_a):
    """One success per entry read back through its GET; the parametrised census does all rows."""
    row = next(r for r in entry.rows if r.status == 200)
    response = _send(api_a, entry, ctx, row.target, row.body(ctx))
    assert response.status_code == 200, (entry.template, response.content)
    assert response.json() == entry.get_row(api_a, ctx, row.target), entry.template


def test_category_defaults_put_replaces_only_this_group(ctx, api_a):
    rome, home = ctx.w.rome, ctx.w.home
    before_home = {k: v for k, v in _defaults_snapshot(ctx).items() if k[0] == home.id}
    body = {str(ctx.dining.id): {"preset": "personal"}}
    response = api_a.put(f"/api/groups/{rome.id}/category-defaults/", body, format="json")
    assert response.status_code == 200, response.content
    after = _defaults_snapshot(ctx)
    assert {k: v for k, v in after.items() if k[0] == home.id} == before_home
    assert {k[1]: v for k, v in after.items() if k[0] == rome.id} == {
        ctx.dining.id: ("personal", {})
    }
    assert response.json() == api_a.get(f"/api/groups/{rome.id}/category-defaults/").json()


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("by=member&from=2026-09-03&to=2026-10-12", ("2026-09-03", "2026-10-12")),
        ("by=member", None),
    ],
)
def test_analytics_echoes_the_requested_range(world, api_a, query, expected):
    if expected is None:
        start = TODAY.replace(day=1)  # views.today is fixed to TODAY
        nxt = (start + datetime.timedelta(days=32)).replace(day=1)
        expected = (start.isoformat(), (nxt - datetime.timedelta(days=1)).isoformat())
    for url in (f"/api/groups/{world.rome.id}/analytics/?{query}", f"/api/home/analytics/?{query}"):
        body = api_a.get(url).json()
        assert (body["from"], body["to"]) == expected, (url, body["from"], body["to"])
