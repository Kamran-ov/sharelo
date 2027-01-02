"""Meals against what is at home (096, ADR 044): the check of every idea, the plan, the rules of the
group, and "We cooked this". Asking Claude is in `meals_asking.py`.

Only recipes are stored. What is at home, missing or kept for the plan is worked out here at each
read, from the pantry as it is now. The pantry keeps packs; here they are added up per product,
because two packs of 500 g are enough for 700 g.
"""

import datetime
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from django.db import transaction
from django.utils import timezone

from accounts.models import Profile
from ai.spending import RUNNING_ENDS
from ledger.errors import LedgerError
from ledger.models import Group
from pantry.models import FoodRule, Meal, MealRound, PantryItem, PlannedMeal, Product, RuleKind
from pantry.services.changes import Answer, carry_out
from pantry.services.food_words import mentions, product_forms, same_product
from pantry.services.names import name_key
from pantry.services.pantry import first_to_use
from pantry.services.sections import section_of
from pantry.services.state import Change, Used, checked_name, products_of
from pantry.services.typical import SOON, use_by

# A group starts with these and can take each away.
BASICS = ("Salt", "Pepper", "Oil", "Water", "Sugar", "Flour", "Vinegar")
MAX_RULES = 100  # per kind
PLAN_DAYS = datetime.timedelta(days=6)  # today and the next six
ASK_COOKED = datetime.timedelta(days=7)  # how long a day that is over is still shown


# ---- the rules of a group ----


@dataclass(frozen=True)
class Rules:
    basics: list[str]
    never: list[str]
    diet: list[str]
    dislikes: list[str]

    def is_basic(self, word: str) -> bool:
        return any(same_product(word, b) for b in self.basics)

    def forbids(self, *texts: str) -> str:
        """The first "never use" word that one of the texts names, or ""."""
        return next((n for n in self.never if any(mentions(t, n) for t in texts)), "")


def rules_of(group: Group) -> Rules:
    rows = list(FoodRule.objects.filter(group=group).order_by("id"))

    def names(kind: RuleKind) -> list[str]:
        return [r.name for r in rows if r.kind == kind and not r.off]

    off = {r.name_key for r in rows if r.kind == RuleKind.BASIC and r.off}
    start = {name_key(b): b for b in BASICS}
    own = [b for b in names(RuleKind.BASIC) if name_key(b) not in start]
    return Rules(
        [b for key, b in start.items() if key not in off] + own,
        names(RuleKind.NEVER),
        names(RuleKind.DIET),
        names(RuleKind.DISLIKE),
    )


def _lock(group: Group) -> None:
    """As `carry_out`, and always before a row of a meal."""
    Group.objects.select_for_update(no_key=True).get(pk=group.pk)


@transaction.atomic
def set_rule(group: Group, kind: str, text: str, on: bool) -> None:
    """One word, so that two people never overwrite each other's list."""
    name, key = checked_name(text)
    _lock(group)
    row = FoodRule.objects.filter(group=group, kind=kind, name_key=key).first()
    if on and (row is None or row.off):
        rules = rules_of(group)
        now = {"basic": rules.basics, "never": rules.never, "diet": rules.diet}
        if len(now.get(kind, rules.dislikes)) >= MAX_RULES:
            raise LedgerError("too_many_rules", f"At most {MAX_RULES}. Remove one first.")
    if row is None:
        row = FoodRule(group=group, kind=kind, name_key=key)
    row.name, row.off = name, not on
    row.save()


# ---- what is at home ----


@dataclass(frozen=True)
class Item:
    """One product with all its packs."""

    key: str
    name: str
    packs: list[PantryItem]
    # Of all packs together; None when one of them has no amount, or they have different units.
    milli: int | None
    unit: str
    date: datetime.date | None
    estimate: bool


def _items(packs: Sequence[PantryItem], own: dict[str, Product]) -> dict[str, Item]:
    by_key: dict[str, list[PantryItem]] = {}
    for pack in packs:
        by_key.setdefault(pack.name_key, []).append(pack)
    found = {}
    for key, same in by_key.items():
        units = {p.unit for p in same}
        known = len(units) == 1 and "" not in units
        dates = [d for p in same if (d := use_by(p, section_of(key, own.get(key)))) is not None]
        first = min(dates, key=lambda d: (d.date, d.estimate), default=None)
        found[key] = Item(
            key=key,
            name=same[-1].name,
            packs=first_to_use(same, own),
            milli=sum(p.amount_milli for p in same) if known else None,
            unit=same[0].unit if known else "",
            date=first.date if first else None,
            estimate=first.estimate if first else False,
        )
    return found


@dataclass(frozen=True)
class Need:
    """What a meal takes of one product, in the unit of the pantry."""

    milli: int
    known: bool  # false: some of it has no amount, or cannot be compared


# What is left of each product: an amount, or None for "there, nobody knows how much". A product
# that is not in it is gone.
Left = dict[str, int | None]


@dataclass
class Stock:
    today: datetime.date
    items: dict[str, Item]  # what meals may use
    every: dict[str, Item]  # also what is left out of ideas: it can still be cooked
    past: list[PantryItem]  # left out, because a typed date is over
    rules: Rules
    plan: list[PlannedMeal]  # what keeps products, in the order in which they get them
    _forms: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for key in self.every:
            for form in product_forms(key):
                self._forms.setdefault(form, key)

    def key_of(self, ingredient: dict[str, Any]) -> str | None:
        """Our product: the one Claude pointed to, else one with the same name."""
        if ingredient["key"] in self.every:
            return ingredient["key"]
        names = (ingredient["word"], ingredient["key"])
        forms = (f for name in names for f in sorted(product_forms(name)))
        return next((self._forms[f] for f in forms if f in self._forms), None)

    def needs(
        self, ingredients: Sequence[dict[str, Any]], items: dict[str, Item] | None = None
    ) -> dict[str, Need]:
        """Per product, because one meal can name it twice; in the unit of `items`."""
        items, found = self.items if items is None else items, {}
        for i in ingredients:
            key = self.key_of(i)
            if key is None or key not in items:
                continue
            item, before = items[key], found.get(key, Need(0, True))
            fits = i["amount_milli"] is not None and i["unit"] == item.unit
            amount = i["amount_milli"] if fits else 0
            found[key] = Need(before.milli + amount, before.known and fits)
        return found

    def take(self, left: Left, meal: Meal) -> Left:
        """What is left when this meal is cooked. Where amounts cannot be compared the product
        counts as used: nobody knows what would be left. Basics are never used up."""
        after = dict(left)
        for key, need in self.needs(meal.ingredients).items():
            if key not in after or self.rules.is_basic(key):
                continue
            rest = after[key]
            if need.known and rest is not None and rest > need.milli:
                after[key] = rest - need.milli
            else:
                del after[key]
        return after

    def all_left(self) -> Left:
        return {key: item.milli for key, item in self.items.items()}

    def left_for(self, meal: Meal | None = None) -> tuple[Left, dict[str, str]]:
        """Without what the plan keeps for OTHER meals, and for which meal each product is kept."""
        left, kept_for = self.all_left(), {}
        for p in self.plan:
            if meal is not None and p.meal_id == meal.pk:
                continue
            left, kept_for = self._after(left, kept_for, p.meal)
        return left, kept_for

    def _after(self, left: Left, kept_for: dict[str, str], meal: Meal) -> tuple[Left, dict]:
        after = self.take(left, meal)
        changed = {k: meal.title for k in left if k not in after or after[k] != left[k]}
        return after, {**kept_for, **changed}

    def planned(self) -> dict[int, tuple[Left, dict[str, str]]]:
        """For each row of the plan, what the meals before it leave."""
        left, kept_for = self.all_left(), {}
        found = {}
        for p in self.plan:
            found[p.pk] = (left, kept_for)
            left, kept_for = self._after(left, kept_for, p.meal)
        return found


def stock_of(group: Group) -> Stock:
    today = timezone.localdate()
    own, rules = products_of(group), rules_of(group)
    packs = list(PantryItem.objects.filter(group=group).order_by("id"))
    past = [p for p in packs if p.best_before is not None and p.best_before < today]
    good = [p for p in packs if p not in past and not rules.forbids(p.name)]
    plan = (
        PlannedMeal.objects.filter(
            group=group, deleted_at__isnull=True, cooked_at__isnull=True, day__gte=today
        )
        .select_related("meal")
        .order_by("day", "id")
    )
    return Stock(today, _items(good, own), _items(packs, own), past, rules, list(plan))


# ---- one meal against it ----


@dataclass(frozen=True)
class Checked:
    meal: Meal
    ingredients: list[dict[str, Any]]
    missing: int  # products to buy
    soon: list[Item]  # "use soon" products it uses, the earliest first
    forbidden: str  # the "never use" word it names


def forbidden_in(
    stock: Stock, title: str, ingredients: Sequence[dict], steps: Sequence[str]
) -> str:
    ours = [stock.every[k].name for i in ingredients if (k := stock.key_of(i)) is not None]
    words = [w for i in ingredients for w in (i["word"], i["name"])]
    return stock.rules.forbids(title, *words, *ours, *steps)


def check(stock: Stock, meal: Meal, left: Left, kept_for: dict[str, str]) -> Checked:
    needs = stock.needs(meal.ingredients)
    shown: list[dict[str, Any]] = []
    missing, soon, seen = set(), {}, set()
    for i in meal.ingredients:
        key = stock.key_of(i)
        item = stock.items.get(key) if key is not None else None
        basic = stock.rules.is_basic(i["word"])
        lacks, need = None, needs.get(key) if key is not None else None
        if item is None or need is None:
            result = "basic" if basic else "missing"
            lacks = i["amount_milli"]
        else:
            rest = left.get(key, 0)
            if key in left and (rest is None or need.milli <= rest):
                result = "home"
                if item.date is not None and stock.today <= item.date <= stock.today + SOON:
                    soon[key] = item
            elif basic:
                result = "basic"
            else:
                enough = item.milli is None or need.milli <= item.milli
                result = "kept" if enough else "short"
                # Once per product, or it would be bought twice.
                if key not in seen and need.milli > (rest or 0):
                    lacks = need.milli - (rest or 0)
        seen.add(key)
        if result not in ("home", "basic"):
            missing.add(key or name_key(i["word"]))
        bought = lacks is not None and result not in ("home", "basic")
        unit = item.unit if item is not None and item.unit else i["unit"]
        shown.append(
            {
                "name": (item.name if item else i["name"]) or i["word"],
                "word": i["word"],
                "amount_milli": i["amount_milli"],
                "unit": i["unit"],
                "result": result,
                "lacks_milli": lacks if bought else None,
                "lacks_unit": unit if bought else "",
                "kept_for": kept_for.get(key, "") if result == "kept" else "",
            }
        )
    return Checked(
        meal,
        shown,
        len(missing),
        sorted(soon.values(), key=lambda x: (x.date, x.key)),
        forbidden_in(stock, meal.title, meal.ingredients, meal.steps),
    )


def _uses(stock: Stock, meal: Meal) -> list[dict[str, Any]]:
    """For "We cooked this": our packs of each product, also those that no idea may use."""
    found = []
    for key, need in stock.needs(meal.ingredients, stock.every).items():
        item = stock.every[key]
        known = need.known and item.milli is not None
        found.append(
            {
                "name": item.name,
                "packs": [p.uid for p in item.packs],
                "need_milli": need.milli if known else None,
                "have_milli": item.milli if known else None,
                "unit": item.unit if known else "",
            }
        )
    return found


def _shown(stock: Stock, c: Checked) -> dict[str, Any]:
    meal = c.meal
    return {
        "uid": meal.uid,
        "title": meal.title,
        "minutes": meal.minutes,
        "people": meal.people,
        "nearest": meal.nearest,
        "favourite": meal.favourite_at is not None,
        "not_this": meal.not_this_at is not None,
        "times_cooked": meal.times_cooked,
        "last_cooked_on": meal.last_cooked_on,
        "can_cook": c.missing == 0 and not c.forbidden,
        "missing": c.missing,
        "forbidden": c.forbidden,
        "soon": [{"name": i.name, "date": i.date, "estimate": i.estimate} for i in c.soon],
        "ingredients": c.ingredients,
        "uses": _uses(stock, meal),
        "steps": meal.steps,
    }


# ---- the page ----


def asking(group: Group, now: datetime.datetime) -> bool:
    """Somebody is waiting for Claude. A start older than that broke off."""
    rows = MealRound.objects.filter(group=group, started_at__gt=now - RUNNING_ENDS)
    return rows.exists()


def _kept(stock: Stock, left: Left) -> list[dict[str, Any]]:
    found = []
    for key, had in stock.all_left().items():
        if key in left and left[key] == had:
            continue
        item = stock.items[key]
        amount = None if had is None else had - (left.get(key) or 0)
        found.append(
            {"name": item.name, "amount_milli": amount, "unit": item.unit if amount else ""}
        )
    return sorted(found, key=lambda k: name_key(k["name"]))


def _round(row: MealRound, shown: list[dict[str, Any]]) -> dict[str, Any]:
    fit = [m for m in shown if not m["nearest"]]
    nearest = sorted((m for m in shown if m["nearest"]), key=lambda m: m["missing"])
    out = row.left_out
    return {
        "uid": row.uid,
        "people": row.people,
        "meal": row.meal,
        "minutes": row.minutes,
        "buy": row.buy,
        "asked_at": row.answered_at,
        "short": row.short,
        "again": row.short and row.tries < 2,
        "left_out": {
            "never": [{"name": n, "meals": k} for n, k in sorted(out.get("never", {}).items())],
            **{why: out.get(why, 0) for why in ("not_this", "time", "missing", "same")},
        },
        "meals": [m for m in fit + (nearest[:1] if row.short else []) if not m["not_this"]],
    }


def read(group: Group) -> dict[str, Any]:
    """Everything of the page. No call, for every member, also without a key."""
    stock = stock_of(group)
    free, kept_for = stock.left_for()
    in_plan = {p.meal_id for p in stock.plan}

    def shown(meal: Meal) -> dict[str, Any]:
        # A meal of the plan must not take its products from itself.
        own = stock.left_for(meal) if meal.pk in in_plan else (free, kept_for)
        return _shown(stock, check(stock, meal, *own))

    rounds = MealRound.objects.filter(group=group, answered_at__isnull=False)
    last = rounds.order_by("-answered_at", "-id").first()
    ideas = Meal.objects.filter(round=last).order_by("position", "id") if last else []
    favourites = Meal.objects.filter(group=group, favourite_at__isnull=False)
    over = (
        PlannedMeal.objects.filter(
            group=group,
            deleted_at__isnull=True,
            cooked_at__isnull=True,
            day__lt=stock.today,
            day__gte=stock.today - ASK_COOKED,
        )
        .select_related("meal")
        .order_by("day", "id")
    )
    before = stock.planned()
    plan = [(p, shown(p.meal)) for p in over]
    plan += [(p, _shown(stock, check(stock, p.meal, *before[p.pk]))) for p in stock.plan]
    return {
        "basics": stock.rules.basics,
        "never": stock.rules.never,
        "diet": stock.rules.diet,
        "dislikes": stock.rules.dislikes,
        "at_home": len(free),
        "past": [{"name": p.name, "best_before": p.best_before} for p in stock.past],
        "kept": _kept(stock, free),
        "asking": asking(group, timezone.now()),
        "round": _round(last, [shown(m) for m in ideas]) if last else None,
        "favourites": [shown(m) for m in favourites.order_by("-favourite_at", "id")],
        "plan": [{"uid": p.uid, "day": p.day, "meal": m} for p, m in plan],
    }


# ---- what people do with a meal ----


def _meal(group: Group, uid: uuid.UUID) -> Meal:
    row = Meal.objects.select_for_update().filter(group=group, uid=uid).first()
    if row is None:
        raise LedgerError("not_found")
    return row


@transaction.atomic
def mark(group: Group, uid: uuid.UUID, favourite: bool | None, not_this: bool | None) -> None:
    row, now = _meal(group, uid), timezone.now()
    if favourite is not None:
        row.favourite_at = (row.favourite_at or now) if favourite else None
    if not_this is not None:
        row.not_this_at = now if not_this else None
    row.save(update_fields=["favourite_at", "not_this_at"])


@transaction.atomic
def plan(group: Group, uid: uuid.UUID, meal_uid: uuid.UUID, day: datetime.date) -> None:
    """The same id again moves it to another day."""
    today = timezone.localdate()
    _lock(group)
    meal = _meal(group, meal_uid)
    if not today <= day <= today + PLAN_DAYS:
        raise LedgerError("invalid_day", "Choose today or one of the next six days.")
    row = PlannedMeal.objects.filter(group=group, uid=uid).first()
    if row is None:
        PlannedMeal.objects.create(group=group, uid=uid, meal=meal, day=day)
    elif row.cooked_at is None:
        row.meal, row.day, row.deleted_at = meal, day, None
        row.save(update_fields=["meal", "day", "deleted_at"])


@transaction.atomic
def unplan(group: Group, uid: uuid.UUID) -> None:
    rows = PlannedMeal.objects.filter(group=group, uid=uid)
    if not rows.exists():
        raise LedgerError("not_found")
    rows.filter(deleted_at__isnull=True).update(deleted_at=timezone.now())


@dataclass(frozen=True)
class Cooked:
    already: bool
    answer: Answer


@transaction.atomic
def cook(
    group: Group,
    uid: uuid.UUID,
    after: int,
    on: datetime.date | None,
    used: Sequence[Used],
    acting: Profile | None,
) -> Cooked:
    """`after`: how often the meal had been cooked when the screen was opened. Two phones show the
    same number, so they make the same id, and the log of changes carries it out once."""
    _lock(group)
    meal = _meal(group, uid)
    if after > meal.times_cooked:
        raise LedgerError("other_number", "This has changed. Open the meal again.")
    change = Change(
        uid=uuid.uuid5(meal.uid, f"cooked {after}"),
        kind="cooked",
        items=[pack for u in used for pack in u.packs],
        on=on,
        used=used,
    )
    answer = carry_out(group, [change], acting)
    [result] = answer.results
    if result.code is not None:
        raise LedgerError(result.code)
    if not result.repeated:
        now = timezone.now()
        meal.times_cooked += 1
        meal.last_cooked_on = timezone.localdate(now)
        meal.save(update_fields=["times_cooked", "last_cooked_on"])
        open_plans = PlannedMeal.objects.filter(
            meal=meal, cooked_at__isnull=True, deleted_at__isnull=True
        )
        first = open_plans.order_by("day", "id").first()
        if first is not None:
            first.cooked_at = now
            first.save(update_fields=["cooked_at"])
    return Cooked(result.repeated, answer)


def export(group: Group) -> dict[str, Any]:
    """For the account's download (043)."""
    rows = FoodRule.objects.filter(group=group, off=False).order_by("id")
    favourites = Meal.objects.filter(group=group, favourite_at__isnull=False).order_by("id")
    planned = PlannedMeal.objects.filter(group=group, deleted_at__isnull=True)
    return {
        "food_rules": [{"kind": r.kind, "name": r.name} for r in rows],
        "favourites": [
            {
                "title": m.title,
                "minutes": m.minutes,
                "people": m.people,
                "ingredients": [
                    {k: i[k] for k in ("word", "name", "amount_milli", "unit")}
                    for i in m.ingredients
                ],
                "steps": m.steps,
            }
            for m in favourites
        ],
        "plan": [
            {"day": p.day.isoformat(), "title": p.meal.title, "cooked": p.cooked_at is not None}
            for p in planned.select_related("meal").order_by("day", "id")
        ],
    }
