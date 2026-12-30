"""`POST /demo/api/demo/start` (085)."""

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from accounts.api.csrf import CsrfProtectedAPIView
from accounts.api.throttles import DemoThrottle
from accounts.models import Profile
from ledger.errors import LedgerError
from sharelo.demo import demos, household, schemas
from sharelo.net import client_ip


class DemoStartSerializer(serializers.Serializer):
    group_id = serializers.IntegerField(
        allow_null=True, help_text="The household; null when the visitor left it"
    )
    ends_at = serializers.DateTimeField()


class DemoStartView(CsrfProtectedAPIView):
    throttle_classes = [DemoThrottle]

    @extend_schema(request=None, responses=DemoStartSerializer)
    def post(self, request):
        # The cookie is sent only under /demo, so the plain address could never find a demo again.
        if not getattr(request, "starts_demo", False):
            raise LedgerError("not_found")
        started = demos.start(request.COOKIES.get(demos.COOKIE), client_ip(request))
        with schemas.inside(started.demo.schema):
            visitor = Profile.objects.get(user__username=household.VISITOR)
            group_id = visitor.main_group_id
        ends_at = demos.ends_at(started.demo)
        response = Response(DemoStartSerializer({"group_id": group_id, "ends_at": ends_at}).data)
        response.set_cookie(
            demos.COOKIE,
            started.key,
            expires=ends_at,
            path=demos.COOKIE_PATH,
            secure=settings.SESSION_COOKIE_SECURE,
            httponly=True,
            samesite="Lax",
        )
        return response
