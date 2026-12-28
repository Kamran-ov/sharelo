"""Household categories (058, ADR 018): who sees which category, the one write check, and merge.

A household is a main group: everyone whose `Profile.main_group` is that group sees and edits the
same own categories. Default categories (`is_default`) are everyone's. This module is the only
writer of Category rows outside migrations (guard in `tests/test_bug_class_guards.py`).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

from django.db import transaction
from django.db.models import F, Q, Value
from django.utils import timezone

from accounts.models import Profile

from ..errors import LedgerError
from ..models import (
    Budget,
    Category,
    CategoryDefault,
    CategoryPreference,
    Expense,
    Group,
    GroupLink,
    Member,
    MerchantMemory,
    RecurringRule,
)
from ..search import Fold

# Icon names drawn by `frontend/src/components/Icon.tsx` (guard: frontend/guard/category-styles).
ICONS = (
    "tag",
    "cart",
    "food",
    "home",
    "car",
    "bolt",
    "ticket",
    "heart",
    "paw",
    "gift",
    "plane",
    "book",
)
# Token names `--category-1…8` in docs/design/tokens.css.
COLORS = tuple(f"cat-{i}" for i in range(1, 9))
NAME_MAX = 60

# Every FK to Category and what a merge does with it (guard:
# test_every_fk_to_category_has_a_merge_decision). Keys are "app_label.Model.field".
MERGE_POLICY = {
    "ledger.Expense.category": "moved: live rows in scope, the locked and counted ids only",
    "ledger.RecurringRule.category": "moved: live rules in scope (else generate_due files under A)",
    "importers.ShopRule.category": "moved: live rules in scope (else bank review suggests A)",
    "importers.BankRowDraft.category": "moved: unsaved review choices in scope (064)",
    "ledger.MerchantMemory.category": "moved: live memories in scope (history suggestion)",
    "ledger.CategoryDefault.category": "moved, or deleted where the group has a default for B",
    "ledger.Budget.category": "moved with its limits, or soft-deleted when B has one like it",
    "ledger.Category.parent": "kept: A has no children; B's parent is untouched",
    "ledger.CategoryPreference.category": "kept: a preference, not a use (A gets one when hidden)",
}


def household_of(profile) -> int | None:
    """The household of a profile = its main group id; None for guests and no main group."""
    return getattr(profile, "main_group_id", None) if profile is not None else None


def visible_q(household: int | None) -> Q:
    """THE visibility rule: defaults for everyone, own rows for their household only. An orphan
    (not default, owner NULL) matches neither branch."""
    if household is None:
        return Q(is_default=True)
    return Q(is_default=True) | Q(owner_id=household)


def fold(text: str) -> str:
    """Python twin of `public.sharelo_fold` for ordering only (equality checks run in SQL)."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def default_named(parent: str | None, name: str) -> Category:
    """A category of the shipped tree by name; a household's same-named row never answers."""
    return Category.objects.get(is_default=True, parent__name=parent, name=name)


def _hidden_ids(household: int | None) -> set[int]:
    if household is None:
        return set()
    return set(
        CategoryPreference.objects.filter(group_id=household, hidden_at__isnull=False).values_list(
            "category_id", flat=True
        )
    )


def _used_in_group(group: Group) -> set[int]:
    from importers.models import ShopRule

    ids: set[int] = set()
    ids.update(Expense.objects.filter(group=group).values_list("category_id", flat=True))
    ids.update(RecurringRule.objects.filter(group=group).values_list("category_id", flat=True))
    # An always-skip rule has no category (064).
    rules = ShopRule.objects.filter(group=group, category__isnull=False)
    ids.update(rules.values_list("category_id", flat=True))
    ids.update(MerchantMemory.objects.filter(group=group).values_list("category_id", flat=True))
    ids.update(CategoryDefault.objects.filter(group=group).values_list("category_id", flat=True))
    # Never a personal budget: its category's name would show somebody has one (071).
    shared_budgets = Budget.objects.filter(group=group, owner=None)
    ids.update(shared_budgets.values_list("category_id", flat=True))
    return ids


@dataclass
class Node:
    id: int
    name: str
    own: bool
    archived: bool
    hidden: bool
    foreign: bool
    icon: str
    color: str
    children: list[Node] = field(default_factory=list)

    def as_dict(self, root: bool = True) -> dict:
        out = {
            "id": self.id,
            "name": self.name,
            "own": self.own,
            "archived": self.archived,
            "hidden": self.hidden,
            "foreign": self.foreign,
            "icon": self.icon,
            "color": self.color,
        }
        if root:
            out["children"] = [c.as_dict(root=False) for c in self.children]
        return out


def tree(household: int | None, group: Group | None = None) -> list[Node]:
    """The household's tree incl. archived own and hidden defaults (flagged: old rows still need
    their labels). With `group`, also every category that group's rows use and the household
    cannot see, flagged `foreign` (a label, never pickable)."""
    visible = set(Category.objects.filter(visible_q(household)).values_list("id", flat=True))
    wanted = set(visible)
    if group is not None:
        wanted |= _used_in_group(group)
    rows = {c.id: c for c in Category.objects.filter(pk__in=wanted)}
    missing_parents = {
        c.parent_id for c in rows.values() if c.parent_id and c.parent_id not in rows
    }
    rows.update({c.id: c for c in Category.objects.filter(pk__in=missing_parents)})
    hidden = _hidden_ids(household)

    def node(c: Category, parent: Node | None) -> Node:
        return Node(
            id=c.id,
            name=c.name,
            own=household is not None and c.owner_id == household,
            archived=c.archived_at is not None or bool(parent and parent.archived),
            hidden=c.id in hidden or bool(parent and parent.hidden),
            foreign=c.id not in visible,
            icon=c.icon,
            color=c.color,
        )

    def order(c: Category) -> tuple:
        # Defaults in seed order, then own ones by folded name.
        return (0, c.id, "") if c.is_default else (1, 0, fold(c.name) + "\x00" + str(c.id))

    roots = sorted((c for c in rows.values() if c.parent_id is None), key=order)
    out = []
    for r in roots:
        n = node(r, None)
        kids = sorted((c for c in rows.values() if c.parent_id == r.id), key=order)
        n.children = [node(k, n) for k in kids]
        out.append(n)
    return out


def labels(category_ids: set[int]) -> dict[int, tuple[str, str | None]]:
    """(main category, sub-category or None) whoever owns them. Only for the categories of rows
    the caller has already read under its own access check (072: `exports.py`), so this is never a
    way to read a name by id."""
    rows = Category.objects.filter(pk__in=category_ids).select_related("parent")
    return {c.id: (c.parent.name, c.name) if c.parent else (c.name, None) for c in rows}


def node_of(household: int | None, category: Category) -> dict:
    parent = None
    if category.parent_id:
        parent = next(n for n in tree(household) if n.id == category.parent_id)
        return next(k for k in parent.children if k.id == category.id).as_dict(root=False)
    return next(n for n in tree(household) if n.id == category.id).as_dict()


def require_usable(household: int | None, category: Category, keep: int | None = None) -> None:
    """The one write check (058 §3): the category is visible to the writer's household, or the
    write leaves the row's current category as it is. Archived/hidden still pass on purpose:
    pickers hide them, stored rules keep working (ADR 018)."""
    if keep is not None and category.pk == keep:
        return
    if category.is_default or (household is not None and category.owner_id == household):
        return
    raise LedgerError("category_not_available", "this category is not one of yours")


def require_usable_id(household: int | None, category_id: int, keep: int | None = None) -> Category:
    category = Category.objects.filter(pk=category_id).first()
    if category is None:
        raise LedgerError("category_not_available", "unknown category")
    require_usable(household, category, keep)
    return category


def _require_household(household: int | None) -> Group:
    if household is None:
        raise LedgerError("no_main_group", "choose a main group (Home) before adding categories")
    # One row lock per household serialises every name check and merge in it.
    return Group.objects.select_for_update().get(pk=household)


def _clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not name or len(name) > NAME_MAX:
        raise LedgerError("invalid_name", f"a name of 1 to {NAME_MAX} characters")
    return name


def _check_style(icon: str | None, color: str | None) -> None:
    if icon not in (None, "") and icon not in ICONS:
        raise LedgerError("invalid_parameter", "icon: not one of the offered icons")
    if color not in (None, "") and color not in COLORS:
        raise LedgerError("invalid_parameter", "color: not one of the offered colours")


def _check_name_free(household: int, parent_id: int | None, name: str, exclude: int | None) -> None:
    siblings = Category.objects.filter(visible_q(household), parent_id=parent_id)
    if exclude is not None:
        siblings = siblings.exclude(pk=exclude)
    taken = siblings.annotate(folded=Fold(F("name"))).filter(folded=Fold(Value(name))).exists()
    if taken:
        raise LedgerError("category_name_taken", f"“{name}” already exists here")


def create_category(
    household: int | None, name: str, parent_id: int | None = None, icon: str = "", color: str = ""
) -> Category:
    with transaction.atomic():
        _require_household(household)
        name = _clean_name(name)
        _check_style(icon, color)
        parent = None
        if parent_id is not None:
            parent = Category.objects.filter(pk=parent_id).filter(visible_q(household)).first()
            if parent is None:
                raise LedgerError("category_not_available", "unknown parent category")
            if parent.parent_id is not None:
                raise LedgerError("category_depth", "categories are two levels deep at most")
            if parent.archived_at is not None or parent.pk in _hidden_ids(household):
                raise LedgerError("category_parent_hidden", "restore the parent category first")
        _check_name_free(household, parent_id, name, None)
        return Category.objects.create(
            name=name, parent=parent, owner_id=household, icon=icon or "", color=color or ""
        )


def update_category(household: int | None, category: Category, changes: dict) -> Category:
    """Own categories only: name, icon, colour, archived. `hidden` is for defaults."""
    with transaction.atomic():
        _require_household(household)
        category = Category.objects.select_for_update().get(pk=category.pk)
        if "hidden" in changes:
            if category.owner_id == household and not category.is_default:
                raise LedgerError("category_is_own", "archive your own category instead")
            if not category.is_default:
                raise LedgerError("category_not_available", "this category is not one of yours")
            _set_hidden(household, category, bool(changes["hidden"]))
            if set(changes) - {"hidden"}:
                raise LedgerError("category_not_own", "default categories cannot be changed")
            return category
        if category.is_default:
            raise LedgerError("category_not_own", "default categories cannot be renamed")
        if category.owner_id != household:
            raise LedgerError("category_not_available", "this category is not one of yours")
        _check_style(changes.get("icon"), changes.get("color"))
        if "name" in changes:
            name = _clean_name(changes["name"])
            _check_name_free(household, category.parent_id, name, category.pk)
            category.name = name
        for key in ("icon", "color"):
            if key in changes:
                setattr(category, key, changes[key] or "")
        if "archived" in changes:
            if changes["archived"] and category.archived_at is None:
                category.archived_at = timezone.now()
            elif not changes["archived"]:
                category.archived_at = None
        category.save()
        return category


def _set_hidden(household: int, category: Category, hidden: bool) -> None:
    CategoryPreference.objects.update_or_create(
        group_id=household,
        category=category,
        defaults={"hidden_at": timezone.now() if hidden else None},
    )


# ---- merge (058 §6) ----


def merge_scope(household: int) -> list[int]:
    """The household's own Home groups: the main group plus every group a household profile has
    an active link to, minus any group with a member from another household (a profile whose
    main group is not this one, incl. none). Guests do not count: they have no Home."""
    home = {household} | set(
        GroupLink.objects.filter(profile__main_group_id=household, active=True).values_list(
            "sub_group_id", flat=True
        )
    )
    shared = set(
        Member.objects.filter(group_id__in=home, profile__isnull=False)
        .exclude(profile__main_group_id=household)
        .values_list("group_id", flat=True)
    )
    return sorted(home - shared)


def _left_out(household: int, source: Category, scope: list[int]) -> list[dict]:
    home = {household} | set(
        GroupLink.objects.filter(profile__main_group_id=household, active=True).values_list(
            "sub_group_id", flat=True
        )
    )
    out = []
    for g in Group.objects.filter(pk__in=home - set(scope)).order_by("name", "id"):
        n = Expense.objects.filter(group=g, category=source).count()
        if not n:
            continue
        others = (
            Member.objects.filter(group=g, profile__isnull=False)
            .exclude(profile__main_group_id=household)
            .order_by("display_name")
            .values_list("display_name", flat=True)
        )
        out.append({"group_id": g.id, "name": g.name, "expenses": n, "shared_with": list(others)})
    return out


def _check_merge(household: int | None, source: Category, target: Category) -> None:
    if household is None:
        raise LedgerError("no_main_group", "choose a main group (Home) first")
    hidden = _hidden_ids(household)
    if not (source.is_default or source.owner_id == household):
        raise LedgerError("category_not_available", "this category is not one of yours")
    if source.children.exists():
        raise LedgerError("category_merge_invalid", "merge its sub-categories one by one")
    target_parent = target.parent
    pickable = (
        target.pk != source.pk
        and target_parent is not None
        and (target.is_default or target.owner_id == household)
        and target.archived_at is None
        and target_parent.archived_at is None
        and target.pk not in hidden
        and target_parent.pk not in hidden
    )
    if not pickable:
        raise LedgerError("category_merge_invalid", "choose another sub-category to move into")


def _budget_moves(household: int, source: Category, target: Category) -> list[tuple[Budget, bool]]:
    """Every live budget on `source`, everyone's, and whether it is dropped: the same person
    (or the whole group) already has one with that period on `target`."""
    kept = set(
        Budget.objects.filter(group_id=household, category=target).values_list("owner_id", "period")
    )
    rows = Budget.objects.filter(group_id=household, category=source).order_by("id")
    return [(b, (b.owner_id, b.period) in kept) for b in rows]


def _budget_outcome(moves: list[tuple[Budget, bool]], viewer: Profile | None) -> str | None:
    """What the person who merges is told. A partner's personal budget is moved or dropped too,
    but never mentioned (071): the answer would show that it exists."""
    seen = {
        "drop" if dropped else "move"
        for b, dropped in moves
        if b.owner_id is None or (viewer is not None and b.owner_id == viewer.id)
    }
    return "mixed" if len(seen) == 2 else next(iter(seen), None)


def merge_preview(
    household: int | None, source: Category, target: Category, viewer: Profile | None = None
) -> dict:
    from importers.models import ShopRule

    _check_merge(household, source, target)
    scope = merge_scope(household)
    return {
        "expenses": Expense.objects.filter(group_id__in=scope, category=source).count(),
        "rules": RecurringRule.objects.filter(group_id__in=scope, category=source).count(),
        "shop_rules": ShopRule.objects.filter(group_id__in=scope, category=source).count(),
        "memories": MerchantMemory.objects.filter(group_id__in=scope, category=source).count(),
        "defaults": CategoryDefault.objects.filter(group_id__in=scope, category=source).count(),
        "budget": _budget_outcome(_budget_moves(household, source, target), viewer),
        "left_out": _left_out(household, source, scope),
        "source_after": "hidden" if source.is_default else "archived",
    }


def merge(
    household: int | None,
    source: Category,
    target: Category,
    expected: int,
    viewer: Profile | None = None,
) -> dict:
    """Move everything in the household's own Home groups from `source` to `target`, then
    archive (own) or hide (default) `source`. Only the expense ids locked and counted here move:
    an insert committed after the lock is not in the list (READ COMMITTED does not block
    inserts) and stays on `source`, so nothing unconfirmed is re-filed."""
    from importers.models import BankRowDraft, ShopRule

    from .budgets import delete_budget

    with transaction.atomic():
        _require_household(household)
        _check_merge(household, source, target)
        scope = merge_scope(household)
        locked = list(
            Expense.objects.select_for_update()
            .filter(group_id__in=scope, category=source)
            .order_by("id")
            .values_list("id", flat=True)
        )
        if len(locked) != expected:
            raise LedgerError(
                "merge_preview_stale",
                f"{len(locked)} expenses would move now, not {expected}; look again",
                data={"expenses": len(locked)},
            )
        moved = Expense.objects.filter(id__in=locked).update(category=target)
        rules = RecurringRule.objects.filter(group_id__in=scope, category=source).update(
            category=target
        )
        shop_rules = ShopRule.objects.filter(group_id__in=scope, category=source).update(
            category=target
        )
        BankRowDraft.objects.filter(row__group_id__in=scope, category=source).update(
            category=target
        )
        memories = MerchantMemory.objects.filter(group_id__in=scope, category=source).update(
            category=target
        )
        defaults = 0
        for d in CategoryDefault.objects.filter(group_id__in=scope, category=source):
            if CategoryDefault.objects.filter(group_id=d.group_id, category=target).exists():
                d.delete()
            else:
                d.category = target
                d.save(update_fields=["category"])
            defaults += 1
        moves = _budget_moves(household, source, target)
        for b, dropped in moves:
            if dropped:
                delete_budget(b)
            else:
                b.category = target
                b.save(update_fields=["category"])
        if source.is_default:
            _set_hidden(household, source, True)
        else:
            Category.objects.filter(pk=source.pk, archived_at__isnull=True).update(
                archived_at=timezone.now()
            )
    return {
        "moved_expenses": moved,
        "rules": rules,
        "shop_rules": shop_rules,
        "memories": memories,
        "defaults": defaults,
        "budget": _budget_outcome(moves, viewer),
    }
