from django.conf import settings
from django.contrib.auth import login, logout, update_session_auth_hash
from django.http import StreamingHttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.api import serializers
from accounts.api.csrf import CsrfProtectedAPIView
from accounts.api.throttles import AuthThrottle
from accounts.services import (
    account,
    auth,
    emails,
    export,
    google,
    password_reset,
    push,
    verification,
)
from accounts.services.access import GUEST_KEY, can_register, require_can_register
from ledger.errors import LedgerError
from ledger.models import Member
from ledger.services import groups
from sharelo.net import client_ip


def me_body(request, guest_refused: list[dict] | None = None) -> dict:
    user = request.user
    profile = getattr(user, "profile", None) if user.is_authenticated else None
    ids = request.session.get(GUEST_KEY) or []
    guests = sorted(Member.objects.filter(id__in=ids).values_list("id", flat=True)) if ids else []
    return {
        "authenticated": profile is not None,
        "profile": None
        if profile is None
        else {
            "id": profile.id,
            "display_name": profile.display_name,
            "email": user.email,
            "main_group_id": profile.main_group_id,
            "email_verified": profile.email_verified_at is not None,
            "has_password": user.has_usable_password(),
            "google_linked": bool(profile.google_sub),
        },
        "guest_memberships": guests,
        "guest_refused": guest_refused or [],
        "google_enabled": bool(settings.GOOGLE_CLIENT_ID),
        "registration_open": settings.REGISTRATION_OPEN,
        "can_register": can_register(request),
        "email_enabled": settings.EMAIL_ENABLED,
        "push_public_key": settings.VAPID_PUBLIC_KEY if settings.PUSH_ENABLED else None,
        # The zone every timestamp's date is shown in (044 class 18): the server's, never the
        # phone's — the zone "today", expense dates and rates are decided in.
        "time_zone": settings.TIME_ZONE,
        "version": {
            "commit": settings.SHARELO_COMMIT or None,
            "deployed_at": settings.SHARELO_DEPLOYED_AT or None,
        },
    }


def sign_in(request, user, status: int = 200) -> Response:
    # login() flushes the session when the user changes; guest memberships must survive it.
    guest_ids = list(request.session.get(GUEST_KEY) or [])
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    refused: list[dict] = []
    profile = getattr(user, "profile", None)
    if guest_ids and profile is None:
        request.session[GUEST_KEY] = guest_ids
    elif guest_ids:
        # The session's guest members become this profile's; only the refused ones stay guests.
        result = groups.adopt_guest_members(profile, guest_ids)
        request.session[GUEST_KEY] = result.kept
        refused = [{"member_id": m, "group_id": g, "code": c} for m, g, c in result.refused]
    return Response(me_body(request, refused), status=status)


@method_decorator(ensure_csrf_cookie, name="get")
class MeView(APIView):
    @extend_schema(responses=serializers.MeSerializer)
    def get(self, request):
        return Response(me_body(request))


class RegisterView(CsrfProtectedAPIView):
    throttle_classes = [AuthThrottle]

    @extend_schema(
        request=serializers.RegisterSerializer, responses={201: serializers.MeSerializer}
    )
    def post(self, request):
        # Before validation: a closed site must not reveal which emails are taken.
        require_can_register(request)
        data = serializers.RegisterSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        profile = auth.register(**data.validated_data)
        verification.send_after_register(profile, client_ip(request), emails.origin_of(request))
        return sign_in(request, profile.user, status=201)


class LoginView(CsrfProtectedAPIView):
    throttle_classes = [AuthThrottle]

    @extend_schema(request=serializers.LoginSerializer, responses=serializers.MeSerializer)
    def post(self, request):
        data = serializers.LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return sign_in(request, auth.authenticate_email(**data.validated_data))


class GoogleView(CsrfProtectedAPIView):
    throttle_classes = [AuthThrottle]

    @extend_schema(request=serializers.GoogleSerializer, responses=serializers.MeSerializer)
    def post(self, request):
        data = serializers.GoogleSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        claims = google.verify_id_token(data.validated_data["id_token"])
        profile = auth.login_with_google(claims, allow_create=can_register(request))
        return sign_in(request, profile.user)


class LogoutView(CsrfProtectedAPIView):
    @extend_schema(request=None, responses=serializers.MeSerializer)
    def post(self, request):
        # logout() flushes the session; free its guest names first so the link can offer them again.
        ids = request.session.get(GUEST_KEY) or []
        for member in Member.objects.filter(id__in=ids):
            groups.release_guest(member)
        logout(request)
        return Response(me_body(request))


class PasswordResetView(CsrfProtectedAPIView):
    throttle_classes = [AuthThrottle]

    @extend_schema(
        request=serializers.PasswordResetSerializer, responses=serializers.EmptySerializer
    )
    def post(self, request):
        data = serializers.PasswordResetSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        password_reset.request_reset(
            data.validated_data["email"], client_ip(request), emails.origin_of(request)
        )
        # The same body whether or not the account exists.
        return Response({})


class PasswordResetConfirmView(CsrfProtectedAPIView):
    throttle_classes = [AuthThrottle]

    @extend_schema(
        request=serializers.PasswordResetConfirmSerializer, responses=serializers.MeSerializer
    )
    def post(self, request):
        data = serializers.PasswordResetConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = password_reset.confirm_reset(**data.validated_data)
        return sign_in(request, user)


class VerifyEmailSendView(CsrfProtectedAPIView):
    @extend_schema(request=None, responses=serializers.EmptySerializer)
    def post(self, request):
        profile = getattr(request.user, "profile", None) if request.user.is_authenticated else None
        if profile is None:
            raise LedgerError("not_authenticated", "Sign in to verify your email.")
        verification.send_verification(profile, client_ip(request), emails.origin_of(request))
        return Response({})


class VerifyEmailConfirmView(CsrfProtectedAPIView):
    throttle_classes = [AuthThrottle]

    @extend_schema(
        request=serializers.VerifyEmailConfirmSerializer,
        responses=serializers.VerifyEmailResultSerializer,
    )
    def post(self, request):
        data = serializers.VerifyEmailConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        verification.confirm(data.validated_data["token"])
        return Response({"email_verified": True})


def _profile(request):
    profile = getattr(request.user, "profile", None) if request.user.is_authenticated else None
    if profile is None:
        raise LedgerError("not_authenticated", "Sign in to manage notifications.")
    return profile


class NotificationPrefsView(CsrfProtectedAPIView):
    @extend_schema(responses=serializers.NotificationPrefsSerializer)
    def get(self, request):
        return Response(push.preferences(_profile(request)))

    @extend_schema(
        request=serializers.NotificationPrefsSerializer,
        responses=serializers.NotificationPrefsSerializer,
    )
    def patch(self, request):
        profile = _profile(request)
        data = serializers.NotificationPrefsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(push.set_preferences(profile, dict(data.validated_data)))


class PushSubscriptionView(CsrfProtectedAPIView):
    @extend_schema(
        request=serializers.PushSubscribeSerializer, responses={201: serializers.EmptySerializer}
    )
    def post(self, request):
        profile = _profile(request)
        data = serializers.PushSubscribeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        push.subscribe(
            profile,
            d["endpoint"],
            d["keys"]["p256dh"],
            d["keys"]["auth"],
            request.headers.get("User-Agent", ""),
        )
        return Response({}, status=201)

    @extend_schema(request=serializers.PushUnsubscribeSerializer, responses={204: None})
    def delete(self, request):
        profile = _profile(request)
        data = serializers.PushUnsubscribeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        push.unsubscribe(profile, data.validated_data["endpoint"])
        return Response(status=204)


def _me(request):
    profile = getattr(request.user, "profile", None) if request.user.is_authenticated else None
    if profile is None:
        raise LedgerError("not_authenticated", "Sign in to manage your account.")
    return profile


class EmailChangeView(CsrfProtectedAPIView):
    throttle_classes = [AuthThrottle]

    @extend_schema(request=serializers.EmailChangeSerializer, responses=serializers.EmptySerializer)
    def post(self, request):
        profile = _me(request)
        data = serializers.EmailChangeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        account.request_email_change(
            profile, **data.validated_data, ip=client_ip(request), origin=emails.origin_of(request)
        )
        # The same body whether or not the new address already has an account.
        return Response({})


class EmailChangeConfirmView(CsrfProtectedAPIView):
    throttle_classes = [AuthThrottle]

    @extend_schema(
        request=serializers.EmailChangeConfirmSerializer,
        responses=serializers.EmailChangeResultSerializer,
    )
    def post(self, request):
        data = serializers.EmailChangeConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        new = account.confirm_email_change(data.validated_data["token"], emails.origin_of(request))
        return Response({"email": new})


class PasswordChangeView(CsrfProtectedAPIView):
    throttle_classes = [AuthThrottle]

    @extend_schema(
        request=serializers.PasswordChangeSerializer, responses=serializers.EmptySerializer
    )
    def post(self, request):
        profile = _me(request)
        data = serializers.PasswordChangeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        account.change_password(profile.user, **data.validated_data)
        # This session keeps working; every other session's auth hash no longer matches.
        update_session_auth_hash(request, profile.user)
        return Response({})


class ExportView(APIView):
    @extend_schema(responses={(200, "application/json"): dict})
    def get(self, request):
        profile = _me(request)
        response = StreamingHttpResponse(
            export.iter_export(profile), content_type="application/json"
        )
        response["Content-Disposition"] = f'attachment; filename="{export.filename()}"'
        return response


class DeleteAccountView(CsrfProtectedAPIView):
    def get_throttles(self):
        # Only the password-checking POST; the preview is read on every sheet opening.
        return [AuthThrottle()] if self.request.method == "POST" else []

    @extend_schema(responses=serializers.DeletePreviewSerializer)
    def get(self, request):
        preview = account.delete_preview(_me(request))
        return Response(
            {
                "solo_groups": [
                    {"id": g.id, "name": g.name, "expense_count": g.expense_count}
                    for g in preview.solo_groups
                ],
                "shared_group_count": preview.shared_group_count,
            }
        )

    @extend_schema(request=serializers.DeleteAccountSerializer, responses=serializers.MeSerializer)
    def post(self, request):
        profile = _me(request)
        data = serializers.DeleteAccountSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        account.check_confirm_word(d["confirm"])
        claims = google.verify_id_token(d["id_token"]) if d.get("id_token") else None
        account.reauthenticate(profile, d.get("password"), claims)
        account.delete_account(profile, d["solo_group_ids"])
        logout(request)
        return Response(me_body(request))
