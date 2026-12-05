"""`expenses.patch_expense`: a partial edit keeps every stored value it was not given (039)."""

import datetime
import inspect
from decimal import Decimal

import pytest

from ledger.errors import LedgerError
from ledger.models import ExchangeRate, Expense
from ledger.services import expenses
from ledger.services.expenses import create_expense, patch_expense

pytestmark = pytest.mark.django_db

DAY = datetime.date(2026, 10, 1)
NEXT = datetime.date(2026, 10, 2)


@pytest.fixture
def ecb(db):
    # EUR per unit: USD 0.8 on DAY, 0.5 on NEXT; GBP 1.25 on DAY.
    ExchangeRate.objects.create(date=DAY, currency="USD", rate_to_eur=Decimal("1.25"))
    ExchangeRate.objects.create(date=NEXT, currency="USD", rate_to_eur=Decimal("2"))
    ExchangeRate.objects.create(date=DAY, currency="GBP", rate_to_eur=Decimal("0.8"))


@pytest.fixture
def ids(members):
    return sorted(m.id for m in members)


@pytest.fixture
def foreign(group, members, category, ecb):
    """USD 11.00 at an overridden rate 0.9 (the day's ECB rate is 0.8), split equally."""
    ann, ben, cy = members
    return create_expense(
        group,
        description="Taxi NYC",
        amount_cents=990,
        currency="EUR",
        original_amount_cents=1100,
        original_currency="USD",
        rate_used=Decimal("0.9"),
        date=DAY,
        category=category,
        payers={ann.id: 990},
        splits={ann.id: 330, ben.id: 330, cy.id: 330},
        split_type="equal",
        notes="keep me",
    )


@pytest.fixture
def home(group, members, category):
    ann, ben, cy = members
    return create_expense(
        group,
        description="Bread",
        amount_cents=900,
        currency="EUR",
        date=DAY,
        category=category,
        payers={ann.id: 900},
        splits={ann.id: 300, ben.id: 300, cy.id: 300},
        split_type="equal",
        notes="keep me",
    )


def fresh(e: Expense) -> Expense:
    return Expense.objects.get(pk=e.pk)


def test_original_amount_alone_keeps_stored_currency_and_rate(foreign, ids):
    patch_expense(foreign, {"original_amount_cents": 2200}, member_ids=ids)
    e = fresh(foreign)
    assert (e.original_amount_cents, e.original_currency, e.rate_used) == (
        2200,
        "USD",
        Decimal("0.9"),
    )
    assert e.amount_cents == 1980  # at the stored 0.9, not the day's 0.8
    assert sorted(s.owed_cents for s in e.splits.all()) == [660, 660, 660]
    assert e.notes == "keep me"


def test_original_currency_alone_looks_up_the_new_rate(foreign, ids):
    patch_expense(foreign, {"original_currency": "GBP"}, member_ids=ids)
    e = fresh(foreign)
    assert (e.original_amount_cents, e.original_currency, e.rate_used) == (
        1100,
        "GBP",
        Decimal("1.25"),
    )
    assert e.amount_cents == 1375


def test_date_change_on_foreign_expense_looks_up_that_days_rate(foreign, ids):
    patch_expense(foreign, {"date": NEXT}, member_ids=ids)
    e = fresh(foreign)
    assert (e.rate_used, e.amount_cents, e.date) == (Decimal("0.5"), 550, NEXT)


def test_rate_alone_reconverts_the_stored_original(foreign, ids):
    patch_expense(foreign, {"rate_used": Decimal("0.95")}, member_ids=ids)
    e = fresh(foreign)
    assert (e.original_amount_cents, e.original_currency, e.rate_used) == (
        1100,
        "USD",
        Decimal("0.95"),
    )
    assert e.amount_cents == 1045


def test_rate_alone_on_home_currency_expense_is_refused(home, ids):
    with pytest.raises(LedgerError) as err:
        patch_expense(home, {"rate_used": Decimal("0.95")}, member_ids=ids)
    assert err.value.code == "incomplete_original"
    assert fresh(home).amount_cents == 900


def test_rate_with_original_amount_on_home_currency_expense_succeeds(home, ids, ecb):
    patch_expense(
        home,
        {"original_amount_cents": 1000, "original_currency": "USD", "rate_used": Decimal("0.95")},
        member_ids=ids,
    )
    e = fresh(home)
    assert (e.amount_cents, e.original_currency, e.rate_used) == (950, "USD", Decimal("0.95"))


def test_amount_and_original_keys_that_disagree_are_refused(foreign, ids):
    with pytest.raises(LedgerError) as err:
        patch_expense(
            foreign, {"amount_cents": 1000, "original_amount_cents": 2200}, member_ids=ids
        )
    assert err.value.code == "rate_mismatch"
    assert fresh(foreign).original_amount_cents == 1100


def test_amount_and_original_keys_that_agree_succeed(foreign, ids):
    patch_expense(foreign, {"amount_cents": 1980, "original_amount_cents": 2200}, member_ids=ids)
    assert fresh(foreign).amount_cents == 1980


def test_description_alone_keeps_notes_category_and_splits(home, ids, category):
    before = sorted((s.member_id, s.owed_cents) for s in home.splits.all())
    patch_expense(home, {"description": "Rolls"}, member_ids=ids)
    e = fresh(home)
    assert (e.description, e.notes, e.category_id) == ("Rolls", "keep me", category.id)
    assert sorted((s.member_id, s.owed_cents) for s in e.splits.all()) == before


def test_update_expense_requires_notes_and_originals():
    params = inspect.signature(expenses.update_expense).parameters
    for name in ("notes", "original_amount_cents", "original_currency", "rate_used"):
        assert params[name].default is inspect.Parameter.empty, name
        assert params[name].kind is inspect.Parameter.KEYWORD_ONLY, name


def test_update_expense_without_notes_is_a_type_error(home):
    with pytest.raises(TypeError, match="notes"):
        expenses.update_expense(  # type: ignore[call-arg]
            home,
            description="x",
            amount_cents=900,
            currency="EUR",
            date=DAY,
            category=home.category,
            payers={p.member_id: p.paid_cents for p in home.payers.all()},
            splits={s.member_id: s.owed_cents for s in home.splits.all()},
            split_type="equal",
            original_amount_cents=None,
            original_currency=None,
            rate_used=None,
        )
    assert fresh(home).notes == "keep me"
