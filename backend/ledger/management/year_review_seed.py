"""Browser-test data of ticket 065 (`e2e_reset --with-year-review` and `--many-expenses N`)."""

import datetime
from decimal import Decimal

from django.utils import timezone

from ledger.models import (
    Category,
    ExchangeRate,
    Expense,
    ExpensePayer,
    ExpenseSplit,
    Group,
    GroupKind,
    Member,
)
from ledger.services import expenses, groups, merchants, recurring

D = datetime.date


def _cat(parent: str, name: str) -> Category:
    return Category.objects.get(is_default=True, parent__name=parent, name=name)


def _linked(home: Group, name: str, currency: str, kind: str) -> tuple[Group, list[Member]]:
    """A group of Alice and Bea, linked into Home by both."""
    pair = [m.profile for m in home.members.filter(profile__isnull=False).order_by("id")]
    group = groups.create_group(pair[0], name, currency)
    groups.join_group_by_token(group.share_token, pair[1].display_name, profile=pair[1])
    Group.objects.filter(pk=group.pk).update(kind=kind)
    return group, list(group.members.order_by("id"))


def seed_year_review(home: Group) -> None:
    """Literal rows for 2023 (from 14 March), 2024 and 2025, all halves unless marked, so 2025 is
    a full past year whatever the day of the test. The running year gets rows dated 1 January and
    today, the only ones that move with the clock.

    2025 in Home: rent 12 × 900.00 (rule, also in 2024), Esselunga 12 × (180.00 + month), Bar Luce
    24 × 4.50,
    "Gift 50.00" (Bea only), train 640.00 in October, a sofa 1,250.00, clothes 210.00; Lisbon
    (trip, 5 days) 830.00, Oslo (trip, 3 days) 612.40, Garage (NOT a trip) 12 × 60.00.
    """
    alice, bea = home.members.order_by("id")
    recurring.create_rule(
        home,
        description="Rent",
        amount_cents=90000,
        payer=alice,
        split_type="equal",
        category=_cat("Home", "Rent"),
        frequency="monthly",
        day_of_month=1,
        start_date=D(2024, 1, 1),
    )
    groceries, dining = _cat("Food and drink", "Groceries"), _cat("Food and drink", "Dining out")
    train, clothing = _cat("Transportation", "Bus/train"), _cat("Life", "Clothing")
    furniture, gifts = _cat("Home", "Furniture"), _cat("Life", "Gifts")
    hotel, parking = _cat("Transportation", "Hotel"), _cat("Transportation", "Parking")

    def add(day, description, category, cents, *, group=home, pair=(alice, bea), only=None):
        return expenses.create_expense_from_preset(
            group,
            preset="personal" if only else "equal",
            payer_id=(only or pair[0]).id,
            member_ids=None if only else [m.id for m in pair],
            description=description,
            amount_cents=cents,
            currency=group.currency,
            date=day,
            category=category,
        )

    today = timezone.localdate()
    recurring.generate_due(D(today.year, 1, 1))  # the daily job's own service, month by month

    for month in range(3, 13):
        add(D(2023, month, 14), "Esselunga", groceries, 21000 + month)
    add(D(2023, 7, 20), "Beach dinner", dining, 14500)
    for month in range(1, 13):
        add(D(2024, month, 9), "Esselunga", groceries, 24000 + month)
        add(D(2025, month, 8), "Esselunga", groceries, 18000 + month)
        add(D(2025, month, 3), "Bar Luce", dining, 450)
        add(D(2025, month, 17), "Bar Luce", dining, 450)
    add(D(2024, 6, 4), "Trenitalia", train, 98000)
    add(D(2024, 11, 25), "Winter coats", clothing, 47000)
    add(D(2025, 3, 22), "Sofa", furniture, 125000)
    add(D(2025, 5, 9), "Gift 50.00", gifts, 15000, only=bea)
    add(D(2025, 9, 12), "Zara", clothing, 21000)
    add(D(2025, 10, 2), "Trenitalia", train, 64000)

    lisbon, pair = _linked(home, "Lisbon", "EUR", GroupKind.TRIP)
    add(D(2025, 7, 3), "Casa do Bairro", hotel, 62000, group=lisbon, pair=pair)
    add(D(2025, 7, 7), "Fado dinner", dining, 21000, group=lisbon, pair=pair)
    oslo, pair = _linked(home, "Oslo", "EUR", GroupKind.TRIP)
    add(D(2025, 12, 5), "Hotel Bristol", hotel, 48000, group=oslo, pair=pair)
    add(D(2025, 12, 7), "Christmas market", dining, 13240, group=oslo, pair=pair)
    garage, pair = _linked(home, "Garage", "EUR", GroupKind.OTHER)
    for month in range(1, 13):
        add(D(2025, month, 2), "Garage", parking, 6000, group=garage, pair=pair)

    add(today, "Esselunga", groceries, 23150)
    if today.year > 2026:  # the running year needs a year before that starts in January
        add(D(today.year - 1, 1, 1), "Esselunga", groceries, 22222)


def seed_many(home: Group, count: int) -> None:
    """`count` expenses spread over Home and 8 linked trips, two of them foreign: what a read of
    Home costs grows with the trips. Rows in bulk: through the service this takes a minute."""
    where = [(home, list(home.members.filter(profile__isnull=False).order_by("id")))]
    for i in range(8):
        currency = {2: "JPY", 5: "SEK"}.get(i, "EUR")
        where.append(_linked(home, f"Trip {i + 1}", currency, GroupKind.TRIP))
    start = D(2024, 1, 1)
    ExchangeRate.objects.bulk_create(
        [
            ExchangeRate(
                date=start + datetime.timedelta(days=d),
                currency=currency,
                rate_to_eur=Decimal(rate),
                source="ecb",
            )
            for currency, rate in (("JPY", "160"), ("SEK", "11.25"))
            for d in range(731)
        ],
        ignore_conflicts=True,
    )
    leaves = list(
        Category.objects.filter(is_default=True, parent__isnull=False).order_by("id")[:20]
    )
    rows = []
    for i in range(count):
        # Half in Home, the rest spread over the trips; every day of both years is used.
        group, _ = where[0] if i % 2 == 0 else where[1 + (i // 2) % 8]
        name = f"Shop {chr(65 + i % 26)}{chr(65 + (i // 26) % 8)}"
        cents = 2 * (500 + i % 4000)
        rows.append(
            Expense(
                group=group,
                description=name,
                merchant_key=merchants.merchant_key(name),
                amount_cents=cents,
                currency=group.currency,
                original_amount_cents=cents,
                original_currency=group.currency,
                rate_used=1,
                date=start + datetime.timedelta(days=(i * 7) % 731),
                category=leaves[i % len(leaves)],
                split_type="equal",
                source="manual",
            )
        )
    made = Expense.objects.bulk_create(rows)
    members = {group.id: pair for group, pair in where}
    ExpensePayer.objects.bulk_create(
        [
            ExpensePayer(expense=e, member=members[e.group_id][0], paid_cents=e.amount_cents)
            for e in made
        ]
    )
    ExpenseSplit.objects.bulk_create(
        [
            ExpenseSplit(expense=e, member=m, owed_cents=e.amount_cents // 2)
            for e in made
            for m in members[e.group_id]
        ]
    )
