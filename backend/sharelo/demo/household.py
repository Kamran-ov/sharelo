"""The invented household of the demo (085): Alex (the visitor) and Sam share a home, and are on the
third day of a week in Lisbon with Kim. No real person, no real company.

Made through the normal services inside a schema of its own, with dates up to today. The numbers
come from a fixed sequence, so two demos of one day are the same.
"""

import datetime
import random
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db.models import DateTimeField, F, Func, Model, Value
from django.db.models.functions import Least
from django.utils import timezone

from accounts.models import Profile
from ledger.models import Category, Expense, Group, GroupKind, Member, Settlement
from ledger.services import balances, budgets, expenses, groups, recurring, trips

DAYS = 365
VISITOR = "alex@example.com"
PARTNER = "sam@example.com"
HOME = "Home"
TRIP = "Lisbon"

FOOD, HOUSE, LIFE = "Food and drink", "Home", "Life"
MOVE, BILLS, FUN = "Transportation", "Utilities", "Entertainment"


@dataclass(frozen=True)
class Habit:
    """Something that comes up on fixed days: `weekdays` (0 = Monday) or one day of the month."""

    text: tuple[str, ...]
    category: tuple[str, str]
    cents: tuple[int, int]
    weekdays: tuple[int, ...] = ()
    day: int | None = None
    months: tuple[int, ...] = ()
    preset: str = "equal"

    def is_on(self, date: datetime.date) -> bool:
        if self.day is not None:
            return date.day == self.day and (not self.months or date.month in self.months)
        return date.weekday() in self.weekdays


ODD = (1, 3, 5, 7, 9, 11)
HABITS = (
    # On the 1st, so that the budgets have something to say on any day of the month.
    Habit(("Monthly stock-up",), (FOOD, "Groceries"), (17000, 21000), day=1),
    Habit(("Dinner with friends",), (FOOD, "Dining out"), (8200, 9800), day=1),
    Habit(("Corner market", "Green grocer"), (FOOD, "Groceries"), (2800, 6400), (1, 5)),
    Habit(("Corner bakery",), (FOOD, "Groceries"), (480, 1250), (6,)),
    Habit(("Pizza night", "Noodle bar", "Little bistro"), (FOOD, "Dining out"), (2400, 5200), (4,)),
    Habit(("Lunch at work",), (FOOD, "Dining out"), (850, 1400), (2,), preset="personal"),
    Habit(("Coffee",), (FOOD, "Dining out"), (180, 420), (0,), preset="personal"),
    Habit(("Tram tickets",), (MOVE, "Bus/train"), (1500, 1500), (3,)),
    Habit(("Fuel",), (MOVE, "Gas/fuel"), (4200, 6100), day=11),
    Habit(("Electricity",), (BILLS, "Electricity"), (6400, 9800), day=9, months=ODD),
    Habit(("Water",), (BILLS, "Water"), (3800, 4400), day=17, months=(2, 6, 10)),
    Habit(("Cinema",), (FUN, "Movies"), (1800, 2600), day=14),
    Habit(("Cleaning things",), (HOUSE, "Household supplies"), (900, 2300), day=6),
    Habit(("New lamp",), (HOUSE, "Furniture"), (7900, 7900), day=20, months=(3,)),
    Habit(("Washing machine repair",), (HOUSE, "Maintenance"), (12500, 12500), day=23, months=(8,)),
    Habit(("Birthday present",), (LIFE, "Gifts"), (2500, 6000), day=19, months=(2, 5, 9, 12)),
    Habit(("Shoes",), (LIFE, "Clothing"), (6900, 11900), day=25, months=(4, 10), preset="personal"),
    Habit(
        ("Dentist",),
        (LIFE, "Medical expenses"),
        (9000, 9000),
        day=8,
        months=(6,),
        preset="personal",
    ),
    Habit(("Weekend by the sea",), (MOVE, "Hotel"), (18000, 26000), day=22, months=(5, 7)),
)
# Description, cents, category, day of the month, who pays (0 = Alex).
RULES = (
    ("Rent", 98000, (HOUSE, "Rent"), 1, 0),
    ("Internet", 2990, (BILLS, "TV/Phone/Internet"), 5, 1),
    ("Film streaming", 1299, (FUN, "Movies"), 12, 1),
)
# Of the trip: days from its first day, cents, description, category, who pays, with Kim.
LISBON = (
    (-24, 26800, "Flights", (MOVE, "Plane"), 0, False),
    (-20, 34500, "Flat near the river", (MOVE, "Hotel"), 1, True),
    (0, 1860, "Tram and lift tickets", (MOVE, "Bus/train"), 0, True),
    (0, 5430, "Grilled fish", (FOOD, "Dining out"), 1, True),
    (1, 1240, "Custard tarts", (FOOD, "Dining out"), 2, True),
    (1, 4200, "Tile museum", (FUN, "Other"), 0, True),
    (1, 6150, "Dinner with music", (FOOD, "Dining out"), 0, True),
    (2, 1980, "Breakfast", (FOOD, "Dining out"), 1, True),
)
TRIP_DAYS = 7


def _person(email: str, name: str) -> Profile:
    user = User(username=email, email=email)
    user.set_unusable_password()
    user.save()
    return Profile.objects.create(user=user, display_name=name, email_verified_at=timezone.now())


def _category(path: tuple[str, str]) -> Category:
    return Category.objects.get(is_default=True, parent__name=path[0], name=path[1])


def build(today: datetime.date) -> None:
    dice = random.Random(85)
    alex, sam = _person(VISITOR, "Alex"), _person(PARTNER, "Sam")
    home = groups.create_group(alex, HOME, "EUR", as_main=True)
    groups.join_group_by_token(home.share_token, "Sam", sam, as_main=True)
    pair = list(home.members.order_by("id"))
    since = today - datetime.timedelta(days=DAYS)

    _rules(home, pair, since, today)
    for n in range(DAYS + 1):
        date = since + datetime.timedelta(days=n)
        for habit in HABITS:
            if habit.is_on(date):
                _spend(home, pair, habit, date, dice)
        if date.day == 28 and date < today:
            _settle(home, pair, date)
    _trip(alex, sam, today)
    _budgets(home, alex, today)
    _typed_on_their_day()


def _rules(home: Group, pair: list[Member], since: datetime.date, today: datetime.date) -> None:
    for text, cents, category, day, payer in RULES:
        recurring.create_rule(
            home,
            description=text,
            amount_cents=cents,
            payer=pair[payer],
            split_type="equal",
            split_params={},
            category=_category(category),
            frequency="monthly",
            day_of_month=day,
            start_date=since,
        )
    failed = recurring.generate_due(today).failed
    if failed:
        raise RuntimeError(f"the demo's rules failed: {failed}")


def _spend(
    home: Group, pair: list[Member], habit: Habit, date: datetime.date, dice: random.Random
) -> None:
    expenses.create_expense_from_preset(
        home,
        preset=habit.preset,
        payer_id=pair[dice.randrange(2)].id,
        description=dice.choice(habit.text),
        amount_cents=dice.randrange(habit.cents[0], habit.cents[1] + 1),
        currency="EUR",
        date=date,
        category=_category(habit.category),
        counts_for=pair[0].profile,
    )


def _settle(home: Group, pair: list[Member], date: datetime.date) -> None:
    """Most of what is open so far, so that the current month always has a balance to look at."""
    net = balances.net_balances(home)[pair[0].id]
    cents = abs(net) // 1000 * 1000
    if cents > 0:
        payer, receiver = (pair[1], pair[0]) if net > 0 else (pair[0], pair[1])
        balances.record_settlement(home, payer, receiver, cents, date)


def _trip(alex: Profile, sam: Profile, today: datetime.date) -> None:
    trip = groups.create_group(alex, TRIP, "EUR")
    groups.set_kind(trip, GroupKind.TRIP)
    me = Member.objects.get(group=trip, profile=alex)
    groups.add_profile_member(trip, sam, me)
    groups.add_placeholder_member(trip, "Kim", me)
    people = list(trip.members.order_by("id"))
    first = today - datetime.timedelta(days=2)
    for offset, cents, text, category, payer, with_kim in LISBON:
        expenses.create_expense_from_preset(
            trip,
            preset="equal",
            payer_id=people[payer].id,
            member_ids=[m.id for m in people[: 3 if with_kim else 2]],
            description=text,
            amount_cents=cents,
            currency="EUR",
            date=first + datetime.timedelta(days=offset),
            category=_category(category),
            counts_for=alex,
        )
    last = first + datetime.timedelta(days=TRIP_DAYS - 1)
    trips.set_dates(trip, {"start_date": first, "end_date": last})
    trips.create_budget(trip, 120000, alex, personal=False)


def _budgets(home: Group, alex: Profile, today: datetime.date) -> None:
    """Groceries near the limit and eating out over it, on any day of the month: the limits are
    set from what the month has so far."""
    food = budgets.create_budget(home, _category((FOOD, "Groceries")), 1, alex, today)
    dining = budgets.create_budget(home, _category((FOOD, "Dining out")), 1, alex, today)
    budgets.create_budget(home, _category((MOVE, "Hotel")), 90000, alex, today, period="yearly")
    month = budgets.month_start(today)
    spent = {
        row.budget_id: row.spent_cents
        for row in budgets.budget_status(home, month, today, viewer=alex)
    }
    budgets.update_budget(food, _tens(spent[food.id] * 100 // 88) + 1000, today=today)
    budgets.update_budget(dining, max(1000, _tens(spent[dining.id] * 9 // 10)), today=today)


def _tens(cents: int) -> int:
    return cents // 1000 * 1000


def _typed_on_their_day() -> None:
    """As if typed on the day itself: a year typed today would be over the limit of one day (084),
    and expenses typed after their month never warn (071)."""

    noon = Func(
        F("date"),
        template="(%(expressions)s + time '12:00') AT TIME ZONE 'UTC'",
        output_field=DateTimeField(),
    )
    models: tuple[type[Model], ...] = (Expense, Settlement)
    # Today's were typed by now at the latest, never in the future.
    for model in models:
        model._default_manager.update(created_at=Least(noon, Value(timezone.now())))
