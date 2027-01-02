"""E2E fixture of ticket 093: Home with Pantry & meals switched on, six products to buy and a few
bought before."""

import uuid

from ledger.models import Group
from ledger.services import groups
from pantry.services.changes import carry_out
from pantry.services.state import Change

TO_BUY = [
    ("Milk", 2_000_000, "ml", "oat"),
    ("Bread", None, "", ""),
    ("Apples", 1_500_000, "g", ""),
    ("Eggs", 6_000, "piece", ""),
    ("Flour", 500_000, "g", ""),
    ("Washing powder", None, "", "the blue one"),
]
BOUGHT = ["Oat milk", "Butter", "Milk", "Tomatoes", "Milk chocolate"]


def _change(kind: str, **values) -> Change:
    return Change(uid=uuid.uuid4(), kind=kind, **values)


def seed_shopping(home: Group) -> None:
    groups.switch_pantry(home, True)
    old = [uuid.uuid4() for _ in BOUGHT]
    added = [_change("add", item=i, name=n) for i, n in zip(old, BOUGHT, strict=True)]
    carry_out(home, [*added, _change("tick", items=old), _change("finish", items=old)], None)
    new = [
        _change("add", item=uuid.uuid4(), name=name, amount_milli=amount, unit=unit, note=note)
        for name, amount, unit, note in TO_BUY
    ]
    carry_out(home, new, None)
