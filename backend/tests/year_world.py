"""Ticket 065 fixture, today = 24 December 2026. Ann and Bea share Life; Gus is a guest there.

Life EUR, cents (Ann / Bea / Gus):
  2024-03-14 Groceries  10000  5000/5000            the first expense: 2024 starts in March
  2025-01-10 Esselunga  20000 10000/10000
  2025-03-03 Taxi        4000  2000/2000
  2025-06-05 Dining      8000  Ann personal
  2025-12-30 Coat       30000 15000/15000           after the 24th: not in "the same days"
  2026-01-05 Esselunga  30000 15000/15000
  2026-01-20, 02-06, 03-07 Bar Luce 500 each, half  three cheap visits
  2026-05-01 Rent       50001 25001/25000           rule-created
  2026-06-10 Gift 50.00  5000  Bea personal
  2026-08-08 Market hall 3000  1000/1000/1000
  2026-11-02 Cab         1200  Ann personal
  2026: Ann 42951, Bea 46750, Gus 1000 = 90701. 2025: Ann 35000, Bea 27000 = 62000.

Linked by both: Rome EUR (trip; Tim is a guest) 1 and 3 July: Ann 4000, Bea 4000 = 8000 in 3 days.
Kyoto JPY (trip, 160 JPY/EUR) 10 September: 10000 EUR-cents. Flat EUR (kind other, NOT a trip)
15 January 40000 and 15 October 1000 = 41000.
  Home 2026: Ann 42951+4000+5000+20500 = 72451, Bea 46750+4000+5000+20500 = 76250 = 148701.
  Home 1 Jan – 24 Dec 2025 = 32000.
"""

import datetime

from ledger.models import ExchangeRate, Group
from ledger.services.groups import add_placeholder_member, create_group, join_group_by_token
from ledger.services.recurring import create_rule
from tests.insights_world import cat, make_profile
from tests.people_world import PeopleWorld, add

D = datetime.date
TODAY = D(2026, 12, 24)


class YearWorld:
    member = staticmethod(PeopleWorld.member)

    def __init__(self):
        self.groceries = cat("Food and drink", "Groceries")
        self.dining = cat("Food and drink", "Dining out")
        self.taxi, self.rent = cat("Transportation", "Taxi"), cat("Home", "Rent")
        self.clothing, self.gifts = cat("Life", "Clothing"), cat("Life", "Gifts")
        self.power = cat("Utilities", "Electricity")
        self.a, self.b = make_profile("Ann"), make_profile("Bea")
        self.life = create_group(self.a, "Life", "EUR", as_main=True)
        join_group_by_token(self.life.share_token, "Bea", profile=self.b, as_main=True)
        self.gus = join_group_by_token(self.life.share_token, "Gus")
        self.ann, self.bea = self.member(self.life, self.a), self.member(self.life, self.b)
        ann, bea, gus = self.ann, self.bea, self.gus
        self.rule = create_rule(
            self.life,
            description="Rent",
            amount_cents=50001,
            payer=bea,
            split_type="exact",
            split_params={"cents": {str(ann.id): 25001, str(bea.id): 25000, str(gus.id): 0}},
            category=self.rent,
            frequency="yearly",
            month=5,
            day_of_month=1,
            start_date=D(2026, 5, 1),
        )
        half = self.half
        half(D(2024, 3, 14), 10000, self.groceries, "Market")
        half(D(2025, 1, 10), 20000, self.groceries, "Esselunga")
        half(D(2025, 3, 3), 4000, self.taxi, "Taxi")
        self.personal(ann, D(2025, 6, 5), 8000, self.dining, "Birthday")
        half(D(2025, 12, 30), 30000, self.clothing, "Coat")
        half(D(2026, 1, 5), 30000, self.groceries, "Esselunga")
        for day in (D(2026, 1, 20), D(2026, 2, 6), D(2026, 3, 7)):
            half(day, 500, self.dining, "Bar Luce")
        add(
            self.life,
            {bea: 50001},
            {ann: 25001, bea: 25000, gus: 0},
            self.rent,
            D(2026, 5, 1),
            description="Rent",
            source="recurring",
            external_id="rule:x:2026-05-01",
            recurring_rule=self.rule,
        )
        self.personal(bea, D(2026, 6, 10), 5000, self.gifts, "Gift 50.00")
        add(
            self.life,
            {ann: 3000},
            {ann: 1000, bea: 1000, gus: 1000},
            self.groceries,
            D(2026, 8, 8),
            "equal",
            "Market hall",
        )
        self.personal(ann, D(2026, 11, 2), 1200, self.taxi, "Cab")

        self.rome, r_ann, r_bea = self.linked("Rome", "EUR", "trip")
        tim = add_placeholder_member(self.rome, "Tim", r_ann)
        three = {r_ann: 3000, r_bea: 3000, tim: 3000}
        add(self.rome, {r_ann: 9000}, three, self.dining, D(2026, 7, 1), "equal", "Carbonara")
        self.half(D(2026, 7, 3), 2000, self.taxi, "Taxi", self.rome, (r_ann, r_bea))
        ExchangeRate.objects.create(date=D(2026, 9, 10), currency="JPY", rate_to_eur=160)
        self.kyoto, k_ann, k_bea = self.linked("Kyoto", "JPY", "trip")
        self.half(D(2026, 9, 10), 1600000, self.groceries, "Nishiki", self.kyoto, (k_ann, k_bea))
        self.flat, f_ann, f_bea = self.linked("Flat", "EUR", "other")
        self.f_ann = f_ann
        for day, cents in ((D(2026, 1, 15), 40000), (D(2026, 10, 15), 1000)):
            self.half(day, cents, self.power, "Power", self.flat, (f_ann, f_bea))

    def linked(self, name, currency, kind):
        group = create_group(self.a, name, currency)
        join_group_by_token(group.share_token, "Bea", profile=self.b)
        Group.objects.filter(pk=group.pk).update(kind=kind)
        group.refresh_from_db()
        return group, self.member(group, self.a), self.member(group, self.b)

    def half(self, day, cents, category, description="x", group=None, who=None):
        one, two = who or (self.ann, self.bea)
        shares = {one: cents - cents // 2, two: cents // 2}
        return add(group or self.life, {one: cents}, shares, category, day, "equal", description)

    def personal(self, who, day, cents, category, description="x"):
        return add(self.life, {who: cents}, {who: cents}, category, day, "personal", description)
