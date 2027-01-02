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
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = LiveItemManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            # `isnull=False` is spelled out: a comparison with NULL passes a CHECK.
            models.CheckConstraint(
                condition=Q(amount_milli__isnull=True, unit="")
                | Q(
                    amount_milli__isnull=False,
                    amount_milli__gt=0,
                    amount_milli__lte=AMOUNT_MAX,
                    unit__in=Unit.values,
                ),
                name="shoppingitem_amount_has_a_unit",
            ),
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


class ProductSection(models.Model):
    """Where this group wants a product, when it is not where the built-in words put it."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    name_key = models.CharField(max_length=400)
    section = models.CharField(max_length=10, choices=Section.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["group", "name_key"], name="uniq_product_section"),
        ]


class ShoppingChange(models.Model):
    """Which changes of a device were carried out: a request can arrive twice (ADR 030). The id is
    given under the group's lock, so the last one of a group is the revision of its list."""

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
