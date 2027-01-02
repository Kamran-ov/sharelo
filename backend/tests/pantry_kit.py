"""094: a pantry for tests. Packs are called "p", "q", … and rows of the list "a", "b", …, with the
ids of `shopping_kit.uid`. Days are numbers counted from today."""

import datetime
import json
from typing import Any

from django.utils import timezone

from ledger.models import Group
from pantry.models import PantryItem, Product
from pantry.services.names import name_key
from tests.shopping_kit import FIXTURES, change, uid

CASES = json.loads((FIXTURES / "094_changes.json").read_text())
DAYS = ("since", "best_before", "opened_on", "touched_on")


def day(n: int | None) -> datetime.date | None:
    return None if n is None else timezone.localdate() + datetime.timedelta(days=n)


def iso(n: int | None) -> str | None:
    return None if n is None else day(n).isoformat()


def pack(group: Group, letter: str, name: str = "Milk", state: str = "there", **over) -> PantryItem:
    """`state`: there, used up, removed. Days as numbers."""
    now = timezone.now()
    days = {k: day(over.pop(k)) for k in DAYS if k in over}
    return PantryItem.all_objects.create(
        group=group,
        uid=uid(letter),
        name=name,
        name_key=name_key(name),
        used_up_at=now if state == "used up" else None,
        deleted_at=now if state == "removed" else None,
        **{"since": day(0), "place": "fridge", **days, **over},
    )


def mark(group: Group, name: str, **values) -> Product:
    return Product.objects.create(group=group, name=name, name_key=name_key(name), **values)


def arrival(pack_letter: str, *rows: str, name: str = "Milk", **values) -> dict[str, Any]:
    return {"item": uid(pack_letter), "items": [uid(x) for x in rows], "name": name, **values}


def finish(*rows: str, put=(), **values) -> dict[str, Any]:
    return change("finish", *rows, on=iso(0), put=list(put), **values)


def used_up(*packs: str, item: str, **values) -> dict[str, Any]:
    return change("used_up", *packs, item=uid(item), on=iso(0), **values)


def typed(letter: str, name: str = "Milk", **values) -> dict[str, Any]:
    return {**change("put", name=name, on=iso(0), **values), "item": uid(letter)}


def url(group: Group) -> str:
    return f"/api/groups/{group.id}/pantry/"


def at_home(answer: dict[str, Any]) -> list[tuple]:
    """(name, amount, unit) of a pantry."""
    return [(p["name"], p["amount_milli"], p["unit"]) for p in answer["items"]]


def pack_state(letter: str) -> str:
    found = PantryItem.all_objects.get(uid=uid(letter))
    return "removed" if found.deleted_at else "used up" if found.used_up_at else "there"
