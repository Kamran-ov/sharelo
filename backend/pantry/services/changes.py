"""The one way to change the shopping list and the pantry of a group (093, 094; ADR 041, 042).

A device sends changes, never a new state: each has an id of its own and names the rows the person
saw. So a change that arrives late or twice does what was meant, and nothing else. Both lists are
in one log and one order, because finishing a shopping and using something up change both.
"""

import datetime
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from accounts.models import Profile
from accounts.services import limits
from ledger.errors import LedgerError
from ledger.models import Group
from pantry.models import PantryItem, Product, ShoppingChange, ShoppingItem
from pantry.services import pantry, shopping
from pantry.services.state import Change, State

MAX_CHANGES = 50  # in one request

KINDS = {**shopping.KINDS, **pantry.KINDS}
# Made by the server only (095 `receipt_reading.confirm`, 096 `meals.cook`): no device may send one.
HANDLERS = {**KINDS, "receipt": pantry.receipt, "cooked": pantry.cooked}
# After one of these the answer has the pantry too. It can be long, so not after every tick.
TOUCH_THE_PANTRY = {*pantry.KINDS, "untick", "section", "receipt", "cooked"}

_ROW = ["name", "name_key", "amount_milli", "unit", "note"]
_ROW += ["ticked_at", "finished_at", "arrived_in", "deleted_at"]
_PACK = ["name", "name_key", "amount_milli", "unit", "little", "place", "best_before"]
_PACK += ["opened_on", "touched_on", "listed", "used_up_at", "deleted_at"]
_PRODUCT = ["name", "section", "food", "place", "always_have"]


@dataclass(frozen=True)
class Result:
    uid: uuid.UUID
    result: str  # done, gone, refused
    code: str | None = None
    repeated: bool = False  # carried out before, by another request


@dataclass(frozen=True)
class Answer:
    results: list[Result]
    list: shopping.Shown
    pantry: pantry.Shown | None  # None: nothing of it can have changed


def _load(group: Group, changes: Sequence[Change], now: datetime.datetime) -> State:
    new = {c.item for c in changes if c.item is not None}
    named = new | {uid for c in changes for uid in c.items}
    mine = ShoppingItem.all_objects.filter(group=group)
    shown = mine.filter(deleted_at__isnull=True, finished_at__isnull=True)
    rows = sorted({*shown, *mine.filter(uid__in=named)}, key=lambda r: r.pk)
    elsewhere = ShoppingItem.all_objects.filter(uid__in=new).exclude(group=group)
    return State(
        group=group,
        now=now,
        today=timezone.localdate(now),
        rows={r.uid: r for r in rows},
        elsewhere=set(elsewhere.values_list("uid", flat=True)),
        pack_ids=named | {a.item for c in changes for a in c.put},
    )


def _write(todo: State) -> None:
    PantryItem.all_objects.bulk_create(todo.new_packs)  # first: finished rows point at them
    PantryItem.all_objects.bulk_update(todo.changed_packs.values(), _PACK)
    ShoppingItem.all_objects.bulk_create(todo.new)
    ShoppingItem.all_objects.bulk_update(todo.changed.values(), _ROW)
    said = todo.changed_products.values()
    Product.objects.bulk_create([p for p in said if p.pk is None])
    Product.objects.bulk_update([p for p in said if p.pk is not None], _PRODUCT)


@transaction.atomic
def carry_out(group: Group, changes: Sequence[Change], acting: Profile | None) -> Answer:
    """Every change once, in the given order; what each became, and the lists after them.

    The group's row is locked, so two requests with the same change run one after the other, and
    the ids of `ShoppingChange` grow in the order the changes were made."""
    Group.objects.select_for_update(no_key=True).get(pk=group.pk)
    wanted = [c.uid for c in changes]
    known = dict(
        ShoppingChange.objects.filter(group=group, uid__in=wanted).values_list("uid", "gone")
    )
    new = [c for c in changes if c.uid not in known]
    if new:
        limits.check_shopping(limits.whom(group, acting), group, len(new))
    todo = _load(group, new, timezone.now())
    results, carried_out = [], []
    for change in changes:
        if change.uid in known:
            results.append(
                Result(change.uid, "gone" if known[change.uid] else "done", repeated=True)
            )
            continue
        try:
            done = HANDLERS[change.kind](todo, change)
        except LedgerError as exc:
            # Not written down: the same change may be possible later (a full list).
            results.append(Result(change.uid, "refused", exc.code))
            continue
        known[change.uid] = not done
        carried_out.append(ShoppingChange(group=group, uid=change.uid, gone=not done))
        results.append(Result(change.uid, "done" if done else "gone"))
    _write(todo)
    ShoppingChange.objects.bulk_create(carried_out)
    touched = any(c.kind in TOUCH_THE_PANTRY for c in changes)
    return Answer(results, shopping.read(group), pantry.read(group) if touched else None)
