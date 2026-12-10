import datetime
import threading
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection

from importers.splitwise import csv_import
from importers.splitwise.csv import parse_csv
from importers.splitwise.csv_import import read_upload
from importers.splitwise.csv_mapper import is_zero_net
from ledger.errors import LedgerError
from ledger.models import (
    Category,
    ExchangeRate,
    Expense,
    Group,
    ImportBatch,
    Member,
    Settlement,
)
from ledger.services import expenses as expenses_service
from ledger.services.balances import net_balances

pytestmark = pytest.mark.django_db

FIXTURES = Path(__file__).parent / "fixtures" / "splitwise_csv"
HOME_TOTAL = {"Alex": -35625, "Sam": 35625}
TRIP_TOTAL = {"Alex": 28500, "Sam": -8833, "Robin": -11834, "Kim": -7833}


def data(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def skip_personal(payload: bytes) -> dict[str, str]:
    """Skip every row someone paid for themselves (045). These tests guard 035's properties;
    the Haircut row of `home*.csv` has no effect on balances either way."""
    return {str(r.line): "skip" for r in parse_csv(payload).rows if is_zero_net(r)}


def prepare(group, payload, **kw):
    kw.setdefault("personal", skip_personal(payload))
    return csv_import.prepare(group, payload, **kw)


def import_file(group, me, payload, name, **kw):
    kw.setdefault("personal", skip_personal(payload))
    return csv_import.import_file(group, me, payload, name, **kw)


def make_group(*names: str, currency: str = "EUR") -> tuple[Group, dict[str, Member]]:
    group = Group.objects.create(name="Casa", currency=currency)
    members = {n: Member.objects.create(group=group, display_name=n) for n in names}
    return group, members


def matched(members: dict[str, Member], **extra) -> dict:
    return {**{n: m.pk for n, m in members.items()}, **extra}


def balances_by_name(group: Group) -> dict[str, int]:
    names = dict(Member.objects.filter(group=group).values_list("id", "display_name"))
    return {names[m]: c for m, c in net_balances(group).items() if c}


def run(group, members, name="home.csv", payload=None, **kw):
    return import_file(
        group,
        next(iter(members.values())),
        payload or data(name),
        name,
        people=kw.pop("people", None) or matched(members),
        **kw,
    )


# ---- KEY ----


@pytest.mark.parametrize(
    ("fixture", "names", "total", "expenses", "payments"),
    [
        ("home.csv", ("Alex", "Sam"), HOME_TOTAL, 4, 1),
        ("trip.csv", ("Alex", "Sam", "Robin", "Kim"), TRIP_TOTAL, 3, 1),
        ("home_decimal_comma.csv", ("Alex", "Sam"), HOME_TOTAL, 4, 1),
    ],
)
def test_import_balances_equal_total_balance_row(fixture, names, total, expenses, payments):
    group, members = make_group(*names)
    run(group, members, fixture)
    assert balances_by_name(group) == {n: c for n, c in total.items() if c}
    assert Settlement.objects.filter(group=group).count() == payments
    assert Expense.objects.filter(group=group).count() == expenses


# ---- re-upload, newer export ----


def test_first_upload_creates_every_row():
    group, members = make_group("Alex", "Sam")
    outcome = run(group, members)
    assert (outcome.created_expenses, outcome.created_payments) == (4, 1)
    assert outcome.skipped == 1  # the all-zero Haircut
    batch = ImportBatch.objects.get(group=group)
    assert (batch.rows_seen, batch.rows_created, batch.rows_skipped) == (6, 5, 1)


def test_reupload_creates_nothing():
    group, members = make_group("Alex", "Sam")
    run(group, members)
    outcome = run(group, members)
    assert (outcome.created_expenses, outcome.created_payments) == (0, 0)
    assert outcome.skipped == 6
    assert Expense.objects.filter(group=group).count() == 4
    assert balances_by_name(group) == HOME_TOTAL


def test_newer_overlapping_export_imports_only_new_rows():
    group, members = make_group("Alex", "Sam")
    run(group, members)
    people = {"Alex": members["Alex"].pk, "Sam B.": members["Sam"].pk, "Kim": "ignore"}
    outcome = run(group, members, "home_newer.csv", people=people)
    assert (outcome.created_expenses, outcome.created_payments) == (2, 0)
    assert balances_by_name(group) == {"Alex": -37125, "Sam": 37125}


def test_identical_rows_in_one_file_are_both_imported_and_a_third_later():
    group, members = make_group("Alex", "Sam")
    head = "Date,Description,Category,Cost,Currency,Alex,Sam\n"
    row = "2026-01-03,Coffee,Dining out,3.00,EUR,1.50,-1.50\n"
    two = (head + row * 2 + "2026-01-31,Total balance, , ,EUR,3.00,-3.00\n").encode()
    three = (head + row * 3 + "2026-01-31,Total balance, , ,EUR,4.50,-4.50\n").encode()
    assert run(group, members, payload=two).created_expenses == 2
    assert run(group, members, payload=three).created_expenses == 1
    assert balances_by_name(group) == {"Alex": 450, "Sam": -450}


# ---- balance check against what the group holds ----


def test_preview_refuses_import_and_names_person_when_balances_differ():
    group, members = make_group("Alex", "Sam", "Robin", "Kim")
    edited = data("trip.csv").replace(b"-118.34,-78.33", b"-118.35,-78.32")
    pre = prepare(group, edited, people=matched(members))
    assert pre.can_import is False
    assert pre.refusal_code == "file_total_mismatch"
    assert "Robin" in pre.refusal and "Kim" in pre.refusal
    assert "Alex" not in pre.refusal


def test_preview_refuses_when_group_balance_differs_and_names_person():
    group, members = make_group("Alex", "Sam")
    run(group, members)
    # Someone deletes nothing but adds a stray Splitwise-looking row by hand: simulate a held
    # row the file cannot explain by soft-deleting nothing and editing an amount in place.
    expense = Expense.objects.get(group=group, description="Dinner")
    payer = expense.payers.get()
    payer.paid_cents += 100
    payer.save()
    split = expense.splits.get(member=members["Sam"])
    split.owed_cents += 100
    split.save()
    newer = data("home_newer.csv")
    pre = prepare(
        group,
        newer,
        people={"Alex": members["Alex"].pk, "Sam B.": members["Sam"].pk, "Kim": "ignore"},
    )
    assert pre.can_import is False
    assert pre.refusal_code == "balance_mismatch"
    assert "Alex" in pre.refusal and "Sam" in pre.refusal
    with pytest.raises(LedgerError) as exc:
        run(
            group,
            members,
            "home_newer.csv",
            people={"Alex": members["Alex"].pk, "Sam B.": members["Sam"].pk, "Kim": "ignore"},
        )
    assert exc.value.code == "balance_mismatch"


def test_preview_allows_import_when_equal():
    group, members = make_group("Alex", "Sam")
    pre = prepare(group, data("home.csv"), people=matched(members))
    assert pre.can_import is True
    assert {b.status for b in pre.balances} == {"ok"}
    assert {b.name: b.file_cents for b in pre.balances} == HOME_TOTAL
    assert {b.name: b.ours_cents for b in pre.balances} == HOME_TOTAL


def test_unreconciled_cent_imports_with_ok_adjusted():
    group, members = make_group("Alex", "Sam")
    payload = (
        b"Date,Description,Category,Cost,Currency,Alex,Sam\n"
        b"2026-01-03,Odd,General,10.00,EUR,5.01,-5.00\n"
        b"2026-01-31,Total balance, , ,EUR,5.01,-5.00\n"
    )
    pre = prepare(group, payload, people=matched(members))
    assert pre.can_import is True
    # Owed sums to 9.99: the cent goes on the owed side of the lowest member id among the
    # row's owers (Alex owes 4.99 of the rest, Sam 5.00), so Alex's net is one cent below the file.
    assert {b.name: b.status for b in pre.balances} == {"Alex": "ok_adjusted", "Sam": "ok"}
    outcome = run(group, members, payload=payload)
    assert outcome.adjusted == 1
    assert balances_by_name(group) == {"Alex": 500, "Sam": -500}


def test_remapped_person_on_reupload_refused_not_doubled():
    group, members = make_group("Alex")
    run(group, members, people={"Alex": members["Alex"].pk, "Sam": "new"})
    placeholder = Member.objects.get(group=group, display_name="Sam")
    other_sam = Member.objects.create(group=group, display_name="Sam (joined)")
    count = Expense.objects.filter(group=group).count()
    people = {"Alex": members["Alex"].pk, "Sam": other_sam.pk}
    pre = prepare(group, data("home.csv"), people=people)
    assert pre.can_import is False
    assert pre.refusal_code == "rows_not_in_file"
    assert len(pre.only_ours) == 5  # every imported row touches Sam
    with pytest.raises(LedgerError) as exc:
        run(group, members, people=people)
    assert exc.value.code == "rows_not_in_file"
    assert Expense.objects.filter(group=group).count() == count
    again = run(group, members, people={"Alex": members["Alex"].pk, "Sam": placeholder.pk})
    assert (again.created_expenses, again.created_payments) == (0, 0)


def test_row_edited_in_splitwise_shows_diff_and_names_the_rows():
    group, members = make_group("Alex", "Sam")
    run(group, members)
    text = data("home.csv").decode()
    edited = text.replace(
        "Dinner,Dining out,45.50,EUR,22.75,-22.75", "Dinner,Dining out,46.50,EUR,23.25,-23.25"
    )
    edited = edited.replace("-356.25,356.25", "-355.75,355.75").encode()
    pre = prepare(group, edited, people=matched(members))
    assert pre.can_import is False
    assert [h.description for h in pre.only_ours] == ["Dinner"]
    assert {b.name: b.status for b in pre.balances} == {"Alex": "diff", "Sam": "diff"}
    assert pre.refusal_code == "rows_not_in_file"
    # The remedy: delete the old version here, upload again.
    expenses_service.delete_expense(Expense.objects.get(group=group, description="Dinner"))
    pre = prepare(group, edited, people=matched(members))
    assert pre.can_import is True
    assert {b.status for b in pre.balances} == {"ok"}
    outcome = run(group, members, payload=edited)
    assert outcome.created_expenses == 1
    assert balances_by_name(group) == {"Alex": -35575, "Sam": 35575}


def test_soft_deleted_imported_row_shows_in_balance_check():
    group, members = make_group("Alex", "Sam")
    run(group, members)
    expenses_service.delete_expense(Expense.objects.get(group=group, description="Dinner"))
    people = {"Alex": members["Alex"].pk, "Sam B.": members["Sam"].pk, "Kim": "ignore"}
    pre = prepare(group, data("home_newer.csv"), people=people)
    assert [h.description for h in pre.deleted_here] == ["Dinner"]
    by_name = {b.name: b for b in pre.balances}
    assert by_name["Alex"].status == "deleted_here"
    assert by_name["Alex"].deleted_cents == 2275
    assert pre.refusal_code == "deleted_rows_not_accepted"
    with pytest.raises(LedgerError) as exc:
        run(group, members, "home_newer.csv", people=people)
    assert exc.value.code == "deleted_rows_not_accepted"
    outcome = run(group, members, "home_newer.csv", people=people, accept_deleted=True)
    assert outcome.created_expenses == 2
    assert not Expense.objects.filter(group=group, description="Dinner").exists()
    again = prepare(group, data("home_newer.csv"), people=people, accept_deleted=True)
    assert {b.name: b.status for b in again.balances}["Alex"] == "deleted_here"


def test_older_export_after_newer_refused():
    group, members = make_group("Alex", "Sam")
    people = {"Alex": members["Alex"].pk, "Sam B.": members["Sam"].pk, "Kim": "ignore"}
    run(group, members, "home_newer.csv", people=people)
    pre = prepare(group, data("home.csv"), people=matched(members))
    assert pre.refusal_code == "rows_not_in_file"
    assert len(pre.only_ours) == 2


def test_balance_check_ignores_manual_rows_and_shows_whole_group_column(category):
    group, members = make_group("Alex", "Sam")
    a, s = members["Alex"], members["Sam"]
    expenses_service.create_expense(
        group,
        description="Manual",
        amount_cents=1000,
        currency="EUR",
        date=datetime.date(2026, 2, 1),
        category=category,
        payers={a.pk: 1000},
        splits={a.pk: 500, s.pk: 500},
        split_type="equal",
    )
    pre = prepare(group, data("home.csv"), people=matched(members))
    assert pre.can_import is True
    by_name = {b.name: b for b in pre.balances}
    assert by_name["Alex"].status == "ok" and by_name["Alex"].ours_cents == -35625
    assert by_name["Alex"].whole_group_cents == -35625 + 500
    run(group, members)
    assert balances_by_name(group) == {"Alex": -35125, "Sam": 35125}


def test_import_into_nonempty_group_adds_the_files_nets(category):
    group, members = make_group("Alex", "Sam")
    a, s = members["Alex"], members["Sam"]
    expenses_service.create_expense(
        group,
        description="Manual",
        amount_cents=2000,
        currency="EUR",
        date=datetime.date(2026, 2, 1),
        category=category,
        payers={s.pk: 2000},
        splits={a.pk: 1000, s.pk: 1000},
        split_type="equal",
    )
    run(group, members)
    assert balances_by_name(group) == {"Alex": -36625, "Sam": 36625}


def test_balances_without_whole_group_column_in_a_splitwise_only_group():
    group, members = make_group("Alex", "Sam")
    pre = prepare(group, data("home.csv"), people=matched(members))
    assert {b.whole_group_cents for b in pre.balances} == {None}


# ---- one transaction ----


def test_import_writes_nothing_when_one_row_fails(monkeypatch):
    group, members = make_group("Alex")
    real = expenses_service.create_expense
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 4:
            raise LedgerError("boom", "last row")
        return real(*args, **kwargs)

    monkeypatch.setattr("importers.splitwise.importer.create_expense", flaky)
    with pytest.raises(LedgerError):
        run(group, members, people={"Alex": members["Alex"].pk, "Sam": "new"})
    assert not Expense.all_objects.filter(group=group).exists()
    assert not Settlement.all_objects.filter(group=group).exists()
    assert not ImportBatch.objects.filter(group=group).exists()
    assert not Member.objects.filter(group=group, display_name="Sam").exists()


def test_write_check_rolls_back_when_db_differs_from_mapping(monkeypatch):
    group, members = make_group("Alex", "Sam")
    real = csv_import.importer._write_rows

    def short(group_, rows, batch):
        real(group_, list(rows)[:-1], batch)

    monkeypatch.setattr(csv_import.importer, "_write_rows", short)
    with pytest.raises(LedgerError) as exc:
        run(group, members)
    assert exc.value.code == "import_write_mismatch"
    assert not Expense.all_objects.filter(group=group).exists()


# ---- people ----


def test_new_person_becomes_unclaimed_placeholder():
    group, members = make_group("Alex")
    outcome = run(group, members, people={"Alex": members["Alex"].pk, "Sam": "new"})
    sam = Member.objects.get(group=group, display_name="Sam")
    assert sam.profile is None and sam.claim_state == "unclaimed"
    assert [m.pk for m in outcome.members_created] == [sam.pk]
    assert balances_by_name(group) == HOME_TOTAL


def test_new_name_matching_existing_member_refused_in_preview_and_import():
    group, members = make_group("Alex", "Sam")
    people = {"Alex": members["Alex"].pk, "Sam": "new"}
    pre = prepare(group, data("home.csv"), people=people)
    assert pre.can_import is False
    assert pre.refusal_code == "name_taken"
    assert "match Sam to the existing member" in pre.refusal
    with pytest.raises(LedgerError) as exc:
        run(group, members, people=people)
    assert exc.value.code == "name_taken"
    assert not Expense.objects.filter(group=group).exists()


def test_person_with_amounts_must_be_mapped():
    group, members = make_group("Alex", "Sam")
    pre = prepare(group, data("home.csv"), people={"Alex": members["Alex"].pk})
    assert pre.refusal_code == "unmapped_person" and "Sam" in pre.refusal
    pre = prepare(group, data("home.csv"), people={"Alex": members["Alex"].pk, "Sam": "ignore"})
    assert pre.refusal_code == "unmapped_person"


def test_all_zero_person_may_be_left_out():
    group, members = make_group("Alex", "Sam")
    people = {"Alex": members["Alex"].pk, "Sam B.": members["Sam"].pk}
    pre = prepare(group, data("home_newer.csv"), people=people)
    assert pre.can_import is True


def test_two_names_one_member_refused():
    group, members = make_group("Alex", "Sam")
    pre = prepare(
        group, data("home.csv"), people={"Alex": members["Alex"].pk, "Sam": members["Alex"].pk}
    )
    assert pre.refusal_code == "map_not_one_to_one"


def test_member_of_other_group_refused():
    group, members = make_group("Alex", "Sam")
    _, others = make_group("Alex", "Sam")
    pre = prepare(
        group, data("home.csv"), people={"Alex": members["Alex"].pk, "Sam": others["Sam"].pk}
    )
    assert pre.refusal_code == "member_not_in_group"


def test_preview_without_people_returns_suggestions_only():
    group, members = make_group("Alex", "Robin")
    pre = prepare(group, data("home.csv"), people=None)
    assert pre.mapped is False and pre.can_import is False
    assert [(p.name, p.suggested_member_id) for p in pre.people] == [
        ("Alex", members["Alex"].pk),
        ("Sam", None),
    ]


# ---- group and currency guards ----


def test_group_currency_missing_from_file_refused():
    group, members = make_group("Alex", "Sam", currency="USD")
    with pytest.raises(LedgerError) as exc:
        prepare(group, data("home.csv"), people=matched(members))
    assert exc.value.code == "currency_mismatch"


def test_multi_currency_file_converts_foreign_rows():
    ExchangeRate.objects.create(
        date=datetime.date(2026, 1, 8), currency="USD", rate_to_eur=Decimal("1.25")
    )
    group, members = make_group("Alex", "Sam")
    pre = prepare(group, data("multi_currency.csv"), people=matched(members))
    assert pre.can_import is True
    statuses = {(b.currency, b.name): b.status for b in pre.balances}
    assert statuses[("EUR", "Alex")] == "ok"
    assert statuses[("USD", "Alex")] == "not_compared"
    run(group, members, "multi_currency.csv")
    museum = Expense.objects.get(group=group, description="Museum")
    assert (museum.amount_cents, museum.original_amount_cents) == (1600, 2000)
    assert museum.original_currency == "USD"
    assert balances_by_name(group) == {"Alex": 2500 - 800, "Sam": -2500 + 800}


def _api_row(group, member, category) -> None:
    expenses_service.create_expense(
        group,
        description="From API",
        amount_cents=100,
        currency="EUR",
        date=datetime.date(2026, 1, 1),
        category=category,
        payers={member.pk: 100},
        splits={member.pk: 100},
        split_type="personal",
        source="splitwise",
        external_id="12345",
    )


def test_csv_upload_into_api_imported_group_needs_confirmation(category):
    """Re-aimed by 046 (was `test_group_with_api_splitwise_rows_refused`, a hard LedgerError):
    the guarded property stays — a CSV upload into an API-imported group never imports
    without the user's confirmation — but it is now a preview refusal the page can show."""
    group, members = make_group("Alex", "Sam")
    _api_row(group, members["Alex"], category)
    pre = prepare(group, data("home.csv"), people=matched(members))
    assert pre.other_route_present is True
    assert pre.refusal_code == "splitwise_api_import_present" and pre.can_import is False
    with pytest.raises(LedgerError) as exc:
        import_file(group, members["Alex"], data("home.csv"), "home.csv", people=matched(members))
    assert exc.value.code == "splitwise_api_import_present"
    assert not ImportBatch.objects.filter(group=group).exists()


def test_csv_upload_into_api_imported_group_with_confirmation_imports(category):
    group, members = make_group("Alex", "Sam")
    _api_row(group, members["Alex"], category)
    pre = prepare(group, data("home.csv"), people=matched(members), accept_other_route=True)
    assert pre.other_route_present is True and pre.can_import is True
    outcome = import_file(
        group,
        members["Alex"],
        data("home.csv"),
        "home.csv",
        people=matched(members),
        accept_other_route=True,
    )
    assert outcome.created_expenses > 0


def test_group_with_manual_expenses_accepted(category):
    group, members = make_group("Alex", "Sam")
    a = members["Alex"]
    expenses_service.create_expense(
        group,
        description="Manual",
        amount_cents=100,
        currency="EUR",
        date=datetime.date(2026, 1, 1),
        category=category,
        payers={a.pk: 100},
        splits={a.pk: 100},
        split_type="personal",
    )
    assert prepare(group, data("home.csv"), people=matched(members)).can_import is True


def test_file_over_two_mib_refused_before_read():
    class Huge:
        size = csv_import.MAX_BYTES + 1
        name = "big.csv"

        def read(self):
            raise AssertionError("must not be read")

    with pytest.raises(LedgerError) as exc:
        read_upload(Huge())
    assert exc.value.code == "file_too_large"
    small = SimpleUploadedFile("home.csv", data("home.csv"))
    assert read_upload(small) == (data("home.csv"), "home.csv")


def test_unknown_category_falls_back_and_is_reported():
    group, members = make_group("Alex", "Sam")
    pre = prepare(group, data("home.csv"), people=matched(members))
    general = Category.objects.get(parent__name="Uncategorized", name="General")
    unknown = [r for r in pre.to_create if getattr(r, "unknown_category", None)]
    assert unknown == []  # Haircut "Other" is all-zero, skipped
    payload = data("home.csv").replace(b"Groceries,Groceries", b"Groceries,Snacks")
    pre = prepare(group, payload, people=matched(members))
    rows = [r for r in pre.to_create if getattr(r, "unknown_category", None)]
    assert [(r.description, r.category_id, r.unknown_category) for r in rows] == [
        ("Groceries", general.pk, "Snacks")
    ]


# ---- concurrency ----


def _race(group_id: int, me_id: int, people: dict) -> list:
    results: list = []
    barrier = threading.Barrier(2)

    def worker():
        try:
            barrier.wait()
            group = Group.objects.get(pk=group_id)
            me = Member.objects.get(pk=me_id)
            outcome = import_file(group, me, data("home.csv"), "home.csv", people=people)
            results.append(("ok", outcome.created_expenses + outcome.created_payments))
        except LedgerError as exc:
            results.append(("refused", exc.code))
        except Exception as exc:  # surfaced in the assertion instead of dying in the thread
            results.append(("crashed", repr(exc)))
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return sorted(results)


@pytest.mark.serial  # two threads, each its own connection, on a committed database
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.parametrize("sam", ["existing", "new"])
def test_concurrent_import_loser_creates_nothing(sam):
    group = Group.objects.create(name="Casa", currency="EUR")
    alex = Member.objects.create(group=group, display_name="Alex")
    if sam == "existing":
        sam_id = Member.objects.create(group=group, display_name="Sam").pk
        people = {"Alex": alex.pk, "Sam": sam_id}
        expected = [("ok", 0), ("ok", 5)]
    else:
        people = {"Alex": alex.pk, "Sam": "new"}
        expected = [("ok", 5), ("refused", "name_taken")]
    assert _race(group.pk, alex.pk, people) == expected
    assert Expense.objects.filter(group=group).count() == 4
    assert Settlement.objects.filter(group=group).count() == 1
    assert balances_by_name(group) == HOME_TOTAL


def test_integrity_error_becomes_import_conflict(monkeypatch):
    group, members = make_group("Alex", "Sam")
    real = csv_import.importer._write_rows

    def twice(group_, rows, batch):
        rows = list(rows)
        real(group_, rows, batch)
        real(group_, rows[:1], batch)  # the same external id again, as a lost race would

    monkeypatch.setattr(csv_import.importer, "_write_rows", twice)
    with pytest.raises(LedgerError) as exc:
        run(group, members)
    assert exc.value.code == "import_conflict"
    assert not Expense.all_objects.filter(group=group).exists()


# ---- 056: the group's kind ----


def test_splitwise_csv_import_sets_kind_from_span():
    """home.csv runs 3 to 15 January: a fresh group becomes a trip."""
    group, members = make_group("Alex", "Sam")
    assert group.kind == "other"
    run(group, members)
    assert Group.objects.get(pk=group.pk).kind == "trip"


def test_splitwise_csv_import_into_used_group_keeps_its_kind(category):
    """A group someone already uses keeps its kind, although the span rule would say trip."""
    group, members = make_group("Alex", "Sam")
    a, s = members["Alex"], members["Sam"]
    expenses_service.create_expense(
        group,
        description="Manual",
        amount_cents=2000,
        currency="EUR",
        date=datetime.date(2026, 1, 20),
        category=category,
        payers={s.pk: 2000},
        splits={a.pk: 1000, s.pk: 1000},
        split_type="equal",
    )
    run(group, members)
    assert Expense.objects.filter(group=group).count() > 1
    assert Group.objects.get(pk=group.pk).kind == "other"
