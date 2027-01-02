"""Are two words the same product, and does a text name one (096, ADR 044)?

Two questions, because their mistakes cost differently. `same_product` decides that something is at
home, so it joins only an English plural with its singular. `mentions` decides that a meal is
removed for a "never use" word, so it finds too much rather than too little. Both compare words as
they are written: no translation, and no knowledge of what is in a product."""

from functools import cache

from pantry.services.names import name_key

_VOWELS = "aeiou"
# Ordinary words of recipes that end like a food: "oats" would remove everything that is coated.
_KITCHEN = {"boil", "coat", "foil", "parboil", "peel", "scale", "slice", "steel", "throat"}


def _words(text: str) -> list[str]:
    return "".join(c if c.isalnum() else " " for c in name_key(text)).split()


def _singulars(word: str) -> set[str]:
    """The word, and what it can be the English plural of."""
    found = {word}
    if len(word) > 3 and word.endswith("s"):
        found.add(word[:-1])
        if word.endswith("es"):
            found.add(word[:-2])
        if word.endswith("ies"):
            found.add(word[:-3] + "y")
    return found


@cache
def product_forms(text: str) -> frozenset[str]:
    """Two names are one product when these sets meet: "Eggs" and "egg", not "Eggplant"."""
    words = _words(text)
    if not words:
        return frozenset()
    *first, last = words
    return frozenset(" ".join([*first, form]) for form in _singulars(last))


def same_product(one: str, other: str) -> bool:
    return bool(product_forms(one) & product_forms(other))


def _stem(word: str) -> str | None:
    """Italian changes the last vowel: uovo, uova; noce, noci."""
    return word[:-1] if len(word) > 3 and word[-1] in _VOWELS else None


def _is_in(rule: str, word: str) -> bool:
    if _singulars(rule) & _singulars(word):
        return True
    if _stem(rule) is not None and _stem(rule) == _stem(word):
        return True
    # Walnuts for "nuts". Without "-es": "minutes" is no "minut".
    plain = {word, word.removesuffix("s")}
    if plain & _KITCHEN:
        return False
    ends = [form for form in _singulars(rule) if len(form) > 2]
    return any(w.endswith(form) for w in plain for form in ends)


@cache
def _rule_words(rule: str) -> tuple[str, ...]:
    return tuple(_words(rule))


def mentions(text: str, rule: str) -> bool:
    """The words of `rule`, one after the other, somewhere in `text`."""
    wanted, words = _rule_words(rule), _words(text)
    return bool(wanted) and any(
        all(_is_in(r, w) for r, w in zip(wanted, words[at:], strict=False))
        for at in range(len(words) - len(wanted) + 1)
    )
