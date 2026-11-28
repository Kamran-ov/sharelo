"""Ticket 027 fixture: two years of Home spending, a linked EUR trip and a linked JPY trip.

Home EUR: Ann, Bea (profiles), Gus (guest). Owed shares by hand, EUR cents, Home (profiles only):

  2025-10  Rent 100000 (rule)                                         = 100000
  2025-11  Rent 100000 (rule) · Groceries 25000                       = 125000
  2026-10  Rent 100000 (rule) · Groceries 20000 · Taxi 4000           = 124000
  2026-11  Rent 100000 (rule) · Groceries 30000 · Groceries 3000 three ways with Gus
           (Ann+Bea 2000, Gus 1000 is a guest share) · Dining "Pizza" 6000
           · Tokyo 13 (see below)                                     = 138013
  2020-03  Groceries 1000 (Ann personal): six calendar years before 2026

Rome EUR trip (Ann, Bea, guest Tim), linked for both: 2026-07-01 Dining 9000 three ways
(Ann+Bea 6000, Tim 3000 guest), 2026-07-05 Taxi 2000 Ann/Bea → 8000 over 5 days (1600/day).

Tokyo JPY trip (Ann only), linked: 2026-11-10 two personal Groceries of 1040 JPY-cents at
160 JPY/EUR, one rule-created and one manual → ONE cell (date, Ann, Groceries) of 2080 → 13.
The rule part alone converts 1040 → 6.5 → 6 (half-even), so fixed = 6 and flexible = 13 − 6 = 7,
while the manual part converted on its own would be 6: the mixed cell of plan review round 1.

Lone EUR (Dee, unlinked): 2026-11-12 Taxi 900, never in Home.
"""

import datetime

from django.contrib.auth import get_user_model

from accounts.models import Profile
from ledger.models import Category, ExchangeRate, Expense, Member
from ledger.services.expenses import create_expense_from_preset
from ledger.services.groups import create_group, join_group_by_token
from ledger.services.recurring import create_rule

D = datetime.date
NOV = (D(2026, 11, 1), D(2026, 11, 30))
OCT = (D(2026, 10, 1), D(2026, 10, 31))
NOV_2025 = (D(2025, 11, 1), D(2025, 11, 30))
YEAR = (D(2026, 1, 1), D(2026, 12, 31))
TOKYO_DAY = D(2026, 11, 10)


def make_profile(name: str) -> Profile:
    user = get_user_model().objects.create_user(username=name.lower(), password="x-pw-9-long")
    return Profile.objects.create(user=user, display_name=name)


def cat(parent: str, name: str) -> Category:
    return Category.objects.get(parent__name=parent, name=name)


def top(name: str) -> Category:
    return Category.objects.get(parent__isnull=True, name=name)


class InsightsWorld:
    def __init__(self):
        self.rent, self.groceries = cat("Home", "Rent"), cat("Food and drink", "Groceries")
        self.dining, self.taxi = cat("Food and drink", "Dining out"), cat("Transportation", "Taxi")
        self.food, self.home_cat, self.transport = (
            top("Food and drink"),
            top("Home"),
            top("Transportation"),
        )
        self.a, self.b = make_profile("Ann"), make_profile("Bea")
        self.home = create_group(self.a, "Home", "EUR", as_main=True)
        join_group_by_token(self.home.share_token, "Bea", profile=self.b, as_main=True)
        self.gus = join_group_by_token(self.home.share_token, "Gus")
        self.ann, self.bea = self.member(self.home, self.a), self.member(self.home, self.b)
        pair = [self.ann, self.bea]

        self.rule = create_rule(
            self.home,
            description="Rent",
            amount_cents=100000,
            payer=self.ann,
            split_type="equal",
            category=self.rent,
            frequency="monthly",
            day_of_month=1,
            start_date=D(2025, 10, 1),
        )
        for day in (D(2025, 10, 1), D(2025, 11, 1), D(2026, 10, 1), D(2026, 11, 1)):
            self.ruled(self.spend(self.home, self.ann, 100000, self.rent, day, pair, "Rent"))
        self.spend(self.home, self.bea, 25000, self.groceries, D(2025, 11, 8), pair)
        self.spend(self.home, self.bea, 20000, self.groceries, D(2026, 10, 8), pair)
        self.spend(self.home, self.ann, 4000, self.taxi, D(2026, 10, 9), pair)
        self.spend(self.home, self.bea, 30000, self.groceries, D(2026, 11, 8), pair, "Market")
        self.spend(self.home, self.ann, 3000, self.groceries, D(2026, 11, 9), [*pair, self.gus])
        self.spend(self.home, self.ann, 6000, self.dining, D(2026, 11, 18), pair, "Pizza")
        self.spend(self.home, self.ann, 1000, self.groceries, D(2020, 3, 10), preset="personal")

        self.rome = create_group(self.a, "Rome", "EUR")
        join_group_by_token(self.rome.share_token, "Bea", profile=self.b)
        self.tim = join_group_by_token(self.rome.share_token, "Tim")
        r_ann, r_bea = self.member(self.rome, self.a), self.member(self.rome, self.b)
        self.spend(self.rome, r_ann, 9000, self.dining, D(2026, 7, 1), [r_ann, r_bea, self.tim])
        self.spend(self.rome, r_bea, 2000, self.taxi, D(2026, 7, 5), [r_ann, r_bea])

        self.tokyo = create_group(self.a, "Tokyo", "JPY")
        ExchangeRate.objects.create(date=TOKYO_DAY, currency="JPY", rate_to_eur=160)
        t_ann = self.member(self.tokyo, self.a)
        self.tokyo_rule = create_rule(
            self.tokyo,
            description="Rice box",
            amount_cents=1040,
            payer=t_ann,
            split_type="personal",
            category=self.groceries,
            frequency="monthly",
            day_of_month=10,
            start_date=TOKYO_DAY,
        )
        rice = self.spend(self.tokyo, t_ann, 1040, self.groceries, TOKYO_DAY, preset="personal")
        Expense.objects.filter(pk=rice.pk).update(recurring_rule=self.tokyo_rule)
        self.spend(self.tokyo, t_ann, 1040, self.groceries, TOKYO_DAY, preset="personal")

        self.d = make_profile("Dee")
        self.lone = create_group(self.d, "Lone", "EUR", as_main=True)
        self.spend(self.lone, self.member(self.lone, self.d), 900, self.taxi, D(2026, 11, 12), None)

    def ruled(self, expense: Expense) -> Expense:
        Expense.objects.filter(pk=expense.pk).update(recurring_rule=self.rule)
        return expense

    @staticmethod
    def spend(group, payer, cents, category, day, members=None, description="x", preset=None):
        return create_expense_from_preset(
            group,
            preset=preset or ("equal" if members else "personal"),
            payer_id=payer.id,
            member_ids=[m.id for m in members] if members else None,
            description=description,
            amount_cents=cents,
            currency=group.currency,
            date=day,
            category=category,
        )

    @staticmethod
    def member(group, profile) -> Member:
        return Member.objects.get(group=group, profile=profile)
