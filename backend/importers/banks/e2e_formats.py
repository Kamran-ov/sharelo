"""Bank formats `e2e_reset` seeds for browser tests (060: there are no built-in banks, so the
e2e people create theirs here exactly as the editor would). Never used outside E2E."""

from importers.banks import formats
from importers.models import BankFormat

REVOLUT_HEADER = (
    "Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance"
)
REVOLUT_SAMPLE = (
    REVOLUT_HEADER + "\n"
    "CARD_PAYMENT,Current,2026-09-01 08:10:00,2026-09-01 08:12:31,Esselunga,-23.40,0.00,EUR,"
    "COMPLETED,976.60\n"
)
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
    "fee_column": "Fee",
    "hint_columns": ["Type"],
    "status": {"column": "State", "keep": ["COMPLETED"]},
    "money_in": False,
}

WISE_HEADER = (
    "ID,Status,Direction,Created on,Finished on,Source fee amount,Source fee currency,"
    "Target fee amount,Target fee currency,Source name,Source amount (after fees),"
    "Source currency,Target name,Target amount (after fees),Target currency,Exchange rate,"
    "Reference,Batch,Created by,Category,Note"
)
WISE_SAMPLE = (
    WISE_HEADER + "\n"
    "CARD-1,COMPLETED,OUT,2026-11-02 08:15:22,2026-11-02 08:15:23,0.00,EUR,,,Alex,23.40,EUR,"
    "Esselunga,23.40,EUR,1.0,,,Alex,Groceries,\n"
)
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

# 061: Wise with the fee and the shop roles mapped, so lines sharing an id merge into one payment.
WISE_SPLIT_SAMPLE = (
    WISE_HEADER + "\n"
    "CARD_TRANSACTION-9000000011,COMPLETED,OUT,2026-11-05 20:15:30,2026-11-05 20:15:31,0.00,VND,,,"
    "Alex,41300.00,VND,Pho Corner,41300.00,VND,1.0,,,Alex,Eating out,\n"
    "CARD_TRANSACTION-9000000011,COMPLETED,OUT,2026-11-05 20:15:30,2026-11-05 20:15:31,0.09,EUR,,,"
    "Alex,14.30,EUR,Pho Corner,438700.00,VND,30678.3,,,Alex,Eating out,\n"
)
WISE_SPLIT = {
    **WISE,
    "fee_column": "Source fee amount",
    "shop_amount_column": "Target amount (after fees)",
    "shop_currency_column": "Target currency",
}

SEEDS = {
    "Revolut": (REVOLUT_SAMPLE, REVOLUT),
    "Wise": (WISE_SAMPLE, WISE),
    "Wise split": (WISE_SPLIT_SAMPLE, WISE_SPLIT),
}


def seed_format(profile, name: str) -> BankFormat:
    """The profile's live format of that name, created from the sample once."""
    found = BankFormat.objects.filter(owner=profile, name=name).first()
    if found is not None:
        return found
    sample, mapping = SEEDS[name]
    return formats.create_format(profile, name, sample.encode(), mapping)
