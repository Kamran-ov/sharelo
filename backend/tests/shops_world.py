"""Ticket 031 fixture: shop expenses in a Home group, November 2026.

Home EUR: Ann, Bea (profiles), Gus (guest). Home shares (profiles only), EUR cents:
  "ESSELUNGA SPA 4417" revolut 6000 Ann/Bea                → 6000
  "Esselunga 0921"     wise    4000 Ann/Bea                → 4000   } Esselunga: 2 visits, 10000
  "Esselunga"          manual  3000 Gus personal (guest)    → 0, not a visit
  "Esselunga"          splitwise 5000 Ann/Bea               → not a shop source
  "Bar Mario"          manual  1500 Ann personal            → 1500
  "Rent"               recurring 90000 Ann/Bea              → not a shop source
"""

from ledger.models import Expense
from ledger.services import merchants
from ledger.services.expenses import create_expense_from_preset
from ledger.services.groups import create_group, join_group_by_token
from tests.insights_world import D, cat, make_profile

NOV = (D(2026, 11, 1), D(2026, 11, 30))


class ShopsWorld:
    def __init__(self, *, remember: bool = True):
        self.groceries = cat("Food and drink", "Groceries")
        self.a, self.b = make_profile("Ann"), make_profile("Bea")
        self.home = create_group(self.a, "Home", "EUR", as_main=True)
        join_group_by_token(self.home.share_token, "Bea", profile=self.b, as_main=True)
        self.gus = join_group_by_token(self.home.share_token, "Gus")
        self.ann = self.home.members.get(profile=self.a)
        self.bea = self.home.members.get(profile=self.b)
        pair = [self.ann, self.bea]
        self.e1 = self.spend(
            "ESSELUNGA SPA 4417", 6000, D(2026, 11, 3), pair, source="revolut", external_id="r1"
        )
        self.e2 = self.spend(
            "Esselunga 0921", 4000, D(2026, 11, 10), pair, source="wise", external_id="w1"
        )
        self.guest_only = self.spend("Esselunga", 3000, D(2026, 11, 11), payer=self.gus)
        self.spend("Esselunga", 5000, D(2026, 11, 12), pair, source="splitwise", external_id="s1")
        self.bar = self.spend("Bar Mario", 1500, D(2026, 11, 14))
        self.spend("Rent", 90000, D(2026, 11, 1), pair, source="recurring", external_id="rule:x")
        if remember:
            merchants.learn(
                self.home,
                text="ESSELUNGA SPA 4417",
                description="Esselunga",
                category=self.groceries,
                preset="equal",
            )

    def spend(self, description, cents, day, members=None, payer=None, **rest) -> Expense:
        payer = payer or self.ann
        return create_expense_from_preset(
            self.home,
            preset="equal" if members else "personal",
            payer_id=payer.id,
            member_ids=[m.id for m in members] if members else None,
            description=description,
            amount_cents=cents,
            currency="EUR",
            date=day,
            category=self.groceries,
            **rest,
        )
