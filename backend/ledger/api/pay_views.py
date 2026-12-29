from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from ledger.api import serializers as sz
from ledger.api.access import GroupScopedView
from ledger.services import notifications, pay


class PayView(GroupScopedView):
    """How I can pay whom I owe (083). The only answer with somebody else's payment details."""

    @extend_schema(responses=sz.PayOutSerializer)
    def get(self, request, group_id, mid):
        return Response(sz.PayOutSerializer(pay.details(self.group, self.me, mid)).data)


class PaidView(GroupScopedView):
    """ "Yes, I paid": records it once, however often it is sent."""

    @extend_schema(
        request=sz.PaidSerializer,
        responses={200: sz.SettlementOutSerializer, 201: sz.SettlementOutSerializer},
    )
    def post(self, request, group_id, mid):
        pay.other_member(self.group, mid)  # 404 before the body is looked at
        body = sz.PaidSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        row, new = pay.record_paid(self.group, self.me, mid, **body.validated_data)
        if new:
            notifications.notify_settlement(row, self.me)
        return Response(sz.SettlementOutSerializer(row).data, status=201 if new else 200)


class RemindView(GroupScopedView):
    @extend_schema(request=None, responses=sz.RemindedSerializer)
    def post(self, request, group_id, mid):
        return Response({"sent": notifications.remind(self.group, self.me, mid)})
