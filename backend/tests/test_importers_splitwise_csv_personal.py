"""Rows someone paid for themselves in a real Splitwise CSV export (045): every person 0.00, a
cost, the payer not in the file. Asked per row, optionally matched by a description marker,
never guessed."""

import dataclasses
import datetime
from pathlib import Path

import pytest

from importers.splitwise import csv_import, csv_mapper
from importers.splitwise.csv import parse_csv
from importers.splitwise.csv_import import import_file, prepare
from ledger.errors import LedgerError
from ledger.models import Category, Expense, Group, ImportBatch, Member, Settlement
from ledger.services import expenses as expenses_service
from ledger.services.analytics import spending_by_member
from ledger.services.balances import net_balances
from ledger.services.splits import split_equal

pytestmark = pytest.mark.django_db

FIXTURES = Path(__file__).parent / "fixtures" / "splitwise_csv"
REAL = (FIXTURES / "real_anonymised.csv").read_bytes()
# File lines of the three zero-net rows (line 2 is the blank line after the header).
SAM_FLIGHT, ALEX_BACHATA, ALEX_COFFEE = "3", "26", "50"
START_MARKERS = {"Sam": {"text": "Sam-", "at": "start"}, "Alex": {"text": "Alex-", "at": "start"}}


def make_group() -> tuple[Group, dict[str, Member]]:
    group = Group.objects.create(name="Casa", currency="EUR")
    members = {n: Member.objects.create(group=group, display_name=n) for n in ("Sam", "Alex")}
    return group, members


def people(members: dict[str, Member]) -> dict[str, int]:
    return {n: m.pk for n, m in members.items()}


def run(group, members, payload=REAL, **kw):
    return import_file(group, members["Sam"], payload, "real.csv", people=people(members), **kw)


def nets_by_name(group: Group) -> dict[str, int]:
    names = dict(Member.objects.filter(group=group).values_list("id", "display_name"))
    return {names[m]: c for m, c in net_balances(group).items()}


def personal_expenses(group: Group) -> list[tuple[str, str, int]]:
    rows = Expense.objects.filter(group=group, split_type="personal").order_by("date")
    return [(e.description, e.payers.get().member.display_name, e.amount_cents) for e in rows]


def code_of(fn, *args, **kw) -> str:
    with pytest.raises(LedgerError) as exc:
        fn(*args, **kw)
    return exc.value.code


# ---- KEY ----


def test_real_export_with_start_markers_imports_66_expenses_1_payment_3_personal_matching_total_balance():  # noqa: E501
    group, members = make_group()
    pre = prepare(group, REAL, people=people(members), markers=START_MARKERS)
    assert pre.can_import, pre.refusal
    assert pre.personal == {"total": 3, "by_marker": 3, "by_hand": 0, "skipped": 0, "unresolved": 0}
    outcome = run(group, members, markers=START_MARKERS)
    assert (outcome.created_expenses, outcome.created_payments, outcome.created_personal) == (
        66,
        1,
        3,
    )
    assert outcome.skipped == 0
    assert personal_expenses(group) == [
        ("flight a-b", "Sam", 2948),
        ("bachata", "Alex", 1000),
        ("coffee", "Alex", 700),
    ]
    assert Expense.objects.filter(group=group).count() == 69
    assert Settlement.objects.filter(group=group).count() == 1
    # = the file's Total balance row, 0.00 / 0.00
    assert nets_by_name(group) == {"Sam": 0, "Alex": 0}
    assert parse_csv(REAL).totals == {"EUR": {"Sam": 0, "Alex": 0}}


def _fifty_fifty(members: dict[str, Member]):
    """A wrong personal builder: the marker person pays, both owe half."""
    both = sorted(m.pk for m in members.values())

    def build(row, member, description, key, categories, group_currency, rate_for, how):
        right = real_builder(
            row, member, description, key, categories, group_currency, rate_for, how
        )
        return dataclasses.replace(
            right, splits=split_equal(right.amount_cents, both), split_type="equal"
        )

    real_builder = csv_mapper._personal_expense
    return build


def test_zero_net_rows_split_fifty_fifty_fail_the_balance_check(monkeypatch):
    group, members = make_group()
    monkeypatch.setattr(csv_mapper, "_personal_expense", _fifty_fifty(members))
    pre = prepare(group, REAL, people=people(members), markers=START_MARKERS)
    assert pre.refusal_code == "balance_mismatch"
    # Refused by the mapped paid/owed rows ("after import"), the file's own nets are fine.
    by_name = {b.name: b for b in pre.balances}
    assert (by_name["Sam"].file_cents, by_name["Alex"].file_cents) == (0, 0)
    assert by_name["Sam"].ours_cents == 2948 - 1474 - 500 - 350 == 624
    assert by_name["Alex"].ours_cents == -624
    assert code_of(run, group, members, markers=START_MARKERS) == "balance_mismatch"
    assert not Expense.all_objects.filter(group=group).exists()
    assert not ImportBatch.objects.filter(group=group).exists()


def test_fifty_fifty_written_to_the_db_fails_the_recheck_after_writing(monkeypatch):
    group, members = make_group()
    both = sorted(m.pk for m in members.values())
    real = csv_import.importer._write_rows

    def wrong(group_, rows, batch):
        out = []
        for r in rows:
            if getattr(r, "personal_how", None):
                r = dataclasses.replace(r, splits=split_equal(r.amount_cents, both))
            out.append(r)
        real(group_, out, batch)

    monkeypatch.setattr(csv_import.importer, "_write_rows", wrong)
    with pytest.raises(LedgerError) as exc:
        run(group, members, markers=START_MARKERS)
    assert exc.value.code == "import_write_mismatch"
    assert "Sam: Splitwise 0.00, after import +6.24" in exc.value.message
    assert not Expense.all_objects.filter(group=group).exists()


# ---- file format ----


def test_real_export_parses_blank_lines_and_space_only_total_cells():
    file = parse_csv(REAL)
    assert file.errors == []
    assert len(file.rows) == 70
    assert file.people == ["Sam", "Alex"]
    assert file.totals == {"EUR": {"Sam": 0, "Alex": 0}}
    assert (file.rows[0].line, file.rows[-1].line) == (3, 72)


def test_real_export_imports_with_no_unknown_categories():
    group, members = make_group()
    pre = prepare(group, REAL, people=people(members), markers=START_MARKERS)
    assert [r.unknown_category for r in pre.to_create if hasattr(r, "unknown_category")] == [
        None
    ] * 69
    run(group, members, markers=START_MARKERS)
    paths = {
        (e.category.parent.name, e.category.name)
        for e in Expense.objects.filter(group=group).select_related("category__parent")
    }
    assert ("Food and drink", "Other") in paths and ("Life", "Other") in paths
    assert ("Entertainment", "Other") in paths
    other = Category.objects.get(parent__name="Life", name="Other")
    assert Expense.objects.filter(group=group, category=other).count() == 4


# ---- default: ask ----


def test_zero_net_rows_unresolved_by_default_refuse_import():
    group, members = make_group()
    pre = prepare(group, REAL, people=people(members))
    assert pre.refusal_code == "personal_rows_unresolved"
    assert not pre.can_import
    assert pre.personal == {"total": 3, "by_marker": 0, "by_hand": 0, "skipped": 0, "unresolved": 3}
    assert [(p.line, p.description, p.amount_cents) for p in pre.personal_rows] == [
        (3, "Sam- flight a-b", 2948),
        (26, "Alex- bachata", 1000),
        (50, "Alex- coffee", 700),
    ]
    assert code_of(run, group, members) == "personal_rows_unresolved"
    assert not Expense.all_objects.filter(group=group).exists()


def test_markers_off_assign_nothing_even_with_prefixes():
    group, members = make_group()
    pre = prepare(group, REAL, people=people(members), markers=None)
    assert {
        (p.assigned_to, p.how, p.description == p.stored_description) for p in pre.personal_rows
    } == {(None, None, True)}


def test_choosing_a_person_for_each_zero_net_row_enables_import():
    group, members = make_group()
    choice = {SAM_FLIGHT: "Alex", ALEX_BACHATA: "Sam", ALEX_COFFEE: "Alex"}
    pre = prepare(group, REAL, people=people(members), personal=choice)
    assert pre.can_import and pre.personal["by_hand"] == 3
    outcome = run(group, members, personal=choice)
    assert outcome.created_personal == 3
    # Chosen by hand: the description is kept as written.
    assert personal_expenses(group) == [
        ("Sam- flight a-b", "Alex", 2948),
        ("Alex- bachata", "Sam", 1000),
        ("Alex- coffee", "Alex", 700),
    ]
    assert nets_by_name(group) == {"Sam": 0, "Alex": 0}


def test_assign_all_to_one_person_enables_import():
    group, members = make_group()
    every = dict.fromkeys((SAM_FLIGHT, ALEX_BACHATA, ALEX_COFFEE), "Sam")
    outcome = run(group, members, personal=every)
    assert outcome.created_personal == 3
    assert {payer for _, payer, _ in personal_expenses(group)} == {"Sam"}


def test_skip_these_rows_imports_66_and_1_and_counts_3_skipped():
    group, members = make_group()
    skip = dict.fromkeys((SAM_FLIGHT, ALEX_BACHATA, ALEX_COFFEE), "skip")
    pre = prepare(group, REAL, people=people(members), personal=skip)
    assert pre.can_import and pre.skipped["personal_skipped"] == 3
    outcome = run(group, members, personal=skip)
    assert (outcome.created_expenses, outcome.created_payments, outcome.created_personal) == (
        66,
        1,
        0,
    )
    assert outcome.skipped == 3
    assert outcome.batch.rows_seen == 70 and outcome.batch.rows_skipped == 3
    assert nets_by_name(group) == {"Sam": 0, "Alex": 0}


# ---- markers ----

SMALL = (
    b"Date,Description,Category,Cost,Currency,Sam,Alex\n\n"
    b"2026-06-01,Coffee (A),Dining out,3.00,EUR,0.00,0.00\n"
    b"2026-06-02,Lunch (S),Dining out,12.00,EUR,0.00,0.00\n"
    b"2026-06-03,Alex- dinner,Dining out,40.00,EUR,-20.00,20.00\n"
    b"2026-06-04,Alex- tea (S),Dining out,2.00,EUR,0.00,0.00\n\n"
    b"2026-06-30,Total balance, , ,EUR,-20.00,20.00\n"
)


def test_suffix_marker_fixture_assigns_and_strips():
    group, members = make_group()
    markers = {"Alex": {"text": "(A)", "at": "end"}, "Sam": {"text": "(S)", "at": "end"}}
    pre = prepare(group, SMALL, people=people(members), markers=markers, personal={"6": "skip"})
    assert pre.can_import, pre.refusal
    outcome = run(group, members, SMALL, markers=markers, personal={"6": "skip"})
    assert outcome.created_personal == 2
    assert personal_expenses(group) == [("Coffee", "Alex", 300), ("Lunch", "Sam", 1200)]


def test_row_matching_two_peoples_markers_stays_unresolved_in_preview():
    group, members = make_group()
    markers = {"Alex": {"text": "Alex-", "at": "start"}, "Sam": {"text": "(S)", "at": "end"}}
    pre = prepare(group, SMALL, people=people(members), markers=markers)
    tea = next(p for p in pre.personal_rows if p.line == 6)
    assert (tea.assigned_to, tea.ambiguous) == (None, ("Alex", "Sam"))
    assert pre.refusal_code == "personal_rows_unresolved" and pre.personal["unresolved"] == 2


def test_markers_apply_only_to_zero_net_rows():
    group, members = make_group()
    markers = {"Alex": {"text": "Alex-", "at": "start"}}
    personal = {"3": "Alex", "4": "Sam"}
    run(group, members, SMALL, markers=markers, personal=personal)
    dinner = Expense.objects.get(group=group, date=datetime.date(2026, 6, 3))
    assert dinner.description == "Alex- dinner" and dinner.split_type != "personal"
    tea = Expense.objects.get(group=group, date=datetime.date(2026, 6, 4))
    assert (tea.description, tea.payers.get().member.display_name) == ("tea (S)", "Alex")


def test_explicit_choice_wins_over_marker():
    group, members = make_group()
    pre = prepare(
        group, REAL, people=people(members), markers=START_MARKERS, personal={ALEX_COFFEE: "Sam"}
    )
    coffee = next(p for p in pre.personal_rows if p.line == 50)
    assert (coffee.assigned_to, coffee.how, coffee.stored_description) == (
        "Sam",
        "hand",
        "Alex- coffee",
    )
    assert pre.personal == {"total": 3, "by_marker": 2, "by_hand": 1, "skipped": 0, "unresolved": 0}


# ---- re-upload, ids, deleted rows ----


def test_reupload_of_same_file_creates_nothing_and_asks_nothing():
    group, members = make_group()
    run(group, members, markers=START_MARKERS)
    again = prepare(group, REAL, people=people(members))
    assert again.personal_rows == [] and again.personal["unresolved"] == 0
    assert again.to_create == [] and again.skipped["existing"] == 70
    assert again.refusal_code is None and again.only_ours == []
    outcome = run(group, members)
    assert (outcome.created_expenses, outcome.created_payments, outcome.created_personal) == (
        0,
        0,
        0,
    )
    assert Expense.objects.filter(group=group).count() == 69


def test_skipped_row_is_asked_again_on_reupload_and_can_be_added_then():
    group, members = make_group()
    run(group, members, personal=dict.fromkeys((SAM_FLIGHT, ALEX_BACHATA, ALEX_COFFEE), "skip"))
    again = prepare(group, REAL, people=people(members))
    assert again.personal["unresolved"] == 3
    outcome = run(group, members, markers=START_MARKERS)
    assert (outcome.created_expenses, outcome.created_payments, outcome.created_personal) == (
        0,
        0,
        3,
    )
    assert nets_by_name(group) == {"Sam": 0, "Alex": 0}


def test_deleted_personal_row_needs_no_accept_but_deleted_shared_row_does():
    group, members = make_group()
    run(group, members, markers=START_MARKERS)
    expenses_service.delete_expense(Expense.objects.get(group=group, description="coffee"))
    pre = prepare(group, REAL, people=people(members))
    assert [h.description for h in pre.deleted_here] == ["coffee"]
    assert {b.status for b in pre.balances} == {"ok"}
    assert pre.refusal_code is None and pre.personal_rows == []

    # The companion: a deleted shared row still needs the accept (035, unchanged).
    expenses_service.delete_expense(Expense.objects.get(group=group, description="Soap"))
    pre = prepare(group, REAL, people=people(members))
    assert pre.refusal_code == "deleted_rows_not_accepted"
    assert code_of(run, group, members) == "deleted_rows_not_accepted"
    assert prepare(group, REAL, people=people(members), accept_deleted=True).refusal_code is None


# ---- analytics ----


def test_personal_rows_count_for_chosen_person_only_in_insights():
    group, members = make_group()
    run(group, members, markers=START_MARKERS)
    spent = spending_by_member(group, datetime.date(2026, 6, 17), datetime.date(2026, 11, 28))
    assert spent == {members["Sam"].pk: 65298 + 2948, members["Alex"].pk: 65301 + 1000 + 700}
    assert sum(spent.values()) == 135247


# ---- refusals (each passing companion is a test above) ----


def test_choice_for_a_line_that_is_not_zero_net_is_400():
    group, members = make_group()
    kw = {"people": people(members)}
    assert code_of(prepare, group, REAL, personal={"4": "Sam"}, **kw) == "invalid_request"
    assert code_of(prepare, group, REAL, personal={"999": "skip"}, **kw) == "invalid_request"
    assert code_of(prepare, group, REAL, personal={"x": "skip"}, **kw) == "invalid_request"
    assert prepare(group, REAL, personal={SAM_FLIGHT: "skip"}, **kw).personal["skipped"] == 1


def test_choice_of_an_ignored_person_is_400():
    group = Group.objects.create(name="Casa", currency="EUR")
    sam = Member.objects.create(group=group, display_name="Sam")
    alex = Member.objects.create(group=group, display_name="Alex")
    data = (
        b"Date,Description,Category,Cost,Currency,Sam,Alex,Kim\n\n"
        b"2026-06-01,Coffee,Dining out,3.00,EUR,0.00,0.00,0.00\n"
        b"2026-06-03,Dinner,Dining out,40.00,EUR,-20.00,20.00,0.00\n\n"
        b"2026-06-30,Total balance, , ,EUR,-20.00,20.00,0.00\n"
    )
    kw = {"people": {"Sam": sam.pk, "Alex": alex.pk, "Kim": "ignore"}}
    assert code_of(prepare, group, data, personal={"3": "Kim"}, **kw) == "invalid_request"
    assert code_of(prepare, group, data, personal={"3": "Nobody"}, **kw) == "invalid_request"
    assert code_of(prepare, group, data, personal={"3": 1}, **kw) == "invalid_request"
    assert prepare(group, data, personal={"3": "Alex"}, **kw).personal["by_hand"] == 1


def test_marker_for_unknown_person_is_400():
    group, members = make_group()
    kw = {"people": people(members)}
    bad = {"Kim": {"text": "K-", "at": "start"}}
    assert code_of(prepare, group, REAL, markers=bad, **kw) == "invalid_request"
    too_long = {"Sam": {"text": "x" * 51, "at": "start"}}
    assert code_of(prepare, group, REAL, markers=too_long, **kw) == "invalid_request"
    assert code_of(prepare, group, REAL, markers={"Sam": "Sam-"}, **kw) == "invalid_request"
    assert prepare(group, REAL, markers=START_MARKERS, **kw).personal["by_marker"] == 3


def test_marker_position_must_be_start_or_end():
    group, members = make_group()
    kw = {"people": people(members)}
    for at in ("middle", None, ""):
        markers = {"Sam": {"text": "Sam-", "at": at}}
        assert code_of(prepare, group, REAL, markers=markers, **kw) == "invalid_request"
    end = {"Sam": {"text": "a-b", "at": "end"}}
    assert prepare(group, REAL, markers=end, **kw).personal["by_marker"] == 1
