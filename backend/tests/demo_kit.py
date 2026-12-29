"""Shared by the tests of the demo (085). Everything goes through HTTP and commands, as a visitor
and the crontab do."""

import hashlib
import json

import pytest
from django.db import connection
from rest_framework.test import APIClient

START = "/demo/api/demo/start"
# Short, so that a test does not wait for a year of expenses; the full year has its own test.
FEW_DAYS = 45


@pytest.fixture(autouse=True)
def short_history(monkeypatch):
    try:
        from sharelo.demo import household
    except ImportError:  # before the feature exists
        return
    monkeypatch.setattr(household, "DAYS", FEW_DAYS)


class Visitor:
    """A browser with a demo open. `real` calls the same address outside the demo."""

    def __init__(self, client: APIClient | None = None):
        self.client = client or APIClient()
        started = self.client.post(START)
        assert started.status_code == 200, (started.status_code, started.content[:200])
        self.home: int = started.json()["group_id"]

    def call(self, method: str, path: str, body=None, **extra):
        send = getattr(self.client, method.lower())
        return send("/demo/api/" + path, body, format="json", **extra)

    def get(self, path: str, **query):
        return self.client.get("/demo/api/" + path, query)

    def ok(self, method: str, path: str, body=None):
        r = self.call(method, path, body)
        assert r.status_code in (200, 201, 204), (method, path, r.status_code, r.content[:300])
        return r.json() if r.content else None

    def leaf(self) -> int:
        """A category an expense can be filed under."""
        return next(c["id"] for p in self.ok("GET", "categories/") for c in p["children"])

    def expense(self, description: str, cents: int = 1234, group: int | None = None) -> dict:
        group = group or self.home
        detail = self.ok("GET", f"groups/{group}/")
        body = {
            "description": description,
            "amount_cents": cents,
            "date": self.ok("GET", f"groups/{group}/expenses/")["results"][0]["date"],
            "category": self.leaf(),
        }
        if not detail["is_solo"]:
            body |= {"payer_member": detail["my_member_id"], "preset": "equal"}
        return self.ok("POST", f"groups/{group}/expenses/", body)


def tables(schema: str = "public") -> list[str]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = %s ORDER BY 1", [schema])
        return [name for (name,) in cursor.fetchall()]


def contents(schema: str = "public") -> dict[str, tuple[int, str]]:
    """Every row of every table, as a count and a hash."""
    found = {}
    with connection.cursor() as cursor:
        for name in tables(schema):
            cursor.execute(
                f"SELECT count(*), md5(string_agg(t::text, E'\\n' ORDER BY t::text)) "
                f'FROM "{schema}"."{name}" t'
            )
            found[name] = cursor.fetchone()
    return found


def relations(prefix: str = "demo") -> list[tuple[str, str]]:
    """Every table, index and sequence in schemas that start with `prefix`, and the schemas."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT n.nspname, coalesce(c.relname, '') FROM pg_namespace n "
            "LEFT JOIN pg_class c ON c.relnamespace = n.oid "
            "WHERE starts_with(n.nspname, %s) ORDER BY 1, 2",
            [prefix],
        )
        return cursor.fetchall()


def visitors_relations() -> list[tuple[str, str]]:
    """Without the day's data, which is nobody's demo."""
    return [r for r in relations() if not r[0].startswith("demo_template_")]


def digest(value) -> str:
    return hashlib.md5(json.dumps(value, sort_keys=True).encode()).hexdigest()
