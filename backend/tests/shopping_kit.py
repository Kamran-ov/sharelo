"""093: a shopping list for tests. Rows are called "a", "b", …; `uid("a")` is always the same id."""

import json
import uuid
from pathlib import Path
from typing import Any

from django.utils import timezone

from ledger.models import Group
from pantry.models import ShoppingItem
from pantry.services.names import name_key

FIXTURES = Path(__file__).parent / "fixtures"
CASES = json.loads((FIXTURES / "093_changes.json").read_text())
NAME_KEYS = json.loads((FIXTURES / "093_name_keys.json").read_text())


def uid(letter: str) -> str:
    return f"00000000-0000-4000-8000-{ord(letter):012x}"


def put(group: Group, letter: str, name: str = "Milk", state: str = "open", **over) -> ShoppingItem:
    """`state`: open, ticked, finished, removed."""
    now = timezone.now()
    return ShoppingItem.all_objects.create(
        group=group,
        uid=uid(letter),
        name=name,
        name_key=name_key(name),
        ticked_at=now if state in ("ticked", "finished") else None,
        finished_at=now if state == "finished" else None,
        deleted_at=now if state == "removed" else None,
        **over,
    )


def change(kind: str, *letters: str, **values) -> dict[str, Any]:
    """`change("add", "a", name=…)`, `change("tick", "a", "b")`, `change("section", name=…)`."""
    rows: dict[str, Any] = {}
    if kind == "add":
        rows = {"item": uid(letters[0])}
    elif letters:
        rows = {"items": [uid(x) for x in letters]}
    return {"id": str(uuid.uuid4()), "type": kind, **rows, **values}


def url(group: Group, tail: str = "") -> str:
    return f"/api/groups/{group.id}/shopping/{tail}"


def send(client, group: Group, member, *changes: dict):
    body = {"member": member.id, "changes": list(changes)}
    return client.post(url(group, "changes/"), body, format="json")


def rows(answer) -> list[tuple]:
    """(name, amount, unit, ticked) of a list."""
    return [(r["name"], r["amount_milli"], r["unit"], r["ticked"]) for r in answer["items"]]


def state_of(letter: str) -> str:
    row = ShoppingItem.all_objects.get(uid=uid(letter))
    if row.deleted_at:
        return "removed"
    if row.finished_at:
        return "finished"
    return "ticked" if row.ticked_at else "open"
