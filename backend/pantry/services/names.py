"""One product under every spelling of its name. `lib/shopping.ts:nameKey` is the same rule on the
device, which groups the lines; both are tested with `tests/fixtures/093_name_keys.json`."""

import unicodedata


def clean(text: str) -> str:
    return " ".join(text.split())


def name_key(name: str) -> str:
    """No accents, lower case, single spaces. No plurals: a guess would join two products."""
    plain = unicodedata.normalize("NFKD", name.lower())
    return clean("".join(c for c in plain if unicodedata.category(c) != "Mn"))
