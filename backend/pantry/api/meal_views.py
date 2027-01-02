"""096: meals from what is at home. Every answer is the whole page after the change."""

from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from ledger.api.access import GroupScopedView
from pantry.api import meal_serializers as sz
from pantry.services import meals, meals_asking
from pantry.services.receipt_reading import require_pantry
from pantry.services.state import Used


class MealsScopedView(GroupScopedView):
    def page(self) -> Response:
        return Response(sz.MealsSerializer(meals.read(self.group)).data)

    def sent(self, serializer: type) -> dict:
        """The checked body of a change."""
        require_pantry(self.group)
        body = serializer(data=self.request.data)
        body.is_valid(raise_exception=True)
        return body.validated_data


class MealsView(MealsScopedView):
    """The rules, the last ideas, favourites and the plan, against the pantry as it is now."""

    @extend_schema(responses=sz.MealsSerializer)
    def get(self, request, group_id):
        return self.page()


class AskView(MealsScopedView):
    """Asks Claude "What can we cook?": one call, and one more when `round.again` says so."""

    @extend_schema(request=sz.AskSerializer, responses=sz.MealsSerializer)
    def post(self, request, group_id):
        sent = self.sent(sz.AskSerializer)
        uid = sent.pop("id")
        meals_asking.ask(self.group, uid, meals_asking.Choices(**sent), self.me.profile)
        return self.page()


class FoodRulesView(MealsScopedView):
    """One word of the basics or the food rules."""

    @extend_schema(request=sz.FoodRuleSerializer, responses=sz.MealsSerializer)
    def post(self, request, group_id):
        sent = self.sent(sz.FoodRuleSerializer)
        meals.set_rule(self.group, sent["kind"], sent["name"], sent["on"])
        return self.page()


class MealView(MealsScopedView):
    @extend_schema(request=sz.MealMarksSerializer, responses=sz.MealsSerializer)
    def patch(self, request, group_id, uid):
        sent = self.sent(sz.MealMarksSerializer)
        meals.mark(self.group, uid, sent.get("favourite"), sent.get("not_this"))
        return self.page()


class PlanView(MealsScopedView):
    @extend_schema(request=sz.PlanMealSerializer, responses=sz.MealsSerializer)
    def post(self, request, group_id):
        sent = self.sent(sz.PlanMealSerializer)
        meals.plan(self.group, sent["id"], sent["meal"], sent["day"])
        return self.page()


class PlannedMealView(MealsScopedView):
    @extend_schema(responses=sz.MealsSerializer)
    def delete(self, request, group_id, uid):
        require_pantry(self.group)
        meals.unplan(self.group, uid)
        return self.page()


class CookedView(MealsScopedView):
    """ "We cooked this": lowers the pantry, once for the whole group."""

    @extend_schema(request=sz.CookedSerializer, responses=sz.CookedResultSerializer)
    def post(self, request, group_id, uid):
        sent = self.sent(sz.CookedSerializer)
        used = [Used(**u) for u in sent["used"]]
        done = meals.cook(self.group, uid, sent["after"], sent.get("on"), used, self.me.profile)
        shown = {
            "already": done.already,
            "list": done.answer.list,
            "pantry": done.answer.pantry,
            "meals": meals.read(self.group),
        }
        return Response(sz.CookedResultSerializer(shown).data)
