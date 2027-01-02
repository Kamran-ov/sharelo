"""How many days a kind of product typically keeps (094, ADR 042).

Ordinary, rather short household values, not taken from an authority. They only sort the pantry,
and the app always calls the result an estimate.
"""

from dataclasses import dataclass

from pantry.models import Section


@dataclass(frozen=True)
class Typical:
    section: str
    fridge: int
    freezer: int
    cupboard: int
    opened: int  # after opening, outside the freezer


TYPICAL = [
    Typical(Section.PRODUCE.value, 7, 240, 7, 3),
    Typical(Section.BAKERY.value, 7, 90, 4, 4),
    Typical(Section.DAIRY.value, 14, 90, 14, 4),
    Typical(Section.MEAT.value, 2, 120, 2, 2),
    Typical(Section.FROZEN.value, 1, 180, 1, 1),
    Typical(Section.DRY.value, 365, 365, 365, 60),
    Typical(Section.SNACKS.value, 180, 180, 180, 30),
    Typical(Section.DRINKS.value, 270, 270, 270, 5),
]
# No estimate, on purpose.
WITHOUT = {Section.HOUSEHOLD, Section.CARE, Section.BABY, Section.OTHER}
