"""A small Italian-style bank with a `Tipo` column (064): the ticket's own example, a card
account whose export also lists currency exchanges."""

from importers.banks import formats, staging
from tests.bank_formats_kit import upload

HEADER = "Data,Tipo,Canale,Descrizione,Importo,Valuta,IBAN beneficiario"
MAPPING = {
    "file_type": "csv",
    "delimiter": ",",
    "encoding": None,
    "date_column": "Data",
    "date_format": "DD/MM/YYYY",
    "amount": {"mode": "signed", "column": "Importo", "money_out": "negative"},
    "decimal": ".",
    "thousands": None,
    "description_columns": ["Descrizione"],
    "merchant_column": None,
    "reference_column": None,
    "currency_column": "Valuta",
    "fee_column": None,
    "hint_columns": [],
    "status": None,
    "money_in": False,
}


def line(
    text="ESSELUNGA 1234",
    amount="-10.00",
    tipo="Pagamento",
    day=1,
    canale="App",
    iban="",
    currency="EUR",
):
    return f"{day:02d}/11/2026,{tipo},{canale},{text},{amount},{currency},{iban}"


def csv(*lines: str) -> bytes:
    return ("\n".join([HEADER, *lines]) + "\n").encode()


SAMPLE = csv(line(), line("Cambio EUR USD", "-50.00", "Cambio valuta", canale="Web"))


def make(profile, sample: bytes = SAMPLE, name="Tipo Bank", **changes):
    return formats.create_format(profile, name, sample, {**MAPPING, **changes})


def stage(world, *lines: str, fmt, profile=None, group=None, name="m.csv"):
    group = group or world.home
    member = world.member(profile or world.a, group)
    return staging.stage_bank_file(group, member, fmt, upload(name, csv(*lines)), None)


def rows_of(result) -> dict:
    """The batch's rows by description."""
    rows = result.batch.bank_rows.select_related("group", "uploaded_by", "import_batch")
    return {r.description: r for r in rows}
