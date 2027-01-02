"""`GET /api/about/` (084): the facts of the privacy page and the terms that differ per server. The
words are in `frontend/src/lib/legal.ts`. Public, and asks the database nothing."""

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from ledger.services import receipts
from pantry.services import receipt_reading


class LimitsSerializer(serializers.Serializer):
    groups = serializers.IntegerField()
    group_members = serializers.IntegerField()
    expenses_per_day = serializers.IntegerField()
    import_rows = serializers.IntegerField()
    receipt_mb = serializers.IntegerField()


class AboutSerializer(serializers.Serializer):
    operator_name = serializers.CharField(allow_null=True)
    operator_contact = serializers.CharField(allow_null=True)
    operator_address = serializers.CharField(allow_null=True, help_text="optional (090)")
    operator_register = serializers.CharField(
        allow_null=True, help_text="company number, optional (090)"
    )
    hosting = serializers.CharField(allow_null=True)
    backup_days = serializers.IntegerField()
    backup_remote_days = serializers.IntegerField(
        allow_null=True, help_text="null: backups do not leave the server"
    )
    receipt_days = serializers.IntegerField(help_text="until a deleted receipt is erased")
    behind_cloudflare = serializers.BooleanField()
    email_enabled = serializers.BooleanField()
    push_enabled = serializers.BooleanField()
    google_enabled = serializers.BooleanField()
    ai_enabled = serializers.BooleanField(help_text="receipts can be read by Claude (095)")
    ai_lines_days = serializers.IntegerField(help_text="until what was read is erased")
    demo_enabled = serializers.BooleanField()
    limits = LimitsSerializer()


class AboutView(APIView):
    authentication_classes: list = []

    @extend_schema(responses=AboutSerializer)
    def get(self, request):
        return Response(
            {
                "operator_name": settings.OPERATOR_NAME or None,
                "operator_contact": settings.OPERATOR_CONTACT or None,
                "operator_address": settings.OPERATOR_ADDRESS or None,
                "operator_register": settings.OPERATOR_REGISTER or None,
                "hosting": settings.HOSTING or None,
                "backup_days": settings.BACKUP_KEEP,
                "backup_remote_days": (
                    settings.BACKUP_REMOTE_DAYS if settings.BACKUP_REMOTE_ON else None
                ),
                "receipt_days": receipts.KEEP_DELETED.days,
                # Forced on by the server compose file: every request comes through the tunnel.
                "behind_cloudflare": settings.TRUST_CF_HEADER,
                "email_enabled": settings.EMAIL_ENABLED,
                "push_enabled": settings.PUSH_ENABLED,
                "google_enabled": bool(settings.GOOGLE_CLIENT_ID),
                "ai_enabled": bool(settings.ANTHROPIC_API_KEY),
                "ai_lines_days": receipt_reading.KEEP_LINES.days,
                "demo_enabled": settings.DEMO_OPEN,
                "limits": {
                    "groups": settings.LIMIT_GROUPS,
                    "group_members": settings.LIMIT_GROUP_MEMBERS,
                    "expenses_per_day": settings.LIMIT_EXPENSES_PER_DAY,
                    "import_rows": settings.LIMIT_IMPORT_ROWS,
                    "receipt_mb": settings.LIMIT_RECEIPT_MB,
                },
            }
        )
