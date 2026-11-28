import datetime
import io
import json
from decimal import Decimal

import pytest
from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connection, transaction

from importers.splitwise import check, importer
from importers.splitwise.client import SplitwiseClient
from ledger.models import Category, ExchangeRate, Expense, Group, ImportBatch, Member, Settlement
from ledger.services.expenses import create_expense
from tests.splitwise_fakes import ALICE, BEA, CARL, SW_GROUP_ID, FakeClient, sw_expense, sw_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def casa():
    group = Group.objects.create(name="Casa", currency="EUR")
    a, b, c = (Member.objects.create(group=group, display_name=n) for n in ("Alice", "Bea", "Carl"))
    return group, a, b, c


@pytest.fixture
def usd_rate():
    ExchangeRate.objects.create(
        date=datetime.date(2021, 8, 10), currency="USD", rate_to_eur=Decimal("1.25")
    )


@pytest.fixture
def fake(monkeypatch):
    holder = {"client": FakeClient()}
    monkeypatch.setattr(SplitwiseClient, "from_env", classmethod(lambda cls: holder["client"]))
    return holder


def map_args(a, b, c) -> list[str]:
    return [f"--map={ALICE}={a.pk}", f"--map={BEA}={b.pk}", f"--map={CARL}={c.pk}"]


def user_map(a, b, c) -> dict[int, int]:
    return {ALICE: a.pk, BEA: b.pk, CARL: c.pk}


def command(name, group, members, *extra) -> str:
    out = io.StringIO()
    call_command(
        name,
        f"--group={SW_GROUP_ID}",
        f"--into={group.pk}",
        *map_args(*members),
        *extra,
        stdout=out,
    )
    return out.getvalue()


def run_check(group, members, *extra) -> str:
    return command("check_splitwise", group, members, *extra)


def run_check_diff(group, members, *extra) -> tuple[str, str]:
    out = io.StringIO()
    with pytest.raises(CommandError) as err:
        call_command(
            "check_splitwise",
            f"--group={SW_GROUP_ID}",
            f"--into={group.pk}",
            *map_args(*members),
            *extra,
            stdout=out,
        )
    return out.getvalue(), str(err.value)


def table(out: str) -> dict[str, str]:
    """'section key' -> the rest of the line, for the table rows."""
    rows = {}
    for line in out.splitlines():
        if line.split(" ", 1)[0] in ("count", "balance", "year", "category"):
            section, rest = line.split(" ", 1)
            key, _, values = rest.strip().partition("  splitwise ")
            rows[f"{section} {key.strip()}"] = "splitwise " + " ".join(values.split())
    return rows


def all_counts() -> dict[str, int]:
    out = {}
    for app in ("ledger", "importers", "accounts", "auth"):
        for model in apps.get_app_config(app).get_models():
            manager = getattr(model, "all_objects", model._default_manager)
            out[model._meta.label] = manager.count()
    return out


def import_all(group, members) -> None:
    command("import_splitwise", group, members)


def without(client: FakeClient, sw_id: int) -> FakeClient:
    client.expenses = [r for r in client.expenses if r["id"] != sw_id]
    return client


# ---- the KEY pair ----


def test_check_after_full_import_is_all_ok_and_exits_zero(casa, usd_rate, fake):
    group, a, b, c = casa
    import_all(group, (a, b, c))
    out = run_check(group, (a, b, c))
    rows = table(out)
    assert rows["count expenses"] == "splitwise 8 ours 8 OK"
    assert rows["count payments"] == "splitwise 1 ours 1 OK"
    assert rows["balance EUR Alice"] == (
        "splitwise +260.67 ours +260.66 OK (cent adjustment, sw ids 5)"
    )
    assert rows["balance EUR Bea"] == "splitwise +87.67 ours +87.67 OK"
    assert rows["balance EUR Carl"] == "splitwise -348.33 ours -348.33 OK"
    assert rows["balance USD Alice"] == "splitwise -3.34 ours -2.68 INFO not compared"
    assert rows["year 2021 EUR"] == "splitwise 1132.00 ours 1132.00 OK"
    assert rows["year 2021 USD"] == "splitwise 10.00 ours 10.00 OK"
    assert rows["category Food and drink › Groceries EUR"] == "splitwise 30.00 ours 30.00 OK"
    assert rows["category Uncategorized › General EUR"] == "splitwise 9.00 ours 9.00 OK"
    assert not [k for k, v in rows.items() if "DIFF" in v]
    assert "only in Splitwise: -" in out and "only ours: -" in out
    assert out.rstrip().endswith("Check: 0 DIFF")


def test_check_with_one_expense_missing_reports_diff_on_count_year_and_balance_and_exits_one(
    casa, usd_rate, fake
):
    group, a, b, c = casa
    # Setup: import without id 1 (30.00 EUR, Alice paid, three ways). Splitwise's balances
    # still include it, so the import prints ✗ lines but completes and commits.
    fake["client"] = without(FakeClient(), 1)
    import_out = command("import_splitwise", group, (a, b, c))
    assert "Balance check: 3 ✗" in import_out
    assert Expense.objects.filter(group=group, source="splitwise").count() == 7
    assert Settlement.objects.filter(group=group, source="splitwise").count() == 1
    assert ImportBatch.objects.count() == 1

    fake["client"] = FakeClient()
    out = io.StringIO()
    error = None
    try:
        call_command(
            "check_splitwise",
            f"--group={SW_GROUP_ID}",
            f"--into={group.pk}",
            *map_args(a, b, c),
            stdout=out,
        )
    except CommandError as exc:
        error = exc
    rows = table(out.getvalue())
    assert rows["count expenses"] == "splitwise 8 ours 7 DIFF"
    assert rows["year 2021 EUR"] == "splitwise 1132.00 ours 1102.00 DIFF"
    assert rows["balance EUR Alice"] == "splitwise +260.67 ours +240.66 DIFF"
    assert rows["balance EUR Bea"] == "splitwise +87.67 ours +97.67 DIFF"
    assert rows["balance EUR Carl"] == "splitwise -348.33 ours -338.33 DIFF"
    assert rows["category Food and drink › Groceries EUR"] == "splitwise 30.00 ours 0.00 DIFF"
    assert "only in Splitwise: 1" in out.getvalue()
    diff_keys = {k for k, v in rows.items() if v.endswith("DIFF")}
    assert diff_keys == {
        "count expenses",
        "year 2021 EUR",
        "balance EUR Alice",
        "balance EUR Bea",
        "balance EUR Carl",
        "category Food and drink › Groceries EUR",
    }
    # Last, so that a DIFF total that is not summed fails here and nowhere earlier.
    assert isinstance(error, CommandError) and str(error) == "6 DIFF"
    assert out.getvalue().rstrip().endswith("Check: 6 DIFF")


# ---- read-only ----


def test_check_writes_nothing(casa, usd_rate, fake):
    group, a, b, c = casa
    import_all(group, (a, b, c))
    before = all_counts()
    run_check(group, (a, b, c))
    run_check(group, (a, b, c), "--json")
    assert all_counts() == before

    Expense.objects.filter(external_id="1").update(deleted_at=datetime.datetime.now(datetime.UTC))
    before = all_counts()
    run_check_diff(group, (a, b, c))
    assert all_counts() == before


def _imported_casa():
    group = Group.objects.create(name="Casa", currency="EUR")
    a, b, c = (Member.objects.create(group=group, display_name=n) for n in ("Alice", "Bea", "Carl"))
    ExchangeRate.objects.create(
        date=datetime.date(2021, 8, 10), currency="USD", rate_to_eur=Decimal("1.25")
    )
    import_all(group, (a, b, c))
    return group, a, b, c


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_check_runs_in_a_read_only_transaction(fake, monkeypatch):
    group, a, b, c = _imported_casa()
    assert not connection.in_atomic_block
    real = check.prepare

    def writes_first(*args, **kwargs):
        ImportBatch.objects.create(group=group, source="splitwise", label="sneaked in")
        return real(*args, **kwargs)

    monkeypatch.setattr(check, "prepare", writes_first)
    with pytest.raises(DatabaseError, match="read-only transaction"):
        check.check_group(
            fake["client"], splitwise_group_id=SW_GROUP_ID, group=group, user_map=user_map(a, b, c)
        )
    assert not ImportBatch.objects.filter(label="sneaked in").exists()


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_writes_succeed_after_check_returns(fake):
    group, a, b, c = _imported_casa()
    assert not connection.in_atomic_block
    report = check.check_group(
        fake["client"], splitwise_group_id=SW_GROUP_ID, group=group, user_map=user_map(a, b, c)
    )
    assert report.diffs == 0
    expense = create_expense(
        group,
        description="after the check",
        amount_cents=300,
        currency="EUR",
        date=datetime.date(2026, 11, 1),
        category=Category.objects.get(name="Groceries"),
        payers={a.pk: 300},
        splits={a.pk: 100, b.pk: 100, c.pk: 100},
        split_type="equal",
    )
    assert Expense.objects.filter(pk=expense.pk, description="after the check").exists()


def test_callers_transaction_stays_writable_after_nested_check(casa, usd_rate, fake):
    group, a, b, c = casa
    import_all(group, (a, b, c))
    with transaction.atomic():
        report = check.check_group(
            fake["client"],
            splitwise_group_id=SW_GROUP_ID,
            group=group,
            user_map=user_map(a, b, c),
        )
        assert report.diffs == 0
        with connection.cursor() as cursor:
            cursor.execute("SHOW transaction_read_only")
            assert cursor.fetchone()[0] == "off"
        batch = ImportBatch.objects.create(group=group, source="splitwise", label="caller write")
    assert ImportBatch.objects.filter(pk=batch.pk).exists()


# ---- json ----


def test_check_json_has_the_same_lines_and_exit_code(casa, usd_rate, fake):
    group, a, b, c = casa
    import_all(group, (a, b, c))
    body = json.loads(run_check(group, (a, b, c), "--json"))
    assert body["diffs"] == 0 and body["splitwise_group"] == SW_GROUP_ID
    assert body["group"] == group.pk
    assert body["skipped"] == {"deleted": 1, "zero_cost": 0}
    by_key = {f"{x['section']} {x['key']}": x for x in body["lines"]}
    assert set(by_key) == set(table(run_check(group, (a, b, c))))
    assert by_key["year 2021 EUR"] == {
        "section": "year",
        "key": "2021 EUR",
        "splitwise": 113200,
        "ours": 113200,
        "unit": "cents",
        "status": "ok",
        "note": "",
    }
    assert by_key["count expenses"]["unit"] == "count"
    assert by_key["balance EUR Alice"]["status"] == "ok_adjusted"
    assert by_key["balance USD Bea"]["status"] == "not_compared"

    Expense.objects.filter(external_id="1").update(deleted_at=datetime.datetime.now(datetime.UTC))
    out, error = run_check_diff(group, (a, b, c), "--json")
    body = json.loads(out)
    assert body["only_in_splitwise"] == [1] and body["diffs"] == 6
    assert error == "6 DIFF"
    statuses = {f"{x['section']} {x['key']}": x["status"] for x in body["lines"]}
    assert statuses["count expenses"] == "diff" and statuses["count payments"] == "ok"


# ---- what each DIFF points at ----


def test_check_reports_soft_deleted_imported_expense_as_only_in_splitwise(casa, usd_rate, fake):
    group, a, b, c = casa
    import_all(group, (a, b, c))
    Expense.objects.filter(external_id="2").update(deleted_at=datetime.datetime.now(datetime.UTC))
    out, error = run_check_diff(group, (a, b, c))
    assert "only in Splitwise: 2" in out and "only ours: -" in out
    assert table(out)["count expenses"] == "splitwise 8 ours 7 DIFF"
    assert error.endswith("DIFF")


def test_check_reports_row_deleted_in_splitwise_after_import_as_only_ours(casa, usd_rate, fake):
    group, a, b, c = casa
    fake["client"] = FakeClient(
        extra_expenses=[
            sw_expense(11, "4.00", [sw_user(BEA, "4.00", "0"), sw_user(CARL, "0", "4.00")])
        ]
    )
    import_all(group, (a, b, c))
    gone = FakeClient(
        extra_expenses=[
            sw_expense(
                11,
                "4.00",
                [sw_user(BEA, "4.00", "0"), sw_user(CARL, "0", "4.00")],
                deleted_at="2021-08-01T00:00:00Z",
            )
        ]
    )
    fake["client"] = gone
    out, _ = run_check_diff(group, (a, b, c))
    rows = table(out)
    assert "only ours: 11" in out and "only in Splitwise: -" in out
    assert rows["count expenses"] == "splitwise 8 ours 9 DIFF"
    assert rows["year 2021 EUR"] == "splitwise 1132.00 ours 1136.00 DIFF"
    assert "deleted 2" in out


def test_check_category_change_in_our_app_is_a_category_diff_only(casa, usd_rate, fake):
    group, a, b, c = casa
    import_all(group, (a, b, c))
    Expense.objects.filter(external_id="1").update(category=Category.objects.get(name="Taxi"))
    out, error = run_check_diff(group, (a, b, c))
    diffs = {k for k, v in table(out).items() if v.endswith("DIFF")}
    assert diffs == {
        "category Food and drink › Groceries EUR",
        "category Transportation › Taxi EUR",
    }
    assert error == "2 DIFF"


def test_check_foreign_balance_is_listed_but_never_a_diff(casa, usd_rate, fake):
    group, a, b, c = casa
    import_all(group, (a, b, c))
    sw_group = FakeClient().group
    for m in sw_group["members"]:
        m["balance"] = [
            x if x["currency_code"] == "EUR" else {**x, "amount": "99.99"} for x in m["balance"]
        ]
    fake["client"] = FakeClient(group=sw_group)
    rows = table(run_check(group, (a, b, c)))
    assert rows["balance USD Bea"] == "splitwise +99.99 ours +5.34 INFO not compared"

    # USD totals are in the original currency, so they are compared exactly.
    Expense.objects.filter(external_id="8").update(original_amount_cents=1001)
    out, _ = run_check_diff(group, (a, b, c))
    rows = table(out)
    assert rows["year 2021 USD"] == "splitwise 10.00 ours 10.01 DIFF"
    assert rows["category Transportation › Hotel USD"] == "splitwise 10.00 ours 10.01 DIFF"
    assert "INFO not compared" in rows["balance USD Bea"]


def test_check_skipped_rows_are_reported_not_compared(casa, usd_rate, fake):
    group, a, b, c = casa
    fake["client"] = FakeClient(
        extra_expenses=[sw_expense(12, "0.00", [sw_user(ALICE, "0.00", "0.00")])]
    )
    import_all(group, (a, b, c))
    out = run_check(group, (a, b, c))
    assert "not imported by design: deleted 1, zero cost 1" in out
    assert table(out)["count expenses"] == "splitwise 8 ours 8 OK"


# ---- refusals (paired with the all-OK test) ----


def test_check_refuses_unmapped_user_and_writes_nothing(casa, usd_rate, fake):
    group, a, b, c = casa
    import_all(group, (a, b, c))
    before = all_counts()
    out = io.StringIO()
    with pytest.raises(CommandError, match="unmapped Splitwise users"):
        call_command(
            "check_splitwise",
            f"--group={SW_GROUP_ID}",
            f"--into={group.pk}",
            f"--map={ALICE}={a.pk}",
            f"--map={BEA}={b.pk}",
            stdout=out,
        )
    assert f"{CARL}  Carl Verdi" in out.getvalue()
    assert all_counts() == before


def test_check_missing_api_key_exits_non_zero(casa, monkeypatch):
    group, a, b, c = casa
    monkeypatch.setenv("SPLITWISE_API_KEY", "")
    with pytest.raises(CommandError, match="missing_api_key"):
        run_check(group, (a, b, c))


def test_check_unknown_group_is_refused(casa, fake):
    group, a, b, c = casa
    with pytest.raises(CommandError, match="no such group"):
        call_command(
            "check_splitwise", f"--group={SW_GROUP_ID}", "--into=999999", stdout=io.StringIO()
        )


def test_malformed_map_keeps_todays_message_in_both_commands(casa, fake):
    group, *_ = casa
    for name in ("check_splitwise", "import_splitwise"):
        with pytest.raises(CommandError) as err:
            call_command(name, f"--group={SW_GROUP_ID}", f"--into={group.pk}", "--map=101:1")
        assert str(err.value) == "--map '101:1': expected <splitwise_user_id>=<member_id>", name


def test_prepare_maps_like_the_import(casa, usd_rate, fake):
    group, a, b, c = casa
    prepared = importer.prepare(
        fake["client"], splitwise_group_id=SW_GROUP_ID, group=group, user_map=user_map(a, b, c)
    )
    assert not prepared.result.refused
    assert sorted(r.sw_id for r in prepared.result.to_write) == [1, 2, 3, 4, 5, 6, 8, 9, 10]
    assert all_counts()["ledger.Expense"] == 0
