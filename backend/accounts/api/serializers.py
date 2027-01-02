from rest_framework import serializers


class RegisterSerializer(serializers.Serializer):
    email = serializers.CharField(allow_blank=True)
    password = serializers.CharField(trim_whitespace=False, allow_blank=True)
    display_name = serializers.CharField(allow_blank=True)


class SignUpSerializer(serializers.Serializer):
    email = serializers.CharField(allow_blank=True)
    display_name = serializers.CharField(allow_blank=True)


class SignUpConfirmSerializer(serializers.Serializer):
    token = serializers.CharField(allow_blank=True)
    password = serializers.CharField(trim_whitespace=False, allow_blank=True)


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
    must_confirm = serializers.BooleanField()
    has_password = serializers.BooleanField()
    google_linked = serializers.BooleanField()


class GuestRefusedSerializer(serializers.Serializer):
    member_id = serializers.IntegerField()
    group_id = serializers.IntegerField()
    code = serializers.CharField()


class VersionSerializer(serializers.Serializer):
    commit = serializers.CharField(allow_null=True)
    deployed_at = serializers.CharField(allow_null=True)


class MeDemoSerializer(serializers.Serializer):
    ends_at = serializers.DateTimeField()


class MeAiSerializer(serializers.Serializer):
    agreed = serializers.BooleanField(help_text="to the text of today; else show it first")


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
    ai = MeAiSerializer(
        allow_null=True, help_text="reading receipts (095); null = not for this person"
    )
    time_zone = serializers.CharField(help_text="IANA zone timestamps' dates are shown in (044)")
    version = VersionSerializer()
    demo = MeDemoSerializer(required=False, allow_null=True, help_text="Only in a demo (085)")


class SignUpResultSerializer(serializers.Serializer):
    me = MeSerializer()
    group_id = serializers.IntegerField(
        allow_null=True, help_text="Open this group: the person is in it"
    )
    join_token = serializers.CharField(
        allow_null=True, help_text="Open this share link: invited, but not in the group yet"
    )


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
    prices = StrictBooleanField(required=False)
    reminders = StrictBooleanField(required=False)


class PushKeysSerializer(serializers.Serializer):
    p256dh = serializers.CharField(max_length=200)
    auth = serializers.CharField(max_length=100)


class PushSubscribeSerializer(serializers.Serializer):
    endpoint = serializers.CharField(max_length=2000)
    keys = PushKeysSerializer()


class PushUnsubscribeSerializer(serializers.Serializer):
    endpoint = serializers.CharField(max_length=2000)


class EmailChangeSerializer(serializers.Serializer):
    new_email = serializers.CharField(allow_blank=True)
    password = serializers.CharField(trim_whitespace=False, allow_blank=True)


class EmailChangeConfirmSerializer(serializers.Serializer):
    token = serializers.CharField(allow_blank=True)


class EmailChangeResultSerializer(serializers.Serializer):
    email = serializers.CharField()


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(trim_whitespace=False, allow_blank=True)
    new_password = serializers.CharField(trim_whitespace=False, allow_blank=True)


class PaymentDetailsSerializer(serializers.Serializer):
    revolut = serializers.CharField(allow_blank=True)
    wise = serializers.CharField(allow_blank=True)
    paypal = serializers.CharField(allow_blank=True)
    iban = serializers.CharField(allow_blank=True)
    iban_holder = serializers.CharField(allow_blank=True)


class PaymentDetailsChangeSerializer(serializers.Serializer):
    """Only what is sent changes. Not trimmed here: the service refuses a line break."""

    revolut = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    wise = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    paypal = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    iban = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    iban_holder = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    password = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    id_token = serializers.CharField(required=False)


class SoloGroupSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    expense_count = serializers.IntegerField()


class DeletePreviewSerializer(serializers.Serializer):
    solo_groups = SoloGroupSerializer(many=True)
    shared_group_count = serializers.IntegerField()


class DeleteAccountSerializer(serializers.Serializer):
    confirm = serializers.CharField(allow_blank=True)
    password = serializers.CharField(trim_whitespace=False, allow_blank=True, required=False)
    id_token = serializers.CharField(required=False)
    solo_group_ids = serializers.ListField(child=serializers.IntegerField(), max_length=1000)
