"""A person's own names and account numbers as their banks write them (064): rows about them are
suggested as Skip, "Transfer between my own accounts".

Equality of the whole text, never a part: "Kamran H" must not catch "Kamran Hotel".
"""

import re
import unicodedata
from collections.abc import Iterable

from django.db import IntegrityError, transaction
from django.utils import timezone

from importers.banks.common import collapse_spaces
from importers.models import OwnAccountName, PendingBankRow
from ledger.errors import LedgerError

MAX_NAMES = 50
MAX_TEXT = 100
MAX_KEY = 400
_NOT_WORD = re.compile(r"[^\w\s]|_")
_DIGIT = re.compile(r"\d")


def own_key(text: str) -> str:
    """Accents, case, punctuation and repeated spaces ignored. With a digit in it (an account
    number) every space goes, so "IT60 X054" is "IT60X054"; a name keeps its spaces, so "Ann A"
    is never "Anna". Not `merchant_key`: that drops digits, and every IBAN would look alike."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    key = " ".join(_NOT_WORD.sub(" ", folded).split())
    if _DIGIT.search(key):
        key = key.replace(" ", "")
    return key[:MAX_KEY]


def names_of(profile_id: int | None) -> set[str]:
    if profile_id is None:
        return set()
    return set(OwnAccountName.objects.filter(owner_id=profile_id).values_list("key", flat=True))


def matches(names: set[str], row: PendingBankRow) -> bool:
    """Compared, each as a whole: the shop, the description, and every Hint column value."""
    if not names:
        return False
    texts = [row.merchant, row.description, *(h["value"] for h in row.hints)]
    return any(key in names for key in map(own_key, texts) if key)


def list_names(profile) -> Iterable[OwnAccountName]:
    return OwnAccountName.objects.filter(owner=profile).order_by("text", "id")


def add_name(profile, text: str) -> OwnAccountName:
    """Adding a name already there returns it: the list holds it once."""
    text = collapse_spaces(text)
    key = own_key(text)
    if not key:
        raise LedgerError("name_empty", "write the name or account number as the bank does")
    if len(text) > MAX_TEXT:
        raise LedgerError("invalid_name", f"at most {MAX_TEXT} characters")
    mine = OwnAccountName.objects.filter(owner=profile)
    found = mine.filter(key=key).first()
    if found is not None:
        return found
    if mine.count() >= MAX_NAMES:
        raise LedgerError("invalid_request", f"at most {MAX_NAMES} names")
    try:
        with transaction.atomic():
            return OwnAccountName.objects.create(owner=profile, text=text, key=key)
    except IntegrityError:  # added twice at the same moment
        return mine.get(key=key)


def remove_name(name: OwnAccountName) -> None:
    if name.deleted_at is None:
        name.deleted_at = timezone.now()
        name.save(update_fields=["deleted_at"])
