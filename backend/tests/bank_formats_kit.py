"""User-created bank formats over the test fixtures (060: there are no built-in banks).

Every test that stages a fixture goes through one of these, exactly as a person would: create a
format from a sample, then upload with it.
"""

import copy
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile

from importers.banks import formats, staging
from importers.models import BankFormat

FIXTURES = Path(__file__).parent / "fixtures" / "banks"

# The pre-060 Revolut fixtures, mapped like a person would: completed lines only, signed amount.
REVOLUT = {
    "file_type": "csv",
    "delimiter": ",",
    "encoding": None,
    "date_column": "Completed Date",
    "date_format": "YYYY-MM-DD HH:MM:SS",
    "amount": {"mode": "signed", "column": "Amount", "money_out": "negative"},
    "decimal": ".",
    "thousands": None,
    "description_columns": ["Description"],
    "merchant_column": None,
    "reference_column": None,
    "currency_column": "Currency",
    # 060 review round 1: Revolut's Fee is added to the amount, as the 020 preset did.
    "fee_column": "Fee",
    "hint_columns": ["Type"],
    "status": {"column": "State", "keep": ["COMPLETED"]},
    "money_in": False,
}

# The pre-060 made-up Wise fixtures (wise_2026_09/10.csv): the bank's id is the row id.
WISE_OLD = {
    "file_type": "csv",
    "delimiter": ",",
    "encoding": None,
    "date_column": "Date",
    "date_format": "DD-MM-YYYY",
    "amount": {"mode": "signed", "column": "Amount", "money_out": "negative"},
    "decimal": ".",
    "thousands": None,
    "description_columns": ["Description"],
    "merchant_column": "Merchant",
    "reference_column": "TransferWise ID",
    "currency_column": "Currency",
    "hint_columns": [],
    "status": None,
    "money_in": False,
}

# The real 2026-12 Wise export's shape (wise_2026_12.csv, anonymised): ticket 060 Acceptance.
WISE = {
    "file_type": "csv",
    "delimiter": ",",
    "encoding": None,
    "date_column": "Created on",
    "date_format": "YYYY-MM-DD HH:MM:SS",
    "amount": {
        "mode": "direction",
        "column": "Source amount (after fees)",
        "direction_column": "Direction",
        "out": ["OUT"],
        "in": ["IN"],
        "skip": ["NEUTRAL"],
    },
    "decimal": ".",
    "thousands": None,
    "description_columns": ["Reference"],
    "merchant_column": "Target name",
    "reference_column": "ID",
    "currency_column": "Source currency",
    "hint_columns": ["Category", "Note"],
    "status": {"column": "Status", "keep": ["COMPLETED"]},
    "money_in": False,
}

# 061: the same Wise shape with the fee and the shop roles mapped (wise_split_payments.csv): four
# card payments each paid from two balances, two ordinary lines, one identical repeat.
WISE_SPLIT = {
    **WISE,
    "fee_column": "Source fee amount",
    "shop_amount_column": "Target amount (after fees)",
    "shop_currency_column": "Target currency",
}

# A made-up bank's XLSX with one signed amount column (madeup_signed.xlsx).
XLSX = {
    "file_type": "xlsx",
    "sheet": "Movements",
    "date_column": "Booking date",
    "date_format": "YYYY-MM-DD HH:MM:SS",
    "amount": {"mode": "signed", "column": "Amount", "money_out": "negative"},
    "decimal": ".",
    "thousands": None,
    "description_columns": ["Text"],
    "merchant_column": None,
    "reference_column": None,
    "currency_column": "Currency",
    "hint_columns": [],
    "status": None,
    "money_in": False,
}

KINDS = {
    "revolut": ("revolut_2026_09.csv", REVOLUT, "Revolut"),
    "wise_old": ("wise_2026_09.csv", WISE_OLD, "Wise (old)"),
    "wise": ("wise_2026_12.csv", WISE, "Wise"),
    "wise_split": ("wise_split_payments.csv", WISE_SPLIT, "Wise split"),
    "xlsx": ("madeup_signed.xlsx", XLSX, "Made-up Bank"),
}


def read(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def upload(name: str, data: bytes | None = None, extra: bytes = b"") -> SimpleUploadedFile:
    body = (read(name) if data is None else data) + extra
    return SimpleUploadedFile(name, body)


def kind_of(fixture: str) -> str:
    if fixture.startswith("revolut"):
        return "revolut"
    if fixture.startswith("wise_split"):
        return "wise_split"
    if fixture.startswith("wise_2026_12"):
        return "wise"
    if fixture.startswith("wise"):
        return "wise_old"
    if fixture.endswith(".xlsx"):
        return "xlsx"
    raise KeyError(fixture)


def mapping(kind: str, **changes) -> dict:
    out = copy.deepcopy(KINDS[kind][1])
    out.update(changes)
    return out


def make_format(profile, kind: str, name: str | None = None, **changes) -> BankFormat:
    sample, base, default_name = KINDS[kind]
    return formats.create_format(
        profile, name or default_name, read(sample), mapping(kind, **changes)
    )


def format_for(profile, fixture: str) -> BankFormat:
    """The profile's live format for this fixture's bank, created once."""
    kind = kind_of(fixture)
    name = KINDS[kind][2]
    found = BankFormat.objects.filter(owner=profile, name=name).first()
    return found or make_format(profile, kind)


def profile_of(member):
    """The member's profile; a profile-less test member gets one (only a person with an account
    owns bank formats since 060)."""
    if member.profile_id is None:
        from django.contrib.auth import get_user_model

        from accounts.models import Profile

        user = get_user_model().objects.create_user(
            username=f"bank-{member.pk}", password="x-pw-9-long"
        )
        member.profile = Profile.objects.create(user=user, display_name=member.display_name)
        member.save(update_fields=["profile"])
    return member.profile


def stage(
    group,
    member,
    fixture: str,
    *,
    data: bytes | None = None,
    extra: bytes = b"",
    from_date=None,
    fmt=None,
):
    """Stage a fixture through the uploader's own format, as the import page does."""
    fmt = fmt or format_for(profile_of(member), fixture)
    return staging.stage_bank_file(group, member, fmt, upload(fixture, data, extra), from_date)


def kind_of_bytes(data: bytes) -> str:
    """Which fixture family a file belongs to, by its first line (tests only: the app itself
    never guesses a bank since 060)."""
    if data[:4] == b"PK\x03\x04":
        return "xlsx"
    first = data.lstrip(b"\xef\xbb\xbf").split(b"\n", 1)[0]
    if first.startswith(b"Type,Product"):
        return "revolut"
    if first.startswith(b"TransferWise ID"):
        return "wise_old"
    if first.startswith(b"ID,Status,Direction"):
        return "wise"
    raise KeyError(first[:60])


def stage_upload(group, member, file, from_date=None, fmt=None):
    """Stage an uploaded-file object through the uploader's own format for its bank."""
    data = file.read()
    file.seek(0)
    if fmt is None:
        kind = kind_of_bytes(data)
        fmt = format_for(profile_of(member), KINDS[kind][0])
    return staging.stage_bank_file(group, member, fmt, file, from_date)
