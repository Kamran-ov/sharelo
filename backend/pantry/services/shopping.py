"""The shared shopping list (093, ADR 041): what each change does to it, and reading it.

`changes.py:carry_out` is the one way in. `lib/shopping.ts:applyChanges` predicts the same result
on the device; both are tested with `tests/fixtures/093_changes.json`.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from django.db.models import Count, Max

from ledger.errors import LedgerError
from ledger.models import Group
from pantry.models import Product, Section, ShoppingItem
from pantry.services import pantry
from pantry.services.names import clean
from pantry.services.sections import is_food, place_of, section_of
from pantry.services.state import (
    Change,
    State,
    checked_amount,
    checked_name,
    last_change,
    products_of,
)

MAX_ON_THE_LIST = 300
MAX_SUGGESTIONS = 200

NOTE_MAX = ShoppingItem._meta.get_field("note").max_length


# ---- changes ----


def _checked(change: Change) -> dict[str, Any]:
    """The values of `add` and `edit`, as they are stored."""
    name, key = checked_name(change.name)
    note = clean(change.note)
    if len(note) > NOTE_MAX:
        raise LedgerError("invalid_note", f"a note has at most {NOTE_MAX} characters")
    amount = checked_amount(change.amount_milli, change.unit)
    return {"name": name, "name_key": key, "note": note, **amount}


def _add(todo: State, change: Change) -> bool:
    if change.item in todo.elsewhere:
        raise LedgerError("client_id_used", "this id belongs to another row")
    if change.item in todo.rows:
        return True
    values = _checked(change)
    if len(todo.shown()) >= MAX_ON_THE_LIST:
        raise LedgerError("list_full", f"a list has at most {MAX_ON_THE_LIST} entries")
    todo.add(change.item, **values)
    return True


def _tick(todo: State, change: Change) -> bool:
    for row in todo.named(change):
        # Somebody has it in the basket, so it was not removed after all.
        todo.set_row(row, ticked_at=row.ticked_at or todo.now, deleted_at=None)
    return True


def _untick(todo: State, change: Change) -> bool:
    """Also after "finished": the last person to look says that it was not bought."""
    for row in todo.named(change):
        if row.ticked_at is not None:
            if row.finished_at is not None:
                pantry.take_back(todo, row)
            todo.set_row(row, ticked_at=None, finished_at=None)
    return True


def _edit(todo: State, change: Change) -> bool:
    """One of the rows gets the values and the others go. Two people editing one line name the
    same rows, so the last one counts and never the sum."""
    values = _checked(change)
    live = [r for r in todo.named(change) if r.deleted_at is None and r.finished_at is None]
    # What is in the basket stays as it was bought while a part of the line is still open.
    rows = [r for r in live if r.ticked_at is None] or live
    if not rows:
        return False
    todo.set_row(rows[0], **values)
    for row in rows[1:]:
        todo.set_row(row, deleted_at=todo.now)
    return True


def _remove(todo: State, change: Change) -> bool:
    for row in todo.named(change):
        if row.ticked_at is None and row.deleted_at is None:
            todo.set_row(row, deleted_at=todo.now)
    return True


def _restore(todo: State, change: Change) -> bool:
    for row in todo.named(change):
        if row.deleted_at is not None:
            todo.set_row(row, deleted_at=None)
    return True


def _section(todo: State, change: Change) -> bool:
    name, key = checked_name(change.name)
    if change.section not in Section.values:
        raise LedgerError("invalid_section", f"one of {', '.join(Section.values)}")
    todo.remember(name, key, section=change.section)
    return True


# "finish" is in `pantry.py`: it is what fills the pantry.
KINDS = {
    "add": _add,
    "tick": _tick,
    "untick": _untick,
    "edit": _edit,
    "remove": _remove,
    "restore": _restore,
    "section": _section,
}


# ---- reading ----


@dataclass(frozen=True)
class Row:
    uid: uuid.UUID
    name: str
    amount_milli: int | None
    unit: str
    note: str
    ticked: bool
    section: str
    food: bool
    place: str


@dataclass(frozen=True)
class Shown:
    revision: int
    items: list[Row]


@dataclass(frozen=True)
class Suggestion:
    name: str
    section: str
    food: bool
    place: str


def _about(key: str, own: dict[str, Product]) -> dict[str, Any]:
    """Where the product belongs, in the shop and at home."""
    said = own.get(key)
    return {
        "section": section_of(key, said),
        "food": is_food(key, said),
        "place": place_of(key, said),
    }


def read(group: Group) -> Shown:
    last = last_change(group)
    rows = list(ShoppingItem.objects.filter(group=group, finished_at__isnull=True).order_by("id"))
    own = products_of(group)
    return Shown(
        last,
        [
            Row(
                uid=r.uid,
                name=r.name,
                amount_milli=r.amount_milli,
                unit=r.unit,
                note=r.note,
                ticked=r.ticked_at is not None,
                **_about(r.name_key, own),
            )
            for r in rows
        ],
    )


def suggestions(group: Group) -> list[Suggestion]:
    """What this group bought before, the most often bought first, in its newest spelling."""
    bought = ShoppingItem.objects.filter(group=group, ticked_at__isnull=False)
    keys = list(
        bought.values("name_key")
        .annotate(times=Count("id"), last=Max("ticked_at"))
        .order_by("-times", "-last", "name_key")
        .values_list("name_key", flat=True)[:MAX_SUGGESTIONS]
    )
    newest = bought.filter(name_key__in=keys).order_by("name_key", "-id").distinct("name_key")
    names = dict(newest.values_list("name_key", "name"))
    own = products_of(group)
    return [Suggestion(names[k], **_about(k, own)) for k in keys if k in names]


def export(group: Group, own: dict[str, Product]) -> dict[str, Any]:
    """For the account's download (043): the group's list without what was removed."""
    return {
        "switched_on": group.pantry_on,
        "items": [
            {
                "name": r.name,
                "amount_milli": r.amount_milli,
                "unit": r.unit,
                "note": r.note,
                "added_at": r.created_at.isoformat(),
                "ticked_at": r.ticked_at.isoformat() if r.ticked_at else None,
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            }
            for r in ShoppingItem.objects.filter(group=group).order_by("id")
        ],
        "sections": [
            {"product": key, "section": p.section} for key, p in sorted(own.items()) if p.section
        ],
    }
