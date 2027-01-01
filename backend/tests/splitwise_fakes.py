"""A stand-in for `SplitwiseClient` that serves the recorded fixture; no network."""

import copy
import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures" / "splitwise"
SW_GROUP_ID = 555
ALICE, BEA, CARL = 101, 102, 103


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(), parse_float=str)


def fixture_expenses() -> list[dict]:
    return load("expenses_page1.json")["expenses"] + load("expenses_page2.json")["expenses"]


class FakeClient:
    def __init__(self, extra_expenses: list[dict] | None = None, group: dict | None = None):
        self.expenses = fixture_expenses() + list(extra_expenses or [])
        self.group = group or load("group.json")["group"]

    def get_current_user(self) -> dict:
        return load("current_user.json")["user"]

    def get_group(self, group_id: int) -> dict:
        assert group_id == SW_GROUP_ID
        return copy.deepcopy(self.group)

    def get_categories(self) -> list[dict]:
        return load("categories.json")["categories"]

    def get_expenses(self, group_id: int) -> list[dict]:
        assert group_id == SW_GROUP_ID
        return copy.deepcopy(self.expenses)


def sw_user(user_id: int, paid: str, owed: str) -> dict:
    names = {ALICE: "Alice", BEA: "Bea", CARL: "Carl"}
    return {
        "user": {"id": user_id, "first_name": names.get(user_id, "Dan"), "last_name": "X"},
        "user_id": user_id,
        "paid_share": paid,
        "owed_share": owed,
    }


def sw_expense(sw_id: int, cost: str, users: list[dict], **kw) -> dict:
    row = {
        "id": sw_id,
        "description": kw.pop("description", f"expense {sw_id}"),
        "details": None,
        "payment": False,
        "cost": cost,
        "currency_code": "EUR",
        "date": "2021-07-01T12:00:00Z",
        "deleted_at": None,
        "category": {"id": 12, "name": "Groceries"},
        "users": users,
    }
    row.update(kw)
    return row


TRIP_ID = 556


def trip_group() -> tuple[dict, list[dict]]:
    """A second Splitwise group for the page (046): Alice and Bea, EUR, balances that match."""
    group = {
        "id": TRIP_ID,
        "name": "Lisbon",
        "members": [
            {
                "id": ALICE,
                "first_name": "Alice",
                "last_name": "Rossi",
                "balance": [{"currency_code": "EUR", "amount": "40.00"}],
            },
            {
                "id": BEA,
                "first_name": "Bea",
                "last_name": "Bianchi",
                "balance": [{"currency_code": "EUR", "amount": "-40.00"}],
            },
        ],
    }
    expenses = [
        sw_expense(
            9001,
            "100.00",
            [sw_user(ALICE, "100.00", "50.00"), sw_user(BEA, "0", "50.00")],
            date="2022-05-01T10:00:00Z",
            description="Hotel",
        ),
        sw_expense(
            9002,
            "20.00",
            [sw_user(BEA, "20.00", "10.00"), sw_user(ALICE, "0", "10.00")],
            date="2022-05-02T10:00:00Z",
            description="Tram",
        ),
    ]
    return group, expenses


class MultiFakeClient:
    """Several Splitwise groups, keyed by id; `calls` records every method called, and
    `on_call` (if set) runs before each one (046: fetch-before-transaction, 429 midway)."""

    def __init__(
        self, groups: dict[int, tuple[dict, list[dict]]] | None = None, user: dict | None = None
    ):
        if groups is None:
            groups = {SW_GROUP_ID: (load("group.json")["group"], fixture_expenses())}
            groups[TRIP_ID] = trip_group()
        self.groups = groups
        self.user = user or {**load("current_user.json")["user"], "default_currency": "EUR"}
        self.calls: list[str] = []
        self.on_call = None

    def _call(self, name: str) -> None:
        self.calls.append(name)
        if self.on_call is not None:
            self.on_call(name)

    def get_current_user(self) -> dict:
        self._call("get_current_user")
        return copy.deepcopy(self.user)

    def get_groups(self) -> list[dict]:
        self._call("get_groups")
        out = [{"id": 0, "name": "Non-group expenses", "members": []}]
        return out + [copy.deepcopy(g) for g, _ in self.groups.values()]

    def get_group(self, group_id: int) -> dict:
        self._call("get_group")
        return copy.deepcopy(self.groups[group_id][0])

    def get_categories(self) -> list[dict]:
        self._call("get_categories")
        return load("categories.json")["categories"]

    def get_expenses(self, group_id: int) -> list[dict]:
        self._call("get_expenses")
        return copy.deepcopy(self.groups[group_id][1])


CONVERSION_ID = 557


def conversion_group(
    *, bgn_balances: tuple[str, str] = ("0.00", "0.00"), conversion: bool = True, extra=()
) -> tuple[dict, list[dict]]:
    """051 K3: a EUR Home with BGN expenses and a Splitwise currency conversion, built only from
    rows the API can return (one `currency_code` each). Alice owes 12.13 BGN over two BGN rows
    (−6.20 EUR converted row by row); the conversion is a EUR row moving 6.20 EUR of debt onto
    her, so Splitwise keeps BGN 0.00 while its BGN leg appears in no row."""
    eur = ("-6.20", "6.20") if conversion else ("0.00", "0.00")
    group = {
        "id": CONVERSION_ID,
        "name": "Home",
        "members": [
            {
                "id": ALICE,
                "first_name": "Alice",
                "last_name": "Rossi",
                "balance": [
                    {"currency_code": "EUR", "amount": eur[0]},
                    {"currency_code": "BGN", "amount": bgn_balances[0]},
                ],
            },
            {
                "id": BEA,
                "first_name": "Bea",
                "last_name": "Bianchi",
                "balance": [
                    {"currency_code": "EUR", "amount": eur[1]},
                    {"currency_code": "BGN", "amount": bgn_balances[1]},
                ],
            },
        ],
    }
    expenses = [
        sw_expense(
            9101,
            "13.50",
            [sw_user(BEA, "13.50", "6.75"), sw_user(ALICE, "0", "6.75")],
            currency_code="BGN",
            date="2026-03-10T10:00:00Z",
            description="Market Sofia",
        ),
        sw_expense(
            9102,
            "10.76",
            [sw_user(BEA, "10.76", "5.38"), sw_user(ALICE, "0", "5.38")],
            currency_code="BGN",
            date="2026-03-11T10:00:00Z",
            description="Bus Plovdiv",
        ),
    ]
    if conversion:
        expenses.append(
            sw_expense(
                9103,
                "6.20",
                [sw_user(BEA, "6.20", "0.00"), sw_user(ALICE, "0", "6.20")],
                date="2026-03-12T10:00:00Z",
                description="Converted 12.13 BGN to 6.20 EUR",
                creation_method="conversion",
            )
        )
    return group, expenses + list(extra)
