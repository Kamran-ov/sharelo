from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from ledger.api.access import GroupScopedView, profile_of
from ledger.api.receipt_views import ReceiptScopedView
from ledger.errors import LedgerError
from pantry.api import serializers as sz
from pantry.services import pantry, receipt_reading, shopping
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


class ReadReceiptView(ReceiptScopedView):
    """Reads a receipt photo of an expense with Claude (095). The same photo is read once."""

    @extend_schema(request=None, responses=sz.ReceiptReadingSerializer)
    def post(self, request, group_id, eid, public_id):
        expense = self.expense(eid)
        receipt_reading.require_pantry(self.group)
        row = receipt_reading.read_stored(self.group, expense, public_id, self.me.profile)
        shown = receipt_reading.shown(self.group, row, expense)
        return Response(sz.ReceiptReadingSerializer(shown).data)


class ReadPhotoView(GroupScopedView):
    """Reads a new photo of a receipt (095). The photo is not kept."""

    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": sz.ReceiptPhotoSerializer},
        responses=sz.ReceiptReadingSerializer,
    )
    def post(self, request, group_id):
        receipt_reading.require_pantry(self.group)
        body = sz.ReceiptPhotoSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        file = body.validated_data["file"]
        row = receipt_reading.read_new(self.group, file, file.size, self.me.profile)
        return Response(sz.ReceiptReadingSerializer(receipt_reading.shown(self.group, row)).data)


class ConfirmReadingView(GroupScopedView):
    """Brings the checked lines home, once for the whole group (095)."""

    @extend_schema(request=sz.ConfirmReadingSerializer, responses=sz.ConfirmedReadingSerializer)
    def post(self, request, group_id, uid):
        body = sz.ConfirmReadingSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        sent = body.validated_data
        put = [
            (Arrival(**{k: v for k, v in line.items() if k != "line"}), line.get("line"))
            for line in sent["put"]
        ]
        done = receipt_reading.confirm(
            self.group, uid, sent.get("on"), put, sent["finish"], self.me.profile
        )
        shown = {"already": done.already, "list": done.answer.list, "pantry": done.answer.pantry}
        return Response(sz.ConfirmedReadingSerializer(shown).data)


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
