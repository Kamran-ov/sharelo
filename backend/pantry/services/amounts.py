"""Amounts in the answers of Claude and in the questions to it (095, 096). Whole numbers only."""

import re

from pantry.models import AMOUNT_MAX, Unit

_SIZE = re.compile(r"(\d{1,7})(?:[.,](\d{1,3}))?", re.ASCII)
# In thousandths of the smallest unit: 1.5 kg is 1,500 thousandths of a kilogram, times 1000 g.
_UNITS = {
    "g": (Unit.GRAM, 1),
    "kg": (Unit.GRAM, 1000),
    "ml": (Unit.MILLILITRE, 1),
    "l": (Unit.MILLILITRE, 1000),
    "piece": (Unit.PIECE, 1),
}
SENT_UNITS = [*_UNITS, "none"]


def read_amount(packs: int, size: str, unit: str) -> tuple[int | None, str, bool]:
    """(thousandths, unit, believable). The sum is done here and not by Claude."""
    # It may change the capitals of a fixed word (docs: "Enum value capitalization").
    size, unit = size.strip(), unit.strip().lower()
    nothing = (None, "")
    if not 1 <= packs <= 999:
        return *nothing, False
    if not size and unit == "none":
        return (packs * 1000, Unit.PIECE.value, True) if packs > 1 else (*nothing, True)
    found = _SIZE.fullmatch(size)
    if found is None or unit not in _UNITS:
        return *nothing, False
    smallest, times = _UNITS[unit]
    milli = int(found[1]) * 1000 + int((found[2] or "").ljust(3, "0"))
    total = milli * times * packs
    return (total, smallest.value, True) if 0 < total <= AMOUNT_MAX else (*nothing, False)


_SHOWN = {Unit.GRAM: ("g", "kg"), Unit.MILLILITRE: ("ml", "l"), Unit.PIECE: ("pcs", "")}


def amount_text(milli: int | None, unit: str) -> str:
    """Such as "1.5 kg": `lib/shopping.ts:amountText`, for a question to Claude."""
    if milli is None:
        return ""
    small, large = _SHOWN[Unit(unit)]
    size, name = (1_000_000, large) if large and milli >= 1_000_000 else (1_000, small)
    whole, rest = divmod(milli, size)
    decimals = f"{rest:0{len(str(size)) - 1}d}".rstrip("0")
    return f"{whole}{'.' if decimals else ''}{decimals} {name}"
