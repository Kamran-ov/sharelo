"""084: one account, one group, and one step towards each of the five limits. The limits are set so
that two steps fit and the third does not."""

import datetime
import itertools
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from django.conf import settings

from accounts.models import Profile
from accounts.services.auth import register
from importers.models import PendingBankRow
from ledger.models import Category, Expense, Group, Member, Receipt
from ledger.services import expenses, groups
from tests.bank_formats_kit import make_format, read, upload
from tests.receipts_kit import PDF
from tests.receipts_kit import upload as upload_receipt

PASSWORD = "correct-horse-battery-9"  # noqa: S105
# A comment line in the middle: the end of the file must stay the end of a PDF.
HALF_MIB = PDF.replace(b"1 0 obj", b"%" * (512 * 1024 - len(PDF) - 1) + b"\n1 0 obj", 1)
_numbers = itertools.count(1)


@dataclass
class Setup:
    profile: Profile
    group: Group
    member: Member


def newcomer(email: str = "new@example.com", **fields) -> Setup:
    """Somebody who signed up after 084, with one group of their own. `fields`: the profile's."""
    profile = register(email, PASSWORD, "Newcomer")
    if fields:
        Profile.objects.filter(pk=profile.pk).update(**fields)
        profile.refresh_from_db()
    group = groups.create_group(profile, "Flat", "EUR")
    return Setup(profile, group, Member.objects.get(group=group, profile=profile))


def expense_body(group: Group, payer: Member, **over) -> dict:
    body = {
        "description": "Bread",
        "amount_cents": 250,
        "date": "2026-10-01",
        "category": Category.objects.get(name="Groceries").id,
    }
    if not groups.is_solo(group):
        body |= {"payer_member": payer.id, "preset": "personal"}
    return body | over


def add_group(client, s: Setup):
    return client.post("/api/groups/", {"name": "More", "currency": "EUR"}, format="json")


def add_member(client, s: Setup):
    name = f"Person {next(_numbers)}"
    return client.post(f"/api/groups/{s.group.id}/members/", {"display_name": name}, format="json")


def add_expense(client, s: Setup, **over):
    body = expense_body(s.group, s.member, client_id=str(uuid.uuid4()), **over)
    return client.post(f"/api/groups/{s.group.id}/expenses/", body, format="json")


def one_row_file():
    """The old Wise fixture's header and one payment with an id nobody had yet."""
    head, line = read("wise_2026_09.csv").decode().splitlines()[:2]
    first, rest = line.split(",", 1)
    return upload("wise_2026_09.csv", f"{head}\n{first}{next(_numbers)},{rest}\n".encode())


def add_rows(client, s: Setup, file=None):
    fmt = s.profile.bank_formats.first() or make_format(s.profile, "wise_old")
    body = {"file": file or one_row_file(), "format": fmt.id}
    return client.post(f"/api/groups/{s.group.id}/bank-imports/", body, format="multipart")


def stored_expense(s: Setup) -> Expense:
    """An expense nobody typed today, to hang a receipt on."""
    return expenses.create_expense(
        s.group,
        description="Old",
        amount_cents=100,
        currency=s.group.currency,
        date=datetime.date(2026, 9, 1),
        category=Category.objects.get(name="Groceries"),
        payers={s.member.id: 100},
        splits={s.member.id: 100},
        split_type="personal",
        source="bank",
    )


def add_receipt(client, s: Setup):
    return upload_receipt(client, s.group.id, stored_expense(s).id, HALF_MIB, "bill.pdf")


@dataclass(frozen=True)
class Limit:
    setting: str
    value: int  # two steps fit
    code: str
    status: int
    step: Callable
    count: Callable[[Setup], int]
    before: int  # what `count` says before the first step

    def lower(self) -> None:
        setattr(settings, self.setting, self.value)


def _files() -> int:
    folder = settings.RECEIPTS_DIR
    return len(list(folder.glob("*.pdf"))) if folder.exists() else 0


LIMITS = {
    "groups": Limit(
        "LIMIT_GROUPS", 3, "limit_groups", 409, add_group, lambda s: Group.objects.count(), 1
    ),
    "members": Limit(
        "LIMIT_GROUP_MEMBERS",
        3,
        "limit_members",
        409,
        add_member,
        lambda s: s.group.members.count(),
        1,
    ),
    "expenses": Limit(
        "LIMIT_EXPENSES_PER_DAY",
        2,
        "limit_expenses",
        429,
        add_expense,
        lambda s: Expense.all_objects.filter(source="manual").count(),
        0,
    ),
    "rows": Limit(
        "LIMIT_IMPORT_ROWS",
        2,
        "limit_import_rows",
        409,
        add_rows,
        lambda s: PendingBankRow.objects.count(),
        0,
    ),
    "receipts": Limit(
        "LIMIT_RECEIPT_MB",
        1,
        "limit_receipts",
        409,
        add_receipt,
        lambda s: Receipt.all_objects.count() + _files(),
        0,
    ),
}
