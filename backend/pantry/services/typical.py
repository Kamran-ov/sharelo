"""How many days a kind of product typically keeps (094, ADR 042).

Ordinary, rather short household values, not taken from an authority. They only sort the pantry,
and the app always calls the result an estimate.
"""

import datetime
from dataclasses import dataclass

from pantry.models import PantryItem, Place, Section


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
SOON = datetime.timedelta(days=3)  # "use soon", as `SOON_DAYS` in lib/pantry.ts

_BY_SECTION = {t.section: t for t in TYPICAL}


@dataclass(frozen=True)
class UseBy:
    date: datetime.date
    estimate: bool  # false only for a date that somebody typed


def use_by(pack: PantryItem, section: str) -> UseBy | None:
    """The date of a pack, for meals (096). `lib/pantry.ts:useBy` is the same rule on the device;
    both are tested with `tests/fixtures/096_use_by.json`."""
    days = _BY_SECTION.get(section)
    found: list[UseBy] = []
    if pack.best_before is not None:
        found.append(UseBy(pack.best_before, False))
    elif days is not None:
        found.append(UseBy(pack.since + datetime.timedelta(getattr(days, pack.place)), True))
    if days is not None and pack.opened_on is not None and pack.place != Place.FREEZER:
        found.append(UseBy(pack.opened_on + datetime.timedelta(days.opened), True))
    # On the same day the typed one counts: it is the first, and `min` keeps the first.
    return min(found, key=lambda u: u.date, default=None)
