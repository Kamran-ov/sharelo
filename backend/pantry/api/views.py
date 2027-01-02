from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from ledger.api.access import GroupScopedView, profile_of
from ledger.errors import LedgerError
from pantry.api import serializers as sz
from pantry.services import shopping


class ShoppingListView(GroupScopedView):
    """The open and the ticked rows. Read every 5 seconds while somebody looks at the list."""

    @extend_schema(responses=sz.ShoppingListSerializer)
    def get(self, request, group_id):
        return Response(sz.ShoppingListSerializer(shopping.read(self.group)).data)


class ShoppingSuggestionsView(GroupScopedView):
    """What the group bought before, for typing."""

    @extend_schema(responses=sz.ShoppingSuggestionSerializer(many=True))
    def get(self, request, group_id):
        found = shopping.suggestions(self.group)
        return Response(sz.ShoppingSuggestionSerializer(found, many=True).data)


class ShoppingChangesView(GroupScopedView):
    """Carries out the changes of one device, in order, each once."""

    @extend_schema(
        request=sz.ShoppingChangesSerializer, responses=sz.ShoppingChangesResultSerializer
    )
    def post(self, request, group_id):
        body = sz.ShoppingChangesSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        if body.validated_data["member"] != self.me.id:
            # Somebody else signed in meanwhile: these wait for the person who made them.
            raise LedgerError("other_member", "these changes were made as somebody else")
        changes = [
            shopping.Change(
                uid=c["id"],
                kind=c["type"],
                **{k: v for k, v in c.items() if k not in ("id", "type")},
            )
            for c in body.validated_data["changes"]
        ]
        results, shown = shopping.carry_out(self.group, changes, profile_of(request))
        answer = {"results": results, "list": shown}
        return Response(sz.ShoppingChangesResultSerializer(answer).data)
