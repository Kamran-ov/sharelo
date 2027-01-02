from rest_framework import serializers

from ledger.api.serializers import StrictInt
from pantry.models import Section, Unit
from pantry.services import shopping

# Which fields each kind of change must have besides `id` and `type`.
NEEDS = {
    "add": {"item", "name"},
    "edit": {"items", "name"},
    "section": {"name", "section"},
}


class ShoppingChangeSerializer(serializers.Serializer):
    """Only the shape is checked here (400 for the whole request). A value that cannot be stored
    refuses its own change and lets the others through."""

    id = serializers.UUIDField(help_text="made on the device; the same id is carried out once")
    type = serializers.ChoiceField(choices=list(shopping.KINDS))
    item = serializers.UUIDField(required=False, help_text="add: the id of the new row")
    items = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        allow_empty=False,
        max_length=1000,
        help_text="the rows that the person saw in the line",
    )
    name = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    amount_milli = StrictInt(
        required=False, allow_null=True, help_text="thousandths of `unit`; null = no amount"
    )
    unit = serializers.CharField(required=False, allow_blank=True, max_length=20)
    note = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    section = serializers.CharField(required=False, max_length=20)

    def validate(self, attrs):
        missing = NEEDS.get(attrs["type"], {"items"}) - attrs.keys()
        if missing:
            raise serializers.ValidationError(f"{attrs['type']} needs {', '.join(sorted(missing))}")
        return attrs


class ShoppingChangesSerializer(serializers.Serializer):
    member = StrictInt(help_text="the member the device made the changes as")
    changes = serializers.ListField(
        child=ShoppingChangeSerializer(), allow_empty=False, max_length=shopping.MAX_CHANGES
    )


class ShoppingItemSerializer(serializers.Serializer):
    uid = serializers.UUIDField()
    name = serializers.CharField()
    amount_milli = serializers.IntegerField(allow_null=True)
    unit = serializers.ChoiceField(choices=[*Unit.values, ""])
    note = serializers.CharField()
    ticked = serializers.BooleanField()
    section = serializers.ChoiceField(choices=Section.choices)


class ShoppingListSerializer(serializers.Serializer):
    revision = serializers.IntegerField(
        help_text="grows with every change; an answer with a smaller one is an older list"
    )
    items = ShoppingItemSerializer(many=True)


class ShoppingResultSerializer(serializers.Serializer):
    id = serializers.UUIDField(source="uid")
    result = serializers.ChoiceField(choices=["done", "gone", "refused"])
    code = serializers.CharField(allow_null=True)


class ShoppingChangesResultSerializer(serializers.Serializer):
    results = ShoppingResultSerializer(many=True)
    list = ShoppingListSerializer()


class ShoppingSuggestionSerializer(serializers.Serializer):
    name = serializers.CharField()
    section = serializers.ChoiceField(choices=Section.choices)
