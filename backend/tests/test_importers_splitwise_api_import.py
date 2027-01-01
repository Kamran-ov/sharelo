"""Splitwise API import (046), below and around the views: the real `SplitwiseClient` behind a
stubbed `_open` (no network), so the key travels the real Authorization path; the key is
looked for everywhere it must never be; transactions, races, the migration backfill."""

import dataclasses
import datetime
import email.message
import importlib
import io
import json
import logging
import threading
import urllib.error
import urllib.parse
from decimal import Decimal

import pytest
from django.apps import apps
from django.contrib.sessions.models import Session
from django.db import connection
from django.test import RequestFactory
from django.views.debug import SafeExceptionReporterFilter

from importers.api import splitwise_api_views
from importers.splitwise import api_import, importer
from importers.splitwise import client as client_module
from importers.splitwise.client import SplitwiseClient, client_for, retry_after_seconds
from ledger.errors import LedgerError
from ledger.models import ExchangeRate, Expense, Group, ImportBatch, Member, Settlement
from ledger.services import rates as rates_service
from tests.splitwise_fakes import (
    ALICE,
    BEA,
    CARL,
    CONVERSION_ID,
    SW_GROUP_ID,
    TRIP_ID,
    MultiFakeClient,
    conversion_group,
    load,
    sw_expense,
    sw_user,
)

pytestmark = pytest.mark.django_db

KEY = "sw-live-key-0c1d2e3f4a5b6c7d8e9f"


class Splitwise:
    """Serves `MultiFakeClient`'s data by URL, the way secure.splitwise.com would."""

    def __init__(self, key: str = KEY):
        self.data = MultiFakeClient()
        self.key = key
        self.fail: dict[str, tuple[int, str | None]] = {}  # path prefix -> (status, Retry-After)
        self.on_request = None
        self.requests: list[str] = []

    def __call__(self, request) -> str:
        url = urllib.parse.urlparse(request.full_url)
        path = url.path.removeprefix("/api/v3.0/")
        query = urllib.parse.parse_qs(url.query)
        self.requests.append(path + ("?" + url.query if url.query else ""))
        if self.on_request is not None:
            self.on_request(path, query)
        for prefix, (status, retry) in self.fail.items():
            if (path + "?" + url.query).startswith(prefix):
                raise http_error(request.full_url, status, retry)
        if request.get_header("Authorization") != f"Bearer {self.key}":
            raise http_error(request.full_url, 401, None)
        d = self.data
        if path == "get_current_user":
            return json.dumps({"user": d.user})
        if path == "get_groups":
            return json.dumps({"groups": d.get_groups()})
        if path.startswith("get_group/"):
            return json.dumps({"group": d.get_group(int(path.split("/")[1]))})
        if path == "get_categories":
            return json.dumps({"categories": d.get_categories()})
        if path == "get_expenses":
            rows = d.get_expenses(int(query["group_id"][0]))
            offset, limit = int(query["offset"][0]), int(query["limit"][0])
            return json.dumps({"expenses": rows[offset : offset + limit]})
        raise AssertionError(path)


def http_error(url: str, status: int, retry: str | None) -> urllib.error.HTTPError:
    headers = email.message.Message()
    if retry is not None:
        headers["Retry-After"] = retry
    return urllib.error.HTTPError(url, status, "error", headers, io.BytesIO(b"{}"))


@pytest.fixture
def splitwise(monkeypatch):
    server = Splitwise()
    monkeypatch.setattr(client_module, "_open", server)
    return server


@pytest.fixture
def usd_rate():
    ExchangeRate.objects.create(
        date=datetime.date(2021, 8, 10), currency="USD", rate_to_eur=Decimal("1.25")
    )


def call(client, route: str, body: dict | None = None, key: str = KEY):
    return client.post(
        f"/api/splitwise/{route}/", body or {}, format="json", HTTP_X_SPLITWISE_KEY=key
    )


def casa_new() -> dict:
    return {
        "splitwise_group_id": SW_GROUP_ID,
        "target": {"new": {"name": "Casa", "currency": "EUR"}},
        "people": {str(ALICE): "me", str(BEA): "new", str(CARL): "new"},
    }


def trip_new(name: str = "Lisbon") -> dict:
    return {
        "splitwise_group_id": TRIP_ID,
        "target": {"new": {"name": name, "currency": "EUR"}},
        "people": {str(ALICE): "me", str(BEA): "new"},
    }


def written() -> tuple[int, ...]:
    return (
        Group.objects.count(),
        Member.objects.count(),
        ImportBatch.objects.count(),
        Expense.all_objects.count(),
        Settlement.all_objects.count(),
    )


# ---- Splitwise's errors ----


def test_invalid_key_is_400_with_clear_message_and_writes_nothing(world, api_a, splitwise):
    before = written()
    for route, body in (("groups", {}), ("preview", trip_new()), ("import", trip_new())):
        res = call(api_a, route, body, key="not-the-key")
        assert res.status_code == 400, res.content
        assert res.json()["code"] == "splitwise_key_invalid"
        assert "Splitwise did not accept this API key" in res.json()["detail"]
    assert written() == before


@pytest.mark.parametrize(
    ("retry", "seconds"),
    [("30", 30), ("Thu, 01 Jan 2099 00:00:00 GMT", None), (None, None), ("soon", None)],
)
def test_rate_limit_is_429_with_retry_after_and_writes_nothing(
    world, api_a, splitwise, retry, seconds
):
    splitwise.fail["get_group"] = (429, retry)
    before = written()
    res = call(api_a, "import", trip_new())
    assert res.status_code == 429, res.content
    body = res.json()
    assert body["code"] == "splitwise_rate_limited"
    if retry and retry.startswith("Thu"):
        assert body["data"]["retry_after_seconds"] > 0  # an HTTP date, converted to seconds
    else:
        assert body["data"] == {"retry_after_seconds": seconds}
    assert written() == before


def test_retry_after_http_date_is_seconds_from_now():
    now = datetime.datetime(2026, 12, 5, 12, 0, tzinfo=datetime.UTC)
    assert retry_after_seconds("Sat, 05 Dec 2026 12:01:30 GMT", now) == 90
    assert retry_after_seconds("Sat, 05 Dec 2026 11:00:00 GMT", now) == 0
    assert retry_after_seconds("120", now) == 120
    assert retry_after_seconds("", now) is None


def test_splitwise_down_is_502(world, api_a, splitwise):
    splitwise.fail["get_groups"] = (503, None)
    res = call(api_a, "groups")
    assert res.status_code == 502 and res.json()["code"] == "splitwise_unavailable"


def test_unknown_splitwise_group_is_404(world, api_a, splitwise):
    splitwise.fail["get_group"] = (404, None)
    res = call(api_a, "stats", {"splitwise_group_id": 999})
    assert res.status_code == 404 and res.json()["code"] == "splitwise_group_not_found"


def test_splitwise_403_is_502_forbidden(world, api_a, splitwise):
    """048: a refusal on the user call is Splitwise's block, never "group not found"; the
    paired success is test_unknown_splitwise_group_is_404 (404 on a group call)."""
    splitwise.fail["get_current_user"] = (403, None)
    res = call(api_a, "groups")
    assert res.status_code == 502 and res.json()["code"] == "splitwise_forbidden"
    assert res.json()["detail"].endswith("Splitwise refused the request (403)")


def test_network_error_is_502(world, api_a, monkeypatch):
    def down(request):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(client_module, "_open", down)
    res = call(api_a, "groups")
    assert res.status_code == 502 and res.json()["code"] == "splitwise_unavailable"


# ---- the key is never kept ----


def _text_columns() -> list[tuple[str, str]]:
    with connection.cursor() as cur:
        cur.execute(
            """SELECT table_name, column_name FROM information_schema.columns
               WHERE table_schema = 'public'
                 AND data_type IN ('text', 'character varying', 'json', 'jsonb')"""
        )
        return cur.fetchall()


def _db_hits(needle: str) -> list[str]:
    hits = []
    with connection.cursor() as cur:
        for table, column in _text_columns():
            cur.execute(
                f'SELECT count(*) FROM "{table}" WHERE "{column}"::text LIKE %s',  # noqa: S608
                [f"%{needle}%"],
            )
            if cur.fetchone()[0]:
                hits.append(f"{table}.{column}")
    for session in Session.objects.all():
        if needle in json.dumps(session.get_decoded()):
            hits.append(f"django_session {session.session_key}")
    return hits


def _assert_key_nowhere(key: str, responses, caplog) -> None:
    assert _text_columns(), "the scan must see the schema"
    assert _db_hits(key) == []
    assert key not in caplog.text
    for res in responses:
        assert key.encode() not in res.content
        assert all(key not in str(v) for v in res.headers.values())


def test_key_never_reaches_db_logs_or_responses_after_full_import(
    world, api_a, splitwise, usd_rate, caplog
):
    caplog.set_level(logging.DEBUG)
    responses = [
        call(api_a, "groups"),
        call(api_a, "stats", {"splitwise_group_id": SW_GROUP_ID}),
        call(api_a, "preview", casa_new()),
        call(api_a, "import", casa_new()),
    ]
    assert [r.status_code for r in responses] == [200, 200, 200, 201]
    assert Expense.objects.filter(source="splitwise").count() > 0
    _assert_key_nowhere(KEY, responses, caplog)


def test_key_never_reaches_db_logs_or_responses_after_failed_import(
    world, api_a, splitwise, caplog
):
    caplog.set_level(logging.DEBUG)
    wrong = "sw-wrong-key-aa11bb22cc33dd44"
    responses = [call(api_a, "import", trip_new(), key=wrong)]
    # And a refusal with the right key: no USD rate, so the Casa import stops on its rows.
    responses.append(call(api_a, "import", casa_new()))
    assert [r.status_code for r in responses] == [400, 400]
    _assert_key_nowhere(wrong, responses, caplog)
    _assert_key_nowhere(KEY, responses, caplog)


def test_error_report_masks_the_key_header():
    request = RequestFactory().post("/api/splitwise/import/", HTTP_X_SPLITWISE_KEY=KEY)
    meta = SafeExceptionReporterFilter().get_safe_request_meta(request)
    assert meta["HTTP_X_SPLITWISE_KEY"] != KEY
    assert KEY not in str(meta)


def test_client_repr_hides_key():
    assert KEY not in repr(SplitwiseClient(KEY))
    assert repr(SplitwiseClient(KEY)) == "SplitwiseClient(<key hidden>)"


def test_client_for_is_real_outside_e2e(settings):
    settings.E2E = False
    assert type(client_for(KEY)) is SplitwiseClient


def test_client_for_is_fake_under_e2e(settings):
    settings.E2E = True
    client = client_for("e2e-good")
    assert type(client).__name__ == "E2EFakeClient"
    # 049 added "Hanoi" to the E2E fixture (its VND row drives the manual-rate journey), 051
    # "Sofia" (a currency conversion behind the preview's "Why it differs").
    assert [g["name"] for g in client.get_groups()] == [
        "Non-group expenses",
        "Casa",
        "Lisbon trip",
        "Hanoi",
        "Sofia",
    ]
    with pytest.raises(LedgerError) as err:
        client_for("e2e-bad").get_groups()
    assert err.value.code == "splitwise_key_invalid"
    with pytest.raises(LedgerError) as err:
        client_for("e2e-busy").get_groups()
    assert err.value.data == {"retry_after_seconds": 60}


def test_e2e_fixture_groups_import_with_matching_balances(world, settings):
    """The recorded e2e data must itself pass the check the e2e journey relies on."""
    settings.E2E = True
    for sw_id, people in (
        (7100, {"9001": "me", "9002": "new"}),
        (7200, None),
        (7400, {"9001": "me", "9002": "new"}),
    ):
        people = people or {"9001": "me", "9002": "new", "9003": "new"}
        pre = api_import.preview(
            client_for("e2e-good"),
            world.a,
            sw_id,
            {"new": {"name": f"g{sw_id}", "currency": "EUR"}},
            people,
        )
        assert pre.can_import, pre.refusal


# ---- transactions ----


@pytest.mark.serial  # needs a committed database: inside a test transaction every call is atomic
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_import_fetches_splitwise_before_opening_a_transaction(world, api_a, splitwise):
    seen: list[bool] = []
    splitwise.on_request = lambda path, query: seen.append(connection.in_atomic_block)
    res = call(api_a, "import", trip_new())
    assert res.status_code == 201, res.content
    assert seen and not any(seen), "a Splitwise request ran inside a transaction"


def test_rate_limit_midway_through_paging_writes_nothing(world, api_a, splitwise, monkeypatch):
    monkeypatch.setattr(client_module, "PAGE_SIZE", 3)
    splitwise.fail["get_expenses?group_id=555&limit=3&offset=3"] = (429, "10")
    before = written()
    res = call(api_a, "import", casa_new())
    assert res.status_code == 429, res.content
    assert written() == before
    assert any("offset=0" in r for r in splitwise.requests)  # page 1 was read


def test_failed_write_check_rolls_back_the_new_group(world, api_a, splitwise, monkeypatch):
    real = importer.balance_rows

    def broken(*args, **kw):
        # As if the rows written differed from the rows checked before writing.
        return [dataclasses.replace(r, status="diff") for r in real(*args, **kw)]

    monkeypatch.setattr(importer, "balance_rows", broken)
    before = written()
    res = call(api_a, "import", trip_new())
    assert res.status_code == 400 and res.json()["code"] == "import_write_mismatch"
    assert written() == before


def test_temporary_ids_give_the_same_cent_rounding_as_real_ids(world, api_a, splitwise, usd_rate):
    """The USD row (10.00 USD -> 8.00 EUR over three people) leaves a cent that goes to the
    lowest member id: preview's temporary ids must hand it to the same person."""
    pre = call(api_a, "preview", casa_new()).json()
    planned = {b["name"]: b["ours_cents"] for b in pre["balances"] if b["currency"] == "USD"}
    out = call(api_a, "import", casa_new()).json()
    group = Group.objects.get(pk=out["group_id"])
    names = dict(Member.objects.filter(group=group).values_list("id", "display_name"))
    actual = {names[m]: c for m, c in importer._imported_nets(group, ["8"]).items()}
    assert actual == {n: c for n, c in planned.items() if c}
    assert sum(actual.values()) == 0 and len(set(map(abs, actual.values()))) > 1


@pytest.mark.serial  # two threads, each its own connection, on a committed database
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_concurrent_import_of_same_group_is_one_success(world, splitwise):
    clients = [world.login(world.a), world.login(world.a)]
    barrier = threading.Barrier(2)
    outcomes: list = []

    def worker(c, name):
        try:
            barrier.wait(timeout=10)
            res = call(c, "import", trip_new(name))
            outcomes.append((res.status_code, res.json().get("code")))
        except Exception as exc:  # surfaced in the assertion, not lost in the thread
            outcomes.append(("crashed", repr(exc)))
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(c, f"L{i}")) for i, c in enumerate(clients)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    ok = [o for o in outcomes if o[0] == 201]
    lost = [o for o in outcomes if o[0] != 201]
    assert len(ok) == 1, outcomes
    assert lost[0] in [(409, "import_conflict"), (400, "rows_in_other_group")], outcomes
    assert Group.objects.filter(name__in=["L0", "L1"]).count() == 1
    assert Expense.objects.filter(source="splitwise").count() == 2


# ---- client ----


def test_get_groups_reads_groups(splitwise):
    groups = SplitwiseClient(KEY).get_groups()
    assert [g["id"] for g in groups] == [0, SW_GROUP_ID, TRIP_ID]


def test_http_401_is_key_invalid(splitwise):
    with pytest.raises(LedgerError) as err:
        SplitwiseClient("nope").get_current_user()
    assert err.value.code == "splitwise_key_invalid"
    assert err.value.__cause__ is None and err.value.__suppress_context__


def test_http_429_carries_retry_after(splitwise):
    splitwise.fail["get_current_user"] = (429, "42")
    with pytest.raises(LedgerError) as err:
        SplitwiseClient(KEY).get_current_user()
    assert (err.value.code, err.value.data) == (
        "splitwise_rate_limited",
        {"retry_after_seconds": 42},
    )


@pytest.mark.parametrize("status", [400, 500, 503])
def test_other_http_errors_are_unavailable(splitwise, status):
    splitwise.fail["get_current_user"] = (status, None)
    with pytest.raises(LedgerError) as err:
        SplitwiseClient(KEY).get_current_user()
    assert err.value.code == "splitwise_unavailable"
    assert KEY not in str(err.value)


# ---- migration ledger 0015 ----


def _backfill():
    return importlib.import_module("ledger.migrations.0015_importbatch_splitwise_group_id").backfill


def test_backfill_reads_splitwise_group_id_from_label(world):
    batch = ImportBatch.objects.create(
        group=world.home, source="splitwise", label=f"splitwise group {SW_GROUP_ID} Casa"
    )
    _backfill()(apps, None)
    batch.refresh_from_db()
    assert batch.splitwise_group_id == SW_GROUP_ID


def test_backfill_ignores_other_labels_and_sources(world):
    csv = ImportBatch.objects.create(
        group=world.home, source="splitwise", label="splitwise csv home.csv"
    )
    bank = ImportBatch.objects.create(
        group=world.home, source="revolut", label="splitwise group 7 x"
    )
    _backfill()(apps, None)
    for batch in (csv, bank):
        batch.refresh_from_db()
        assert batch.splitwise_group_id is None


def test_command_import_records_the_splitwise_group(world, monkeypatch):
    group = Group.objects.create(name="Casa", currency="EUR")
    a, b, c = (Member.objects.create(group=group, display_name=n) for n in ("A", "B", "C"))
    ExchangeRate.objects.create(
        date=datetime.date(2021, 8, 10), currency="USD", rate_to_eur=Decimal("1.25")
    )
    fake = MultiFakeClient()
    result = importer.import_group(
        fake,
        splitwise_group_id=SW_GROUP_ID,
        group=group,
        user_map={ALICE: a.pk, BEA: b.pk, CARL: c.pk},
        dry_run=False,
    )
    assert result.batch.splitwise_group_id == SW_GROUP_ID
    assert load("group.json")["group"]["id"] == SW_GROUP_ID


# ---- the commands (019/026) with the new error codes (result review 046 point 2) ----


@pytest.mark.parametrize("command", ["import_splitwise", "check_splitwise"])
@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "splitwise_key_invalid"),
        (403, "splitwise_forbidden"),
        (429, "splitwise_rate_limited"),
        (503, "splitwise_unavailable"),
    ],
)
def test_command_stops_before_writing_on_splitwise_error(
    world, splitwise, monkeypatch, command, status, code
):
    """No pre-046 test asserted `splitwise_http`, so nothing was re-aimed; this guards the
    property plan 046 §2 names: a Splitwise failure stops either command before anything is
    written, and the message carries the new code."""
    from django.core.management import call_command
    from django.core.management.base import CommandError

    group = Group.objects.create(name="Casa", currency="EUR")
    a, b, c = (Member.objects.create(group=group, display_name=n) for n in ("A", "B", "C"))
    monkeypatch.setenv("SPLITWISE_API_KEY", KEY)
    splitwise.fail["get_group"] = (status, "5")
    before = written()
    with pytest.raises(CommandError) as err:
        call_command(
            command,
            f"--group={SW_GROUP_ID}",
            f"--into={group.pk}",
            f"--map={ALICE}={a.pk}",
            f"--map={BEA}={b.pk}",
            f"--map={CARL}={c.pk}",
            stdout=io.StringIO(),
        )
    assert code in str(err.value)
    assert KEY not in str(err.value)
    assert written() == before


# ---- why a foreign balance differs (051 §3) ----

CONV_PEOPLE = {str(ALICE): "me", str(BEA): "new"}


def conv_preview(profile, group_data, target=None, people=None) -> api_import.Preview:
    client = MultiFakeClient({CONVERSION_ID: group_data})
    return api_import.preview(
        client,
        profile,
        CONVERSION_ID,
        target or {"new": {"name": "Home SW", "currency": "EUR"}},
        people or CONV_PEOPLE,
    )


def line(pre: api_import.Preview, currency: str, name: str) -> dict:
    body = splitwise_api_views.preview_body(pre)
    return next(b for b in body["balances"] if b["currency"] == currency and b["name"] == name)


def x_rate(currency: str, day: datetime.date) -> Decimal:
    return rates_service.rate(day, currency, "EUR")


def assert_identities(b: dict, rate: Decimal) -> None:
    """`rate` is X -> EUR on the latest day of an X row; recomputed here, not read back."""
    e = b["explain"]
    listed = sum(r["x_cents"] for r in e["rows"] if r["x_cents"] is not None)
    assert listed + e["unexplained_cents"] == e["in_currency_cents"]
    ref_in = rates_service.convert_with_rate(e["in_currency_cents"], rate)
    assert e["shown_diff_cents"] == e["rates_cents"] - ref_in
    shown = b["ours_cents"] - rates_service.convert_with_rate(b["splitwise_cents"], rate)
    assert e["shown_diff_cents"] == shown


def test_preview_lists_the_rows_behind_a_foreign_balance_difference(world):
    pre = conv_preview(world.a, conversion_group())
    b = line(pre, "BGN", "Ann")
    assert (b["splitwise_cents"], b["currency"]) == (0, "BGN")
    assert (b["ours_cents"], b["ours_currency"]) == (-620, "EUR")
    e = b["explain"]
    assert e["shown_diff_cents"] == -620
    assert e["in_currency_cents"] == 1213
    assert e["rows"] == [
        {
            "sw_id": 9103,
            "date": datetime.date(2026, 3, 12),
            "description": "Converted 12.13 BGN to 6.20 EUR",
            "currency_code": "EUR",
            "cost_cents": 620,
            "own_cents": -620,
            "x_cents": None,
            "why": "conversion",
            "held_by": None,
        }
    ]
    assert e["unexplained_cents"] == 1213
    assert e["rates_cents"] == 0
    assert_identities(b, x_rate("BGN", datetime.date(2026, 3, 11)))
    # The group-currency line is compared as before and carries no explanation.
    eur = line(pre, "EUR", "Ann")
    assert (eur["status"], eur["explain"], eur["ours_currency"]) == ("ok", None, "EUR")


def test_preview_lists_conversions_already_held_by_the_target(world):
    group_data = conversion_group()
    first = api_import.import_group(
        MultiFakeClient({CONVERSION_ID: group_data}),
        world.a,
        CONVERSION_ID,
        {"new": {"name": "Home SW", "currency": "EUR"}},
        CONV_PEOPLE,
    )
    sw_group, rows = group_data
    rows.append(
        sw_expense(
            9105,
            "10.00",
            [sw_user(ALICE, "10.00", "5.00"), sw_user(BEA, "0", "5.00")],
            date="2026-03-20T10:00:00Z",
        )
    )
    sw_group["members"][0]["balance"][0]["amount"] = "0.01"
    sw_group["members"][1]["balance"][0]["amount"] = "-0.01"
    bea = Member.objects.get(group=first.group, display_name="Bea Bianchi")
    pre = conv_preview(
        world.a,
        (sw_group, rows),
        target={"group_id": first.group.pk},
        people={str(ALICE): "me", str(BEA): bea.pk},
    )
    assert [r.sw_id for r in pre.to_create] == [9105]  # the conversion row is held, not pending
    e = line(pre, "BGN", "Ann")["explain"]
    assert [(r["sw_id"], r["why"], r["x_cents"]) for r in e["rows"]] == [(9103, "conversion", None)]
    assert (e["in_currency_cents"], e["unexplained_cents"], e["rates_cents"]) == (1213, 1213, 0)


def test_preview_listed_rows_cover_part_and_the_rest_is_unexplained(world):
    from ledger.services.expenses import create_expense

    held = sw_expense(
        9104,
        "6.00",
        [sw_user(ALICE, "6.00", "3.00"), sw_user(BEA, "0", "3.00")],
        currency_code="BGN",
        date="2026-03-13T10:00:00Z",
        description="Taxi Varna",
    )
    a, b = world.member(world.a, world.rome), world.member(world.b, world.rome)
    create_expense(
        world.rome,
        description="Taxi Varna",
        amount_cents=307,
        currency="EUR",
        date=datetime.date(2026, 3, 13),
        category=world.groceries,
        payers={a.pk: 307},
        splits={a.pk: 154, b.pk: 153},
        split_type="exact",
        source="splitwise",
        external_id="9104",
    )
    pre = conv_preview(world.a, conversion_group(extra=[held]))
    assert pre.refusal_code == "rows_in_other_group"  # still explained alongside the refusal
    bl = line(pre, "BGN", "Ann")
    e = bl["explain"]
    assert [(r["sw_id"], r["why"], r["x_cents"]) for r in e["rows"]] == [
        (9103, "conversion", None),
        (9104, "held_elsewhere", 300),
    ]
    assert e["rows"][1]["held_by"] == {"group_id": world.rome.pk, "name": "Rome"}
    assert e["in_currency_cents"] == 1213
    assert e["unexplained_cents"] == 913
    assert e["rates_cents"] == 0
    assert_identities(bl, x_rate("BGN", datetime.date(2026, 3, 13)))


def test_preview_lists_nothing_when_a_foreign_balance_agrees_in_its_own_currency(world):
    # Splitwise's BGN balance equals the BGN rows; the conversion row exists but explains nothing.
    group_data = conversion_group(bgn_balances=("-12.13", "12.13"))
    pre = conv_preview(world.a, group_data)
    for name in ("Ann", "Bea Bianchi"):
        b = line(pre, "BGN", name)
        assert b["status"] == "not_compared"
        assert b["ours_cents"] == rates_service.convert_with_rate(
            b["splitwise_cents"], x_rate("BGN", datetime.date(2026, 3, 11))
        )
        assert b["explain"] is None


def test_preview_puts_the_difference_on_unexplained_when_no_row_is_listed(world):
    pre = conv_preview(world.a, conversion_group(conversion=False))
    b = line(pre, "BGN", "Ann")
    e = b["explain"]
    assert e["rows"] == []
    assert (e["shown_diff_cents"], e["in_currency_cents"]) == (-620, 1213)
    assert e["unexplained_cents"] == 1213
    assert e["rates_cents"] == 0
    assert_identities(b, x_rate("BGN", datetime.date(2026, 3, 11)))


def test_deleted_and_zero_cost_rows_are_never_listed(world):
    deleted = sw_expense(
        9106,
        "20.00",
        [sw_user(ALICE, "20.00", "10.00"), sw_user(BEA, "0", "10.00")],
        currency_code="BGN",
        date="2026-03-14T10:00:00Z",
        deleted_at="2026-03-15T10:00:00Z",
    )
    zero = sw_expense(
        9107,
        "0.00",
        [sw_user(ALICE, "0.00", "0.00"), sw_user(BEA, "0.00", "0.00")],
        currency_code="BGN",
        date="2026-03-14T10:00:00Z",
    )
    deleted_conversion = sw_expense(
        9108,
        "6.20",
        [sw_user(BEA, "6.20", "0.00"), sw_user(ALICE, "0", "6.20")],
        date="2026-03-16T10:00:00Z",
        creation_method="conversion",
        deleted_at="2026-03-17T10:00:00Z",
    )
    pre = conv_preview(world.a, conversion_group(extra=[deleted, zero, deleted_conversion]))
    b = line(pre, "BGN", "Ann")
    e = b["explain"]
    assert [r["sw_id"] for r in e["rows"]] == [9103]
    assert (e["in_currency_cents"], e["unexplained_cents"], e["rates_cents"]) == (1213, 1213, 0)
    assert_identities(b, x_rate("BGN", datetime.date(2026, 3, 11)))


def test_preview_rates_line_carries_per_row_conversion_rounding(world):
    """USD floats: two rows at 1.25 and 1.10 USD per EUR. Splitwise agrees in USD, so the whole
    shown difference is rates and rounding (each row at its own day vs the latest day)."""
    for day, rate in ((datetime.date(2026, 3, 10), "1.25"), (datetime.date(2026, 3, 11), "1.10")):
        ExchangeRate.objects.create(date=day, currency="USD", rate_to_eur=Decimal(rate))
    group = {
        "id": CONVERSION_ID,
        "name": "Trip",
        "members": [
            {"id": ALICE, "first_name": "Alice", "last_name": "Rossi",
             "balance": [{"currency_code": "USD", "amount": "-20.02"}]},
            {"id": BEA, "first_name": "Bea", "last_name": "Bianchi",
             "balance": [{"currency_code": "USD", "amount": "20.02"}]},
        ],
    }  # fmt: skip
    rows = [
        sw_expense(
            9201 + i,
            "10.01",
            [sw_user(BEA, "10.01", "0.00"), sw_user(ALICE, "0", "10.01")],
            currency_code="USD",
            date=f"2026-03-1{i}T10:00:00Z",
        )
        for i in range(2)
    ]
    pre = conv_preview(world.a, (group, rows))
    b = line(pre, "USD", "Ann")
    assert (b["splitwise_cents"], b["ours_cents"]) == (-2002, -801 - 910)
    e = b["explain"]
    assert e["shown_diff_cents"] == -1711 - (-1820)
    assert (e["in_currency_cents"], e["unexplained_cents"], e["rows"]) == (0, 0, [])
    assert e["rates_cents"] == 109
    assert_identities(b, x_rate("USD", datetime.date(2026, 3, 11)))


def test_foreign_balance_explanation_never_refuses_the_import(world, api_a, monkeypatch):
    client = MultiFakeClient({CONVERSION_ID: conversion_group()})
    monkeypatch.setattr(splitwise_api_views, "_client", lambda request: client)
    body = {
        "splitwise_group_id": CONVERSION_ID,
        "target": {"new": {"name": "Home SW", "currency": "EUR"}},
        "people": CONV_PEOPLE,
    }
    pre = call(api_a, "preview", body).json()
    assert pre["can_import"] and pre["refusal_code"] is None
    assert any(b["explain"] for b in pre["balances"])
    res = call(api_a, "import", body)
    assert res.status_code == 201, res.content
    assert res.json()["created_expenses"] == 3


def test_e2e_fixture_conversion_group_explains_its_bgn_line(world, settings):
    """The E2E "Sofia" group gives the e2e journey the K3 numbers on Ann's BGN line."""
    settings.E2E = True
    pre = api_import.preview(
        client_for("e2e-good"),
        world.a,
        7400,
        {"new": {"name": "Sofia", "currency": "EUR"}},
        {"9001": "me", "9002": "new"},
    )
    e = line(pre, "BGN", "Ann")["explain"]
    assert [(r["sw_id"], r["why"]) for r in e["rows"]] == [(74003, "conversion")]
    assert (e["shown_diff_cents"], e["in_currency_cents"], e["unexplained_cents"]) == (
        -620,
        1213,
        1213,
    )
    assert e["rates_cents"] == 0
