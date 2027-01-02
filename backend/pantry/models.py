"""Pantry and meals (093, ADR 041), an app of its own. The only trace of it in `ledger` is the
switch `Group.pantry_on`."""

from django.db import models
from django.db.models import Q

AMOUNT_MAX = 999_999_999  # thousandths: about a ton


class Unit(models.TextChoices):
    """The smallest unit of each family. 1.5 kg is 1,500,000 thousandths of a gram."""

    GRAM = "g"
    MILLILITRE = "ml"
    PIECE = "piece"


class Section(models.TextChoices):
    """In the order of a shop."""

    PRODUCE = "produce"
    BAKERY = "bakery"
    DAIRY = "dairy"
    MEAT = "meat"
    FROZEN = "frozen"
    DRY = "dry"
    SNACKS = "snacks"
    DRINKS = "drinks"
    HOUSEHOLD = "household"
    CARE = "care"
    BABY = "baby"
    OTHER = "other"


class Place(models.TextChoices):
    """Where a product is at home (094)."""

    FRIDGE = "fridge"
    FREEZER = "freezer"
    CUPBOARD = "cupboard"


def _amount_has_a_unit(name: str) -> models.CheckConstraint:
    # `isnull=False` is spelled out: a comparison with NULL passes a CHECK.
    return models.CheckConstraint(
        condition=Q(amount_milli__isnull=True, unit="")
        | Q(
            amount_milli__isnull=False,
            amount_milli__gt=0,
            amount_milli__lte=AMOUNT_MAX,
            unit__in=Unit.values,
        ),
        name=name,
    )


class LiveItemManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class ShoppingItem(models.Model):
    """One adding to the list. A line on the screen is the sum of its rows, made on the device:
    with one row per line, an offline tick would also take what somebody added meanwhile.

    Ticked = bought. Finished = the shopping it was bought in is over, so it is not shown."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    uid = models.UUIDField(unique=True)  # made on the device
    name = models.CharField(max_length=100)
    name_key = models.CharField(max_length=400)  # `services.names.name_key`
    amount_milli = models.IntegerField(null=True, blank=True)
    unit = models.CharField(max_length=5, choices=Unit.choices, blank=True, default="")
    note = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    ticked_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    # The pack it came home in when the shopping was finished (094).
    arrived_in = models.ForeignKey(
        "PantryItem", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = LiveItemManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            _amount_has_a_unit("shoppingitem_amount_has_a_unit"),
            models.CheckConstraint(condition=~Q(name_key=""), name="shoppingitem_key_not_empty"),
            models.CheckConstraint(
                condition=Q(finished_at__isnull=True) | Q(ticked_at__isnull=False),
                name="shoppingitem_finished_was_ticked",
            ),
        ]
        indexes = [
            models.Index(
                fields=["group", "id"],
                condition=Q(deleted_at__isnull=True, finished_at__isnull=True),
                name="shoppingitem_on_the_list",
            ),
            models.Index(
                fields=["group", "name_key", "-id"],
                condition=Q(deleted_at__isnull=True, ticked_at__isnull=False),
                name="shoppingitem_bought_before",
            ),
        ]


class PackAtHomeManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True, used_up_at__isnull=True)


class PantryItem(models.Model):
    """One pack at home (094, ADR 042). Packs are never summed, so that "opened" and a date say
    which one they mean. `objects` are the packs that are still there."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    uid = models.UUIDField(unique=True)  # made on the device
    name = models.CharField(max_length=100)
    name_key = models.CharField(max_length=400)
    amount_milli = models.IntegerField(null=True, blank=True)
    unit = models.CharField(max_length=5, choices=Unit.choices, blank=True, default="")
    # Without an amount, "have it" and "little left" are all there is to say.
    little = models.BooleanField(default=False)
    place = models.CharField(max_length=8, choices=Place.choices)
    best_before = models.DateField(null=True, blank=True)  # only what somebody typed
    since = models.DateField()
    opened_on = models.DateField(null=True, blank=True)
    # Null, exactly: nobody has changed or confirmed it since it came in.
    touched_on = models.DateField(null=True, blank=True)
    # It was put back on the shopping list once, so a late second phone does not do it again.
    listed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    used_up_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = PackAtHomeManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            _amount_has_a_unit("pantryitem_amount_has_a_unit"),
            models.CheckConstraint(condition=~Q(name_key=""), name="pantryitem_key_not_empty"),
            models.CheckConstraint(
                condition=Q(little=False) | Q(amount_milli__isnull=True),
                name="pantryitem_little_has_no_amount",
            ),
            models.CheckConstraint(
                condition=Q(place__in=Place.values), name="pantryitem_known_place"
            ),
        ]
        indexes = [
            models.Index(
                fields=["group", "id"],
                condition=Q(deleted_at__isnull=True, used_up_at__isnull=True),
                name="pantryitem_at_home",
            ),
        ]


class Product(models.Model):
    """What this group said about a product, where the built-in words are not right for it."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    name_key = models.CharField(max_length=400)
    name = models.CharField(max_length=100, blank=True, default="")  # the newest spelling
    section = models.CharField(max_length=10, choices=Section.choices, blank=True, default="")
    food = models.BooleanField(null=True, blank=True)  # null: as its section
    place = models.CharField(max_length=8, choices=Place.choices, blank=True, default="")
    always_have = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["group", "name_key"], name="uniq_product_section"),
        ]


class ReceiptReading(models.Model):
    """One photo of a receipt, read once by Claude for this group (095, ADR 043). The row is
    written before the call and stays, so that the same photo is neither read nor added twice; its
    content is emptied after 30 days (`receipt_reading.empty_old`)."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    # Also the id of the change that brings it home (`changes.carry_out`), which is why twice is
    # once.
    uid = models.UUIDField(unique=True)
    sha256 = models.CharField(max_length=64)  # of the photo after `receipt_images.clean_photo`
    started_at = models.DateTimeField(null=True, blank=True)  # null: nobody is reading it
    read_at = models.DateTimeField(null=True, blank=True)
    # [{printed, name, amount_milli, unit, food, sure}]; null: not read, or emptied.
    lines = models.JSONField(null=True, blank=True)
    total_cents = models.IntegerField(null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True, default="")
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["group", "sha256"], name="uniq_reading_photo"),
        ]


class ReceiptWord(models.Model):
    """How this group calls what a receipt prints: a name somebody corrected (095)."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    printed_key = models.CharField(max_length=400)
    name = models.CharField(max_length=100)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["group", "printed_key"], name="uniq_receipt_word"),
        ]


class RuleKind(models.TextChoices):
    BASIC = "basic"
    NEVER = "never"
    DIET = "diet"
    DISLIKE = "dislike"


class FoodRule(models.Model):
    """What a group always has, never uses or does not like (096, ADR 044). One word per row, so
    that two people who change the rules at once do not undo each other. No person is stored: it
    would tie a detail about somebody's health to a name."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=7, choices=RuleKind.choices)
    name = models.CharField(max_length=100)
    name_key = models.CharField(max_length=400)
    off = models.BooleanField(default=False)  # taken away, also one that the code starts with

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["group", "kind", "name_key"], name="uniq_food_rule"),
        ]


class MealRound(models.Model):
    """One question "What can we cook?" (096). Written before the call, so that it is asked at most
    twice and by one phone at a time."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    uid = models.UUIDField()  # made on the device
    people = models.IntegerField()
    meal = models.CharField(max_length=9)
    minutes = models.IntegerField(null=True, blank=True)  # null: as long as it takes
    buy = models.IntegerField()  # how many things may be missing
    language = models.CharField(max_length=3)
    tries = models.IntegerField(default=0)  # answers that could be used, at most 2
    started_at = models.DateTimeField(null=True, blank=True)  # null: nobody is asking
    answered_at = models.DateTimeField(null=True, blank=True)
    short = models.BooleanField(default=False)  # fewer than two ideas fit
    left_out = models.JSONField(default=dict)  # how many ideas were dropped, and why
    rejected = models.JSONField(default=list)  # [{title, why}], for the second question

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["group", "uid"], name="uniq_meal_round"),
            models.CheckConstraint(
                condition=Q(tries__gte=0, tries__lte=2), name="mealround_at_most_two_tries"
            ),
        ]


class Meal(models.Model):
    """One idea that was shown: only the recipe. What is at home or missing changes with the pantry,
    so it is worked out at each read (`services.meals`) and never stored."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    uid = models.UUIDField(unique=True)
    round = models.ForeignKey(MealRound, on_delete=models.PROTECT, related_name="+")
    position = models.IntegerField(default=0)
    nearest = models.BooleanField(default=False)  # did not fit, but needs the fewest things
    title = models.CharField(max_length=100)
    minutes = models.IntegerField()
    people = models.IntegerField()
    # [{word, key, name, amount_milli, unit}]: Claude's word, and our product when it named one.
    ingredients = models.JSONField()
    steps = models.JSONField()
    favourite_at = models.DateTimeField(null=True, blank=True)
    not_this_at = models.DateTimeField(null=True, blank=True)
    # Part of the id of "We cooked this" (`services.meals.cook`): both phones know it.
    times_cooked = models.IntegerField(default=0)
    last_cooked_on = models.DateField(null=True, blank=True)


class PlannedMeal(models.Model):
    """A meal on a day. Until it is cooked, and while the day is not over, its products are kept."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    uid = models.UUIDField()  # made on the device
    meal = models.ForeignKey(Meal, on_delete=models.PROTECT, related_name="+")
    day = models.DateField()
    cooked_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["group", "uid"], name="uniq_planned_meal"),
        ]


class ShoppingChange(models.Model):
    """Which changes of a device were carried out, for the list and the pantry: a request can
    arrive twice (ADR 030). The id is given under the group's lock, so the last one of a group is
    the revision of both."""

    uid = models.UUIDField()
    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    # An edit that found nothing to change: a repeat must say so again, or the text is lost.
    gone = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            # Per group: an id known elsewhere says nothing about this group's list.
            models.UniqueConstraint(fields=["group", "uid"], name="uniq_shopping_change"),
        ]
        indexes = [
            models.Index(fields=["group", "-id"], name="shoppingchange_last"),
            models.Index(fields=["group", "created_at"], name="shoppingchange_day"),
        ]
