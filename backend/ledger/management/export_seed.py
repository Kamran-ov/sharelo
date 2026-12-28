"""`e2e_reset --with-export` (072): a list longer than one page, with what an export can get wrong.

Home, 130 expenses from 1 March 2026 on, one a day:
  63 "Market 001…063", Groceries: amounts all different and not in date order, every third one
     personal to Alice, one paid by both, one paid in USD, one named "=SUM(A1) Market 021"
  67 "Fuel 001…067", Taxi
London in GBP (0.80 GBP per EUR), linked by both, 3 expenses: two Markets and a Fuel.
Bea paid Alice 12.34 on 2 April.
"""

import datetime
from decimal import Decimal

from ledger.models import Category, ExchangeRate, Group, Member
from ledger.services import balances, expenses, groups

FIRST = datetime.date(2026, 3, 1)
MARKETS, FUELS = 63, 67


def _add(group: Group, payers: dict, splits: dict, **fields) -> None:
    expenses.create_expense(
        group,
        amount_cents=sum(payers.values()),
        currency=group.currency,
        payers={m.id: c for m, c in payers.items()},
        splits={m.id: c for m, c in splits.items()},
        **fields,
    )


def _half(cents: int, a: Member, b: Member) -> dict:
    return {a: cents - cents // 2, b: cents // 2}


def seed_export(home: Group) -> None:
    alice = Member.objects.get(group=home, display_name="Alice")
    bea = Member.objects.get(group=home, display_name="Bea")
    groceries = Category.objects.get(is_default=True, name="Groceries")
    taxi = Category.objects.get(is_default=True, name="Taxi")
    for n in range(1, MARKETS + 1):
        cents = 500 + (n * 37 % 64) * 101  # 37 and 64 share no factor: 63 different amounts
        payers, splits, split_type = {alice: cents}, _half(cents, alice, bea), "equal"
        extra: dict = {}
        name = f"Market {n:03d}"
        if n % 3 == 0:
            splits, split_type = {alice: cents}, "personal"
        if n == 20:
            payers, split_type = {alice: cents - 100, bea: 100}, "exact"
        if n == 21:
            name = f"=SUM(A1) {name}"
        if n == 22:
            extra = {
                "original_amount_cents": 2 * cents,
                "original_currency": "USD",
                "rate_used": Decimal("0.5"),
            }
        day = FIRST + datetime.timedelta(days=n - 1)
        _add(
            home,
            payers,
            splits,
            split_type=split_type,
            description=name,
            date=day,
            category=groceries,
            **extra,
        )
    for n in range(1, FUELS + 1):
        cents = 1000 + n
        _add(
            home,
            {bea: cents},
            _half(cents, alice, bea),
            split_type="equal",
            description=f"Fuel {n:03d}",
            date=FIRST + datetime.timedelta(days=n - 1),
            category=taxi,
        )
    balances.record_settlement(home, bea, alice, 1234, datetime.date(2026, 4, 2))

    london = groups.create_group(alice.profile, "London", "GBP")
    groups.join_group_by_token(london.share_token, "Bea", profile=bea.profile)
    l_alice = Member.objects.get(group=london, profile=alice.profile)
    l_bea = Member.objects.get(group=london, profile=bea.profile)
    for n, (name, cents, category) in enumerate(
        (
            ("Borough Market", 3333, groceries),
            ("Camden Market", 777, groceries),
            ("Fuel", 4000, taxi),
        )
    ):
        day = datetime.date(2026, 4, 10 + n)
        ExchangeRate.objects.update_or_create(
            date=day, currency="GBP", defaults={"rate_to_eur": Decimal("0.80"), "source": "ecb"}
        )
        _add(
            london,
            {l_alice: cents},
            _half(cents, l_alice, l_bea),
            split_type="equal",
            description=name,
            date=day,
            category=category,
        )
