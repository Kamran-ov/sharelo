"""How somebody can be paid (ticket 083, ADR 038): checked values; a change needs the password.

The owner reads and writes them here. The only other reader is `ledger/services/pay.py`, which
decides who else may see them. `tests/test_bug_class_guards.py` lists who may name the model.
"""

import logging
import re

from django.db import transaction

from accounts.models import PaymentDetails, Profile
from accounts.services import account, emails
from accounts.services.access import require_confirmed
from ledger.errors import LedgerError

logger = logging.getLogger(__name__)

FIELDS = ("revolut", "wise", "paypal", "iban", "iban_holder")
LABELS = {
    "revolut": "Revolut name",
    "wise": "Wise name",
    "paypal": "PayPal.Me name",
    "iban": "IBAN",
    "iban_holder": "account holder",
}

# Letters and digits only, so a name can never change the address it is put into. Lengths: Revolut
# and PayPal document theirs; Wise says "your name and a number", and 40 is our own bound.
NAME_RULES = {"revolut": (3, 16), "wise": (1, 40), "paypal": (1, 20)}
_NAME = re.compile(r"[A-Za-z0-9]+")

_IBAN = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")
# Length per SEPA country (SWIFT IBAN registry). Other countries: the check digits alone.
IBAN_LENGTHS = {
    **{"AD": 24, "AL": 28, "AT": 20, "BE": 16, "BG": 22, "CH": 21, "CY": 28, "CZ": 24, "DE": 22},
    **{"DK": 18, "EE": 20, "ES": 24, "FI": 18, "FR": 27, "GB": 22, "GI": 23, "GR": 27, "HR": 21},
    **{"HU": 28, "IE": 22, "IS": 26, "IT": 27, "LI": 21, "LT": 20, "LU": 20, "LV": 21, "MC": 27},
    **{"MD": 24, "ME": 22, "MK": 19, "MT": 31, "NL": 18, "NO": 15, "PL": 28, "PT": 25, "RO": 24},
    **{"RS": 22, "SE": 24, "SI": 19, "SK": 24, "SM": 27, "VA": 22},
}
HOLDER_MAX = 70


def name_ok(service: str, name: str) -> bool:
    shortest, longest = NAME_RULES[service]
    return shortest <= len(name) <= longest and _NAME.fullmatch(name) is not None


def clean_name(service: str, text: str) -> str:
    name = text.strip(" ").removeprefix("@")
    if name == "" and text.strip(" ") == "":
        return ""
    if not name_ok(service, name):
        shortest, longest = NAME_RULES[service]
        raise LedgerError(
            "invalid_payment_name",
            f"{LABELS[service]}: only the name, {shortest} to {longest} letters and digits, "
            "no link.",
        )
    return name


def clean_iban(text: str) -> str:
    iban = "".join(text.split()).upper()
    if iban == "":
        return ""
    length = IBAN_LENGTHS.get(iban[:2])
    if (
        _IBAN.fullmatch(iban) is None
        or (length is not None and len(iban) != length)
        # ISO 13616: country and check digits to the end, letters as 10…35, remainder 1.
        or int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 != 1
    ):
        raise LedgerError("invalid_iban", "This IBAN is not correct. Check every digit.")
    return iban


def clean_holder(text: str) -> str:
    # A line break would add an element to the QR code.
    if not all(c.isprintable() for c in text) or len(text) > HOLDER_MAX:
        raise LedgerError(
            "invalid_iban_holder", f"The account holder is one line, {HOLDER_MAX} letters at most."
        )
    return " ".join(text.split())


def read(profile: Profile) -> dict[str, str]:
    row = PaymentDetails.objects.filter(profile=profile).first()
    return {f: getattr(row, f) if row else "" for f in FIELDS}


def _clean(changes: dict[str, str]) -> dict[str, str]:
    out = {}
    for field, text in changes.items():
        if field == "iban":
            out[field] = clean_iban(text)
        elif field == "iban_holder":
            out[field] = clean_holder(text)
        else:
            out[field] = clean_name(field, text)
    return out


def change(
    profile: Profile,
    changes: dict[str, str],
    password: str | None,
    google_claims: dict | None,
    origin: str,
) -> dict[str, str]:
    """The confirmation comes first, so nobody without it learns anything from the checks."""
    require_confirmed(profile)  # 084: the warning would go to an address nobody proved
    account.reauthenticate(profile, password, google_claims, "change your payment details")
    if not changes:
        raise LedgerError("invalid_request", "nothing to change")
    wanted = _clean(changes)
    with transaction.atomic():
        Profile.objects.select_for_update().get(pk=profile.pk)
        before = read(profile)
        after = {**before, **wanted}
        if after["iban"] == "":
            after["iban_holder"] = ""
        elif after["iban_holder"] == "":
            raise LedgerError("iban_holder_required", "An IBAN needs the name of its holder.")
        changed = [f for f in FIELDS if before[f] != after[f]]
        if changed:
            PaymentDetails.objects.update_or_create(profile=profile, defaults=after)
            _tell_owner(profile, changed, origin)
    return after


def _tell_owner(profile: Profile, changed: list[str], origin: str) -> None:
    """Inside the transaction: without the warning there is no change (ADR 038)."""
    labels = [LABELS[f] for f in changed]
    try:
        emails.payment_details_message(profile.user.email, labels, origin).send()
    except Exception as exc:
        logger.exception("payment details mail failed (profile %s)", profile.id)
        raise LedgerError(
            "email_send_failed",
            "Nothing was changed, because the email that tells you about it could not be sent. "
            "Try again later.",
        ) from exc
