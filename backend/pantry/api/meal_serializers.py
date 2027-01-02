"""096: meals from what is at home."""

from rest_framework import serializers

from accounts.api.serializers import StrictBooleanField
from ledger.api.serializers import BoundedDate, StrictInt
from pantry.api.serializers import AMOUNT_HELP, PantrySerializer, ShoppingListSerializer
from pantry.models import RuleKind, Unit
from pantry.services import meals_asking as asking

UNITS = [*Unit.values, ""]
RESULTS = ["home", "basic", "short", "kept", "missing"]


# ---- what the page shows ----


class MealIngredientSerializer(serializers.Serializer):
    name = serializers.CharField(help_text="our product's name, else the word of the answer")
    word = serializers.CharField(help_text="what Claude called it")
    amount_milli = serializers.IntegerField(allow_null=True, help_text=AMOUNT_HELP)
    unit = serializers.ChoiceField(choices=UNITS)
    result = serializers.ChoiceField(
        choices=RESULTS,
        help_text="home; basic = one of the group's basics; short = not enough; kept = promised to "
        "a planned meal; missing. The last three have to be bought",
    )
    lacks_milli = serializers.IntegerField(
        allow_null=True, help_text="what to buy, once per product; null = no amount is known"
    )
    lacks_unit = serializers.ChoiceField(choices=UNITS)
    kept_for = serializers.CharField(help_text="kept: the title of the planned meal")


class MealSoonSerializer(serializers.Serializer):
    name = serializers.CharField()
    date = serializers.DateField()
    estimate = serializers.BooleanField()


class MealUseSerializer(serializers.Serializer):
    """For "We cooked this": one product that is in the pantry."""

    name = serializers.CharField()
    packs = serializers.ListField(child=serializers.UUIDField())
    need_milli = serializers.IntegerField(
        allow_null=True, help_text="null = nobody knows how much is used: ask what is left"
    )
    have_milli = serializers.IntegerField(allow_null=True)
    unit = serializers.ChoiceField(choices=UNITS)


class MealSerializer(serializers.Serializer):
    uid = serializers.UUIDField()
    title = serializers.CharField()
    minutes = serializers.IntegerField()
    people = serializers.IntegerField()
    nearest = serializers.BooleanField(help_text="it did not fit; the nearest to what is at home")
    favourite = serializers.BooleanField()
    not_this = serializers.BooleanField()
    times_cooked = serializers.IntegerField(help_text="send it as `after` when it is cooked")
    last_cooked_on = serializers.DateField(allow_null=True)
    can_cook = serializers.BooleanField(help_text="nothing is missing and no rule forbids it")
    missing = serializers.IntegerField(help_text="how many products have to be bought")
    forbidden = serializers.CharField(help_text='the "never use" word it contains, or empty')
    soon = MealSoonSerializer(many=True, help_text='"use soon" products it uses')
    ingredients = MealIngredientSerializer(many=True)
    uses = MealUseSerializer(many=True)
    steps = serializers.ListField(child=serializers.CharField())


class MealNeverSerializer(serializers.Serializer):
    name = serializers.CharField()
    meals = serializers.IntegerField()


class MealLeftOutSerializer(serializers.Serializer):
    """How many ideas were dropped, and why."""

    never = MealNeverSerializer(many=True)
    not_this = serializers.IntegerField()
    time = serializers.IntegerField()
    missing = serializers.IntegerField()
    same = serializers.IntegerField()


class MealRoundSerializer(serializers.Serializer):
    uid = serializers.UUIDField()
    people = serializers.IntegerField()
    meal = serializers.ChoiceField(choices=asking.MEALS)
    minutes = serializers.IntegerField(allow_null=True)
    buy = serializers.IntegerField()
    asked_at = serializers.DateTimeField()
    short = serializers.BooleanField(help_text="fewer than two ideas fit")
    again = serializers.BooleanField(help_text="send the same question once more")
    left_out = MealLeftOutSerializer()
    meals = MealSerializer(many=True)


class PlannedMealSerializer(serializers.Serializer):
    uid = serializers.UUIDField()
    day = serializers.DateField(help_text="a day that is over: was it cooked?")
    meal = MealSerializer()


class PastPackSerializer(serializers.Serializer):
    name = serializers.CharField()
    best_before = serializers.DateField()


class KeptProductSerializer(serializers.Serializer):
    name = serializers.CharField()
    amount_milli = serializers.IntegerField(allow_null=True, help_text="null = all of it")
    unit = serializers.ChoiceField(choices=UNITS)


class MealsSerializer(serializers.Serializer):
    basics = serializers.ListField(child=serializers.CharField())
    never = serializers.ListField(child=serializers.CharField())
    diet = serializers.ListField(child=serializers.CharField())
    dislikes = serializers.ListField(child=serializers.CharField())
    at_home = serializers.IntegerField(help_text="products a question can use; 0 = do not ask")
    past = PastPackSerializer(many=True, help_text="left out: a typed date is over")
    kept = KeptProductSerializer(many=True, help_text="promised to planned meals")
    asking = serializers.BooleanField(help_text="somebody is waiting for Claude")
    round = MealRoundSerializer(allow_null=True, help_text="the last answered question")
    favourites = MealSerializer(many=True)
    plan = PlannedMealSerializer(many=True)


# ---- what people send ----


class AskSerializer(serializers.Serializer):
    id = serializers.UUIDField(help_text="made on the device; the same id is asked at most twice")
    people = StrictInt(min_value=1, max_value=12)
    meal = serializers.ChoiceField(choices=asking.MEALS)
    minutes = StrictInt(allow_null=True, help_text="15, 30, 60 or null")
    buy = StrictInt(help_text="0 or 3")
    language = serializers.RegexField(
        r"\A[a-z]{2,3}\Z", help_text="the browser's language, without a country"
    )

    def validate_minutes(self, value):
        if value is not None and value not in asking.MINUTES:
            raise serializers.ValidationError("15, 30, 60 or null")
        return value

    def validate_buy(self, value):
        if value not in asking.BUY:
            raise serializers.ValidationError("0 or 3")
        return value


class FoodRuleSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=RuleKind.values)
    name = serializers.CharField(allow_blank=True, max_length=1000)
    on = StrictBooleanField(help_text="false takes the word away")


class MealMarksSerializer(serializers.Serializer):
    favourite = StrictBooleanField(required=False)
    not_this = StrictBooleanField(required=False, help_text="not suggested again for 30 days")


class PlanMealSerializer(serializers.Serializer):
    id = serializers.UUIDField(help_text="made on the device; the same id moves the meal")
    meal = serializers.UUIDField()
    day = BoundedDate(help_text="today or one of the next six days")


class UsedSerializer(serializers.Serializer):
    packs = serializers.ListField(
        child=serializers.UUIDField(), allow_empty=False, max_length=500, help_text="of one product"
    )
    amount_milli = StrictInt(required=False, allow_null=True, help_text="used, not left")
    unit = serializers.CharField(required=False, allow_blank=True, max_length=20)
    left = serializers.CharField(
        required=False, max_length=20, help_text="instead of an amount: little or none"
    )


class CookedSerializer(serializers.Serializer):
    after = StrictInt(min_value=0, help_text="`times_cooked` when the screen was opened")
    on = BoundedDate(required=False, help_text="the day on the phone; absent = the server's today")
    used = serializers.ListField(child=UsedSerializer(), max_length=asking.MAX_INGREDIENTS)


class CookedResultSerializer(serializers.Serializer):
    already = serializers.BooleanField(help_text="entered before; nothing was changed")
    list = ShoppingListSerializer()
    pantry = PantrySerializer()
    meals = MealsSerializer()
