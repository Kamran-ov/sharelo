"""What a batch of changes can touch: the shopping list and the pantry of one group, loaded once,
changed in memory and written once at the end (093, 094). What each change does is in
`shopping.py` and `pantry.py`.
"""

import datetime
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

from django.db.models import Max

from ledger.errors import LedgerError
from ledger.models import Group
from pantry.models import (
    AMOUNT_MAX,
    PantryItem,
    Place,
    Product,
    ShoppingChange,
    ShoppingItem,
    Unit,
)
from pantry.services import sections
from pantry.services.names import clean, name_key

NAME_MAX = ShoppingItem._meta.get_field("name").max_length
KEY_MAX = ShoppingItem._meta.get_field("name_key").max_length

# An offline change may arrive weeks later, and a phone's clock may be wrong.
OLDEST_DAY = datetime.timedelta(days=60)
AHEAD = datetime.timedelta(days=1)


# ---- what a device sends ----


@dataclass(frozen=True)
class Arrival:
    """One line of a finished shopping on its way into the pantry."""

    item: uuid.UUID  # the new pack
    items: Sequence[uuid.UUID]  # the rows of the line
    name: str
    amount_milli: int | None = None
    unit: str = ""
    place: str = ""  # empty = nobody chose one
    best_before: datetime.date | None = None
    food: bool | None = None  # only from a receipt (095): what somebody said about it there


@dataclass(frozen=True)
class Used:
    """What a meal took of one product (096): an amount, or what is left, "little" or "none"."""

    packs: Sequence[uuid.UUID]
    amount_milli: int | None = None
    unit: str = ""
    left: str = ""


@dataclass(frozen=True)
class Change:
    uid: uuid.UUID
    kind: str
    item: uuid.UUID | None = None  # the id of a new row
    items: Sequence[uuid.UUID] = ()
    name: str = ""
    amount_milli: int | None = None
    unit: str = ""
    note: str = ""
    section: str = ""
    # 094
    on: datetime.date | None = None  # the day on the phone of the person who did it
    put: Sequence[Arrival] = ()
    little: bool = False
    place: str = ""
    best_before: datetime.date | None = None
    opened_on: datetime.date | None = None
    food: bool | None = None
    always_have: bool | None = None
    used: Sequence[Used] = ()  # 096


def checked_name(text: str) -> tuple[str, str]:
    name = clean(text)
    key = name_key(name)
    if not key or len(name) > NAME_MAX or len(key) > KEY_MAX:
        raise LedgerError("invalid_name", f"a name of 1 to {NAME_MAX} characters")
    return name, key


def checked_amount(amount: int | None, unit: str) -> dict[str, Any]:
    good = unit == "" if amount is None else 0 < amount <= AMOUNT_MAX and unit in Unit.values
    if not good:
        raise LedgerError("invalid_amount", "a positive amount with a unit, or neither")
    return {"amount_milli": amount, "unit": unit}


def check_place(place: str) -> None:
    """Empty = nobody chose one."""
    if place and place not in Place.values:
        raise LedgerError("invalid_place", f"one of {', '.join(Place.values)}")


# ---- both lists ----


def is_there(pack: PantryItem) -> bool:
    return pack.used_up_at is None and pack.deleted_at is None


@dataclass
class State:
    group: Group
    now: datetime.datetime
    today: datetime.date
    rows: dict[uuid.UUID, ShoppingItem]
    elsewhere: set[uuid.UUID]  # row ids that another group has
    pack_ids: set[uuid.UUID]  # every id this batch may use for a pack
    new: list[ShoppingItem] = field(default_factory=list)
    changed: dict[uuid.UUID, ShoppingItem] = field(default_factory=dict)
    new_packs: list[PantryItem] = field(default_factory=list)
    changed_packs: dict[uuid.UUID, PantryItem] = field(default_factory=dict)
    changed_products: dict[str, Product] = field(default_factory=dict)

    def named(self, change: Change) -> list[ShoppingItem]:
        """Oldest first. An id that is unknown or another group's is simply not there."""
        wanted = set(change.items)
        return [row for uid, row in self.rows.items() if uid in wanted]

    def set_row(self, row: ShoppingItem, **values: Any) -> None:
        for name, value in values.items():
            setattr(row, name, value)
        if row.pk is not None:
            self.changed[row.uid] = row

    def add(self, uid: uuid.UUID, **values: Any) -> None:
        self.rows[uid] = ShoppingItem(group=self.group, uid=uid, **values)
        self.new.append(self.rows[uid])

    def shown(self) -> list[ShoppingItem]:
        return [r for r in self.rows.values() if r.deleted_at is None and r.finished_at is None]

    # The pantry is read only when a change needs it: most are ticks.

    @cached_property
    def packs(self) -> dict[uuid.UUID, PantryItem]:
        arrived = [r for r in self.rows.values() if r.arrived_in_id is not None]
        mine = PantryItem.all_objects.filter(group=self.group)
        found = {
            *mine.filter(deleted_at__isnull=True, used_up_at__isnull=True),
            *mine.filter(uid__in=self.pack_ids),
            *mine.filter(pk__in=[r.arrived_in_id for r in arrived]),
        }
        by_pk = {p.pk: p for p in sorted(found, key=lambda p: p.pk)}
        for row in arrived:
            row.arrived_in = by_pk[row.arrived_in_id]  # one object per pack, and no query later
        return {p.uid: p for p in by_pk.values()}

    @cached_property
    def packs_elsewhere(self) -> set[uuid.UUID]:
        theirs = PantryItem.all_objects.filter(uid__in=self.pack_ids).exclude(group=self.group)
        return set(theirs.values_list("uid", flat=True))

    def packs_there(self, change: Change) -> list[PantryItem]:
        return [p for p in self.packs_named(change) if is_there(p)]

    def packs_named(self, change: Change) -> list[PantryItem]:
        wanted = set(change.items)
        return [p for uid, p in self.packs.items() if uid in wanted]

    def set_pack(self, pack: PantryItem, **values: Any) -> None:
        for name, value in values.items():
            setattr(pack, name, value)
        if pack.pk is not None:
            self.changed_packs[pack.uid] = pack

    def add_pack(self, uid: uuid.UUID, **values: Any) -> PantryItem:
        self.packs[uid] = PantryItem(group=self.group, uid=uid, **values)
        self.new_packs.append(self.packs[uid])
        return self.packs[uid]

    def day(self, change: Change) -> datetime.date:
        on = change.on
        if on is None or not self.today - OLDEST_DAY <= on <= self.today + AHEAD:
            return self.today
        return on

    @cached_property
    def products(self) -> dict[str, Product]:
        return products_of(self.group)

    def remember(self, name: str, key: str, **values: Any) -> None:
        product = self.products.setdefault(key, Product(group=self.group, name_key=key))
        for field_name, value in {"name": name, **values}.items():
            setattr(product, field_name, value)
        self.changed_products[key] = product

    def is_food(self, key: str) -> bool:
        return sections.is_food(key, self.products.get(key))

    def place_of(self, key: str) -> str:
        return sections.place_of(key, self.products.get(key))


# ---- reading, for both ----


def products_of(group: Group) -> dict[str, Product]:
    return {p.name_key: p for p in Product.objects.filter(group=group)}


def last_change(group: Group) -> int:
    """The revision of both lists. Read it before the rows: they can then be newer than it says,
    never older. The other way round a device would keep an old list as the newest."""
    return ShoppingChange.objects.filter(group=group).aggregate(last=Max("id"))["last"] or 0
