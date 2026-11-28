from rest_framework import serializers


class RegisterSerializer(serializers.Serializer):
    email = serializers.CharField(allow_blank=True)
    password = serializers.CharField(trim_whitespace=False, allow_blank=True)
    display_name = serializers.CharField(allow_blank=True)


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField(allow_blank=True)
    password = serializers.CharField(trim_whitespace=False, allow_blank=True)


class PasswordResetSerializer(serializers.Serializer):
    email = serializers.CharField(allow_blank=True)


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(allow_blank=True)
    token = serializers.CharField(allow_blank=True)
    new_password = serializers.CharField(trim_whitespace=False, allow_blank=True)


class VerifyEmailConfirmSerializer(serializers.Serializer):
    token = serializers.CharField(allow_blank=True)


class VerifyEmailResultSerializer(serializers.Serializer):
    email_verified = serializers.BooleanField()


class EmptySerializer(serializers.Serializer):
    pass


class GoogleSerializer(serializers.Serializer):
    id_token = serializers.CharField()


class MeProfileSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    display_name = serializers.CharField()
    email = serializers.CharField()
    main_group_id = serializers.IntegerField(allow_null=True)
    email_verified = serializers.BooleanField()


class GuestRefusedSerializer(serializers.Serializer):
    member_id = serializers.IntegerField()
    group_id = serializers.IntegerField()
    code = serializers.CharField()


class VersionSerializer(serializers.Serializer):
    commit = serializers.CharField(allow_null=True)
    deployed_at = serializers.CharField(allow_null=True)


class MeSerializer(serializers.Serializer):
    authenticated = serializers.BooleanField()
    profile = MeProfileSerializer(allow_null=True)
    guest_memberships = serializers.ListField(child=serializers.IntegerField())
    guest_refused = GuestRefusedSerializer(many=True)
    google_enabled = serializers.BooleanField()
    registration_open = serializers.BooleanField()
    can_register = serializers.BooleanField()
    email_enabled = serializers.BooleanField()
    push_public_key = serializers.CharField(allow_null=True)
    version = VersionSerializer()


class StrictBooleanField(serializers.BooleanField):
    """JSON true/false only: "yes" or 1 is a client bug, not a preference."""

    def to_internal_value(self, data):
        if not isinstance(data, bool):
            self.fail("invalid", input=data)
        return data


class NotificationPrefsSerializer(serializers.Serializer):
    expenses = StrictBooleanField(required=False)
    payments = StrictBooleanField(required=False)
    weekly = StrictBooleanField(required=False)
    budgets = StrictBooleanField(required=False)


class PushKeysSerializer(serializers.Serializer):
    p256dh = serializers.CharField(max_length=200)
    auth = serializers.CharField(max_length=100)


class PushSubscribeSerializer(serializers.Serializer):
    endpoint = serializers.CharField(max_length=2000)
    keys = PushKeysSerializer()


class PushUnsubscribeSerializer(serializers.Serializer):
    endpoint = serializers.CharField(max_length=2000)
