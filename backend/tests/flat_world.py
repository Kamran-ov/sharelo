"""A flat of three accounts (076): Ann and Bea stay, Eve's access ends."""

import datetime

from django.test import Client
from rest_framework.test import APIClient

from accounts.services.auth import register
from ledger.models import Category, ExpensePayer, ExpenseSplit, Group, Member, Settlement
from ledger.services import groups, recurring

DAY = datetime.date(2026, 10, 1)


class Flat:
    def __init__(self, names=("Ann", "Bea", "Eve")):
        self.profiles = {
            n: register(f"{n.lower()}@flat.example", "correct-horse-battery-9", n) for n in names
        }
        first = self.profiles[names[0]]
        self.group: Group = groups.create_group(first, "Flat", "EUR")
        for n in names[1:]:
            groups.join_group_by_token(self.group.share_token, n, self.profiles[n])
        self.groceries = Category.objects.get(name="Groceries", is_default=True)
        self.dining = Category.objects.get(name="Dining out", is_default=True)
        self.base = f"/api/groups/{self.group.id}"

    def member(self, name: str) -> Member:
        return Member.objects.get(group=self.group, display_name=name)

    def id(self, name: str) -> int:
        return self.member(name).id

    def client(self, name: str) -> APIClient:
        client = APIClient()
        client.force_login(self.profiles[name].user)
        return client

    def end(self, name: str, by: str = "Ann") -> None:
        r = self.client(by).post(f"{self.base}/members/{self.id(name)}/end-access")
        assert r.status_code == 200, r.content
        self.group.refresh_from_db()

    def restore(self, name: str, by: str = "Ann") -> None:
        r = self.client(by).post(f"{self.base}/members/{self.id(name)}/restore-access")
        assert r.status_code == 200, r.content

    def claim(self, name: str, client: Client | None = None) -> None:
        r = (client or self.client(name)).post(
            f"/api/join/{self.group.share_token}/claim", {"member_id": self.id(name)}, format="json"
        )
        assert r.status_code == 200, r.content

    def body(self, payer: str = "Ann", **over) -> dict:
        return {
            "description": "Dinner",
            "amount_cents": 1000,
            "date": DAY.isoformat(),
            "category": self.groceries.id,
            "payer_member": self.id(payer),
            **over,
        }

    def add(self, by: str = "Ann", **over):
        return self.client(by).post(f"{self.base}/expenses/", self.body(**over), format="json")

    def rule(self, payer: str = "Ann", split_type="equal", split_params=None, **over):
        values = {
            "description": "Rent",
            "amount_cents": 1000,
            "payer": self.member(payer),
            "split_type": split_type,
            "split_params": split_params or {},
            "category": self.groceries,
            "frequency": "monthly",
            "day_of_month": 1,
            "start_date": DAY,
        }
        return recurring.create_rule(self.group, **{**values, **over})

    def shares(self, expense_id: int) -> dict[str, int]:
        """By name, only those with a row, so "no row for Eve" is part of every comparison."""
        rows = ExpenseSplit.objects.filter(expense_id=expense_id).order_by("member_id")
        return {s.member.display_name: s.owed_cents for s in rows.select_related("member")}

    def money(self) -> list:
        """Every stored money row of the group."""
        return [
            list(ExpensePayer.objects.filter(expense__group=self.group).order_by("id").values()),
            list(ExpenseSplit.objects.filter(expense__group=self.group).order_by("id").values()),
            list(Settlement.all_objects.filter(group=self.group).order_by("id").values()),
        ]
