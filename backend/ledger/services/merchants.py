"""Merchant memory (ticket 030): what a group last chose for a shop, keyed by `merchant_key`.

`merchant_key` steps, in this order (the order matters: prefixes are read before punctuation
is blanked, digits are dropped before trailing noise is stripped):
1. casefold, NFKD, drop combining marks;
2. payment-processor prefix (`sumup *`, `zettle_*`, `paypal *`, `sq *`, `iz *`, `sp *`) — only
   with its `*`/`_`, so a shop really called "SP Ottica" keeps its name;
3. dots inside letter runs go (`s.p.a.` → `spa`), any other non-letter/digit/`&` → space;
4. every token containing a digit goes: card numbers, masked cards, dates, references;
5. trailing legal forms, cities and country codes go, never the last token;
6. collapse spaces; an empty result falls back to the plain text, so a key is never empty
   (blank text gives "", which callers treat as "no shop");
7. cut to MAX_KEY_LENGTH: NFKD can lengthen text (`ß` → `ss`, `ﬃ` → `ffi`) and bank texts
   are unbounded, so without the cut a key overflows `MerchantMemory.merchant_key` (200) or
   `Expense.merchant_key` (300) and the write fails (ticket 034).

Trap: the lists in step 5 are short and explicit on purpose. A new noisy suffix gets a list
entry and a table row in the tests, never fuzzy matching (ticket 030 Out of scope).
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from ledger.models import Category, Expense, Group, MerchantMemory, Source

_PREFIX = re.compile(r"^\s*(?:sumup|zettle|iz|paypal|sq|sp)\s*[*_]+")
_INNER_DOT = re.compile(r"(?<=[^\W\d_])\.(?=[^\W\d_])")
_NOT_WORD = re.compile(r"[^\w&\s]|_")
_DIGIT = re.compile(r"\d")

LEGAL_FORMS = frozenset(
    "spa srl srls snc sas ltd limited gmbh ag sa sl bv nv inc llc plc co".split()
)
CITIES = frozenset(
    (
        "milano milan roma rome torino napoli firenze bologna genova venezia verona padova "
        "bergamo monza london paris berlin madrid barcelona amsterdam lisbon lisboa vienna wien "
        "baku dublin"
    ).split()
)
COUNTRIES = frozenset("it ita gb uk de fr es nl pt at ie us az".split())
_TRAILING = LEGAL_FORMS | CITIES | COUNTRIES
# The narrower of the two key columns (MerchantMemory.merchant_key); test-pinned to the model.
MAX_KEY_LENGTH = 200


def _plain(text: str) -> str:
    return " ".join(text.split()).casefold()


def merchant_key(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    folded = _PREFIX.sub(" ", folded)
    folded = _INNER_DOT.sub("", folded)
    folded = _NOT_WORD.sub(" ", folded)
    tokens = [t for t in folded.split() if not _DIGIT.search(t)]
    while len(tokens) > 1 and tokens[-1] in _TRAILING:
        tokens.pop()
    key = " ".join(tokens) or _plain(text)
    return key[:MAX_KEY_LENGTH].rstrip()


def lookup(group: Group, text: str) -> MerchantMemory | None:
    return lookup_many(group, [text]).get(merchant_key(text))


def lookup_many(group: Group, texts: Iterable[str]) -> dict[str, MerchantMemory]:
    keys = {merchant_key(t) for t in texts}
    if not keys:
        return {}
    rows = MerchantMemory.objects.filter(group=group, merchant_key__in=keys)
    return {m.merchant_key: m for m in rows.select_related("category")}


def _live_for_update(group: Group, key: str) -> MerchantMemory | None:
    return MerchantMemory.objects.select_for_update().filter(group=group, merchant_key=key).first()


def learn(
    group: Group,
    *,
    text: str,
    description: str,
    category: Category,
    preset: str,
    params: Mapping[str, Any] | None = None,
) -> MerchantMemory:
    """The most recent choice wins: update the live memory for the shop, or start one."""
    key = merchant_key(text)
    values = {
        "description": description[:300],
        "category": category,
        "preset": preset,
        "params": dict(params or {}),
        "last_used_at": timezone.now(),
    }
    # Joins the caller's transaction (067: one round trip per bank row less, twice). An error in
    # here is a bug, never a refusal, so undoing the caller's whole decision is right.
    with transaction.atomic(savepoint=False):
        memory = _live_for_update(group, key)
        if memory is None:
            try:
                with transaction.atomic():  # savepoint: a concurrent create keeps us usable
                    return MerchantMemory.objects.create(group=group, merchant_key=key, **values)
            except IntegrityError:
                memory = _live_for_update(group, key)
                if memory is None:
                    raise
        for name, value in values.items():
            setattr(memory, name, value)
        memory.times_used += 1
        memory.save()
        return memory


def learn_from_expense(expense: Expense) -> MerchantMemory | None:
    """A manual expense refreshes a shop that is already known; it never creates one.

    Only description and category: a manual expense keeps no preset params, so it cannot
    supply a split that pairs with the memory's (plan 030 Open question 2).
    """
    if expense.source != Source.MANUAL:
        return None
    memory = _live_for_update(expense.group, merchant_key(expense.description))
    if memory is None:
        return None
    memory.description = expense.description
    memory.category = expense.category
    memory.times_used += 1
    memory.last_used_at = timezone.now()
    memory.save()
    return memory


def learn_link(group: Group, *, text: str, expense: Expense) -> MerchantMemory | None:
    """A bank row linked to a hand-typed expense (040) refreshes a known shop; it never creates one.

    Description and category only: the split is kept, because a hand-typed expense carries no
    preset, and a guessed one would make the shop `history` and so bulk-eligible (plan 040
    review round 1).
    """
    memory = _live_for_update(group, merchant_key(text))
    if memory is None:
        return None
    memory.description = expense.description[:300]
    memory.category_id = expense.category_id
    memory.times_used += 1
    memory.last_used_at = timezone.now()
    memory.save()
    return memory


def forget(memory: MerchantMemory) -> None:
    if memory.deleted_at is not None:
        return
    memory.deleted_at = timezone.now()
    memory.save(update_fields=["deleted_at", "updated_at"])
