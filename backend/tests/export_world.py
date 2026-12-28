"""Ticket 072 fixture: PeopleWorld (Ann and Bea's Life, Gus a guest, the Kyoto trip in JPY) plus
what an export can get wrong: every split type, two payers, a foreign original, a former member,
payments, another household's category, and a second trip where the same friend has another name.

The readers here turn a finished file back into plain values, without the app's own code."""

import csv
import io
import zipfile
from xml.etree import ElementTree

from openpyxl import load_workbook

from ledger.models import ExchangeRate, Expense, Member
from ledger.services import balances, categories
from ledger.services.groups import create_group, end_access, join_group_by_token
from tests.people_world import PeopleWorld, add, nov

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


class ExportWorld(PeopleWorld):
    def __init__(self):
        super().__init__()
        ann, bea, gus = self.ann, self.bea, self.gus
        self.dan = join_group_by_token(self.life.share_token, "Dan")
        three = {ann: 1000}
        add(self.life, three, {ann: 200, bea: 300, self.dan: 500}, self.dining, nov(14), "shares")
        add(self.life, {gus: 999}, {gus: 1, bea: 998}, self.dining, nov(15), "exact")
        end_access(self.life, ann, self.dan.pk)
        ExchangeRate.objects.create(date=nov(13), currency="USD", rate_to_eur="1.1")
        self.foreign = add(
            self.life,
            {ann: 909},
            {ann: 455, bea: 454},
            self.taxi,
            nov(13),
            "equal",
            "Airport",
            original_amount_cents=1000,
            original_currency="USD",
            rate_used=self.usd_rate(),
        )
        balances.record_settlement(self.life, bea, ann, 5000, nov(20), "half of it")
        balances.record_settlement(self.life, gus, bea, 300, nov(25))
        balances.record_settlement(self.kyoto, self.k_bea, self.k_tim, 1600, nov(12))

        # Tim's own category in the trip, and Tim as "Timothy" in a newer trip.
        self.tims = categories.create_category(self.t.main_group_id, "Tim's hobby")
        add(self.kyoto, {self.k_tim: 3200}, {self.k_tim: 3200}, self.tims, nov(11), "personal")
        self.oslo = create_group(self.a, "Oslo", "EUR")
        self.o_tim = join_group_by_token(self.oslo.share_token, "Timothy", profile=self.t)
        self.o_zoe = join_group_by_token(self.oslo.share_token, "Zoe")
        self.o_ann = self.member(self.oslo, self.a)
        add(
            self.oslo,
            {self.o_ann: 1000},
            {self.o_ann: 334, self.o_tim: 333, self.o_zoe: 333},
            self.dining,
            nov(18),
            "equal",
        )

    @staticmethod
    def usd_rate():
        from ledger.services import rates

        return rates.rate(nov(13), "USD", "EUR")


def cents(text: str) -> int:
    """ "1234.56" or "1234,56" → 123456; an empty cell is 0."""
    if text == "":
        return 0
    units, rest = text.replace(",", ".").split(".")
    assert len(rest) == 2, text
    sign = -1 if units.startswith("-") else 1
    return sign * (abs(int(units)) * 100 + int(rest))


def read_csv(data: bytes, delimiter: str = ",") -> list[list[str]]:
    assert data.startswith(b"\xef\xbb\xbf")
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), delimiter=delimiter))


def as_dicts(rows: list[list]) -> list[dict]:
    header, *body = rows
    assert len(set(header)) == len(header), header
    return [dict(zip(header, r, strict=True)) for r in body]


def sheet_xml(data: bytes, number: int = 1) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(f"xl/worksheets/sheet{number}.xml").decode()


def raw_cells(data: bytes, number: int = 1) -> list[list[tuple[str, str]]]:
    """(cell type, content) as they stand in the XML, before any reader interprets them."""
    root = ElementTree.fromstring(sheet_xml(data, number))
    out = []
    for row in root.iterfind(".//m:row", NS):
        cells = []
        for c in row.iterfind("m:c", NS):
            value = c.find("m:v", NS)
            text = value.text if value is not None else c.findtext("m:is/m:t", "", NS)
            cells.append((c.get("t", "n"), text or ""))
        out.append(cells)
    return out


def read_xlsx(data: bytes) -> dict[str, list[list[str]]]:
    """Sheet → rows of texts; numbers as their digits in the file, dates as YYYY-MM-DD."""
    book = load_workbook(io.BytesIO(data))
    out = {}
    for n, ws in enumerate(book.worksheets, 1):
        root = ElementTree.fromstring(sheet_xml(data, n))
        texts = {c.get("r"): c.findtext("m:v", None, NS) for c in root.iterfind(".//m:c", NS)}
        rows = []
        for row in ws.iter_rows():
            line = []
            for c in row:
                if c.value is None:
                    line.append("")
                elif c.is_date:
                    line.append(c.value.date().isoformat())
                elif c.data_type == "n":
                    line.append(texts[c.coordinate])
                else:
                    line.append(c.value)
            rows.append(line)
        out[ws.title] = rows
    return out


def stored(expense: Expense) -> dict[Member, int]:
    return {s.member: s.owed_cents for s in expense.splits.select_related("member")}
