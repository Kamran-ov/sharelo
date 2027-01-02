"""085: what a demo refuses, what it sends (nothing), and how many there can be."""

import datetime
import threading
import urllib.error
import uuid

import pytest
import time_machine
from django.conf import settings as django_settings
from django.core import mail
from django.db import connection
from django.urls import get_resolver
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.email import brevo
from accounts.models import OperatorSwitch, PushSubscription
from accounts.push import webpush
from accounts.services import emails, operator_overview
from ledger.models import Expense, Group, Member
from ledger.services import rate_sources
from sharelo.background import after_answer
from sharelo.demo import demos, household, rules, schemas
from tests.demo_kit import START, Visitor, contents, short_history  # noqa: F401
from tests.source_scan import backend_sources
from tests.test_api_access import _routes

pytestmark = pytest.mark.django_db
ENDPOINT = "https://fcm.googleapis.com/fcm/send/"


# ---- the table ----


def _of_the_api() -> set[tuple[str, str]]:
    found = set()
    for route, view in _routes(get_resolver().url_patterns):
        view_class = getattr(view, "cls", None) or getattr(view, "view_class", None)
        if not route.startswith("api/") or view_class is None or route == "api/demo/start":
            continue
        for method in ("get", "post", "put", "patch", "delete"):
            if hasattr(view_class, method):
                found.add((method.upper(), route.removeprefix("api/")))
    return found


def test_every_route_is_allowed_or_refused():
    allowed = {(m, route) for route, methods in rules.ALLOWED.items() for m in methods.split()}
    refused = {(m, route) for route, methods in rules.REFUSED.items() for m in methods}
    assert allowed & refused == set()
    routes = _of_the_api()
    assert routes - allowed - refused == set(), "decide: allowed or refused?"
    assert (allowed | refused) - routes == set(), "no such route"


def test_a_route_nobody_decided_about_is_refused():
    assert rules.sentence("POST", "groups/<int:group_id>/new-thing/") == rules.UNDECIDED
    assert rules.sentence("DELETE", "me") == rules.UNDECIDED


def _path(route: str, visitor: Visitor) -> str:
    group = visitor.ok("GET", f"groups/{visitor.home}/")
    sam = next(m["id"] for m in group["members"] if m["id"] != group["my_member_id"])
    expense = visitor.ok("GET", f"groups/{visitor.home}/expenses/")["results"][0]["id"]
    with schemas.inside(schemas.demos()[0].schema):
        token = Group.objects.get(pk=visitor.home).share_token
    for name, value in (
        ("<int:group_id>", visitor.home),
        ("<int:eid>", expense),
        ("<int:mid>", sam),
        ("<int:format_id>", 1),
        ("<str:token>", token),
        ("<uuid:public_id>", uuid.uuid4()),
        ("<uuid:uid>", uuid.uuid4()),
    ):
        route = route.replace(name, str(value))
    assert "<" not in route
    return route


@pytest.fixture
def nothing_leaves(monkeypatch, push, settings):
    """Every way out of the program, watched."""
    went = []

    def note(name):
        def gone(*args, **kwargs):
            went.append(name)
            raise urllib.error.URLError("watched")

        return gone

    settings.EMAIL_ENABLED = True
    monkeypatch.setattr("urllib.request.urlopen", note("urlopen"))
    monkeypatch.setattr("requests.sessions.Session.request", note("requests"))
    monkeypatch.setattr(rate_sources, "_open", note("rates"))
    yield went
    assert went == []
    assert mail.outbox == []
    assert push.calls == []


def test_every_refused_action_says_so_and_sends_nothing(nothing_leaves):
    visitor = Visitor()
    name = schemas.demos()[0].schema
    before, public = contents(name), contents()
    for route, methods in rules.REFUSED.items():
        path = _path(route, visitor)
        for method, sentence in methods.items():
            r = visitor.call(method, path, {})
            assert r.status_code == 403, (method, path, r.status_code)
            assert r.json() == {"code": "demo_blocked", "detail": sentence}
            assert sentence.startswith("Not in the demo: ") and sentence.count(".") == 1
    assert contents(name) == before
    assert contents() == public


def test_the_same_requests_pass_with_a_real_account(world, api_a):
    """Not refused by something else: past the demo's rule each does what it always did."""
    home = world.home.id
    link = api_a.post(f"/api/groups/{home}/share-link")
    assert link.status_code == 200 and link.json()["share_token"]
    assert api_a.get(f"/api/join/{link.json()['share_token']}/").status_code == 200
    for method, path, status in (
        ("post", f"groups/{home}/members/{world.member(world.b, world.home).id}/remind", 400),
        ("post", f"groups/{home}/bank-imports/", 415),
        ("post", "bank-formats/sniff", 415),
        ("post", "account/password", 400),
        ("patch", "account/payment-details", 400),
        ("post", "push/subscriptions", 400),
    ):
        r = getattr(api_a, method)(f"/api/{path}", {}, format="json")
        assert (r.status_code, r.json()["code"] == "demo_blocked") == (status, False), path


def test_the_share_link_is_not_in_the_answers():
    visitor = Visitor()
    mine = visitor.ok("GET", f"groups/{visitor.home}/")
    assert (mine["share_token"], mine["can_invite"]) == (None, False)
    made = visitor.ok("POST", "groups/", {"name": "New", "currency": "EUR"})
    assert made["share_token"] is None


def test_me_says_it_is_a_demo(settings):
    settings.GOOGLE_CLIENT_ID = "x.apps.googleusercontent.com"
    visitor = Visitor()
    me = visitor.ok("GET", "me")
    assert me["demo"]["ends_at"] and me["authenticated"]
    assert (me["google_enabled"], me["push_public_key"]) == (False, None)
    assert me["can_register"] is True
    # The switch is in the real tables, not in the copy.
    OperatorSwitch.objects.create(name=OperatorSwitch.SIGN_UP_CLOSED, on=True)
    assert visitor.ok("GET", "me")["can_register"] is False
    assert APIClient().get("/api/me").json()["demo"] is None


# ---- the second lock ----


def test_the_second_lock(push, settings):
    settings.EMAIL_ENABLED = True
    Visitor()
    send = {"api_key": "k", "sender": ("S", "s@example.com"), "to": "x@example.com"}
    send |= {"subject": "s", "text": "t", "html": "h"}
    device = PushSubscription(endpoint=ENDPOINT + "x", p256dh="p", auth="a")
    with schemas.inside(schemas.demos()[0].schema):
        with pytest.raises(brevo.BrevoError, match="demo"):
            brevo.send(**send)
        assert webpush.send(device, {}) is webpush.Outcome.FAILED
        with pytest.raises(urllib.error.URLError, match="demo"):
            rate_sources.download("https://www.ecb.europa.eu/x")
        with pytest.raises(RuntimeError, match="demo"):
            emails.test_message("x@example.com", "https://sharelo.example")
        with pytest.raises(RuntimeError, match="demo"):
            after_answer(lambda: None)
    assert push.calls == []


def test_outside_a_demo_the_same_functions_work(push, monkeypatch, world):
    asked = []
    monkeypatch.setattr(rate_sources, "_open", lambda url, *a: asked.append(url) or b"x")
    assert rate_sources.download("https://www.ecb.europa.eu/x") == b"x"
    device = PushSubscription.objects.create(
        profile=world.a, endpoint=ENDPOINT + "y", p256dh="p", auth="a"
    )
    assert webpush.send(device, {}) is webpush.Outcome.SENT
    emails.test_message("x@example.com", "https://sharelo.example").send()
    done = []
    after_answer(lambda: done.append(1))
    assert (len(asked), len(push.calls), len(mail.outbox), done) == (1, 1, 1, [1])


# ---- starting ----


def start(client: APIClient | None = None, ip: str = "203.0.113.5"):
    return (client or APIClient()).post(START, REMOTE_ADDR=ip)


def test_a_second_start_opens_the_same_demo():
    visitor = Visitor()
    visitor.expense("Mine")
    again = Visitor(visitor.client)
    assert len(schemas.demos()) == 1
    assert "Mine" in again.get(f"groups/{again.home}/expenses/").content.decode()


def test_the_limits_for_a_network_and_in_all(settings):
    settings.DEMO_PER_NETWORK, settings.DEMO_MAX = 2, 3
    assert [start().status_code for _ in range(3)] == [200, 200, 429]
    refused = start()
    assert refused.json()["code"] == "demo_full" and "sharelo_demo" not in refused.cookies
    # One network of IPv6 is one visitor.
    assert start(ip="2001:db8:1:2::1").status_code == 200
    assert start(ip="198.51.100.9").status_code == 429
    assert len(schemas.demos()) == 3
    with time_machine.travel(timezone.now() + demos.LIFETIME, tick=False):
        assert start().status_code == 200
        assert len(schemas.demos()) == 1


def test_a_place_is_free_again_after_an_end(settings):
    settings.DEMO_PER_NETWORK = 1
    made = timezone.now()
    with time_machine.travel(made, tick=False):
        assert start().status_code == 200
        [first] = schemas.demos()
    with time_machine.travel(made + demos.LIFETIME - datetime.timedelta(seconds=1), tick=False):
        assert start().status_code == 429
    with time_machine.travel(made + demos.LIFETIME, tick=False):
        assert start().status_code == 200
        [second] = schemas.demos()
    assert second.schema != first.schema


def test_ipv6_counts_by_network(settings):
    settings.DEMO_PER_NETWORK = 1
    assert start(ip="2001:db8:1:2::1").status_code == 200
    assert start(ip="2001:db8:1:2:ffff::9").status_code == 429
    assert start(ip="2001:db8:1:3::1").status_code == 200


def test_the_network_is_not_readable_in_the_database():
    start(ip="203.0.113.77")
    with connection.cursor() as cursor:
        cursor.execute("SELECT string_agg(description, ' ') FROM pg_description WHERE objsubid = 0")
        assert "203.0.113.77" not in cursor.fetchone()[0]


def test_switched_off(settings):
    settings.DEMO_OPEN = False
    r = start()
    assert (r.status_code, r.json()["code"]) == (404, "demo_closed")
    assert schemas.demos() == schemas.templates() == []


def test_a_start_needs_the_forms_token_and_the_prefix():
    strict = APIClient(enforce_csrf_checks=True)
    assert strict.post(START).status_code == 403
    assert APIClient().post("/api/demo/start").status_code == 404
    assert schemas.demos() == []


def test_too_many_starts_a_minute(monkeypatch):
    from accounts.api.throttles import DemoThrottle

    monkeypatch.setattr(DemoThrottle, "THROTTLE_RATES", {"demo": "2/min"})
    visitor = APIClient()
    assert [start(visitor).status_code for _ in range(3)] == [200, 200, 429]


# ---- numbers and names ----


def test_operator_numbers_do_not_change_with_a_demo(world):
    def numbers():
        seen = operator_overview.server()
        page = operator_overview.page("", False, 1)
        return (
            seen["database"],
            seen["nobody"],
            operator_overview.totals(),
            operator_overview.sign_ups(),
            [p.pk for p in page.rows],
        )

    before = numbers()
    assert before[0] > 0
    Visitor().expense("Dinner")
    assert numbers() == before


def _unnamed(text: str, schema: str) -> str:
    """Only where the table is named: an operator class or function stays in `public`."""
    for word in (" ON ", "REFERENCES "):
        text = text.replace(f"{word}{schema}.", f"{word}X.")
    return text


def _shape(schema: str) -> dict[str, list]:
    """Tables, columns, indexes and constraints, with the schema's own name taken out."""
    parts = {
        "columns": "SELECT table_name, column_name, data_type, is_nullable, column_default, "
        "is_identity, character_maximum_length FROM information_schema.columns "
        "WHERE table_schema = %s",
        "indexes": "SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = %s",
        "constraints": "SELECT t.relname, c.conname, c.condeferred, pg_get_constraintdef(c.oid) "
        "FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid "
        "WHERE t.relnamespace = %s::regnamespace",
    }
    found = {}
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL search_path TO ''")
        for part, sql in parts.items():
            cursor.execute(sql, [schema])
            found[part] = sorted(
                tuple(_unnamed(str(v), schema) for v in row)
                for row in cursor.fetchall()
                if row[0] != "django_migrations"
            )
        cursor.execute("SET LOCAL search_path TO public")
    return found


def test_a_copy_has_every_table_index_and_foreign_key():
    Visitor()
    real, copy = _shape("public"), _shape(schemas.demos()[0].schema)
    for part, rows in real.items():
        assert len(rows) > 60, part
        assert copy[part] == rows, part


PUBLIC_IS_NAMED = {
    "accounts/services/operator_overview.py": "the size of the real tables, on the operator's page",
    "ledger/management/commands/e2e_reset.py": "a command",
    "ledger/search.py": "the two search functions, which read no table",
    "ledger/services/categories.py": "a comment",
    "ledger/services/db_figures.py": "a command: figures beside a backup",
    "sharelo/demo/schemas.py": "makes the copies",
}


def test_only_these_places_name_public():
    named = {
        source.path
        for source in backend_sources()
        if not source.is_migration
        and any(word in source.text for word in ("public.", "'public'", '"public"'))
    }
    assert named == set(PUBLIC_IS_NAMED), "can a request of a demo reach it?"


# ---- the household ----


def test_a_visitor_can_add_an_expense_and_sees_it_in_the_balance():
    visitor = Visitor()

    def mine() -> int:
        me = visitor.ok("GET", f"groups/{visitor.home}/")["my_member_id"]
        return visitor.ok("GET", f"groups/{visitor.home}/balances/")["nets"][str(me)]

    before = mine()
    visitor.expense("Dinner", 5000)
    assert mine() == before + 2500


@pytest.mark.calendar_matrix
def test_the_household(calendar_today):
    visitor = Visitor()
    with schemas.inside(schemas.demos()[0].schema):
        for expense in Expense.objects.prefetch_related("payers", "splits"):
            assert sum(p.paid_cents for p in expense.payers.all()) == expense.amount_cents
            assert sum(s.owed_cents for s in expense.splits.all()) == expense.amount_cents
            assert expense.date <= calendar_today
        assert not Expense.objects.filter(created_at__gt=timezone.now()).exists()
        assert Member.objects.filter(display_name="Kim", profile=None).count() == 1
    for group in visitor.ok("GET", "groups/"):
        nets = visitor.ok("GET", f"groups/{group['id']}/balances/")["nets"]
        assert len(nets) >= 2 and sum(nets.values()) == 0
    states = {
        b["category_label"]: b["state"]
        for b in visitor.ok("GET", f"groups/{visitor.home}/budgets/status/")["rows"]
    }
    assert states["Food and drink › Groceries"] == "warning"
    assert states["Food and drink › Dining out"] == "over"
    trip = next(g for g in visitor.ok("GET", "groups/") if g["name"] == "Lisbon")
    assert trip["kind"] == "trip"
    assert visitor.ok("GET", f"groups/{trip['id']}/trip/")["start_date"] == str(
        calendar_today - datetime.timedelta(days=2)
    )


def test_a_whole_year(monkeypatch):
    monkeypatch.setattr(household, "DAYS", 365)
    visitor = Visitor()
    with schemas.inside(schemas.demos()[0].schema):
        assert 380 <= Expense.objects.count() <= 520
    assert visitor.expense("Dinner")["id"] > schemas.FIRST_ID  # the day's limit is not used up


# ---- with real commits ----


@pytest.fixture
def real_commits(transactional_db, settings):
    yield
    connection.close()
    demos.drop_all()


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_callbacks_after_a_commit_stay_in_the_demo(real_commits, world, push, monkeypatch):
    from ledger.services import notifications

    visitor = Visitor()
    demo = schemas.demos()[0].schema
    keys = {"p256dh": "p", "auth": "a"}
    PushSubscription.objects.create(profile=world.b, endpoint=ENDPOINT + "real", **keys)
    with schemas.inside(demo):
        PushSubscription.objects.create(
            profile=Member.objects.get(group_id=visitor.home, display_name="Sam").profile,
            endpoint=ENDPOINT + "demo",
            **keys,
        )
    seen, real = [], notifications.deliver

    def watched(*args, **kwargs):
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_schemas(false)")
            path = cursor.fetchone()[0]
        asked = []

        def note(execute, sql, *rest):
            asked.append(sql)
            return execute(sql, *rest)

        with connection.execute_wrapper(note):
            real(*args, **kwargs)
        seen.append((path, len(asked), [s for s in asked if "public" in s]))

    monkeypatch.setattr(notifications, "deliver", watched)
    visitor.expense("Dinner")
    group = visitor.ok("GET", f"groups/{visitor.home}/")
    me = group["my_member_id"]
    sam = next(m["id"] for m in group["members"] if m["id"] != me)
    visitor.ok(
        "POST",
        f"groups/{visitor.home}/settlements/",
        {"from_member": me, "to_member": sam, "amount_cents": 100, "date": "2026-10-01"},
    )
    assert [path for path, _, _ in seen] == [[demo], [demo]]
    assert all(asked > 0 and to_public == [] for _, asked, to_public in seen)
    assert push.calls == []

    # The same in the real app reaches Bea's device.
    client = world.login(world.a)
    body = world.expense_body(world.home, world.a)
    assert (
        client.post(f"/api/groups/{world.home.id}/expenses/", body, format="json").status_code
        == 201
    )
    assert len(push.calls) == 1 and seen[-1][0] == ["public"]


def test_a_request_is_not_one_transaction():
    """Callbacks run at the commit inside the view, before the middleware leaves the demo."""
    assert django_settings.DATABASES["default"].get("ATOMIC_REQUESTS", False) is False
    assert connection.settings_dict["ATOMIC_REQUESTS"] is False


def _path_now() -> str:
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_schema()")
        return cursor.fetchone()[0]


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_the_next_request_reads_the_real_tables(real_commits, world, monkeypatch):
    from ledger.api import views

    client = world.login(world.a)
    visitor = Visitor(client)
    name = schemas.demos()[0].schema

    def check(what: str) -> None:
        assert schemas.current() is None, what
        assert _path_now() == "public", what
        assert {g["name"] for g in client.get("/api/groups/").json()} == {"Home", "Rome"}, what

    visitor.ok("GET", "groups/")
    check("a normal answer")
    assert visitor.call("POST", "auth/logout").status_code == 403
    check("a refusal")
    assert visitor.get("groups/1/").status_code == 404
    check("a 404")
    export = visitor.get("account/export")
    assert export.status_code == 200 and not export.streaming and export.content[:2] == b"PK"
    check("an answer that is written while it is sent")

    def broken(*args, **kwargs):
        raise RuntimeError("a bug")

    with monkeypatch.context() as patched:
        patched.setattr(views, "_group_detail", broken)
        with pytest.raises(RuntimeError, match="a bug"):
            visitor.get(f"groups/{visitor.home}/")
    check("an exception")

    with schemas.inside(name):
        connection.close()
        assert _path_now() == name  # replaced in the middle, and still in the demo
    check("a new connection in the middle")

    with schemas.inside(name):
        connection.connection.close()  # broken under us
    connection.close_if_unusable_or_obsolete()
    check("a connection that broke")

    with pytest.raises(RuntimeError), schemas.inside(name), schemas.inside(name):
        pass
    check("entered twice")


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_starts_at_the_same_moment_do_not_pass_the_limit(real_commits, settings):
    settings.DEMO_PER_NETWORK = 2
    answers = []

    def tap():
        try:
            answers.append(start().status_code)
        finally:
            connection.close()

    threads = [threading.Thread(target=tap) for _ in range(4)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    assert sorted(answers) == [200, 200, 429, 429]
    assert len(schemas.demos()) == 2


def test_no_schema_name_from_outside_gets_into_sql():
    for bad in ("public; DROP", "demo_x", "demo_" + "g" * 32, "sharelo", "demo_" + "a" * 32 + "\n"):
        with pytest.raises(ValueError, match="not the schema of a demo"):
            schemas.drop(bad)
    with pytest.raises(ValueError, match="never the real tables"):
        schemas.drop("public")
