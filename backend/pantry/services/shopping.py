"""The shared shopping list (093, ADR 041).

A device sends changes, never a new state of the list: each has an id of its own and names the rows
the person saw. So a change that arrives late or twice does what was meant, and nothing else.
`lib/shopping.ts:applyChanges` predicts the same result on the device; both are tested with
`tests/fixtures/093_changes.json`.
"""

import datetime
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from django.db import transaction
from django.db.models import Count, Max
from django.utils import timezone

from accounts.models import Profile
from accounts.services import limits
from ledger.errors import LedgerError
from ledger.models import Group
from pantry.models import AMOUNT_MAX, ProductSection, Section, ShoppingChange, ShoppingItem, Unit
from pantry.services.names import clean, name_key
from pantry.services.sections import section_of

MAX_CHANGES = 50  # in one request
MAX_ON_THE_LIST = 300
MAX_SUGGESTIONS = 200

NAME_MAX = ShoppingItem._meta.get_field("name").max_length
NOTE_MAX = ShoppingItem._meta.get_field("note").max_length
KEY_MAX = ShoppingItem._meta.get_field("name_key").max_length


# ---- changes ----


@dataclass(frozen=True)
class Change:
    uid: uuid.UUID
    kind: str
    item: uuid.UUID | None = None  # add
    items: Sequence[uuid.UUID] = ()
    name: str = ""
    amount_milli: int | None = None
    unit: str = ""
    note: str = ""
    section: str = ""


@dataclass(frozen=True)
class Result:
    uid: uuid.UUID
    result: str  # done, gone, refused
    code: str | None = None


@dataclass
class _List:
    """The rows a batch can touch, changed here and written once at the end."""

    group: Group
    now: datetime.datetime
    rows: dict[uuid.UUID, ShoppingItem]
    elsewhere: set[uuid.UUID]  # row ids that another group has
    new: list[ShoppingItem] = field(default_factory=list)
    changed: dict[uuid.UUID, ShoppingItem] = field(default_factory=dict)

    def named(self, change: Change) -> list[ShoppingItem]:
        """Oldest first. An id that is unknown or another group's is simply not there."""
        wanted = set(change.items)
        return [row for uid, row in self.rows.items() if uid in wanted]

    def set(self, row: ShoppingItem, **values: Any) -> None:
        for name, value in values.items():
            setattr(row, name, value)
        if row.pk is not None:
            self.changed[row.uid] = row

    def shown(self) -> int:
        return sum(r.deleted_at is None and r.finished_at is None for r in self.rows.values())


def _checked(change: Change) -> dict[str, Any]:
    """The values of `add` and `edit`, as they are stored."""
    name, note = clean(change.name), clean(change.note)
    key = name_key(name)
    if not key or len(name) > NAME_MAX or len(key) > KEY_MAX:
        raise LedgerError("invalid_name", f"a name of 1 to {NAME_MAX} characters")
    if len(note) > NOTE_MAX:
        raise LedgerError("invalid_note", f"a note has at most {NOTE_MAX} characters")
    amount = change.amount_milli
    good = (
        change.unit == ""
        if amount is None
        else 0 < amount <= AMOUNT_MAX and change.unit in Unit.values
    )
    if not good:
        raise LedgerError("invalid_amount", "a positive amount with a unit, or neither")
    return {
        "name": name,
        "name_key": key,
        "amount_milli": amount,
        "unit": change.unit,
        "note": note,
    }


def _add(todo: _List, change: Change) -> bool:
    if change.item in todo.elsewhere:
        raise LedgerError("client_id_used", "this id belongs to another row")
    if change.item in todo.rows:
        return True
    values = _checked(change)
    if todo.shown() >= MAX_ON_THE_LIST:
        raise LedgerError("list_full", f"a list has at most {MAX_ON_THE_LIST} entries")
    row = ShoppingItem(group=todo.group, uid=change.item, **values)
    todo.rows[change.item] = row
    todo.new.append(row)
    return True


def _tick(todo: _List, change: Change) -> bool:
    for row in todo.named(change):
        # Somebody has it in the basket, so it was not removed after all.
        todo.set(row, ticked_at=row.ticked_at or todo.now, deleted_at=None)
    return True


def _untick(todo: _List, change: Change) -> bool:
    """Also after "finished": the last person to look says that it was not bought."""
    for row in todo.named(change):
        if row.ticked_at is not None:
            todo.set(row, ticked_at=None, finished_at=None)
    return True


def _edit(todo: _List, change: Change) -> bool:
    """One of the rows gets the values and the others go. Two people editing one line name the
    same rows, so the last one counts and never the sum."""
    values = _checked(change)
    live = [r for r in todo.named(change) if r.deleted_at is None and r.finished_at is None]
    # What is in the basket stays as it was bought while a part of the line is still open.
    rows = [r for r in live if r.ticked_at is None] or live
    if not rows:
        return False
    todo.set(rows[0], **values)
    for row in rows[1:]:
        todo.set(row, deleted_at=todo.now)
    return True


def _remove(todo: _List, change: Change) -> bool:
    for row in todo.named(change):
        if row.ticked_at is None and row.deleted_at is None:
            todo.set(row, deleted_at=todo.now)
    return True


def _restore(todo: _List, change: Change) -> bool:
    for row in todo.named(change):
        if row.deleted_at is not None:
            todo.set(row, deleted_at=None)
    return True


def _finish(todo: _List, change: Change) -> bool:
    for row in todo.named(change):
        if row.ticked_at is not None and row.finished_at is None:
            todo.set(row, finished_at=todo.now)
    return True


def _section(todo: _List, change: Change) -> bool:
    key = name_key(change.name)
    if not key or len(clean(change.name)) > NAME_MAX or len(key) > KEY_MAX:
        raise LedgerError("invalid_name", f"a name of 1 to {NAME_MAX} characters")
    if change.section not in Section.values:
        raise LedgerError("invalid_section", f"one of {', '.join(Section.values)}")
    ProductSection.objects.update_or_create(
        group=todo.group, name_key=key, defaults={"section": change.section}
    )
    return True


KINDS = {
    "add": _add,
    "tick": _tick,
    "untick": _untick,
    "edit": _edit,
    "remove": _remove,
    "restore": _restore,
    "finish": _finish,
    "section": _section,
}
_COLUMNS = [
    "name",
    "name_key",
    "amount_milli",
    "unit",
    "note",
    "ticked_at",
    "finished_at",
    "deleted_at",
]


def _load(group: Group, changes: Iterable[Change], now: datetime.datetime) -> _List:
    added = {c.item for c in changes if c.item is not None}
    named = added | {uid for c in changes for uid in c.items}
    mine = ShoppingItem.all_objects.filter(group=group)
    shown = mine.filter(deleted_at__isnull=True, finished_at__isnull=True)
    rows = sorted({*shown, *mine.filter(uid__in=named)}, key=lambda r: r.pk)
    elsewhere = ShoppingItem.all_objects.filter(uid__in=added).exclude(group=group)
    return _List(group, now, {r.uid: r for r in rows}, set(elsewhere.values_list("uid", flat=True)))


@transaction.atomic
def carry_out(
    group: Group, changes: Sequence[Change], acting: Profile | None
) -> tuple[list[Result], "Shown"]:
    """Every change once, in the given order; what each became, and the list after them.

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
            results.append(Result(change.uid, "gone" if known[change.uid] else "done"))
            continue
        try:
            done = KINDS[change.kind](todo, change)
        except LedgerError as exc:
            # Not written down: the same change may be possible later (a full list).
            results.append(Result(change.uid, "refused", exc.code))
            continue
        known[change.uid] = not done
        carried_out.append(ShoppingChange(group=group, uid=change.uid, gone=not done))
        results.append(Result(change.uid, "done" if done else "gone"))
    ShoppingItem.all_objects.bulk_create(todo.new)
    ShoppingItem.all_objects.bulk_update(todo.changed.values(), _COLUMNS)
    ShoppingChange.objects.bulk_create(carried_out)
    return results, read(group)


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


@dataclass(frozen=True)
class Shown:
    revision: int
    items: list[Row]


@dataclass(frozen=True)
class Suggestion:
    name: str
    section: str


def _own_sections(group: Group) -> dict[str, str]:
    return dict(ProductSection.objects.filter(group=group).values_list("name_key", "section"))


def read(group: Group) -> Shown:
    """The revision is read first: the rows can then be newer than it says, never older. The other
    way round a device would keep an old list as the newest."""
    last = ShoppingChange.objects.filter(group=group).aggregate(last=Max("id"))["last"]
    rows = list(ShoppingItem.objects.filter(group=group, finished_at__isnull=True).order_by("id"))
    own = _own_sections(group)
    return Shown(
        last or 0,
        [
            Row(
                r.uid,
                r.name,
                r.amount_milli,
                r.unit,
                r.note,
                r.ticked_at is not None,
                section_of(r.name_key, own),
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
    own = _own_sections(group)
    return [Suggestion(names[k], section_of(k, own)) for k in keys if k in names]


def export(group: Group) -> dict[str, Any]:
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
            {"product": key, "section": section}
            for key, section in sorted(_own_sections(group).items())
        ],
    }
