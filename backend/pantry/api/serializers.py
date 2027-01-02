from rest_framework import serializers

from accounts.api.serializers import StrictBooleanField
from ledger.api.serializers import BoundedDate, StrictInt
from pantry.models import Place, Section, Unit
from pantry.services import changes, shopping

# Which fields each kind of change must have besides `id` and `type`; the others need `items`.
NEEDS = {
    "add": {"item", "name"},
    "edit": {"items", "name"},
    "section": {"name", "section"},
    "put": {"item", "name"},
    "used_up": {"items", "item"},
    "relist": {"items", "item"},
    "opened": {"items", "opened_on"},
    "pantry_edit": {"items", "name"},
    "product": {"name"},
}
AMOUNT_HELP = "thousandths of `unit`; null = no amount"
PLACE_HELP = "only when somebody chose it; absent = the product's usual place"


class ArrivalSerializer(serializers.Serializer):
    item = serializers.UUIDField(help_text="the id of the new pack")
    items = serializers.ListField(
        child=serializers.UUIDField(),
        allow_empty=False,
        max_length=1000,
        help_text="the rows of this line of the list",
    )
    name = serializers.CharField(allow_blank=True, max_length=1000)
    amount_milli = StrictInt(required=False, allow_null=True, help_text=AMOUNT_HELP)
    unit = serializers.CharField(required=False, allow_blank=True, max_length=20)
    place = serializers.CharField(required=False, max_length=20, help_text=PLACE_HELP)
    best_before = BoundedDate(required=False, allow_null=True)


class ShoppingChangeSerializer(serializers.Serializer):
    """Only the shape is checked here (400 for the whole request). A value that cannot be stored
    refuses its own change and lets the others through."""

    id = serializers.UUIDField(help_text="made on the device; the same id is carried out once")
    type = serializers.ChoiceField(choices=list(changes.KINDS))
    item = serializers.UUIDField(
        required=False,
        help_text="the id of the new row: add, put, and what used_up and relist may list",
    )
    items = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        allow_empty=False,
        max_length=1000,
        help_text="the rows that the person saw in the line",
    )
    name = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    amount_milli = StrictInt(required=False, allow_null=True, help_text=AMOUNT_HELP)
    unit = serializers.CharField(required=False, allow_blank=True, max_length=20)
    note = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    section = serializers.CharField(required=False, max_length=20)
    # 094, the pantry
    on = BoundedDate(required=False, help_text="the day on the phone; absent = the server's today")
    put = serializers.ListField(
        child=ArrivalSerializer(),
        required=False,
        max_length=shopping.MAX_ON_THE_LIST,
        help_text="finish: what goes into the pantry",
    )
    little = StrictBooleanField(required=False, help_text="little left; only without an amount")
    place = serializers.CharField(required=False, max_length=20, help_text=PLACE_HELP)
    best_before = BoundedDate(required=False, allow_null=True)
    opened_on = BoundedDate(required=False, allow_null=True, help_text="opened: null = not opened")
    food = StrictBooleanField(required=False, help_text="product")
    always_have = StrictBooleanField(required=False, help_text="product")

    def validate(self, attrs):
        missing = NEEDS.get(attrs["type"], {"items"}) - attrs.keys()
        if missing:
            raise serializers.ValidationError(f"{attrs['type']} needs {', '.join(sorted(missing))}")
        if attrs["type"] == "product" and not {"food", "always_have"} & attrs.keys():
            raise serializers.ValidationError("product needs food or always_have")
        return attrs


class ShoppingChangesSerializer(serializers.Serializer):
    member = StrictInt(help_text="the member the device made the changes as")
    changes = serializers.ListField(
        child=ShoppingChangeSerializer(), allow_empty=False, max_length=changes.MAX_CHANGES
    )


class ShoppingItemSerializer(serializers.Serializer):
    uid = serializers.UUIDField()
    name = serializers.CharField()
    amount_milli = serializers.IntegerField(allow_null=True)
    unit = serializers.ChoiceField(choices=[*Unit.values, ""])
    note = serializers.CharField()
    ticked = serializers.BooleanField()
    section = serializers.ChoiceField(choices=Section.choices)
    food = serializers.BooleanField(help_text="goes into the pantry when it is bought")
    place = serializers.ChoiceField(choices=Place.choices, help_text="its usual place at home")


class ShoppingListSerializer(serializers.Serializer):
    revision = serializers.IntegerField(
        help_text="grows with every change; an answer with a smaller one is an older list"
    )
    items = ShoppingItemSerializer(many=True)


class ShoppingResultSerializer(serializers.Serializer):
    id = serializers.UUIDField(source="uid")
    result = serializers.ChoiceField(choices=["done", "gone", "refused"])
    code = serializers.CharField(allow_null=True)


class ShoppingSuggestionSerializer(serializers.Serializer):
    name = serializers.CharField()
    section = serializers.ChoiceField(choices=Section.choices)
    food = serializers.BooleanField()
    place = serializers.ChoiceField(choices=Place.choices)


class PantryItemSerializer(serializers.Serializer):
    uid = serializers.UUIDField()
    name = serializers.CharField()
    amount_milli = serializers.IntegerField(allow_null=True)
    unit = serializers.ChoiceField(choices=[*Unit.values, ""])
    little = serializers.BooleanField()
    place = serializers.ChoiceField(choices=Place.choices)
    best_before = serializers.DateField(allow_null=True, help_text="only what somebody typed")
    since = serializers.DateField()
    opened_on = serializers.DateField(allow_null=True)
    touched_on = serializers.DateField(
        allow_null=True, help_text="last changed or confirmed; null = not since it came in"
    )
    section = serializers.ChoiceField(choices=Section.choices)


class PantryProductSerializer(serializers.Serializer):
    name = serializers.CharField()
    food = serializers.BooleanField(allow_null=True, help_text="null = nobody said")
    always_have = serializers.BooleanField()


class TypicalDaysSerializer(serializers.Serializer):
    """Typical days from `since`, and after opening. For an estimate, never a statement."""

    section = serializers.ChoiceField(choices=Section.choices)
    fridge = serializers.IntegerField()
    freezer = serializers.IntegerField()
    cupboard = serializers.IntegerField()
    opened = serializers.IntegerField()


class PantrySerializer(serializers.Serializer):
    revision = serializers.IntegerField(help_text="the same number as the shopping list's")
    items = PantryItemSerializer(many=True)
    products = PantryProductSerializer(many=True, help_text="those that somebody marked")
    typical = TypicalDaysSerializer(many=True)


# ---- reading a receipt (095) ----


class ReceiptPhotoSerializer(serializers.Serializer):
    file = serializers.FileField(help_text="one photo, at most 10,485,760 bytes; not kept")


class ReceiptLineSerializer(serializers.Serializer):
    printed = serializers.CharField(help_text="the line as it stands on the receipt")
    name = serializers.CharField()
    amount_milli = serializers.IntegerField(allow_null=True)
    unit = serializers.ChoiceField(choices=[*Unit.values, ""])
    food = serializers.BooleanField(help_text="the group's word, else what Claude thinks")
    sure = serializers.BooleanField(help_text="false: somebody should look at it")
    section = serializers.ChoiceField(choices=Section.choices)
    place = serializers.ChoiceField(choices=Place.choices)


class ReceiptDiffersSerializer(serializers.Serializer):
    receipt_cents = serializers.IntegerField()
    expense_cents = serializers.IntegerField(help_text="as it was typed, in `currency`")
    currency = serializers.CharField()
    receipts = serializers.IntegerField(help_text="how many receipts the expense has")


class ReceiptReadingSerializer(serializers.Serializer):
    uid = serializers.UUIDField()
    already = serializers.BooleanField(help_text="its products are in the pantry already")
    lines = ReceiptLineSerializer(many=True, help_text="empty 30 days after it was read")
    differs = ReceiptDiffersSerializer(
        allow_null=True, help_text="the totals of the receipt and its expense are not the same"
    )


class ReceiptArrivalSerializer(ArrivalSerializer):
    items = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        default=list,
        max_length=1000,
        help_text="the rows of the shopping list that this line is",
    )
    food = StrictBooleanField(required=False, help_text="said about the product; remembered")
    line = StrictInt(
        required=False, min_value=0, help_text="its number in the reading, to learn a correction"
    )


class ConfirmReadingSerializer(serializers.Serializer):
    on = BoundedDate(required=False, help_text="the day on the phone; absent = the server's today")
    put = serializers.ListField(
        child=ReceiptArrivalSerializer(), max_length=shopping.MAX_ON_THE_LIST
    )
    finish = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        default=list,
        max_length=1000,
        help_text="rows of the list that are done and do not go home",
    )


class ConfirmedReadingSerializer(serializers.Serializer):
    already = serializers.BooleanField(help_text="it was in the pantry before; nothing was added")
    list = ShoppingListSerializer()
    pantry = PantrySerializer()


class ShoppingChangesResultSerializer(serializers.Serializer):
    results = ShoppingResultSerializer(many=True)
    list = ShoppingListSerializer()
    pantry = PantrySerializer(
        allow_null=True, help_text="null when none of the changes can have touched it"
    )
