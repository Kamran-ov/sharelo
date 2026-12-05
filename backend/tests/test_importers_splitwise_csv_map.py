"""Pure mapping of Splitwise CSV rows; member ids are plain ints, no database."""

import datetime
from decimal import Decimal

import pytest

from importers.splitwise.csv import CsvRow
from importers.splitwise.csv_mapper import (
    CsvExpense,
    CsvPayment,
    CsvSkipped,
    CsvUnassigned,
    Marker,
    PersonalChoice,
    assign_external_ids,
    external_id_for,
    map_row,
    match_marker,
)
from importers.splitwise.mapper import NameCategoryMap
from ledger.errors import LedgerError

OURS = [
    (1, None, "Food and drink"),
    (2, "Food and drink", "Groceries"),
    (3, "Food and drink", "Other"),
    (4, None, "Home"),
    (5, "Home", "Other"),
    (6, "Home", "Rent"),
    (7, None, "Uncategorized"),
    (8, "Uncategorized", "General"),
    (9, "Food and drink", "Dining out"),
]
CATEGORIES = NameCategoryMap(OURS)
ALEX, SAM, ROBIN, KIM = 10, 20, 30, 40
PEOPLE = {"Alex": ALEX, "Sam": SAM, "Robin": ROBIN, "Kim": KIM}
DAY = datetime.date(2026, 3, 2)


def row(
    cost: int,
    category: str = "Groceries",
    currency: str = "EUR",
    line: int = 2,
    description: str = "Row",
    day: datetime.date = DAY,
    **nets: int,
) -> CsvRow:
    return CsvRow(line, day, description, category, cost, currency, nets)


def mapped(r: CsvRow, *, people=PEOPLE, group_id: int = 1, rate=None, personal=None):
    def rate_for(day, currency):
        if rate is None:
            raise LedgerError("no_rate", f"{currency} {day}")
        return rate

    return map_row(
        r,
        member_for=people,
        categories=CATEGORIES,
        group_id=group_id,
        group_currency="EUR",
        rate_for=rate_for,
        personal=personal,
    )


def code_of(r: CsvRow, **kw) -> str:
    with pytest.raises(LedgerError) as exc:
        mapped(r, **kw)
    return exc.value.code


def test_single_payer_equal_row_pays_cost_and_owes_half():
    e = mapped(row(5000, Alex=2500, Sam=-2500))
    assert isinstance(e, CsvExpense)
    assert (e.payers, e.splits, e.split_type) == ({ALEX: 5000}, {ALEX: 2500, SAM: 2500}, "equal")
    assert e.nets() == {ALEX: 2500, SAM: -2500}


def test_paid_for_other_row_is_full_for_other():
    e = mapped(row(2400, Alex=-2400, Sam=2400))
    assert (e.payers, e.splits, e.split_type) == ({SAM: 2400}, {ALEX: 2400}, "full_for_other")


def test_unequal_row_is_exact():
    e = mapped(row(120000, "Rent", Alex=-48000, Sam=48000))
    assert (e.payers, e.splits, e.split_type) == ({SAM: 120000}, {ALEX: 48000, SAM: 72000}, "exact")


def test_multi_payer_row_paid_and_owed_each_sum_to_cost():
    e = mapped(row(10000, "Dining out", Alex=3500, Sam=1500, Robin=-2500, Kim=-2500))
    assert e.payers == {ALEX: 6000, SAM: 4000}
    assert e.splits == {ALEX: 2500, SAM: 2500, ROBIN: 2500, KIM: 2500}
    assert sum(e.payers.values()) == sum(e.splits.values()) == 10000
    assert e.split_type == "equal"


def test_exact_three_way_row_keeps_the_files_cents():
    e = mapped(row(1000, Sam=-333, Robin=666, Kim=-333))
    assert e.payers == {ROBIN: 1000}
    assert e.splits == {SAM: 333, ROBIN: 334, KIM: 333}
    assert e.adjustments == []


def test_unreconciled_cent_goes_to_lowest_member_and_is_counted():
    e = mapped(row(1000, Robin=501, Kim=-500))
    # Owed sums to 9.99; the cent goes to the lowest member id among the row's owers (Robin),
    # never to Alex or Sam who are not in the row.
    assert e.payers == {ROBIN: 1000}
    assert e.splits == {ROBIN: 500, KIM: 500}
    assert [(a.member_id, a.delta) for a in e.adjustments] == [(ROBIN, -1)]


def test_gap_over_one_cent_refused():
    assert code_of(row(1000, Robin=502, Kim=-500)) == "splitwise_sum_mismatch"


def test_payment_row_is_settlement_from_positive_to_negative():
    p = mapped(row(5000, "Payment", description="Kim paid Alex", Alex=-5000, Kim=5000))
    assert isinstance(p, CsvPayment)
    assert (p.from_member_id, p.to_member_id, p.amount_cents) == (KIM, ALEX, 5000)
    assert p.nets() == {KIM: 5000, ALEX: -5000}
    assert p.notes == "Kim paid Alex"


def test_payment_with_two_payers_refused():
    bad = row(5000, "payment", Alex=-5000, Kim=2500, Sam=2500)
    assert code_of(bad) == "splitwise_payment_shape"
    assert code_of(row(5000, "Payment", Alex=-4000, Kim=4000)) == "splitwise_payment_shape"


def test_all_zero_row_in_multi_person_file_is_unassigned():
    # Re-aimed by 045 (was test_all_zero_row_skipped_as_no_effect): such a row is never
    # dropped and never guessed; it waits for a person or Skip.
    u = mapped(row(3000, "Other", Alex=0, Sam=0))
    assert isinstance(u, CsvUnassigned) and u.nets() == {}
    s = mapped(row(3000, "Other", Alex=0, Sam=0), personal="skip")
    assert isinstance(s, CsvSkipped) and s.reason == "personal_skipped" and s.key == u.key
    e = mapped(row(3000, "Other", Alex=0, Sam=0), personal=PersonalChoice(SAM, "Row", "hand"))
    assert isinstance(e, CsvExpense)
    assert (e.payers, e.splits, e.split_type, e.personal_how) == (
        {SAM: 3000},
        {SAM: 3000},
        "personal",
        "hand",
    )
    assert e.nets() == {SAM: 0}


def test_zero_net_row_id_does_not_depend_on_choice():
    r = row(3000, "Other", description="Alex- coffee", Alex=0, Sam=0)
    variants = [
        mapped(r),
        mapped(r, personal="skip"),
        mapped(r, personal=PersonalChoice(ALEX, "coffee", "marker")),
        mapped(r, personal=PersonalChoice(SAM, "Alex- coffee", "hand")),
    ]
    for v in variants:  # each as its own upload: dup index 0
        assign_external_ids([v])
    key = "\x1f".join(["1", "2026-03-02", "Alex- coffee", "3000", "EUR", ""])
    assert {v.external_id for v in variants} == {external_id_for(key, 0, "EUR")}


def test_ids_of_non_zero_rows_unchanged_by_zero_net_rows():
    shared = [row(5000, line=3, Alex=2500, Sam=-2500), row(5000, line=5, Alex=2500, Sam=-2500)]
    zero = row(5000, line=4, Alex=0, Sam=0)
    alone = [mapped(r) for r in shared]
    assign_external_ids(alone)
    mixed = [mapped(shared[0]), mapped(zero), mapped(shared[1])]
    assign_external_ids(mixed)
    assert [mixed[0].external_id, mixed[2].external_id] == [a.external_id for a in alone]
    assert mixed[1].external_id not in {a.external_id for a in alone}


def test_foreign_zero_net_row_becomes_converted_personal_expense():
    r = row(2000, "Groceries", "USD", Alex=0, Sam=0)
    e = mapped(r, rate=Decimal("0.8"), personal=PersonalChoice(ALEX, "Row", "hand"))
    assert (e.amount_cents, e.payers, e.splits) == (1600, {ALEX: 1600}, {ALEX: 1600})
    assert (e.original_amount_cents, e.original_currency, e.rate_used) == (
        2000,
        "USD",
        Decimal("0.8"),
    )


SAM_ALEX = {"Sam": Marker("Sam-", "start"), "Alex": Marker("Alex-", "start")}


def test_start_marker_assigns_and_strips_case_insensitively():
    assert match_marker("  alex-  Coffee ", SAM_ALEX) == match_marker("ALEX- Coffee", SAM_ALEX)
    m = match_marker("  alex-  Coffee ", SAM_ALEX)
    assert (m.name, m.description, m.ambiguous) == ("Alex", "Coffee", ())
    assert match_marker("Sam- flight a-b", SAM_ALEX).description == "flight a-b"
    # Casefolding changes length here; the cut is still made on the original text.
    m = match_marker("STRASSE- Bier", {"Kim": Marker("straße-", "start")})
    assert (m.name, m.description) == ("Kim", "Bier")


def test_end_marker_assigns_and_strips():
    markers = {"Alex": Marker("(A)", "end"), "Sam": Marker(" - sam ", "end")}
    m = match_marker("Coffee (a)", markers)
    assert (m.name, m.description) == ("Alex", "Coffee")
    assert match_marker("Tickets - Sam", markers).description == "Tickets"


def test_marker_on_the_other_side_does_not_match():
    m = match_marker("coffee Alex-", SAM_ALEX)
    assert (m.name, m.description) == (None, "coffee Alex-")
    assert match_marker("(A) Coffee", {"Alex": Marker("(A)", "end")}).name is None


def test_row_matching_two_peoples_markers_stays_unresolved():
    markers = {"Alex": Marker("K", "start"), "Sam": Marker("k:", "start")}
    m = match_marker("K: coffee", markers)
    assert (m.name, m.description, m.ambiguous) == (None, "K: coffee", ("Alex", "Sam"))
    both_sides = {"Alex": Marker("A-", "start"), "Sam": Marker("(S)", "end")}
    assert match_marker("A- lunch (S)", both_sides).ambiguous == ("Alex", "Sam")


def test_marker_leaving_an_empty_description_is_not_a_match():
    assert match_marker("Alex-", SAM_ALEX).name is None
    assert match_marker(" alex-   ", SAM_ALEX).name is None


def test_empty_marker_text_matches_nothing():
    markers = {"Alex": Marker("", "start"), "Sam": Marker("   ", "end")}
    assert match_marker("coffee", markers) == match_marker("coffee", {})
    assert match_marker("coffee", markers).name is None


def test_zero_cost_row_skipped():
    s = mapped(row(0, Alex=0, Sam=0))
    assert isinstance(s, CsvSkipped) and s.reason == "zero_cost"


def test_person_columns_exceeding_cost_refused():
    assert code_of(row(1000, Alex=1500, Sam=-1500)) == "splitwise_csv_row"
    assert code_of(row(1000, Alex=-1, Sam=0)) == "splitwise_csv_row"


def test_unmapped_person_with_amount_refused():
    assert code_of(row(1000, Alex=500, Zoe=-500)) == "unmapped_person"


def test_category_by_name_unique_child_parent_and_fallback():
    assert CATEGORIES.resolve("Groceries") == (2, None)
    assert CATEGORIES.resolve(" groceries ") == (2, None)
    assert CATEGORIES.resolve("Home") == (4, None)
    assert CATEGORIES.resolve("Other") == (8, "Other")  # under two parents: ambiguous
    assert CATEGORIES.resolve("Snacks") == (8, "Snacks")
    assert CATEGORIES.resolve("Food and drink - Snacks") == (8, "Food and drink - Snacks")
    e = mapped(row(5000, "Snacks", Alex=2500, Sam=-2500))
    assert (e.category_id, e.unknown_category) == (8, "Snacks")


def test_parent_dash_other_maps_to_that_parents_other():
    assert CATEGORIES.resolve("Food and drink - Other") == (3, None)
    assert CATEGORIES.resolve(" home - other ") == (5, None)
    assert CATEGORIES.resolve("Home - Rent") == (6, None)
    e = mapped(row(5000, "Food and drink - Other", Alex=2500, Sam=-2500))
    assert (e.category_id, e.unknown_category) == (3, None)


def test_unknown_parent_dash_child_falls_back_and_is_counted():
    assert CATEGORIES.resolve("Life - Other") == (8, "Life - Other")  # no Life in OURS
    assert CATEGORIES.resolve("Food and drink - Rent") == (8, "Food and drink - Rent")
    e = mapped(row(5000, "Nope - Other", Alex=2500, Sam=-2500))
    assert (e.category_id, e.unknown_category) == (8, "Nope - Other")


def ids_of(*rows: CsvRow, people=PEOPLE, group_id: int = 1) -> list[str]:
    out = [mapped(r, people=people, group_id=group_id) for r in rows]
    assign_external_ids(out)
    return [r.external_id for r in out]


def test_external_id_survives_rename_new_zero_column_and_column_order():
    first = ids_of(row(5000, Alex=2500, Sam=-2500))
    renamed = ids_of(
        row(5000, Kim=0, **{"Sam B.": -2500}, Alex=2500),
        people={"Alex": ALEX, "Sam B.": SAM, "Kim": KIM},
    )
    recategorised = ids_of(row(5000, "Dining out", Alex=2500, Sam=-2500))
    assert first == renamed == recategorised
    assert first[0].startswith("swcsv:EUR:") and len(first[0]) == len("swcsv:EUR:") + 64


def test_payment_id_survives_a_rename_in_its_generated_description():
    before = ids_of(row(100, "Payment", description="Alex paid Sam", Alex=100, Sam=-100))
    after = ids_of(row(100, "Payment", description="Alex paid Sam B.", Alex=100, Sam=-100))
    assert before == after


def test_identical_rows_get_distinct_ids():
    same = row(300, "Dining out", Alex=150, Sam=-150)
    two = ids_of(same, same)
    three = ids_of(same, same, same)
    assert len(set(two)) == 2
    assert three[:2] == two
    other = ids_of(row(300, "Dining out", description="Other", Alex=150, Sam=-150))
    assert other[0] not in two


def test_external_id_differs_per_target_group():
    r = row(5000, Alex=2500, Sam=-2500)
    assert ids_of(r, group_id=1) != ids_of(r, group_id=2)


def test_foreign_row_converted_at_rate_and_flagged():
    e = mapped(row(2000, "Other", "USD", Alex=-1000, Sam=1000), rate=Decimal("0.8"))
    assert (e.amount_cents, e.original_amount_cents, e.original_currency) == (1600, 2000, "USD")
    assert e.rate_used == Decimal("0.8")
    assert sum(e.payers.values()) == sum(e.splits.values()) == 1600
    assert e.nets() == {ALEX: -800, SAM: 800}
    p = mapped(row(1000, "Payment", "USD", Alex=1000, Sam=-1000), rate=Decimal("0.8"))
    assert p.amount_cents == 800 and "Splitwise: 10.00 USD" in p.notes


def test_foreign_row_without_rate_is_a_row_error():
    assert code_of(row(2000, "Other", "USD", Alex=-1000, Sam=1000)) == "no_rate"
