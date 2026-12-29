from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from accounts.api.csrf import CsrfProtectedAPIView
from accounts.services.access import guest_ids
from ledger.api import serializers as sz
from ledger.api.access import GroupScopedView, profile_of, require_profile
from ledger.errors import LedgerError
from ledger.services import trip_summary, trips


class TripScopedView(GroupScopedView):
    """Every write answers with the whole card, so the screen needs no second request."""

    def card(self, status: int = 200) -> Response:
        return Response(sz.TripSerializer(trips.report(self.group, self.me)).data, status=status)


class TripView(TripScopedView):
    """What can still be spent today, for every date a device can have now (081)."""

    @extend_schema(responses=sz.TripSerializer)
    def get(self, request, group_id):
        return self.card()

    @extend_schema(request=sz.TripDatesSerializer, responses=sz.TripSerializer)
    def patch(self, request, group_id):
        require_profile(request)
        body = sz.TripDatesSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        if not body.validated_data:
            raise LedgerError("invalid_request", "nothing to change")
        self.group = trips.set_dates(self.group, dict(body.validated_data))
        return self.card()


class TripSummaryView(GroupScopedView):
    """What the trip cost (082). `finished_from` tells the page whether to show it yet."""

    @extend_schema(responses=sz.TripSummarySerializer)
    def get(self, request, group_id):
        return Response(sz.TripSummarySerializer(trip_summary.report(self.group, self.me)).data)


class TripCompareView(CsrfProtectedAPIView):
    """The trips of this session next to each other (082), guests included, as `groups/`."""

    @extend_schema(responses=sz.TripCompareSerializer)
    def get(self, request):
        found = trip_summary.compare(profile_of(request), guest_ids(request))
        return Response(sz.TripCompareSerializer(found).data)


class TripBudgetListView(TripScopedView):
    @extend_schema(request=sz.TripBudgetWriteSerializer, responses={201: sz.TripSerializer})
    def post(self, request, group_id):
        profile = require_profile(request)
        body = sz.TripBudgetWriteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        trips.create_budget(
            self.group,
            d["amount_cents"],
            profile,
            personal=d["person"] == "me",
            visible_to_others=d.get("visible_to_others"),
        )
        return self.card(201)


class TripBudgetDetailView(TripScopedView):
    @extend_schema(request=sz.TripBudgetUpdateSerializer, responses=sz.TripSerializer)
    def patch(self, request, group_id, tid):
        budget = trips.find(self.group, require_profile(request), tid)
        body = sz.TripBudgetUpdateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        if not body.validated_data:
            raise LedgerError("invalid_request", "nothing to change")
        trips.update_budget(budget, **body.validated_data)
        return self.card()

    @extend_schema(responses={204: None})
    def delete(self, request, group_id, tid):
        trips.delete_budget(trips.find(self.group, require_profile(request), tid))
        return Response(status=204)
