"""Ticket 032 fixture: Esselunga in every spelling around the 2024/2025 boundary.

Home EUR: Ann, Bea (profiles), Gus (guest). Rows (EUR cents):
  "ESSELUNGA SPA 4417"  revolut  2025-03-04  6000  Ann/Bea   (staged + resolved, real bank path)
  "ESSELUNGA SPA 4417"  revolut  2024-12-31  2500  Ann/Bea   (Completed 23:30 local = Rome)
  "esselunga milano"    wise     2025-06-01  1800  Ann/Bea
  "Esselunga 0921"      manual   2025-11-20  4000  Ann/Bea
  "Esselunga"           splitwise 2025-01-01 3000  Ann/Bea   (Splitwise 2024-12-31T23:30:00Z,
                                                              Rome 2025-01-01 00:30: real import)
  "Café Rossi"          manual   2025-02-02   350  Ann personal
  "Farmacia Centrale"   manual   2025-05-05  1200  Ann/Bea/Gus
So Esselunga in 2025 = 6000 + 1800 + 4000 + 3000 = 14800 over 4 rows; all years = 5 rows.
"""

import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from importers.banks import review, staging
from importers.splitwise.client import SplitwiseClient
from ledger.models import Expense
from ledger.services.expenses import create_expense_from_preset
from ledger.services.groups import create_group, join_group_by_token
from tests.insights_world import D, cat, make_profile
from tests.splitwise_fakes import ALICE, BEA, CARL, SW_GROUP_ID, FakeClient, sw_expense, sw_user

REVOLUT = (
    "Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance\n"
    "CARD_PAYMENT,Current,2025-03-04 10:00:00,2025-03-04 10:01:00,ESSELUNGA SPA 4417,"
    "-60.00,0.00,EUR,COMPLETED,940.00\n"
    "CARD_PAYMENT,Current,2024-12-31 23:29:00,2024-12-31 23:30:00,ESSELUNGA SPA 4417,"
    "-25.00,0.00,EUR,COMPLETED,1000.00\n"
)
SW_ESSELUNGA = 9001


class SearchWorld:
    def __init__(self, monkeypatch):
        self.groceries = cat("Food and drink", "Groceries")
        self.pharmacy = cat("Life", "Medical expenses")
        self.dining = cat("Food and drink", "Dining out")
        self.a, self.b = make_profile("Ann"), make_profile("Bea")
        self.home = create_group(self.a, "Home", "EUR", as_main=True)
        join_group_by_token(self.home.share_token, "Bea", profile=self.b, as_main=True)
        self.gus = join_group_by_token(self.home.share_token, "Gus")
        self.ann = self.home.members.get(profile=self.a)
        self.bea = self.home.members.get(profile=self.b)
        self.pair = [self.ann, self.bea]

        self.bank = self._bank_rows()
        self.bank_2025 = self.bank["2025-03-04"]
        self.bank_2024 = self.bank["2024-12-31"]
        self.wise = self.spend(
            "esselunga milano", 1800, D(2025, 6, 1), self.pair, source="wise", external_id="w1"
        )
        self.manual = self.spend("Esselunga 0921", 4000, D(2025, 11, 20), self.pair)
        self.splitwise = self._splitwise_row(monkeypatch)
        self.cafe = self.spend("Café Rossi", 350, D(2025, 2, 2), category=self.dining)
        self.pharma = self.spend(
            "Farmacia Centrale",
            1200,
            D(2025, 5, 5),
            [self.ann, self.bea, self.gus],
            category=self.pharmacy,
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
            category=rest.pop("category", self.groceries),
            **rest,
        )

    def _bank_rows(self) -> dict[str, Expense]:
        upload = SimpleUploadedFile("revolut.csv", REVOLUT.encode())
        batch = staging.stage_bank_file(self.home, self.ann, upload).batch
        out = {}
        for row in batch.bank_rows.order_by("date"):
            done = review.resolve_row(
                row, self.ann, "shared", category=self.groceries, preset="equal"
            )
            out[done.expense.date.isoformat()] = done.expense
        return out

    def _splitwise_row(self, monkeypatch) -> Expense:
        client = FakeClient()
        client.expenses = [
            sw_expense(
                SW_ESSELUNGA,
                "30.00",
                [sw_user(ALICE, "30.00", "15.00"), sw_user(BEA, "0.00", "15.00")],
                description="Esselunga",
                date="2024-12-31T23:30:00Z",
            )
        ]
        monkeypatch.setattr(SplitwiseClient, "from_env", classmethod(lambda cls: client))
        call_command(
            "import_splitwise",
            f"--group={SW_GROUP_ID}",
            f"--into={self.home.pk}",
            f"--map={ALICE}={self.ann.pk}",
            f"--map={BEA}={self.bea.pk}",
            f"--map={CARL}={self.gus.pk}",
            stdout=io.StringIO(),
        )
        return Expense.objects.get(source="splitwise", external_id=str(SW_ESSELUNGA))
