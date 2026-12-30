"""085: a demo reaches nothing outside itself."""

import pytest
from django.db import DatabaseError, connection, transaction
from rest_framework.test import APIClient

from importers.banks import own_names
from ledger.models import Category, Expense, Group
from tests.bank_formats_kit import make_format
from tests.demo_kit import Visitor, contents, short_history  # noqa: F401
from tests.test_api_access import NON_GROUP_ROUTES, ROUTES, rome_ids  # noqa: F401

pytestmark = pytest.mark.django_db

MARKER = "Zanzibar"


@pytest.fixture
def real(world, rome_ids):  # noqa: F811
    """The world of test_api_access.py with a word in it that no demo has."""
    Group.objects.filter(pk=world.rome.pk).update(name=f"{MARKER} trip")
    Expense.objects.filter(pk=rome_ids["e"]).update(description=f"{MARKER} taxi")
    return rome_ids


# ---- KEY ----


def test_a_demo_gets_404_for_every_group_outside(world, real):
    visitor = Visitor()
    before = contents()
    answered, changed = [], []
    for template, method, body, *_ in ROUTES:
        # Each row alone: what one deletes or changes must not decide the answer of the next.
        with transaction.atomic():
            r = visitor.call(method, template.format(**real), body(world) if body else None)
            if r.status_code != 404 or MARKER in r.content.decode():
                answered.append(f"{method} {template}: {r.status_code}")
            if contents() != before:
                changed.append(f"{method} {template}")
            transaction.set_rollback(True)
    assert answered == [], f"{len(answered)} of {len(ROUTES)} routes answered"
    assert changed == []


def test_the_other_routes_say_nothing_of_the_real_world(world, real):
    visitor = Visitor()
    ids = {
        "g": world.rome.id,
        "t": world.rome.share_token,
        "c": Category.objects.get(is_default=True, name="General").id,
        "f": make_format(world.a, "wise").id,
        "n": own_names.add_name(world.a, "Ann A").id,
    }
    before = contents()
    wrong = []
    for template, method, *_ in NON_GROUP_ROUTES:
        if template == "demo/start":
            continue
        r = visitor.call(method, template.format(**ids), {})
        text = b"".join(r.streaming_content) if r.streaming else r.content
        said = [w for w in (MARKER, "a@example.com", "Ann", "Gus") if w.encode() in text]
        if said or r.status_code >= 500:
            wrong.append(f"{method} {template}: {r.status_code} {said}")
        if "{t}" in template and r.status_code != 404:
            wrong.append(f"{method} {template}: {r.status_code}, not 404")
    assert wrong == []
    assert contents() == before


def test_a_demo_gets_404_for_a_group_of_another_demo():
    one, two = Visitor(), Visitor()
    group = one.ok("POST", "groups/", {"name": MARKER, "currency": "EUR"})["id"]
    assert one.get(f"groups/{group}/").json()["name"] == MARKER
    assert two.get(f"groups/{group}/").status_code == 404
    assert MARKER not in two.get("groups/").content.decode()


# ---- the companion: the demo's own group works ----


def test_the_demos_own_groups_work():
    visitor = Visitor()
    for path in (
        "",
        "expenses/",
        "balances/",
        "settlements/",
        "budgets/",
        "budgets/status/",
        "recurring/",
        "recurring/upcoming/",
        "analytics/",
        "analytics/look-ahead/",
        "analytics/people/",
        "subscriptions/",
        "summary/",
        "merchants/",
        "shop-rules/",
        "bank-rows/",
        "descriptions/",
        "category-defaults/",
        "expenses/export/?file=xlsx",
    ):
        r = visitor.client.get(f"/demo/api/groups/{visitor.home}/{path}")
        assert r.status_code == 200, (path, r.content[:300])
    for path in ("me", "groups/", "home/expenses/", "home/analytics/", "trips/compare/"):
        assert visitor.get(path).status_code == 200, path


def test_two_visitors_do_not_see_each_others_changes():
    one, two = Visitor(), Visitor()
    pages = [
        "groups/",
        "categories/",
        "home/expenses/",
        "home/analytics/",
        *(
            f"groups/{two.home}/{p}"
            for p in ("", "expenses/", "balances/", "budgets/", "analytics/", "analytics/people/")
        ),
    ]
    before = {p: two.get(p).content for p in pages}
    one.expense(f"{MARKER} dinner", 999_99)
    one.ok("POST", "groups/", {"name": MARKER, "currency": "EUR"})
    parent = one.ok("GET", "categories/")[0]["id"]
    one.ok("POST", "categories/", {"name": MARKER, "parent": parent})
    budget = one.ok("GET", f"groups/{one.home}/budgets/")[0]["id"]
    one.ok("DELETE", f"groups/{one.home}/budgets/{budget}/")
    assert MARKER in one.get("home/expenses/").content.decode()

    assert {p: two.get(p).content for p in pages} == before
    found = two.get(f"groups/{two.home}/expenses/", q=MARKER).json()
    assert found["results"] == []


def test_search_works_in_a_demo():
    """`public` is not on the path, and the extensions of 032 live there."""
    visitor = Visitor()
    visitor.expense("Caffè Perù")
    hits = {}
    for word in ("caffe", "PERÙ", "caf", "cafffe"):
        rows = visitor.get(f"groups/{visitor.home}/expenses/", q=word).json()["results"]
        hits[word] = [r["description"] for r in rows]
    # Parts of words, whatever the accent; no correction of a typing mistake, as in the real app.
    assert hits == {
        "caffe": ["Caffè Perù"],
        "PERÙ": ["Caffè Perù"],
        "caf": ["Caffè Perù"],
        "cafffe": [],
    }


def test_the_search_of_a_demo_uses_its_index():
    from django.db.models import Value

    from ledger.search import Fold, SearchText
    from sharelo.demo import schemas

    Visitor()
    with schemas.inside(schemas.demos()[0].schema), connection.cursor() as cursor:
        cursor.execute("SET LOCAL enable_seqscan = off")
        found = Expense.objects.annotate(text=SearchText()).filter(
            text__contains=Fold(Value("market"))
        )
        assert "expense_search_trgm" in found.explain()


def test_public_cannot_be_reached():
    from sharelo.demo import schemas

    Visitor()
    # After the start: a copy holds every table there is.
    with connection.cursor() as cursor:
        cursor.execute("CREATE TABLE public.only_real (id integer)")
    name = schemas.demos()[0].schema
    with schemas.inside(name), connection.cursor() as cursor:
        cursor.execute("SELECT current_schemas(true)")
        assert [s for s in cursor.fetchone()[0] if not s.startswith("pg_temp")] == [
            "pg_catalog",
            name,
        ]
        for sql in (
            "SELECT * FROM only_real",
            "SELECT similarity('a', 'b')",
            "SELECT unaccent('a')",
            "SELECT * FROM django_migrations",
        ):
            with pytest.raises(DatabaseError, match="does not exist"), transaction.atomic():
                cursor.execute(sql)


# ---- cookies ----


def test_a_sign_in_cookie_means_nothing_in_the_demo(world):
    client = world.login(world.a)
    visitor = Visitor(client)
    inside = visitor.ok("GET", "me")["profile"]
    assert inside["display_name"] == "Alex"
    assert visitor.get(f"groups/{world.rome.id}/").status_code == 404
    # The same browser is still signed in to the real app, and the demo's cookie is nothing there.
    assert client.get("/api/me").json()["profile"]["display_name"] == "Ann"
    assert client.get(f"/api/groups/{visitor.home}/").status_code == 404
    assert client.cookies["sharelo_demo"]["path"] == "/demo"
    assert client.cookies["sharelo_demo"]["httponly"]


def test_the_demos_cookie_does_not_sign_in():
    visitor = Visitor()
    assert visitor.client.get("/api/me").json()["authenticated"] is False


def test_without_a_demo_every_address_says_it_has_ended():
    for client in (APIClient(), _with_cookie("x" * 43), _with_cookie("'; DROP SCHEMA public")):
        r = client.get("/demo/api/groups/")
        assert (r.status_code, r.json()["code"]) == (410, "demo_ended")


def _with_cookie(value: str) -> APIClient:
    client = APIClient()
    client.cookies["sharelo_demo"] = value
    return client
