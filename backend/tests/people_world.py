"""Ticket 063 fixture: a household (Ann, Bea) with one guest, a foreign trip and a private trip.

Life EUR (main group of Ann and Bea; Gus is a guest). November 2026, cents, as payers → shares:

  1  Groceries 1000  Ann            → 334 Ann, 333 Bea, 333 Gus        (three ways, uneven)
  2  Groceries 1001  Bea            → 334 Ann, 667 Bea                 (percentage 33.33/66.67)
  3  Dining    2500  Ann 2000, Bea 500 → 1250 Ann, 1250 Bea            (two payers)
  4  Dining     700  Ann            → 700 Bea                          (full for the other)
  5  Taxi       900  Ann            → 900 Ann                          (personal)
  6  Rent     50001  Bea            → 25001 Ann, 25000 Bea             (rule-created)

  Spent: Ann 27819, Bea 27950, Gus 333 = 56102.  Paid: Ann 4600, Bea 51502, Gus 0 = 56102.
  Personal: Ann 900 (5), Bea 700 (4).

Kyoto JPY at 160 JPY/EUR (Ann is "Annie" there; Bea; Tim has his own Home), linked by both:
  10 Nov Groceries 1040 Ann personal; 10 Nov Groceries 2080 Ann, equal Ann/Bea (1040 each);
  11 Nov Dining 4800 Tim, equal three ways (1600 each).
  Ann's 10 Nov Groceries are one date and category with both kinds: 1040 → 6.5 → 6 personal and
  6 shared, 12 together (2080 converted at once would be 13).
"""

import datetime

from ledger.models import ExchangeRate, Expense, Member
from ledger.services.expenses import create_expense
from ledger.services.groups import create_group, join_group_by_token
from ledger.services.recurring import create_rule
from tests.insights_world import cat, make_profile

D = datetime.date
NOV = (D(2026, 11, 1), D(2026, 11, 30))
SPENT = {"ann": 27819, "bea": 27950, "gus": 333}
PAID = {"ann": 4600, "bea": 51502, "gus": 0}
TOTAL = 56102


def nov(day: int) -> datetime.date:
    return D(2026, 11, day)


def add(group, payers, splits, category, day, split_type="exact", description="x", **extra):
    return create_expense(
        group,
        description=description,
        amount_cents=sum(payers.values()),
        currency=group.currency,
        date=day,
        category=category,
        payers={m.id: c for m, c in payers.items()},
        splits={m.id: c for m, c in splits.items()},
        split_type=split_type,
        **extra,
    )


class PeopleWorld:
    def __init__(self):
        self.groceries, self.dining = (
            cat("Food and drink", "Groceries"),
            cat("Food and drink", "Dining out"),
        )
        self.taxi, self.rent = cat("Transportation", "Taxi"), cat("Home", "Rent")
        self.food = self.groceries.parent
        self.a, self.b, self.t = make_profile("Ann"), make_profile("Bea"), make_profile("Tim")
        self.life = create_group(self.a, "Life", "EUR", as_main=True)
        join_group_by_token(self.life.share_token, "Bea", profile=self.b, as_main=True)
        self.gus = join_group_by_token(self.life.share_token, "Gus")
        self.ann, self.bea = self.member(self.life, self.a), self.member(self.life, self.b)
        ann, bea, gus = self.ann, self.bea, self.gus

        add(
            self.life,
            {ann: 1000},
            {ann: 334, bea: 333, gus: 333},
            self.groceries,
            nov(2),
            description="Market",
        )
        add(
            self.life,
            {bea: 1001},
            {ann: 334, bea: 667},
            self.groceries,
            nov(3),
            "percentage",
        )
        add(
            self.life,
            {ann: 2000, bea: 500},
            {ann: 1250, bea: 1250},
            self.dining,
            nov(4),
            "equal",
        )
        self.for_bea = add(self.life, {ann: 700}, {bea: 700}, self.dining, nov(5), "full_for_other")
        add(self.life, {ann: 900}, {ann: 900}, self.taxi, nov(6), "personal")
        self.rule = create_rule(
            self.life,
            description="Rent",
            amount_cents=50001,
            payer=bea,
            split_type="equal",
            category=self.rent,
            frequency="monthly",
            day_of_month=1,
            start_date=nov(1),
        )
        add(
            self.life,
            {bea: 50001},
            {ann: 25001, bea: 25000, gus: 0},
            self.rent,
            nov(1),
            description="Rent",
            source="recurring",
            external_id="rule:x:2026-11-01",
            recurring_rule=self.rule,
        )

        create_group(self.t, "Tim's", "EUR", as_main=True)
        self.kyoto = create_group(self.a, "Kyoto", "JPY")
        annie = self.member(self.kyoto, self.a)
        Member.objects.filter(pk=annie.pk).update(display_name="Annie")
        join_group_by_token(self.kyoto.share_token, "Bea", profile=self.b)
        join_group_by_token(self.kyoto.share_token, "Tim", profile=self.t)
        self.k_ann, self.k_bea, self.k_tim = (
            self.member(self.kyoto, p) for p in (self.a, self.b, self.t)
        )
        k_ann, k_bea, k_tim = self.k_ann, self.k_bea, self.k_tim
        for day in (nov(10), nov(11)):
            ExchangeRate.objects.create(date=day, currency="JPY", rate_to_eur=160)
        add(self.kyoto, {k_ann: 1040}, {k_ann: 1040}, self.groceries, nov(10), "personal")
        add(
            self.kyoto,
            {k_ann: 2080},
            {k_ann: 1040, k_bea: 1040},
            self.groceries,
            nov(10),
            "equal",
        )
        add(
            self.kyoto,
            {k_tim: 4800},
            {k_ann: 1600, k_bea: 1600, k_tim: 1600},
            self.dining,
            nov(11),
            "equal",
        )

    @staticmethod
    def member(group, profile) -> Member:
        return Member.objects.get(group=group, profile=profile)

    def secret_trip(self):
        """Only Bea is in it, and she has it linked into the shared Home."""
        secret = create_group(self.b, "Secret trip", "EUR")
        me = self.member(secret, self.b)
        add(
            secret,
            {me: 12345},
            {me: 12345},
            self.groceries,
            nov(12),
            "personal",
            "Secret shop",
        )
        create_rule(
            secret,
            description="Secret box",
            amount_cents=999,
            payer=me,
            split_type="personal",
            category=self.dining,
            frequency="monthly",
            day_of_month=1,
            start_date=nov(1),
        )
        return secret


def live_total(group, f, t) -> int:
    """The group's total straight from the expense amounts: independent of every report."""
    return sum(
        Expense.objects.filter(group=group, date__gte=f, date__lte=t).values_list(
            "amount_cents", flat=True
        )
    )
