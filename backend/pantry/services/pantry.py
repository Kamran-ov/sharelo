"""What we have at home (094, ADR 042): what each change does to the pantry, and reading it.

`changes.py:carry_out` is the one way in. `lib/pantry.ts:applyAll` predicts the same result on the
device; both are tested with `tests/fixtures/094_changes.json`.
"""

import datetime
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from ledger.errors import LedgerError
from ledger.models import Group
from pantry.models import AMOUNT_MAX, PantryItem, Product, ShoppingItem
from pantry.services.sections import section_of
from pantry.services.state import (
    Arrival,
    Change,
    State,
    check_place,
    checked_amount,
    checked_name,
    is_there,
    last_change,
    products_of,
)
from pantry.services.typical import TYPICAL, Typical, use_by

MAX_PACKS = 500  # for typing; finishing a shopping is never refused for it


# ---- checks ----


def _check_food(todo: State, key: str) -> None:
    """Only the group's own mark refuses. Typing what just its section calls "not food" is meant."""
    said = todo.products.get(key)
    if said is not None and said.food is False:
        raise LedgerError("not_food", "this product is marked as not food")


def _check_pack_id(todo: State, uid: uuid.UUID) -> None:
    if uid in todo.packs_elsewhere:
        raise LedgerError("client_id_used", "this id belongs to another pack")


def _check_row_id(todo: State, change: Change) -> None:
    if change.item in todo.elsewhere:
        raise LedgerError("client_id_used", "this id belongs to another row")


def _amount_or_little(change: Change) -> dict[str, Any]:
    if change.little and change.amount_milli is not None:
        raise LedgerError("invalid_amount", "an amount, or little left")
    return {**checked_amount(change.amount_milli, change.unit), "little": change.little}


def _place_for(todo: State, name: str, key: str, chosen: str) -> str:
    """A device sends a place only when somebody chose it, and it is remembered: what a phone
    guessed offline must not become the group's word."""
    if chosen and chosen != todo.place_of(key):
        todo.remember(name, key, place=chosen)
    return todo.place_of(key)


# ---- from the shopping list ----


def _checked_arrival(todo: State, a: Arrival) -> tuple[str, str, dict[str, Any]]:
    _check_pack_id(todo, a.item)
    check_place(a.place)
    name, key = checked_name(a.name)
    return name, key, checked_amount(a.amount_milli, a.unit)


def _sum(rows: Sequence[ShoppingItem]) -> dict[str, Any]:
    units = {r.unit for r in rows}
    if "" in units or len(units) > 1:
        return {"amount_milli": None, "unit": ""}
    return {"amount_milli": min(sum(r.amount_milli for r in rows), AMOUNT_MAX), "unit": units.pop()}


def _finish(todo: State, change: Change) -> bool:
    """The shopping is over. Only rows that THIS change finishes can arrive at home: the other
    phone may have finished some or all of them a moment ago."""
    arriving = [(a, *_checked_arrival(todo, a)) for a in change.put]  # before anything is changed
    finished: dict[uuid.UUID, ShoppingItem] = {}
    for row in todo.named(change):
        if row.ticked_at is not None and row.finished_at is None:
            todo.set_row(row, finished_at=todo.now)
            finished[row.uid] = row
    for arrival, name, key, amount in arriving:
        line = set(arrival.items)
        rows = [finished.pop(uid) for uid in line if uid in finished]
        # What the phone believes about food may be old; the group's word counts.
        if not rows or not todo.is_food(key) or arrival.item in todo.packs:
            continue
        pack = todo.add_pack(
            arrival.item,
            name=name,
            name_key=key,
            place=_place_for(todo, name, key, arrival.place),
            best_before=arrival.best_before,
            since=todo.day(change),
            # The rest of the line came home with the other phone.
            **(amount if len(rows) == len(line) else _sum(rows)),
        )
        for row in rows:
            todo.set_row(row, arrived_in=pack)
    return True


def receipt(todo: State, change: Change) -> bool:
    """A receipt that somebody checked (095). `items` are rows of the list that are done with it.

    A line with rows is a line of a finished shopping: what the other phone finished a moment ago
    is at home already. A line without is like typing. Ticked or not does not matter here: the
    tick may still wait on a phone, and the product is on the receipt."""
    arriving = [(a, *_checked_arrival(todo, a)) for a in change.put]  # before anything is changed
    if sum(is_there(p) for p in todo.packs.values()) + len(arriving) > MAX_PACKS:
        raise LedgerError("pantry_full", f"a pantry has at most {MAX_PACKS} entries")
    finished: dict[uuid.UUID, ShoppingItem] = {}
    for row in todo.named(change):
        if row.finished_at is None:
            ticked = row.ticked_at or todo.now
            todo.set_row(row, ticked_at=ticked, finished_at=todo.now, deleted_at=None)
            finished[row.uid] = row
    for arrival, name, key, amount in arriving:
        # A row this server has never heard of still waits on the phone.
        line = {uid for uid in arrival.items if uid in todo.rows}
        rows = [finished.pop(uid) for uid in line if uid in finished]
        if arrival.food is not None:
            todo.remember(name, key, food=arrival.food)
        said = todo.products.get(key)
        # Only the group's own mark keeps it out: the person saw the line and ticked it.
        if (line and not rows) or (said is not None and said.food is False):
            continue
        if arrival.item in todo.packs:
            continue
        pack = todo.add_pack(
            arrival.item,
            name=name,
            name_key=key,
            place=_place_for(todo, name, key, arrival.place),
            best_before=arrival.best_before,
            since=todo.day(change),
            **(amount if amount["amount_milli"] is not None or not rows else _sum(rows)),
        )
        for row in rows:
            todo.set_row(row, arrived_in=pack)
    return True


def take_back(todo: State, row: ShoppingItem) -> None:
    """Unticked after it was finished, so it was not bought and its pack is not there either. Not
    when another row came home in the same pack, or somebody has done anything with it since."""
    packs = todo.packs  # also makes `arrived_in` below one object per pack
    pack = row.arrived_in
    todo.set_row(row, arrived_in=None)
    if pack is None or pack.touched_on is not None:
        return
    if any(r.arrived_in is pack for r in todo.rows.values()):
        return
    if pack.pk is not None:
        unseen = ShoppingItem.all_objects.filter(arrived_in=pack).exclude(uid__in=todo.rows)
        if unseen.exists():
            return
    todo.set_pack(packs[pack.uid], deleted_at=todo.now)


# ---- at home ----


def _put(todo: State, change: Change) -> bool:
    _check_pack_id(todo, change.item)
    if change.item in todo.packs:
        return True
    name, key = checked_name(change.name)
    amount = checked_amount(change.amount_milli, change.unit)
    check_place(change.place)
    _check_food(todo, key)
    if sum(is_there(p) for p in todo.packs.values()) >= MAX_PACKS:
        raise LedgerError("pantry_full", f"a pantry has at most {MAX_PACKS} entries")
    todo.add_pack(
        change.item,
        name=name,
        name_key=key,
        place=_place_for(todo, name, key, change.place),
        best_before=change.best_before,
        since=todo.day(change),
        **amount,
    )
    return True


def _list_again(todo: State, packs: Sequence[PantryItem], uid: uuid.UUID) -> None:
    """Back on the shopping list, by name only: what was left of the old amount says nothing about
    the next purchase. Once per pack, so a late second phone does not list what was bought again;
    and not when the product is on the list or in the basket."""
    if not packs or any(p.listed for p in packs):
        return
    for pack in packs:
        todo.set_pack(pack, listed=True)
    name, key = packs[-1].name, packs[-1].name_key
    if any(r.name_key == key for r in todo.shown()) or uid in todo.rows:
        return
    todo.add(uid, name=name, name_key=key)


def _use_up(
    todo: State, change: Change, gone: Sequence[PantryItem], row_id: Callable[[str], uuid.UUID]
) -> None:
    """`row_id`: of the new row on the list, when it was the last one of an always-have product."""
    for pack in gone:
        todo.set_pack(pack, used_up_at=todo.now, touched_on=todo.day(change))
    for key in {p.name_key for p in gone}:
        said = todo.products.get(key)
        left = any(is_there(p) and p.name_key == key for p in todo.packs.values())
        if said is not None and said.always_have and not left:
            _list_again(todo, [p for p in gone if p.name_key == key], row_id(key))


def _used_up(todo: State, change: Change) -> bool:
    _check_row_id(todo, change)
    _use_up(todo, change, todo.packs_there(change), lambda key: change.item)
    return True


def first_to_use(packs: Sequence[PantryItem], own: dict[str, Product]) -> list[PantryItem]:
    """Opened ones, then the earliest date, then the oldest (096)."""

    def rank(pack: PantryItem) -> tuple[bool, datetime.date, int]:
        by = use_by(pack, section_of(pack.name_key, own.get(pack.name_key)))
        return pack.opened_on is None, by.date if by else datetime.date.max, pack.pk

    return sorted(packs, key=rank)


def cooked(todo: State, change: Change) -> bool:
    """A meal was cooked (096). The amount that was USED arrives, not what is left as in `_left`:
    the log carries this change out once, and what somebody took meanwhile stays taken."""
    for used in change.used:  # before anything is changed
        checked_amount(used.amount_milli, used.unit)
        if (used.amount_milli is None) != (used.left in ("little", "none")) or (
            used.amount_milli is not None and used.left
        ):
            raise LedgerError("invalid_amount", "an amount, or what is left: little or none")
    for used in change.used:
        wanted = set(used.packs)
        there = [p for uid, p in todo.packs.items() if uid in wanted and is_there(p)]
        packs = first_to_use(there, todo.products)
        gone: list[PantryItem] = []
        if used.left:
            gone = list(packs)
            if used.left == "little" and packs:
                last = gone.pop()
                todo.set_pack(
                    last, amount_milli=None, unit="", little=True, touched_on=todo.day(change)
                )
        need = used.amount_milli or 0
        for pack in packs:
            if need == 0 or pack.amount_milli is None or pack.unit != used.unit:
                continue
            taken = min(need, pack.amount_milli)
            need -= taken
            if taken == pack.amount_milli:
                gone.append(pack)
            else:
                rest = pack.amount_milli - taken
                todo.set_pack(pack, amount_milli=rest, touched_on=todo.day(change))
        _use_up(todo, change, gone, lambda key: uuid.uuid5(change.uid, key))
    return True


def _relist(todo: State, change: Change) -> bool:
    """Only for what is used up: somebody may have brought it back meanwhile."""
    _check_row_id(todo, change)
    gone = [p for p in todo.packs_named(change) if p.used_up_at is not None]
    _list_again(todo, gone, change.item)
    return True


def _back(todo: State, change: Change) -> bool:
    for pack in todo.packs_named(change):
        if not is_there(pack):
            todo.set_pack(pack, used_up_at=None, deleted_at=None, listed=False)
    return True


def _left(todo: State, change: Change) -> bool:
    """What is left, never "half of it": two people who both halve 2 l leave 1 l."""
    values = _amount_or_little(change)
    for pack in todo.packs_there(change):
        todo.set_pack(pack, touched_on=todo.day(change), **values)
    return True


def _opened(todo: State, change: Change) -> bool:
    """Null is Undo. Of two people, the one who opened it first is right."""
    for pack in todo.packs_there(change):
        day = change.opened_on
        if day is not None and pack.opened_on is not None:
            day = min(day, pack.opened_on)
        todo.set_pack(pack, opened_on=day, touched_on=todo.day(change))
    return True


def _seen(todo: State, change: Change) -> bool:
    for pack in todo.packs_there(change):
        todo.set_pack(pack, touched_on=todo.day(change))
    return True


def _edit(todo: State, change: Change) -> bool:
    """As on the list: one pack gets the values, the others of the line go, the last edit counts.
    The place is this pack's only: moving one says nothing about the next."""
    name, key = checked_name(change.name)
    values = _amount_or_little(change)
    check_place(change.place)
    _check_food(todo, key)
    packs = todo.packs_there(change)
    if not packs:
        return False
    todo.set_pack(
        packs[0],
        name=name,
        name_key=key,
        place=change.place or packs[0].place,
        best_before=change.best_before,
        touched_on=todo.day(change),
        **values,
    )
    for pack in packs[1:]:
        todo.set_pack(pack, deleted_at=todo.now)
    return True


def _take_out(todo: State, change: Change, packs: Sequence[PantryItem]) -> None:
    for pack in packs:
        todo.set_pack(pack, deleted_at=todo.now, touched_on=todo.day(change))


def _remove(todo: State, change: Change) -> bool:
    """Typed by mistake. Unlike "used up" it puts nothing on the list."""
    _take_out(todo, change, todo.packs_there(change))
    return True


def _product(todo: State, change: Change) -> bool:
    name, key = checked_name(change.name)
    said = {"food": change.food, "always_have": change.always_have}
    todo.remember(name, key, **{k: v for k, v in said.items() if v is not None})
    if change.food is False:
        packs = [p for p in todo.packs.values() if p.name_key == key and is_there(p)]
        _take_out(todo, change, packs)
    return True


KINDS = {
    "finish": _finish,
    "put": _put,
    "used_up": _used_up,
    "relist": _relist,
    "back": _back,
    "left": _left,
    "opened": _opened,
    "seen": _seen,
    "pantry_edit": _edit,
    "pantry_remove": _remove,
    "product": _product,
}


# ---- reading ----


@dataclass(frozen=True)
class Pack:
    uid: uuid.UUID
    name: str
    amount_milli: int | None
    unit: str
    little: bool
    place: str
    best_before: datetime.date | None
    since: datetime.date
    opened_on: datetime.date | None
    touched_on: datetime.date | None
    section: str


@dataclass(frozen=True)
class Marked:
    """A product with a mark that somebody may want to take back."""

    name: str
    food: bool | None
    always_have: bool


@dataclass(frozen=True)
class Shown:
    revision: int
    items: list[Pack]
    products: list[Marked]
    typical: list[Typical]


def read(group: Group) -> Shown:
    last = last_change(group)
    packs = list(PantryItem.objects.filter(group=group).order_by("id"))
    own = products_of(group)
    return Shown(
        last,
        [
            Pack(
                uid=p.uid,
                name=p.name,
                amount_milli=p.amount_milli,
                unit=p.unit,
                little=p.little,
                place=p.place,
                best_before=p.best_before,
                since=p.since,
                opened_on=p.opened_on,
                touched_on=p.touched_on,
                section=section_of(p.name_key, own.get(p.name_key)),
            )
            for p in packs
        ],
        [
            Marked(p.name, p.food, p.always_have)
            for _, p in sorted(own.items())
            if p.always_have or p.food is not None
        ],
        TYPICAL,
    )


def _iso(day: datetime.date | None) -> str | None:
    return day.isoformat() if day else None


def export(group: Group, own: dict[str, Product]) -> dict[str, Any]:
    """For the account's download (043): without what was removed."""
    return {
        "items": [
            {
                "name": p.name,
                "amount_milli": p.amount_milli,
                "unit": p.unit,
                "little_left": p.little,
                "place": p.place,
                "best_before": _iso(p.best_before),
                "since": _iso(p.since),
                "opened_on": _iso(p.opened_on),
                "last_changed_on": _iso(p.touched_on),
                "used_up_at": _iso(p.used_up_at),
            }
            for p in PantryItem.all_objects.filter(group=group, deleted_at__isnull=True).order_by(
                "id"
            )
        ],
        "products": [
            {"product": key, "food": p.food, "place": p.place, "always_have": p.always_have}
            for key, p in sorted(own.items())
            if p.always_have or p.food is not None or p.place
        ],
    }
