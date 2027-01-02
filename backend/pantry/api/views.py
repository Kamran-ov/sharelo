from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from ledger.api.access import GroupScopedView, profile_of
from ledger.errors import LedgerError
from pantry.api import serializers as sz
from pantry.services import pantry, shopping
from pantry.services.changes import carry_out
from pantry.services.state import Arrival, Change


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


class PantryView(GroupScopedView):
    """What is at home (094). Read every 5 seconds while somebody looks at it."""

    @extend_schema(responses=sz.PantrySerializer)
    def get(self, request, group_id):
        return Response(sz.PantrySerializer(pantry.read(self.group)).data)


def _change(sent: dict[str, Any]) -> Change:
    values = {k: v for k, v in sent.items() if k not in ("id", "type", "put")}
    put = [Arrival(**a) for a in sent.get("put", [])]
    return Change(uid=sent["id"], kind=sent["type"], put=put, **values)


class ShoppingChangesView(GroupScopedView):
    """Carries out the changes of one device to the list and the pantry, in order, each once."""

    @extend_schema(
        request=sz.ShoppingChangesSerializer, responses=sz.ShoppingChangesResultSerializer
    )
    def post(self, request, group_id):
        body = sz.ShoppingChangesSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        if body.validated_data["member"] != self.me.id:
            # Somebody else signed in meanwhile: these wait for the person who made them.
            raise LedgerError("other_member", "these changes were made as somebody else")
        sent = [_change(c) for c in body.validated_data["changes"]]
        answer = carry_out(self.group, sent, profile_of(request))
        return Response(sz.ShoppingChangesResultSerializer(answer).data)
