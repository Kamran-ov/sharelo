from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from accounts.api.csrf import CsrfProtectedAPIView
from ai import consent
from ledger.api.access import require_profile
from ledger.api.serializers import StrictInt


class AiConsentSerializer(serializers.Serializer):
    version = StrictInt(help_text="of the text that was shown")


class ConsentView(CsrfProtectedAPIView):
    """Agreeing that receipts are read by Claude (095), and taking it back."""

    @extend_schema(request=AiConsentSerializer, responses={204: None})
    def post(self, request):
        profile = require_profile(request)
        body = AiConsentSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        consent.agree(profile, body.validated_data["version"])
        return Response(status=204)

    @extend_schema(responses={204: None})
    def delete(self, request):
        consent.take_back(require_profile(request))
        return Response(status=204)
